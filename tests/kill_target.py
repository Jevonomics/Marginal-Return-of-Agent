"""Started and killed by test_resume.py."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from harness.mock import MockAPI, Worker
from tests.util import go, projects, spec

if __name__ == "__main__":
    out = Path(sys.argv[1])
    sp = [spec(n=6, level="linked", seed=21), spec(n=3, style="sessions", block="A2", seed=22), spec(n=4, style="no communication", block="NC", seed=23),
          spec(n=4, style="king", block="EK", seed=24)]
    api = MockAPI("muse", Worker(projects(sp), skill=0.9), bill_path=out / "bill.txt", delay=0.02, timeout_rate=float(sys.argv[2]), seed=int(sys.argv[3]))
    res, err, *_ = go(out, sp, api, alarms=False)
    if err:
        print(err)
    sys.exit(bool(err))
