"""Fault check of the new team types with the real model: two king runs, one dice run, 8 agents. Never used as data."""
import sys
sys.path.insert(0, '.')
from harness.client import Client
from harness.grid import expand
from harness.money import Ledger, usd
from harness.providers import HTTPProvider
from harness.run import run_many
specs = expand("EK", "pilot", ns=[8], runs=2, first=700, tag="check") + expand("ED", "pilot", ns=[8], runs=1, first=700, tag="check")
led = Ledger("results/ledger.sqlite")
before = led.spent("muse")
cl = Client("muse", HTTPProvider("muse", "pilot"), led, "pilot")
done, err = run_many(specs, cl, "results/raw", 3, on_done=lambda r: print("finished", r["id"], flush=True))
print("spent $", round(usd(led.spent("muse") - before), 3), "| stopped:", cl.reason, "| errors:", err)
