"""Every model call goes through here: reserve, call, save, settle, watch the alarms."""
import random
import threading
import time

from .money import CapReached, cost
from .agent import scrub
from .providers import Fatal, Interrupted, MaybeBilled, NotBilled


class AlarmTripped(RuntimeError):
    pass


class InfraFailure(RuntimeError):
    """The service failed repeatedly. The run is paused and can be resumed."""


class Alarms:
    """Alarms 4 and 5 and the model-version check. A tripped alarm stays until a person clears it."""
    WINDOW, RATIO = 50, 1.30
    FAIL_WINDOW, FAIL_MIN, FAIL_SHARE = 200, 50, 0.02

    def __init__(self, ledger, enabled=True):
        self.l, self.enabled = ledger, enabled
        ledger.db.execute("CREATE TABLE IF NOT EXISTS alarms(provider TEXT, seq INTEGER, msg TEXT, cleared TEXT, t REAL)")

    def tripped(self, provider):
        with self.l.lock:
            r = self.l.db.execute("SELECT msg FROM alarms WHERE provider=? AND cleared IS NULL", (provider,)).fetchone()
        return r and r[0]

    def clear(self, provider, note):
        """Calls made before clearing are not looked at again."""
        with self.l.lock:
            self.l.db.execute("UPDATE alarms SET cleared=?, seq=? WHERE provider=? AND cleared IS NULL", (note, self.l.seq, provider))

    def trip(self, provider, msg):
        with self.l.lock:
            self.l.db.execute("INSERT INTO alarms VALUES(?,?,?,NULL,?)", (provider, self.l.seq, msg, time.time()))
        raise AlarmTripped(f"{provider}: {msg}")

    def check(self, provider, model=None):
        if not self.enabled:
            return
        msg = self.tripped(provider)
        if msg:
            raise AlarmTripped(f"{provider}: {msg}")
        with self.l.lock:
            since = self.l.db.execute("SELECT COALESCE(MAX(seq),0) FROM alarms WHERE provider=? AND cleared IS NOT NULL", (provider,)).fetchone()[0]
            rows = self.l.db.execute("SELECT status, amount, meter FROM calls WHERE provider=? AND seq>? AND status!='reserved' ORDER BY seq DESC LIMIT ?",
                                     (provider, since, self.FAIL_WINDOW)).fetchall()
            first = self.l.db.execute("SELECT model FROM calls WHERE provider=? AND model IS NOT NULL AND seq>? ORDER BY seq LIMIT 1", (provider, since)).fetchone()
        done = [(a, m) for s, a, m in rows if s == "settled" and m][:self.WINDOW]
        if len(done) == self.WINDOW:
            real, meter = sum(a for a, _ in done), sum(m for _, m in done)
            if real > self.RATIO * meter:
                self.trip(provider, f"real cost is {real / meter:.2f} times the meter over the last {self.WINDOW} calls")
        bad = sum(s in ("kept", "released", "failed") for s, _, _ in rows)
        if len(rows) >= self.FAIL_MIN and bad > self.FAIL_SHARE * len(rows):
            self.trip(provider, f"{bad} of the last {len(rows)} calls were rejected or failed")
        if model and first and model != first[0]:
            self.trip(provider, f"model changed from {first[0]} to {model}")


class Client:
    def __init__(self, provider_name, api, ledger, phase, alarms=True, max_tries=8, max_parallel=128, backoff=2.0):
        self.name, self.api, self.ledger, self.phase = provider_name, api, ledger, phase
        self.alarms = Alarms(ledger, alarms)
        self.max_tries, self.backoff = max_tries, backoff
        self.gate = threading.Semaphore(max_parallel)
        self.stop = threading.Event()   # set when money or an alarm says stop
        self.reason = None

    def halt(self, why):
        self.reason = self.reason or str(why)
        self.stop.set()

    def call(self, body, meta, prompt_upper, save, meter):
        """save(call_id, reply) must be durable before it returns. meter(usage) -> cost on the experiment meter."""
        base = f"{meta['run']}/r{meta['round']}/a{meta['agent']}"
        n = 0
        while self.ledger.status(f"{base}/{n}") is not None:
            n += 1  # attempts made before a restart
        for attempt in range(self.max_tries):
            cid = f"{base}/{n + attempt}"
            with self.gate:
                if self.stop.is_set():
                    raise InfraFailure(f"stopped: {self.reason}")
                try:
                    self.alarms.check(self.name)
                    self.ledger.reserve(cid, self.name, self.phase, meta["run"], prompt_upper, body["max_tokens"])
                except (CapReached, AlarmTripped) as e:
                    self.halt(e)
                    raise
                wait = None
                try:
                    reply = self.api.call(body, meta)
                except NotBilled as e:
                    self.ledger.release(cid, str(e))
                    wait = e.wait
                except MaybeBilled as e:
                    self.ledger.keep(cid, str(e))
                    wait = e.wait
                except Interrupted as e:   # the service gave up part-way; billed, but not the agent's doing
                    u = e.reply["usage"]
                    self.ledger.settle(cid, self.name, u["prompt"], u["cached"], u["output"], e.reply["model"], status="failed")
                except Fatal as e:
                    self.ledger.release(cid, str(e)[:200])
                    raise InfraFailure(str(e)) from None
                else:
                    reply = scrub(reply)
                    save(cid, reply)
                    u = reply["usage"]
                    self.ledger.settle(cid, self.name, u["prompt"], u["cached"], u["output"], reply["model"])
                    self.ledger.set_meter(cid, meter(u))
                    if u["prompt"] > prompt_upper or u["output"] > body["max_tokens"]:
                        self.halt(f"call {cid} used more tokens than its reservation allows")
                        self.alarms.trip(self.name, self.reason)
                    try:
                        self.alarms.check(self.name, reply["model"])
                    except AlarmTripped as e:
                        self.halt(e)  # this reply is saved; nothing new will start
                    return reply
            time.sleep(wait if wait is not None else self.backoff * 2 ** min(attempt, 5) * random.random())
        raise InfraFailure(f"{base}: {self.max_tries} failed attempts")


def settle_saved(ledger, provider, cid, reply, meter):
    """After a crash: a reply that was saved but never settled."""
    if ledger.status(cid) in ("reserved", "kept"):
        u = reply["usage"]
        ledger.settle(cid, provider, u["prompt"], u["cached"], u["output"], reply["model"], late=True)
        ledger.set_meter(cid, meter)
