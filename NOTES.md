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

## Decisions made while building (for the owner to confirm)

1. **Producers return `(answer, handover)`.** The plan wants one requirement per function but does not say how a producer is tested. Its answer is specified and tested; the format of the handover is left open.
2. **Rounds.** All agents send their request at the same moment, then the replies are carried out one by one in random order. Agents in the same round do not see each other's actions.
3. **The prompt states the team size** ("Team size: 8"). Everything else is identical. Without it a solo agent would spend money looking for colleagues.
4. **No-communication agents** get only the index and pages of their own share, and "Team size: 1".
5. **M must be a multiple of 16**, so that every project has exactly the same mix.
6. **Chat Completions for both models.** Meta recommends its Responses API, which keeps reasoning between turns.
7. **A2** states the team size as the number of sessions, like the team it is compared with.
8. **Interval.** The plain bootstrap interval was too narrow at N = 16 and 32 (10 to 14 runs). Two small-sample corrections were added (`analysis/stats.py`).

## Environment

Containers run in Colima (installed with Homebrew, together with the Docker command line; VM: 4 CPUs, 3 GB). Start with `colima start`, stop with `colima stop`.
