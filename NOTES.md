# Notes

## Phase 0: ground check (2026-12-25)

### Has anyone already done C?

**Not found.** No source we read lets the project grow in proportion to the team at a fixed budget per agent and measures output. The plan's stop condition is not met. Three rounds of searching ("returns to scale", "weak scaling", "Gustafson", team and codebase size together).

| Source | Team size | Fixed | Does the project grow with N? | Read |
|---|---|---|---|---|
| [When Agents Coordinate](https://arxiv.org/abs/2608.16801) | 1-16 | Task; no budget | No. Two longer chains (8 and 16 steps), fixed while N changes. Its exponents (e.g. 1.92) are for messages, not output | Main text |
| [Organizing Intelligence](https://arxiv.org/abs/2611.05417) | theory | - | Theory. Its conclusion asks for exactly this kind of data: "how output scales with the number of identical AI copies at fixed compute per copy" | Key sections |
| [Teams as Distributed Systems](https://arxiv.org/abs/2603.12229) | 1-5 | Task | No. Names Gustafson's law as future work | Partly |
| [Paradigm 3](https://www.paradigm3.org/research/swarms) | 2-32 | Total budget and task | No | Main text |
| [Toby Ord](https://www.tobyord.com/writing/swarm-scaling) | 1, 4, 16 | Budget per agent and task | No: this is our block B. Exponents 0.48 to 0.68 | Full |
| [Science of Scaling Agent Systems](https://arxiv.org/abs/2512.08296) | 1-9 | Total tokens and task | No | Partly |
| [Collective Intelligence at Scale](https://allpurpose.com/research/collective-intelligence-at-scale) | 1-2,048 | Time and task | No | Full |
| [OpenTeam](https://arxiv.org/abs/2612.31619) | 1-128 | Time and task | No | Partly |
| [Teams of Coding Agents](https://arxiv.org/abs/2610.17471) | 2-16 | Task | No | Partly |
| [Parallel Agent Teams](https://arxiv.org/abs/2611.09798) | 2-100 | Time per agent and task | No: best of N | Partly |
| [Ringelmann effect](https://arxiv.org/abs/2606.02646), [2609.31563](https://arxiv.org/abs/2609.31563), [2606.00655](https://arxiv.org/abs/2606.00655) | 1-30 | Questions | No | Partly |
| [Budgeted synergy](https://arxiv.org/abs/2601.17311) | theory | Total budget | No | Partly |

"Partly" means the opening sections in full and the rest through a summary. Recheck before the post claims novelty. [Amdahl, Gustafson, coding agents, and you](https://surfingcomplexity.blog/2026/01/19/amdahl-gustafson-coding-agents-and-you/) makes the argument for C without measuring it and is worth citing.

Warnings from others that apply here: agents opened hidden tests in 234 runs of 2608.16801, so isolation has to be real; idle agents at large N look like coordination loss; single agents suffer from stale context, which is what A2 is for.

### Prices, IDs and limits

Read from the providers' pages on 2026-12-25. Prices and model IDs match the plan.

| | Muse Ember 1.1 | DeepSeek V4.1 Flash |
|---|---|---|
| Rate limit | **3,000 requests and 4M tokens per minute** (the plan had 150 and 3M) | 2,500 calls at once |
| Context, max output | 1,048,576 / 524,288 | 1M / 384K |
| Reasoning | `minimal` to `max`, **default `max`**, cannot be switched off | on by default (`high`), can be switched off |
| Reasoning across turns | Chat Completions drops it | Must be sent back when tools are used, or the call fails |
| Cached tokens in reply | `usage.prompt_tokens_details.cached_tokens` | `usage.prompt_cache_hit_tokens` |
| Cache separation | `prompt_cache_key` | `user_id` |
| Alias | none stated | currently serves `DeepSeek-V4.1-Flash-1214` |

- **Meta has no hard spending limit**, only an e-mail alert. It charges the card at a payment threshold (amount not on the page; the plan says $20) and on the 1st of each month. Our ledger is the only hard stop.
- Neither provider says whether timed-out calls are billed. The ledger counts them at the worst case.
- Not found: minimum length and lifetime of Meta's cache.

## Phase 1: fake-data results

`results/phase1_simulation.json`. The plan does not define "low", "medium" and "high" noise, so the levels were fitted to its table (run-to-run spread of about 30%, 45% and 60%). Matching the table is therefore not independent evidence; the false-claim rates are.

- With the planned solo completion of 40%, a true slope of 1 is wrongly called increasing or decreasing in at most 3.7% of simulations.
- **Exception:** if single agents differ a lot from each other (log spread 0.8), lucky solo runs hit the ceiling and false claims reach 7.6% at 40% completion, 16.8% at 50% and 35.8% at 60%. Proposed extra condition for Gate 1: solo completion at or below 40% and solo spread at or below 0.6.

## Decisions made while building (for the owner to confirm)

1. **Producers return `(answer, handover)`.** The plan wants one requirement per function but does not say how a producer is tested. Its answer is specified and tested; the format of the handover is left open.
2. **Loose and linked projects are matched.** Same data types, steps and kinds of answer. The only difference is that linked consumers start from a handover instead of the data (their pages are about 20% longer, because they name the producer).
3. **Rounds.** All agents send their request at the same moment, then the replies are carried out one by one in random order. Agents in the same round do not see each other's actions. In round 1 nobody can see another's claim, so this adds some duplicated work that grows with N and **pushes the slope down**. The alternative, one agent after another within a round, hides that cost and makes N = 32 runs many times slower.
4. **The prompt states the team size** ("Team size: 8"). Everything else is identical.
5. **No-communication agents** get only the index and pages of their own share, and "Team size: 1". Each function is scored in its owner's folder, so helper files are not lost in a merge.
6. **Alarm 1 uses N = 1 without communication as its baseline.** Block C's solo runs have a board and would not be a like-for-like comparison. Ten such runs were added to the main grid at Gate 0.
7. **M must be a multiple of 16**, so that every project has exactly the same mix.
8. **Chat Completions for both models.** Meta recommends its Responses API, which keeps reasoning between turns.
9. **A2** states the team size as the number of sessions, like the team it is compared with.
10. **Intervals.** Bootstrap over projects as planned, with two small-sample corrections, because some cells have only 6 to 14 runs.
11. **"Crash" and "handover misread" are separate.** A consumer that raises an error may have met an unexpected format or have its own bug. The two cannot be told apart, so the post should compare the crash rate of consumers with that of unlinked functions.

## Independent review

A separate agent that had not written the code reviewed the first version and reported 15 findings, plus minor ones. All were fixed or, for the design choices, documented above. Most fixes have a test. Without one: the rate limiter now counting requested output, and the stop when two scorings of a run differ. Alarms 1 and 3 are run by hand with `python -m analysis.alarms`, not automatically. The most serious: every compaction would have been refused by Meta; four kinds of ordinary agent output could make a run impossible to finish, more often at large N; the isolation test did not test the real path; pilot and main runs would have been pooled; agents were retired with money left after reading a lot. The fixes themselves have not had a second independent review.

Cannot be checked without a paid call: whether the real APIs accept our requests exactly as sent, whether Meta counts reasoning towards `max_tokens`, and how often its cache hits.

## Environment

Containers run in Colima (installed with Homebrew, together with the Docker command line; VM: 4 CPUs, 3 GB). Start with `colima start`, stop with `colima stop`.

## Phase 3: pilot log

**2026-12-25, task found unusable and changed.** The first solo runs translated the whole specification with one small program (512 of 512 functions, loose and linked, with about 40% of the allowance unspent), because all functions shared about 62 template sentences. Functions now come from a pool in which a model has rewritten each one as free prose, kept only if a second call could implement it from the page alone (151 of 160 kept, $0.074; `tasks/pool.py`). The shortcut has not appeared since.

**Lost replies.** Most runs that produced nothing had hit the reply limit: Meta returns no tool calls when a reply is cut off, so everything in it was lost. Agents are now told the limit and the longest reply they can afford. The earlier prose runs (tags `pool-` and `pool2-`) were made without this and must not be used to judge the task.

**Pass test, repeated with the reply-limit fix** (tag `pool3-`, 8 loose solo runs per size, $0.01): 65.5 passed of 128 and 74.5 of 384. Ratio 1.14, 95% interval 0.90 to 1.40; no run came out empty. The interval is wide, so a moderate effect of project size is not ruled out.

**Tuning** (tag `tune-`, 4 runs per cell, N = 1 and 4). $0.005 is too little: solo linked runs gave 0 to 24. Chosen for every team size: $0.01 per agent, 192 functions per agent, minimal reasoning (other levels were not tested).

**Alarm 1: quiet** (tag `alarm1`, loose, no communication). N = 8 (5 runs) gave 73.2 per agent against 77.9 for N = 1 (10 runs): ratio 0.94, 99% interval 0.76 to 1.15. Solo completion was 40.6%, just over the 40% Gate 1 limit; the solo runs of block C, which have the board, decide.

**Reply times (Meta):** median 2.4 s, 99th percentile 58 s, longest 382 s. One slow reply holds up its whole team for that round, so it costs time, not money.

**DeepSeek, N = 1 and 4** (tags `ds`, `ds03`). The API works; real cost 1.03 to 1.05 times the meter. At $0.01 it is too weak to measure: solo 15.8 loose and 1.8 linked functions (4 runs each). At $0.03 solo loose rises to 80.7 (3 runs: 104, 102, 36), but linked stays erratic (4, 65, 0). Its budget is not yet chosen.

**Noise, block C at N = 1, 8, 32** (tag `noise`; 6, 4 and 3 runs per level; pool of 7,503 functions; $2.87). Functions passed per agent: loose 80.8, 44.2, 31.1; linked 31.8, 19.8, 10.1. Spread between runs: about 27% for N = 1, 13% for N = 8, 10% for N = 32, below the "low noise" case of Phase 1. With that noise (team 0.12, agent 0.25; also with the team part doubled) the simulation finds a slope of 0.8 in every one of 1,200 simulated experiments.

**A shortcut was tried again and failed** (linked, N = 8, project 900500). One agent wrote a program that interprets the prose by keywords and generated every file still missing. 6 of those 1,216 files passed (0.5%); of the 320 written by hand, 183 passed. It also misled teammates, who saw every file in place. The run is kept. The share of passes in mass-generated files should be watched in the main run.

**Solo completion** at 192 functions per agent: 41% of loose work (16 solo runs), slightly above the 40% limit of Gate 1. No run came near the ceiling (best 111 of 192).

**Rate limiter.** At 26 runs at once the token limit binds. Waiting was not first come, first served, so large requests waited up to 11 minutes. Fixed after these runs. It affects time, not budgets.

**Phase 4, 2026-12-25.** 208 functions per agent; pool enlarged to 8,112 (`main.jsonl`, $0.27); DeepSeek on loose work only at $0.03. The whole planned analysis is one script, `analysis/report.py`, tested on a fake experiment with known slopes. Muse Ember pilot total: $7.92.

## Second literature check, 2026-12-26: structure of teams

Prompted by the owner's question whether leaders fix the cost of self-organisation. Downloaded and read in part (abstract plus the sections on design and scaling), except where noted.

| Source | What it adds |
|---|---|
| [NatureSwarm](https://arxiv.org/abs/2612.06455) (3 Dec 2026) | **Missed in Phase 0, and close to block C:** simulated rescue teams of 8 to 128 drones (1,024 with a frontier model) where the work grows with the team. Leaderless rules held steady (82% to 79% of victims); a single coordinator run by small models fell from 83% to 41%. Crossover at about 10 and 21 drones for two small models. A two-level coordinator lost to leaderless rules with every smaller model from 16 drones on; separate coordinators for districts known in advance did much better. A frontier model's coordinator kept its lead. Simulation with listed options; no dollar budget per agent; it names coding agents as an open question |
| [Drop the Hierarchy and Roles](https://arxiv.org/abs/2603.28990) | 4 to 256 agents. A fixed speaking order with self-chosen roles beat a coordinator by 14%; weaker models still gained from rigid structure. Quality judged by a model; task does not grow |
| [Teams as Distributed Systems](https://arxiv.org/abs/2603.12229) | 1 to 5 coding agents, fixed task. Preassigned work: median speedup 1.26, self-assigned 0.85 (current version) |
| [Science of Scaling Agent Systems](https://arxiv.org/abs/2512.08296) | Centralised, decentralised, hybrid at equal compute. From +81% to -70% depending on the task; no structure wins everywhere |
| [Can AI Models Direct Each Other?](https://arxiv.org/abs/2603.26458) | One manager, one worker. Strong manager with weak worker 62%, strong agent alone 60%, weak with weak 42%, weak alone 44% |
| [Loop-Back Authority](https://arxiv.org/abs/2609.14767) | Report writing: the manager's revisions made reports worse, at 51.5% more tokens |
| [Cursor, January 2026](https://cursor.com/blog/scaling-agents) and [February](https://cursor.com/blog/self-driving-codebases) | Practice, not a controlled test: 20 equal agents worked like 1 to 3; planners with sub-planners and workers solved most of it |

**Consequence:** "nobody has grown the work with the team" is no longer true and must not be claimed. Not found: such a test for coding work with a fixed dollar budget per agent, or one that compares these structures there.

## Copies collide, 2026-12-26

**Pilot boards** (tag `noise`, 6 runs with 32 agents, 367 posts). Of 312 claims that could be read automatically, 143 (46%) began at a module number divisible by 100; 1% would by chance. No post was found in which an agent assigned work to others. In the three loose runs, 19 to 23 of 32 agents wrote their first function in a module where another agent also began.

**Upper limit of the prize.** In those loose runs teams reached 39% of solo output per agent. If every extra copy of a function had been a new passing function, it would have been 64%. This overstates it, because some rewrites repair a file.

**Pick a spot** (`scripts_pilot/pick_a_spot.py`, one-shot, 768 modules, about $0.15). Chance that two copies trying to avoid each other choose the same module: DeepSeek 66%, Muse Ember 3% (chance: 0.1%). Saying that the others are exact copies changed neither. With longer thinking DeepSeek fell to 3%. **Caveat:** 182 of 640 Muse replies came back empty at the length limit, so its figures come from the replies that finished.

**Hidden gems** (`scripts_pilot/hidden_gem.py`, $0.014). Differently worded requests for a little-known place often got the same answer (up to 63%). Already studied by others, so not pursued.

**Closest earlier work.** [2604.09502](https://arxiv.org/abs/2604.09502): models lag behind people in diverging when that is rewarded. [2608.12547](https://arxiv.org/abs/2608.12547): copies told that they play copies do poorly in teams of four or more. [2611.36764](https://arxiv.org/abs/2611.36764): private randomness lowers correlation at two of three shares but does not restore the advantage. So "AI copies make the same choices" is **not** new. Not found: what it costs a team doing real work, and how much a random start recovers.

**New team types.** The prompts differ in one line (`ORGS` in `harness/agent.py`); the current team's prompt is identical to the pilot's. In king teams the others wait, at no cost, until the king's first post (at most 10 rounds). A post over 1,000 characters is now reported as cut off, for every team type; before, it was cut silently. The new prompts have only been run with a mock model.

**Number of runs.** With the pilot's noise (10%), 6 king runs against 6 dice runs would recognise truly equal teams only about half the time; 10 against 10 about 80%. Hence 10.

**Fault check of the new team types** (tag `check`, 8 agents, two king runs and one dice run, $0.26): no fault. Details in `PREREGISTRATION.md`. Main run approved by the owner on 2026-12-26.
