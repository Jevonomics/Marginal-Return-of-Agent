"""python -m harness --blocks C B A1 A2 NC D --phase main --batches 5 --batch 1
python -m harness --blocks NC --phase pilot --n 1 8 --levels loose --runs 6     (part of a block)
python -m harness --blocks R --phase main --tag start                           (alarm 3)
--dry-run lists the runs and their total allowance without starting them.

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
ap.add_argument("--n", type=int, nargs="+", help="only these team sizes")
ap.add_argument("--levels", nargs="+", choices=["loose", "linked"])
ap.add_argument("--runs", type=int, help="runs per cell")
ap.add_argument("--first", type=int, default=0, help="number of the first project")
ap.add_argument("--tag", default="")
ap.add_argument("--dry-run", action="store_true")
a = ap.parse_args()

specs = batches([s for b in a.blocks for s in expand(b, a.phase, None, a.n, a.levels, a.runs, a.first, a.tag)], a.batches)[a.batch - 1]
providers = {s["provider"] for s in specs}
if len(providers) != 1:
    raise SystemExit("run one provider at a time")
name = providers.pop()
allowance = sum(usd(s["budget"]) * s["N"] for s in specs)
print(f"{len(specs)} runs, allowance ${allowance:.2f} in total")
if a.dry_run:
    for s in specs:
        print(s["id"])
    raise SystemExit
api = HTTPProvider(name, a.phase)
root = Path(__file__).parent.parent / "results"
client = Client(name, api, Ledger(root / "ledger.sqlite"), a.phase)
# Shows progress and spend only, never results by N (Phase 5).
done, errors = run_many(specs, client, root / "raw", a.workers, on_done=lambda r: print(f"finished {r['id']}  total ${usd(client.ledger.spent(name)):.3f}", flush=True))
print(f"{len(done)} of {len(specs)} runs finished; ledger: {client.ledger.summary()}")
if client.reason:
    print("STOPPED:", client.reason)
for e in sorted({str(e) for e in errors.values()}):
    print("stopped:", e)
