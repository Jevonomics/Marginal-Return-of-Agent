"""A fake model and a fake provider that keeps its own bill. Free. Used to test the harness."""
import hashlib
import json
import random
import re
import threading
import time

from .agent import COMPACT, NOTES
from .money import MODEL_IDS, cost
from .providers import Fatal, Interrupted, MaybeBilled, NotBilled


def h(*a):
    return int.from_bytes(hashlib.sha256("|".join(map(str, a)).encode()).digest()[:8], "big") / 2**64


class MockAPI:
    def __init__(self, provider, policy, bill_path=None, cache_rate=1.0, timeout_rate=0.0, reject_rate=0.0, broken_rate=0.0, delay=0.0, model=None, seed=0):
        self.p, self.policy, self.bill_path, self.cache = provider, policy, bill_path, cache_rate
        self.timeout_rate, self.reject_rate, self.broken_rate, self.delay = timeout_rate, reject_rate, broken_rate, delay
        self.model, self.rng, self.lock = model or MODEL_IDS[provider], random.Random(seed), threading.Lock()
        self.billed = self.calls = self.answered = self.in_flight = self.max_in_flight = 0
        self.prev = {}

    def call(self, body, meta):
        with self.lock:
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
            r1, r2, r3, d = (self.rng.random() for _ in range(4))
        try:
            if self.delay:
                time.sleep(self.delay * (0.5 + d))
            if r1 < self.reject_rate:
                raise NotBilled("HTTP 429", 0.0)
            check(self.p, body)
            text = json.dumps(body["messages"])
            prompt = len(text) // 4 + 400
            msg, out = self.policy(body, meta)
            out = min(out, body["max_tokens"])
            finish = "tool_calls" if msg.get("tool_calls") else "stop"
            if self.policy.greedy:
                out = body["max_tokens"]
            with self.lock:
                known = min(self.prev.get(meta["session"], 0), prompt)
                self.prev[meta["session"]] = prompt
                cached = int(known * self.cache)
                c = cost(self.p, prompt, cached, out)
                self.billed += c
                self.calls += 1
                if self.bill_path:
                    with open(self.bill_path, "a") as f:
                        f.write(f"{meta['run']} {meta['round']} {meta['agent']} {c}\n")
            if r2 < self.timeout_rate:
                raise MaybeBilled("timeout")   # billed, but we never see the reply
            with self.lock:
                self.answered += 1
            if r3 < self.broken_rate:
                raise Interrupted({"message": {}, "finish": "aborted", "model": self.model, "usage": {"prompt": prompt, "cached": cached, "output": out, "reasoning": 0}})
            return {"message": {"role": "assistant", **msg}, "finish": finish, "model": self.model, "fingerprint": None, "raw_usage": {},
                    "usage": {"prompt": prompt, "cached": cached, "output": out, "reasoning": 0}}
        finally:
            with self.lock:
                self.in_flight -= 1


def check(provider, body):
    """Rules from the providers' documentation; breaking one is an HTTP 400."""
    allowed = {"model", "messages", "tools", "max_tokens", "reasoning_effort"} | ({"thinking"} if provider == "deepseek" else set())
    if set(body) - allowed:
        raise Fatal(f"HTTP 400: unknown or unsupported {set(body) - allowed}")
    json.dumps(body, ensure_ascii=False).encode()          # must be valid UTF-8
    if provider == "muse" and body.get("reasoning_effort") == "none":
        raise Fatal("HTTP 400: reasoning_effort none")
    open_calls = []
    for m in body["messages"]:
        if m["role"] == "tool":
            if m["tool_call_id"] not in open_calls:
                raise Fatal("HTTP 400: tool result without a call")
            open_calls.remove(m["tool_call_id"])
            continue
        if open_calls:
            raise Fatal("HTTP 400: tool call without a result")
        if m["role"] == "assistant":
            open_calls = [t["id"] for t in m.get("tool_calls") or []]
            for t in m.get("tool_calls") or []:
                json.loads(t["function"]["arguments"])
            thinking = body.get("thinking", {}).get("type") != "disabled"
            if provider == "deepseek" and thinking and "reasoning_content" not in m:
                raise Fatal("HTTP 400: reasoning_content must be passed back")
            if not m.get("content") and not m.get("tool_calls"):
                raise Fatal("HTTP 400: empty assistant message")


def tc(n, name, **args):
    return {"id": f"c{n}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class DoNothing:
    greedy = False

    def __call__(self, body, meta):
        return {"content": "Nothing to do."}, 20


class Worker:
    """Follows a sensible procedure: read the index, claim a module on the board, read its page, write its functions.

    It is a pure function of the conversation, so a resumed run behaves exactly like an uninterrupted one.
    projects: {run id: Project}. variant(meta) -> 'tuple' or 'dict' picks the handover format.
    """

    def __init__(self, projects, skill=1.0, tokens_per_fn=400, variant=None, greedy=False, coordinate=True):
        self.projects, self.skill, self.tokens, self.greedy = projects, skill, tokens_per_fn, greedy
        self.variant, self.coordinate = variant or (lambda meta: "tuple"), coordinate

    def source(self, p, f, meta):
        s = f.source
        if h(meta["run"], f.name, "skill") > self.skill:
            s = s.replace("return [r,", "return [None,") if f.kind == "consumer" else s.replace("return r", "return None")
        if self.variant(meta) == "dict":
            if f.kind == "producer":
                s += (f"\n_orig = {f.name}\ndef {f.name}(data):\n    a, (x, n, s) = _orig(data)\n    return a, {{'final': x, 'size': n, 'scalar': s}}\n")
            elif f.kind == "consumer":
                s = s.replace("x, size, scalar = handover", "x, size, scalar = handover['final'], handover['size'], handover['scalar']")
        return s

    def __call__(self, body, meta):
        p, msgs = self.projects[meta["run"]], body["messages"]
        has_board = any(t["function"]["name"] == "read_board" for t in body["tools"])
        done, claimed, taken, index = set(), [], set(), ""
        for m in msgs[1:]:
            c = m.get("content") or ""
            if m["role"] == "user" and c.startswith(NOTES):
                n = json.loads(c[len(NOTES):])
                done, claimed, taken, index = set(n["done"]), n["claimed"], set(n["taken"]), n["index"]
            for t in m.get("tool_calls") or []:
                a = json.loads(t["function"]["arguments"])
                if t["function"]["name"] == "write_file":
                    done.add(a["path"].split("/")[-1][:-3])
                if t["function"]["name"] == "read_file" and a["path"].startswith("spec/"):
                    claimed.append(a["path"][5:-3])
            if m["role"] == "tool":
                if m["tool_call_id"].startswith("cidx"):
                    index += c
                taken |= set(re.findall(r"CLAIM (m\d+)", c))
        if msgs[-1].get("content") == COMPACT:
            return {"content": json.dumps({"done": sorted(done), "claimed": claimed, "taken": sorted(taken), "index": index})}, 300
        if not index:
            calls = [tc("idx", "read_file", path="INDEX.md")] + ([tc(1, "read_board")] if has_board else [])
            return {"content": "", "tool_calls": calls}, 60
        mods = re.findall(r"spec/(m\d+)\.md", index)
        by_mod = p.modules()
        for c in claimed:
            for f in by_mod[c]:
                if f.name not in done:
                    return {"content": "", "tool_calls": [tc(1, "write_file", path=f.path, content=self.source(p, f, meta))]}, self.tokens
        avoid = set(claimed) | (taken if self.coordinate else set())
        free = [m for m in mods if m not in avoid]
        if not free:
            return {"content": "All modules are taken."}, 20
        order = lambda m: h(meta["session"], m)
        prompt = msgs[0]["content"]
        if (g := re.search(r"Yours is (m\d+)", prompt)):              # dice: in order from the starting module
            order = lambda m: (mods.index(m) - mods.index(g[1])) % len(mods)
        elif (g := re.search(r"You are member (\d+)", prompt)):       # king: own assignment first
            me, team = int(g[1]), int(re.search(r"Team size: (\d+)", prompt)[1])
            share = [mods[i * len(mods) // team:(i + 1) * len(mods) // team] for i in range(team)]
            if "You are the manager" in prompt and not any(t["function"]["name"] == "post_to_board" for m in msgs for t in m.get("tool_calls") or []):
                text = "\n".join(f"ASSIGN {i + 1} {s[0]} {s[-1]}" for i, s in enumerate(share))
                return {"content": "", "tool_calls": [tc(1, "post_to_board", message=text)]}, 200
            seen = re.search(rf"ASSIGN {me} (m\d+) (m\d+)", json.dumps(msgs))
            order = lambda m: (not (seen and seen[1] <= m <= seen[2]), m)
        pick = min(free, key=order)
        calls = [tc(1, "read_file", path=f"spec/{pick}.md")]
        if has_board:
            calls += [tc(2, "post_to_board", message=f"CLAIM {pick}"), tc(3, "read_board")]
        return {"content": "", "tool_calls": calls}, 80
