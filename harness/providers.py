"""The two paid APIs (Chat Completions format) and the errors a call can end in."""
import json
import os
import threading
import time
from pathlib import Path

from .money import MODEL_IDS, deepseek_peak

BASE = {"muse": "https://api.meta.ai/v1", "deepseek": "https://api.deepseek.com"}
KEY_VARS = {"muse": "META_API_KEY", "deepseek": "DEEPSEEK_API_KEY"}
APPROVALS = Path(__file__).parent.parent / "configs" / "approved_phases.json"


class NotBilled(Exception):
    """Refused before any work was done (rate limit, connection never opened). Retry."""
    def __init__(self, msg, wait=None):
        super().__init__(msg)
        self.wait = wait


class MaybeBilled(Exception):
    """Timeout, dropped connection or server error: the call may have been billed. Retry."""
    def __init__(self, msg, wait=None):
        super().__init__(msg)
        self.wait = wait


class Interrupted(Exception):
    """The service broke off its own reply and reported the usage. Retry."""
    def __init__(self, reply):
        super().__init__(reply["finish"])
        self.reply = reply


BROKEN_OFF = ("insufficient_system_resource", "aborted")


class Fatal(Exception):
    """The request itself is wrong. Do not retry."""


class NotApproved(RuntimeError):
    pass


class RateLimiter:
    """Keeps below requests and tokens per minute. First come, first served: otherwise small requests keep overtaking large ones."""

    def __init__(self, rpm, tpm):
        self.cap, self.level = {"r": rpm, "t": tpm}, {"r": rpm / 10, "t": tpm / 10}
        self.t = time.monotonic()
        self.lock = threading.Lock()
        self.next_ticket = self.serving = 0

    def wait(self, tokens):
        with self.lock:
            ticket, self.next_ticket = self.next_ticket, self.next_ticket + 1
        while True:
            with self.lock:
                now = time.monotonic()
                for k, c in self.cap.items():
                    self.level[k] = min(c / 10, self.level[k] + (now - self.t) * c / 60)
                self.t = now
                if ticket == self.serving and self.level["r"] >= 1 and self.level["t"] >= min(tokens, self.cap["t"] / 10):
                    self.level["r"] -= 1
                    self.level["t"] -= tokens
                    self.serving += 1
                    return
            time.sleep(0.05)


class HTTPProvider:
    """A paid API. Refuses to exist unless the owner has approved the phase."""

    def __init__(self, name, phase, rpm=2400, tpm=3_200_000):
        approved = json.loads(APPROVALS.read_text())
        if f"{name}:{phase}" not in approved:
            raise NotApproved(f"paid calls for {name}:{phase} are not approved in {APPROVALS.name}")
        import httpx
        self.httpx = httpx
        key = os.environ.get(KEY_VARS[name])
        if not key:
            raise NotApproved(f"environment variable {KEY_VARS[name]} is not set")
        self.name, self.model = name, MODEL_IDS[name]
        self.http = httpx.Client(base_url=BASE[name], headers={"Authorization": f"Bearer {key}"},
                                 timeout=httpx.Timeout(600, connect=20), limits=httpx.Limits(max_connections=256))
        self.limiter = RateLimiter(rpm, tpm)

    def call(self, body, meta):
        if self.name == "deepseek":
            while deepseek_peak():
                time.sleep(60)
        self.limiter.wait(len(json.dumps(body["messages"])) // 3 + body["max_tokens"])   # Meta counts the requested output too
        extra = {"prompt_cache_key": meta["session"]} if self.name == "muse" else {"user_id": meta["session"]}
        try:
            r = self.http.post("/chat/completions", json={**body, **extra})
        except (self.httpx.ConnectError, self.httpx.ConnectTimeout, self.httpx.PoolTimeout) as e:
            raise NotBilled(type(e).__name__) from None
        except self.httpx.HTTPError as e:
            raise MaybeBilled(type(e).__name__) from None
        if r.status_code == 429:
            raise NotBilled("HTTP 429", retry_after(r))
        if r.status_code >= 500:
            raise MaybeBilled(f"HTTP {r.status_code}", retry_after(r) or 60)
        if r.status_code != 200:
            raise Fatal(f"HTTP {r.status_code}: {r.text[:300]}")
        try:
            reply = parse(self.name, r.json())
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise MaybeBilled(f"unreadable reply: {type(e).__name__}") from None
        if reply["finish"] in BROKEN_OFF:
            raise Interrupted(reply)
        return reply


def retry_after(r):
    try:
        return min(300.0, float(r.headers.get("retry-after", "")))
    except ValueError:
        return None


def version(provider, d):
    """`deepseek-flash` is an alias that can move, so the fingerprint counts as part of its version."""
    return d["model"] + (f"|{d.get('system_fingerprint')}" if provider == "deepseek" else "")


def parse(provider, d):
    u = d["usage"]
    if provider == "deepseek":
        cached = u["prompt_cache_hit_tokens"]
    else:
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    c = d["choices"][0]
    return {"message": c["message"], "finish": c.get("finish_reason"), "model": version(provider, d),
            "fingerprint": d.get("system_fingerprint"), "raw_usage": u,
            "usage": {"prompt": u["prompt_tokens"], "cached": cached, "output": u["completion_tokens"],
                      "reasoning": (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0}}
