# Do AI agents have increasing, constant, or decreasing returns to scale?

See [PLAN.md](PLAN.md) for the experiment and [NOTES.md](NOTES.md) for sources and decisions. No paid runs have been made yet.

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
colima start                                  # or any Docker
.venv/bin/pytest                              # everything runs on a mock model, free
.venv/bin/python -m analysis.simulate         # Phase 1 table
```

`tasks/` project generator and scorer, `harness/` agent loop, meters and sandbox, `configs/` one file per block, `analysis/` simulation and statistics, `tests/` checks. Paid calls are refused unless the phase is listed in `configs/approved_phases.json`.
