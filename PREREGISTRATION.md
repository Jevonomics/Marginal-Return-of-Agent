# Frozen plan: does an AI team need a boss, or just a dice roll?

Final version, 2026-12-26, approved by the owner before any run of this experiment. The git tag `preregistration` marks it. Anything that departs from it will be labelled exploratory or listed as a deviation.

## Question

Copies of one AI model tend to make the same choices, so a team of them collides: in the pilot's 32-agent teams, 46% of claims began at a round hundred, and about two thirds of agents began on a module that another agent also began on. How much of the lost work does a random starting point recover, and does a boss do better?

## Team types

Loose work only: every function stands alone. The instructions differ in one line. Model, tools, budget, projects and scoring are the same.

| Block | Team type | The line that differs |
|---|---|---|
| E | As they are | Members decide for themselves what to work on |
| ET | Told | Also: the others are exact copies of you |
| ED | **Dice** | Also: each has a starting module drawn at random; begin there and continue in order |
| EK | **King** | Member 1 is the manager and assigns the work; the others wait for the first post at no cost |

- Dice are drawn independently, so two agents can get the same start. Nothing is planned or divided.
- The king has the same model and the same $0.01 as everyone else, and leading is paid from it. If it has not posted after 10 rounds, the others start anyway.
- King teams also know their member numbers, which an assignment needs. The other types do not.

## Runs

| | 1 agent | 8 agents | 32 agents |
|---|---|---|---|
| As they are | 10 | 5 | 6 |
| Told | – | 5 | 4 |
| Dice | – | 5 | 10 |
| King | – | 5 | 10 |

60 runs, $11.30 of allowance, about $12.40 in real cost, with a hard cap of $14. Two batches of 30 runs, balanced across team types, in random order. Between them only alarms and spending are looked at, never results by team type.

Muse Ember 1.1, minimal reasoning, $0.01 and 208 functions per agent, settings in `configs/`. Runs with the same number share a project across team types. Projects are new draws but share functions with the pilot and each other (pool `main.jsonl`, SHA-256 beginning `af37d02444a9`).

**Before the main run,** three small runs (8 agents; two king, one dice; about $0.30, under the pilot cap) check that the new instructions work. They may lead to a change only if something is broken, such as a king who never assigns work. Any change is recorded here, and these runs are never used as data.

*Result of the check (three runs, $0.26):* no fault, nothing changed. Both kings assigned every member a range in round 2, and all members worked in it. All dice agents began at their module and went on in order. They did not use the message board, so two that drew the same start wrote the same ten modules. That is left as it is: it is how this team type behaves. Claude has seen the scores of these runs; its predictions below were written before.

## Outcome and analysis

Y is the number of functions that pass all 8 hidden tests. `python -m analysis.dice` produces every number. Intervals are 95%, from resampling whole runs, widened for small groups.

**Primary claim, the only one:** output of dice teams over teams as they are, 32 agents.

| Verdict | Rule |
|---|---|
| Dice help | interval above 1 and estimate at least 1.15 |
| Dice help, but too little to matter | interval above 1, estimate below 1.15 |
| Dice hurt | interval below 1 |
| Not shown | anything else |

**Key secondary result:** king teams over dice teams, 32 agents.

| Verdict | Rule, in this order |
|---|---|
| The king does better | interval above 1 |
| Dice do better | interval below 1 |
| The king is not meaningfully better | upper end below 1.15 |
| Cannot tell | anything else |

"A boss did no better" may be written only under the second or third verdict.

**Explanatory only:** the other comparisons, including Told; the same at 8 agents; output per agent relative to solo; each type's slope from 1 to 32 agents; and the mechanism (extra copies written, agents who began on the same module, where the budget went).

With the pilot's noise, a 30% gain from dice would be detected almost always and a 20% gain about 77% of the time. Truly equal dice and king teams would be recognised about 80% of the time.

## Predictions

| Output with 32 agents | Owner | Claude |
|---|---|---|
| Dice over as they are | 1.40 (added later) | 1.25 |
| King over dice | 0.80 (added later) | 1.05 |

Claude's were made after seeing the pilot of the current team, but before any dice or king run. The owner's were added on 2026-12-26, after the tag `preregistration`, with 4 of 60 main runs finished. By then the owner had been told that the fault check passed and how those teams behaved, but no scores; nobody had looked at main results by team type.

## Exclusions

Only infrastructure failures, decided without looking at the score, and rerun with the same project: the host fails and the run cannot be resumed; the provider changes the model or stays unavailable; or a harness bug affects the run (all affected runs are treated alike). A weak king, a wasteful agent or a bad plan is a result.

## Limits, stated in advance

- Work that divides easily, one small model, small budgets. Dice cannot decide what must be built first.
- The king's success depends partly on how its instructions are written.
- Agents act in simultaneous rounds and cannot see claims made in the same round. This makes collisions more likely than in teams that act one at a time.
- That AI copies make similar choices is known (NOTES.md). What is tested here is its cost to a working team, and the cure.

## Deviations and interruptions

- **2026-12-26, cost alarm.** Batch 1 paused after 29 minutes, with 4 runs finished: real cost was 1.30 times the meter over 50 calls. Cause: slightly smaller cache discounts than the meter assumes, about $0.003 in that window; prices were unchanged and the overall ratio was 1.11. Agents' budgets are not affected. The owner allowed this one alarm to be cleared and cleared again while the ratio over the last 500 calls stays below 1.2 (`scripts_main/run_batches.py`). The experiment's code is unchanged, and paused runs continue from their last completed round.
- **2026-12-26, refused calls.** After resuming, Meta refused 67 calls (HTTP 429) and the 2% alarm paused the run, with 7 runs finished. Refused calls are not billed and agents do not see them. The published limits had probably not been reached; the cause is not known. Resumed with 6 teams at a time instead of 10. The owner allowed repeats of this alarm to be cleared after a wait of 10 minutes, up to the third pause in a row without a finished run.
- **2026-12-26, refused calls, continued.** After that resume all 92 calls were refused, so the run was stopped by hand. Spending on the account had stopped just above $10. The owner was advised to check for an account spending limit; a single test call was then accepted (`scripts_main/why_refused.py`) and the run resumed. An account limit is the likely cause, but Meta's stated reason was not recorded.
- **2026-12-26, limit for clearing the cost alarm raised from 1.2 to 1.3.** With 38 runs finished, the cost alarm tripped at 1.53 over 50 calls and the ratio over the last 500 calls was 1.21, above the 1.2 limit. Cause: a few long calls received no cache discount, the four largest adding about $0.01 in total; prices were unchanged and the overall ratio was 1.11. The owner raised the limit to 1.3. The $14 cap is unchanged, and no results had been compared by team type. One call that timed out is counted at its maximum possible cost, about $0.01.
