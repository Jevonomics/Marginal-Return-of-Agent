"""python -m harness --blocks C B --phase pilot --batches 5 --batch 1 [--workers 6]

Paid calls happen only for phases the owner has listed in configs/approved_phases.json.
Interrupt at any time and run the same command again to continue.
"""
import argparse
from pathlib import Path

from .client import Client
from .grid import batches, expand
from .money import Ledger, usd
from .providers import HTTPProvider
from .run import run_many

ap = argparse.ArgumentParser()
ap.add_argument("--blocks", nargs="+", required=True)
ap.add_argument("--phase", choices=["pilot", "main"], required=True)
ap.add_argument("--batches", type=int, default=1)
ap.add_argument("--batch", type=int, default=1)
ap.add_argument("--workers", type=int, default=4)
a = ap.parse_args()

specs = batches([s for b in a.blocks for s in expand(b, a.phase)], a.batches)[a.batch - 1]
providers = {s["provider"] for s in specs}
if len(providers) != 1:
    raise SystemExit("run one provider at a time")
name = providers.pop()
api = HTTPProvider(name, a.phase)
root = Path(__file__).parent.parent / "results"
client = Client(name, api, Ledger(root / "ledger.sqlite"), a.phase)
# Shows progress and spend only, never results by N (Phase 5).
done, errors = run_many(specs, client, root / "raw", a.workers, on_done=lambda r: print(f"finished {r['id']}  total ${usd(client.ledger.spent(name)):.3f}", flush=True))
print(f"{len(done)} of {len(specs)} runs finished; ledger: {client.ledger.summary()}")
for e in sorted({str(e) for e in errors.values()}):
    print("stopped:", e)
