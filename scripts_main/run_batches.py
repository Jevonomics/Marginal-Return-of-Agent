"""Run the main batches. Clears the 50-call cost alarm, and only that one, while real cost over the last
500 settled calls stays below 1.2 times the meter (owner's permission, 2026-12-26). Anything else stops here."""
import subprocess
import sys

sys.path.insert(0, ".")
from harness.client import Alarms
from harness.grid import batches, expand
from harness.money import Ledger
from pathlib import Path

LIMIT, WINDOW, MAX_CLEARS = 1.2, 500, 40
BLOCKS = ["E", "ET", "ED", "EK"]


def finished(b):
    return all((Path("results/raw") / s["id"] / "result.json").exists() for s in batches([s for k in BLOCKS for s in expand(k, "main")], 2)[b - 1])


def clear_cost_alarm():
    """True if there was nothing to clear, or only the cost alarm within the limit."""
    led = Ledger("results/ledger.sqlite")
    try:
        msgs = [m for m, in led.db.execute("SELECT msg FROM alarms WHERE provider='muse' AND cleared IS NULL")]
        if not msgs:
            return False
        a, m = led.db.execute("SELECT SUM(amount), SUM(meter) FROM (SELECT amount, meter FROM calls WHERE provider='muse' AND phase='main' "
                              "AND status='settled' AND meter>0 ORDER BY seq DESC LIMIT ?)", (WINDOW,)).fetchone()
        print("alarm:", msgs, f"| last {WINDOW} calls: {a / m:.3f} times the meter", flush=True)
        if a >= LIMIT * m or not all(x.startswith("real cost is ") for x in msgs):
            return False
        Alarms(led).clear("muse", f"cost alarm, {a / m:.3f} over last {WINDOW} calls; owner's standing permission")
        print("cleared", flush=True)
        return True
    finally:
        led.close()


clears = 0
for b in (1, 2):
    clears += clear_cost_alarm()
    while not finished(b):
        subprocess.run([sys.executable, "-m", "harness", "--blocks", *BLOCKS, "--phase", "main", "--batches", "2", "--batch", str(b), "--workers", "10"])
        if finished(b):
            break
        if clears >= MAX_CLEARS or not clear_cost_alarm():
            sys.exit(f"batch {b} stopped and needs a person")
        clears += 1
    print(f"BATCH {b} DONE, alarms cleared so far: {clears}", flush=True)
