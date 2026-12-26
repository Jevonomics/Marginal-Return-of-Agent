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

**Still open:** whether a solo agent's output is independent of project size. Trial results so far are inconclusive (26 of 32 against 14.5 of 112; after a prompt change 5 of 48 against 17 of 112), and distorted by the lost replies.
