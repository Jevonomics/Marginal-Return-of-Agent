# Frozen plan for the main run

Written on 2026-12-25, after the pilot and before any main run. The git tag `preregistration` marks the exact version. Anything that departs from this document will be labelled exploratory or listed as a deviation.

## Question

When a project and its team grow together, with a fixed budget per agent, does output keep pace? Does the answer change when the pieces of work depend on each other?

## Predictions

| | Loose slope | Linked slope |
|---|---|---|
| Owner's prediction | 0.75 | 0.65 |
| Pilot estimate (97.5% interval) | 0.72 (0.63 to 0.84) | 0.68 (0.57 to 0.79) |

The owner made these predictions **after seeing the pilot estimates**, so they are not blind.

Hypotheses from the original plan, kept unchanged:

1. Loose work shows roughly constant returns in C. (The pilot already points against this.)
2. Linked work shows a lower slope than loose work.
3. B (a fixed project) shows lower returns than C at both levels.

## Settings, the same for every team size

| | Muse Ember 1.1 | DeepSeek V4.1 Flash |
|---|---|---|
| Budget per agent | $0.01 | $0.03 |
| Functions per agent (m) | 208 | 208 |
| Reasoning | minimal | off |

- Longest reply 6,000 tokens; an agent stops when it can no longer afford 800. A conversation is shortened at 40,000 tokens.
- Budgets are counted with our own meter at list prices. Real cost was 8 to 13% higher in the pilot (Muse Ember).
- Function pool: `main.jsonl`, SHA-256 beginning `af37d02444a9`, 8,112 functions. It contains the reference solutions, so it is published only after the experiment.
- Main projects use new seeds. They are new draws, but **they share functions with pilot projects and with each other**, because all come from one pool. A project for 32 agents uses 82% of it.
- All settings are in `configs/`; the prompt and tools are in `harness/agent.py`.

## Grid

| Block | Teams (N) | Runs per level | Runs | Allowance |
|---|---|---|---|---|
| **C**: project grows with the team | 1, 2, 4, 8, 16, 32 | 60, 40, 30, 20, 14, 10 | 348 | $19.28 |
| B: project fixed at 8m | 1, 2, 4, 16, 32 (8 comes from C) | 16, 12, 10, 8, 6 | 104 | $8.00 |
| A1: one agent with the team's budget | 8, 32 | 10, 6 | 32 | $5.44 |
| A2: the same, as fresh sessions in a row | 8, 32 | 10, 6 | 32 | $5.44 |
| NC: work divided in advance, no communication | 8, 32 (loose also 1) | 10, 6 (10) | 42 | $5.54 |
| D: double budget and double m | 1, 8 | 16, 8 | 48 | $3.20 |
| R: same four projects at start, middle and end | 1 | 4 each time | 24 | $0.24 |
| **DC**: C repeated with DeepSeek, loose only | 1, 2, 4, 8, 16, 32 | 30, 20, 15, 10, 6, 4 | 85 | $13.02 |

Muse Ember runs go in 5 batches, each with a balanced share of every block, in random order. DeepSeek follows, outside its peak-price hours. Between batches only the alarms and the spending are looked at, **never results by team size**.

Caps on real cost, pilot included: $65 Muse Ember, $15 DeepSeek. If a cap or an alarm stops the run early, the finished runs are analysed and the missing cells are reported.

## Outcome

Y is the number of functions that pass all 8 hidden tests. Every project is scored twice; if the scores differ, the run stops until the scorer is fixed.

## Analysis

`python -m analysis.report` (code in `analysis/report.py`, `analysis/stats.py`, `analysis/alarms.py`) produces every number.

**The two primary claims, and no others:** the slope of log mean Y on log N in block C, for loose and for linked work, each with a 97.5% interval. Intervals come from resampling whole projects (10,000 draws), widened for small cells as described in `contrast` and `stretch`.

| Verdict | Rule, applied in this order |
|---|---|
| Approximately constant | interval entirely within 0.9 to 1.1 |
| Increasing | interval entirely above 1 |
| Decreasing | interval entirely below 1 |
| Inconclusive | anything else |

**Key secondary result:** the linked slope minus the loose slope (95%).

**Other planned results (95%, explanatory only):** output gained per doubling of N; B's slope and its difference from C; team output against A1 and A2; teams that organise themselves against work divided in advance; the slope from 1 to 8 agents at the normal and the double budget; the DeepSeek slope; the breakdown of losses.

**Does each primary verdict survive?** Leaving out any one team size, and replacing N by dollars spent or by tokens used. All of these are reported, whatever they show.

A separate agent will recompute the main numbers from the raw data without seeing the analysis code.

## Exclusions

A run is excluded only for one of these infrastructure failures, decided **without looking at its score**, and is rerun with the same seed:

1. The container or the host fails and the run cannot be resumed from its last checkpoint.
2. The provider changes the model version during a run, or stays unavailable so that the run cannot be finished.
3. A bug in the harness that affects the run, described in the write-up. All runs affected by the bug are treated alike.

An agent that stops early, wastes its budget, breaks files or generates them in bulk is a result, not a failure. The number of excluded runs is reported.

## Known limits, decided in advance to be stated

- Agents act in simultaneous rounds and cannot see each other's claims within a round. This adds duplicated work and lowers the slope for teams.
- Block NC differs from C in two ways at once: the work is divided in advance, and there is no communication.
- Partners in linked work are more often held by someone else in larger teams. That is the effect being measured.
- The functions repeat a limited set of underlying operations in different words, so agents can reuse code.
- Two small models and one kind of generated coding work.
