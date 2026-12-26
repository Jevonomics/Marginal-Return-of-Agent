"""Prices, the experiment meter and the real ledger. All money is in whole picodollars (1e-12 $).

$1 per 1M tokens = 1,000,000 picodollars per token, so every price is exact.
"""
import fcntl
import json
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

USD = 10**12

# Checked against the providers' pages on 2026-12-25 (see NOTES.md).
PRICES = {  # per token: (input, cached input, output)
    "muse": (70_000, 2_000, 350_000),
    "deepseek": (150_000, 3_000, 600_000),   # off-peak; peak is double and never used
}
MODEL_IDS = {"muse": "muse-ember-1.1", "deepseek": "deepseek-flash"}

# Hard caps from PLAN.md. Raising any of these needs the owner.
CAPS = {"muse": 65 * USD, "deepseek": 15 * USD}
PHASE_CAPS = {("muse", "pilot"): 9 * USD, ("muse", "main"): 14 * USD, ("deepseek", "pilot"): 1 * USD}


def usd(p):
    return p / USD


def cost(provider, prompt, cached, output):
    i, c, o = PRICES[provider]
    return (prompt - cached) * i + cached * c + output * o


# ---------------------------------------------------------------- experiment meter
class Meter:
    """An agent's allowance at list prices, as if its own earlier text were always discounted."""

    def __init__(self, provider, budget, spent=0, prior=0, head=0):
        self.provider, self.budget, self.spent = provider, budget, spent
        self.prior = prior   # tokens of the agent's own earlier text in the next prompt
        self.head = head     # tokens of the fixed opening (survives compaction)

    def left(self):
        return self.budget - self.spent

    def affordable_output(self, prompt_upper):
        """Output tokens that surely fit, given an upper bound for the prompt."""
        known = min(self.prior, prompt_upper)
        room = self.left() - cost(self.provider, prompt_upper, known, 0)
        return max(0, room // PRICES[self.provider][2])

    def charge(self, prompt, output, resent_output):
        """resent_output: how much of the output will be part of the next prompt."""
        known = min(self.prior, prompt)
        c = cost(self.provider, prompt, known, output)
        self.spent += c
        if not self.head:
            self.head = prompt
        self.prior = prompt + resent_output
        return {"cost": c, "new_input": prompt - known, "known_input": known, "output": output}

    def compacted(self):
        self.prior = self.head

    def state(self):
        return dict(provider=self.provider, budget=self.budget, spent=self.spent, prior=self.prior, head=self.head)


# ---------------------------------------------------------------- real ledger
class CapReached(RuntimeError):
    pass


class LedgerError(RuntimeError):
    pass


def deepseek_peak(now=None, margin_min=20):
    """True during DeepSeek peak hours or shortly before them. Chinese holidays are ignored (safe side)."""
    d = datetime.fromtimestamp(now if now is not None else time.time(), timezone.utc)
    m = d.hour * 60 + d.minute
    return d.weekday() < 5 and any(a * 60 - margin_min <= m < b * 60 for a, b in ((1, 4), (6, 10)))


class Ledger:
    """What the providers bill. Reserve the worst case before a call, settle after it.

    status: reserved (in flight) -> settled (billed amount known)
                                 -> kept    (outcome unknown: worst case counts as spent)
                                 -> failed   (service broke off; billed amount known)
                                 -> released (provider rejected the call, nothing billed)
    Only one process may hold a ledger. Reservations left by a dead process become 'kept'.
    """

    def __init__(self, path, caps=None, phase_caps=None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.caps = CAPS if caps is None else caps
        self.phase_caps = PHASE_CAPS if phase_caps is None else phase_caps
        self._lockfile = open(f"{path}.lock", "w")
        try:
            fcntl.flock(self._lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise LedgerError("another process is using this ledger") from e
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS calls(
            id TEXT PRIMARY KEY, seq INTEGER, provider TEXT, phase TEXT, run TEXT, status TEXT, reserved INTEGER,
            amount INTEGER, meter INTEGER, prompt INTEGER, cached INTEGER, output INTEGER, model TEXT, note TEXT, t REAL)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS i1 ON calls(provider, phase)")
        self.orphans = [r[0] for r in self.db.execute("SELECT id FROM calls WHERE status='reserved'")]
        self.db.execute("UPDATE calls SET status='kept', note='process ended during call' WHERE status='reserved'")
        self.totals = {}
        for p, ph, a in self.db.execute("SELECT provider, phase, SUM(amount) FROM calls GROUP BY provider, phase"):
            self.totals[p, ph] = a
        self.seq = self.db.execute("SELECT COALESCE(MAX(seq),0) FROM calls").fetchone()[0]

    def spent(self, provider, phase=None):
        return sum(a for (p, ph), a in self.totals.items() if p == provider and phase in (None, ph))

    def reserve(self, call_id, provider, phase, run, prompt_upper, max_output):
        need = cost(provider, prompt_upper, 0, max_output)
        with self.lock:
            if provider not in self.caps:
                raise CapReached(f"no cap defined for {provider}")
            if self.spent(provider) + need > self.caps[provider]:
                raise CapReached(f"{provider} cap ${usd(self.caps[provider]):.2f}: spent ${usd(self.spent(provider)):.4f}, call may need ${usd(need):.4f}")
            pc = self.phase_caps.get((provider, phase))
            if pc is not None and self.spent(provider, phase) + need > pc:
                raise CapReached(f"{provider} {phase} cap ${usd(pc):.2f} would be crossed")
            self.seq += 1
            self.db.execute("INSERT INTO calls(id,seq,provider,phase,run,status,reserved,amount,t) VALUES(?,?,?,?,?,'reserved',?,?,?)",
                            (call_id, self.seq, provider, phase, run, need, need, time.time()))
            self.totals[provider, phase] = self.totals.get((provider, phase), 0) + need
        return need

    def _finish(self, call_id, status, amount=None, frm=("reserved",), **kw):
        with self.lock:
            row = self.db.execute("SELECT provider, phase, status, amount FROM calls WHERE id=?", (call_id,)).fetchone()
            if row is None:
                raise LedgerError(f"unknown call {call_id}")
            if row[2] not in frm:
                raise LedgerError(f"call {call_id} is already {row[2]}")
            amount = row[3] if amount is None else amount
            cols = "".join(f", {k}=?" for k in kw)
            self.db.execute(f"UPDATE calls SET status=?, amount=?{cols} WHERE id=?", (status, amount, *kw.values(), call_id))
            self.totals[row[0], row[1]] += amount - row[3]

    def settle(self, call_id, provider, prompt, cached, output, model="", late=False, status="settled"):
        """late=True: the reply was saved but the process died before settling."""
        a = cost(provider, prompt, cached, output)
        self._finish(call_id, status, a, ("reserved", "kept") if late else ("reserved",),
                     prompt=prompt, cached=cached, output=output, model=model)
        return a

    def set_meter(self, call_id, meter):
        with self.lock:
            self.db.execute("UPDATE calls SET meter=? WHERE id=?", (meter, call_id))

    def keep(self, call_id, note):
        self._finish(call_id, "kept", note=note)

    def release(self, call_id, note):
        self._finish(call_id, "released", 0, note=note)

    def status(self, call_id):
        with self.lock:
            r = self.db.execute("SELECT status FROM calls WHERE id=?", (call_id,)).fetchone()
        return r[0] if r else None

    def summary(self):
        out = {}
        with self.lock:
            for p, ph, s, n, a, m in self.db.execute(
                    "SELECT provider, phase, status, COUNT(*), SUM(amount), SUM(meter) FROM calls GROUP BY 1,2,3"):
                out[f"{p}/{ph}/{s}"] = {"calls": n, "usd": usd(a), "meter_usd": usd(m or 0)}
        return out

    def recent(self, provider, n):
        with self.lock:
            return self.db.execute("SELECT status, amount, meter FROM calls WHERE provider=? AND status!='reserved' ORDER BY seq DESC LIMIT ?",
                                   (provider, n)).fetchall()

    def close(self):
        self.db.close()
        self._lockfile.close()
