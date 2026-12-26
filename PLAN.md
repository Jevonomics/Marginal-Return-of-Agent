# Do AI agents have increasing, constant, or decreasing returns to scale?

Plan for Claude Code. Read the whole file before starting. Stop at each **GATE** and wait for the owner. If anything here is impossible or contradictory, stop and say so; do not quietly work around it.

- **Headline question:** when a project grows with the team, does output keep pace, and does that change when the work is interconnected?
- **Output:** a blog post with charts, backed by reproducible code and data
- **Models:** Muse Ember 1.1 (main), DeepSeek V4.1 Flash (check)
- **Planned spend:** $63.48 ($53.80 Muse Ember, $9.68 DeepSeek)
- **Hard caps, enforced in code on real billed cost:** $65 Muse Ember, $15 DeepSeek

## 1. The questions

| | Question | What grows with N | What stays fixed | Role |
|---|---|---|---|---|
| **C** | If everything doubles, does output double? | Agents, total budget, project size | Budget per agent | **Main result** |
| B | What does another agent add to the same project? | Agents, total budget | Budget per agent, project size | Contrast |
| A | Does a team beat one agent with the same total money? | – | Total budget, project size | Contrast |

Only C is returns to scale in the strict economic sense. B can show decreasing returns just because the work runs out.

**Notation:** N = agents, b = budget per agent, M = project size, m = project size per agent, Y = output.

**Measures**

- **C (primary):** the slope of log Y on log N across N = 1 to 32. Above 1 is increasing, 1 is constant, below 1 is decreasing. Also report `log2(Y(2N) / Y(N))` for each doubling, because the curve may bend.
- **B:** the same measures, always shown beside the share of the project completed.
- **A:** the ratio of team output to solo output at equal money and project size.

**The two primary claims, and no others:** (1) the slope of C for loose work, and (2) the slope of C for linked work. The difference between them is the key secondary result. Everything else explains these.

## 2. What is already known

A and B are well studied. Treat them as contrasts and sanity checks. If our results differ sharply, look for a bug first.

- [Paradigm 3, Swarms do not yet raise the roof](https://www.paradigm3.org/research/swarms): fixed total budgets. Teams buy speed at the cost of efficiency. A single agent working in fresh sessions beat the team in the one case where teams had looked better.
- [Toby Ord, Swarm Scaling](https://www.tobyord.com/writing/swarm-scaling)
- [Towards a Science of Scaling Agent Systems](https://arxiv.org/abs/2512.08296)
- [Language Model Teams as Distributed Systems](https://arxiv.org/pdf/2603.12229): 1 to 5 agents, task dependency varied
- [When Agents Coordinate](https://arxiv.org/pdf/2608.16801): **closest to C.** Extends a task so larger teams have work, but does not grow it in proportion to the team or estimate returns to scale
- [Collective Intelligence at Scale](https://allpurpose.com/research/collective-intelligence-at-scale)
- [Organizing Intelligence](https://arxiv.org/pdf/2611.05417): theory calling for this kind of measurement

This list came from a quick search and most papers were read through summaries. In Phase 0, read the closest ones properly and search again. **If someone has already done C with a fixed budget per agent, stop and tell the owner.**

## 3. The task

Agents build a Python library from a specification split into pages, with one function per file. **Output Y is the number of requirements that pass hidden tests**, with one requirement per function.

| Level | Interconnection |
|---|---|
| **Loose** | Every function stands alone |
| **Linked** | One quarter are producers. The other three quarters each consume a value handed over by a producer in another module |

**How linking works.** The specification fixes each public function's name, inputs and final answer. It does not fix the format of the value a producer hands to its consumers, so agents must agree on one. A consumer's hidden test runs producer then consumer and checks only the final answer. This tests real coordination without the scorer needing to know the chosen format.

**Growing the project:** M = N × m. As M grows, hold constant the mix of function templates, their difficulty, module size, the share of linked functions and the number of consumers per producer. Links always go one step, so dependency chains never get longer. Producers are assigned at random across the whole project. At larger N a partner function is therefore more likely to belong to someone else. That is the coordination effect being measured, so state it in the post.

**Rules for a fair score**

- Generate projects from seeds with a script. Hidden tests use inputs that are not in the specification.
- Load each function separately when scoring, so one broken file cannot zero a whole project.
- Score every final workspace twice. If the scores differ, fix the scorer.
- Set m so that one agent with budget b completes **about 40%** of its share. At 50% or more, lucky solo runs hit the ceiling and create false increasing returns.
- Give agents a short project index and let them open pages as needed. Log what each agent spends on orientation, since the index grows with M.
- Hidden tests and reference solutions must never exist inside the agent's container.

## 4. Experiment grid

b = $0.01 to start. Small teams get more repeats because they are cheap and noisy, and every comparison depends on them.

| Block | Configurations | Runs per level | Runs (2 levels) | Est. cost |
|---|---|---|---|---|
| **C: project grows** | N = 1, 2, 4, 8, 16, 32; M = N × m | 60, 40, 30, 20, 14, 10 | 348 | $19.28 |
| B: fixed project | N = 1, 2, 4, 16, 32; M = 8m (N = 8 reuses C) | 16, 12, 10, 8, 6 | 104 | $8.00 |
| A1: one long-running agent | Budget and project of the N = 8 and 32 teams | 10, 6 | 32 | $5.44 |
| A2: one agent, fresh sessions | 8 or 32 sessions in a row, budget b each, same workspace and board | 10, 6 | 32 | $5.44 |
| No communication | N = 8, 32; M = N × m | 10, 6 | 32 | $5.44 |
| Double allowance | N = 1, 8; budget 2b and 2m per agent | 16, 8 | 48 | $3.20 |
| Muse Ember pilot | Phase 3 | | – | $7.00 |
| **Muse Ember total** | | | | **$53.80** |
| DeepSeek pilot | Phase 3 | | – | $1.00 |
| DeepSeek: repeat C | N = 1, 2, 4, 8, 16, 32 | 30, 20, 15, 10, 6, 4 | 170 | $8.68 |
| **DeepSeek total** | | | | **$9.68** |

- **A2 is the fairest control.** A team differs from A1 in two ways: it works in parallel and each member starts with a fresh context. A2 has the fresh contexts without the parallel work.
- **Double allowance** checks whether the answer depends on the arbitrary choice of b.
- **Reserve:** the Muse Ember cap leaves about $11. Use it for more C runs if the pilot is noisy.

### Can this many runs answer the question?

A simulation of this grid, using assumed noise, gave these chances of reaching the right verdict on C for one level:

| True slope | Low noise | Medium noise | High noise |
|---|---|---|---|
| 0.70 (clearly decreasing) | 100% | 100% | 100% |
| 0.85 | 100% | 96% | 82% |
| 1.00, confirmed as constant | 96% | 46% | 2% |
| 1.15 (increasing) | 100% | 96% | 66% |

**The weak spot is proving "constant".** If noise is medium or high, a true constant may come out as "inconclusive". Replace the assumed noise with pilot data at Gate 1. DeepSeek has fewer runs and can confirm only the general pattern.

## 5. Built-in alarms

Run these throughout. If one trips, **stop spending** and investigate.

1. **Known answer: constant.** Loose work with no communication is just separate agents doing separate jobs, so output must scale one for one. Compare N = 8 and 32 with N = 1. If the ratio per agent is clearly different from 1, the harness is broken. Test this in the pilot, before the main run.
2. **Known answer: zero.** Agents that do nothing must score 0. Reference solutions must score 100%.
3. **Same thing twice.** Repeat a few N = 1 runs at the start, middle and end. A shift means the model or service changed.
4. **Real cost against expected cost.** Pause if real billed cost exceeds the experiment's own meter by 30% over the last 50 calls.
5. **Rejected or failed calls** above 2%.

## 6. Money

Each provider automatically discounts text it has seen before, but DeepSeek's documentation calls this best-effort. By our estimate, a session with no discounts would cost **about 7 times more** (roughly $0.05 instead of $0.008 on Muse Ember). So use two separate meters:

- **Experiment meter:** decides when an agent's budget is spent. It uses list prices and always treats an agent's own earlier text as discounted. Every agent is then treated the same, however lucky it was with the cache.
- **Real ledger:** adds up what the provider actually bills. It enforces the caps.

**Ledger rules**

- Before each call, reserve the worst case (no discount, full output). Refuse the call if it could cross a cap.
- If a call times out, keep the reservation as spent, because it may still be billed.
- Set output limits on every call. Reasoning counts as output, and a cut-off answer is still billed. Do not start a call an agent cannot afford to finish.
- Retries caused by the service count against the ledger, not the agent.
- Keep separate caps per phase: $7 Muse Ember and $1 DeepSeek for the pilot. Raising a cap requires the owner.
- At every gate, compare the ledger with the provider's billing page. Stop if they differ by more than 5%.

**Meta bills after use and charges the card each time the balance reaches $20.** That is not a limit. Ask the owner to set a spend limit in the account if one exists. DeepSeek is prepaid.

## 7. Models

| | Muse Ember 1.1 | DeepSeek V4.1 Flash |
|---|---|---|
| Model ID | `muse-ember-1.1` | `deepseek-flash` |
| Input / cached / output per 1M tokens | $0.07 / $0.002 / $0.35 | $0.15 / $0.003 / $0.60 off-peak |
| Docs | [Pricing and limits](https://dev.meta.ai/docs/pricing-rate-limits), [caching](https://dev.meta.ai/docs/prompt-caching) | [Pricing](https://api-docs.deepseek.com/quick_start/pricing), [caching](https://api-docs.deepseek.com/guides/kv_cache) |

- Confirm prices, IDs and rate limits first. Muse Ember was reported at 150 requests and 3 million tokens per minute. At that rate the main run takes **roughly 20 hours**, so it must survive interruptions.
- Run DeepSeek only off-peak. Peak is 01:00–04:00 and 06:00–10:00 UTC, Monday to Friday (5–8 pm and 10 pm–2 am Pacific Standard Time, from Sunday evening to early Friday).
- Record the model version returned with every call. If it changes, stop. `deepseek-flash` is an alias that can move.
- Fix one reasoning setting per model in the pilot, then never change it. Do not rely on defaults.

## 8. Harness

A small agent loop written directly on the two APIs. Do not use Claude Code subagents as experimental agents.

- **Tools:** read file, write file, run command, post to board, read board.
- **Team:** identical agents, shared workspace, one append-only message board, no manager. Agents claim their own work.
- **Same treatment for everyone:** N = 1 gets the same prompt, tools and board. Prompts must not hint at the expected result.
- **No-communication teams:** no board and separate workspaces. Work is split evenly in advance and merged at the end. In linked work, producers and consumers may land with different agents.
- **Turns:** agents act in rounds, one turn each, in random order. Slow responses then cannot change who gets ahead. Do not report wall-clock time as a result.
- **Isolation:** one container per run, no network, no API keys inside, CPU and time limits. Writes are atomic.
- **Caching:** each agent's prompt starts with a unique ID so agents do not share discounts, and stays unchanged at the front so its own discount works.
- **Context:** compact at a fixed length, charge it to the agent and log it.
- **Quitting early:** prompt an agent once to continue. Log unused budget.
- **Records:** save every request, response, message and final workspace. Raw data is never edited. Each run records the code version and seed.

Read API keys from environment variables. Never print, log or commit them.

## 9. Phases

### Phase 0: Check the ground (free)
Literature, prices, IDs, limits. Write `NOTES.md`.

### Phase 1: Test the analysis on fake data (free)
Simulate teams with slopes of 0.7, 0.85, 1 and 1.15, including lucky runs that hit the project ceiling. Confirm the analysis reaches the right verdict about as often as the table in section 4, and wrongly claims increasing or decreasing no more than 5% of the time.

### Phase 2: Build and try to break it (free)
With a mock model, verify each of these with an automated test:
- both known-answer alarms work
- a planted coordination failure is detected in linked work
- difficulty and linking stay constant as M grows
- hidden files cannot be reached, including by a deliberate attempt
- caps hold with 32 agents at once, with timeouts and with zero cache discounts
- killing the program mid-run loses nothing and double-counts nothing

Then have a separate agent that did not write the code review the harness, scorer and analysis against this plan.

**GATE 0:** report test results and review findings. No paid calls before approval.

### Phase 3: Pilot (up to $7 Muse Ember, $1 DeepSeek)
Work in steps, and stop at the first failure:
1. One agent, one project. Check real cost against the meter and the discount rate.
2. Tune b, m, reasoning setting and prompt on **N = 1 and N = 4 equally**. Then freeze them.
3. Run alarm 1: loose work, no communication, N = 1 and N = 8.
4. Run C at N = 1, 8 and 32 to measure noise.
5. Run DeepSeek at N = 1 and 4.

Read at least 15 transcripts. Look for agents misusing tools, gaming tests, or spending most of their budget on orientation. Pilot projects are never used in the final data.

**GATE 1: go or no-go.** Continue only if all of these hold:
- alarms are quiet
- real cost is within 30% of the meter
- agents spend at least half their budget on actual work
- the simulation, rerun with pilot noise, gives at least an 80% chance of detecting a slope of 0.8
- the full run fits under the caps

If not, show the owner the options: spend the reserve, cut contrasts, or stop. Protect block C first.

### Phase 4: Freeze the plan
Commit and tag `PREREGISTRATION.md` with the final grid, exact analysis code, exclusion rules, hypotheses and the owner's own predictions. Starting hypotheses:

1. Loose work shows roughly constant returns in C.
2. Linked work shows a lower slope than loose work.
3. B shows lower returns than C at both levels.

Exclude a run only for an infrastructure failure listed in advance, decided **without looking at its score**, and rerun it with the same seed. An agent failing is a result. Report the number excluded.

### Phase 5: Main run
Split the Muse Ember grid into batches that each contain a balanced share of **every** block, in random order. Any drift in the service then affects all blocks equally, and stopping early still leaves usable data. Do not look at results by N until all batches finish. Between batches, check only the alarms and spend. Run DeepSeek after Muse Ember.

### Phase 6: Analyze
1. Plot every run before fitting anything.
2. Run the frozen analysis: slopes from mean output at each N, with intervals from bootstrapping over projects. Use 97.5% intervals for the two primary claims, since there are two, and 95% elsewhere.
3. Verdict for each primary claim:
   - **Approximately constant:** interval entirely within 0.9 to 1.1
   - **Increasing:** otherwise, interval entirely above 1
   - **Decreasing:** otherwise, interval entirely below 1
   - **Inconclusive:** anything else. Say so plainly.
4. Compare linked with loose. Then break down the losses: work running out, coordination, duplicated work, mismatched handovers, orientation and unused budget.
5. Compare teams with A1 and A2.
6. Check that the verdict survives: dropping any one N, the double allowance, actual spend instead of budget, and counting tokens instead of dollars.
7. Have a separate agent recompute the main numbers from raw data without seeing the original analysis code. They must match.

Label anything not in the frozen plan as exploratory.

**GATE 2:** show the owner the main charts and a five-line summary.

### Phase 7: Write the post
About 1,500 words for curious readers who are not economists.

1. The answer, in the first paragraph
2. Why "adding an agent" is three questions, and what others already found on two
3. Setup, in one table
4. Main chart: output relative to one agent, against N, for loose and linked work, with a dashed constant-returns line
5. Same teams on a fixed project
6. Teams against one well-funded agent
7. Does DeepSeek agree?
8. A practical rule for choosing N
9. Predictions that were wrong, exclusions, and links to the frozen plan and data
10. Limits

Every number must trace to a script output. Do not publish anything; hand the draft to the owner.

## 10. What this experiment cannot show

Say this in the post.

- It covers two small, inexpensive models. Larger models may coordinate better.
- It covers one kind of work: generated coding projects. Real projects are messier.
- It covers one team design with no manager, up to 32 agents, and small budgets per agent.
- A different message board or prompt could change the result.

## 11. Repository

```
PLAN.md  NOTES.md  PREREGISTRATION.md  README.md
tasks/      project generator and scorer
harness/    agent loop, board, meters, sandbox
configs/    one file per block
analysis/   simulation, statistics, charts
results/    run table, raw records
post/       draft and figures
```

## 12. Amendments approved by the owner

**Gate 0, 2026-12-25.** Pilot approved, capped at $7 Muse Ember and $1 DeepSeek.

1. The main grid gains 10 loose N = 1 runs without communication ($0.10), the like-for-like baseline for alarm 1.
2. Alarm 3 is funded: four projects per level, repeated at the start, middle and end (`configs/R.json`, $0.24).
3. Gate 1 also requires a solo agent to complete at most 40% of its project on average, and a log spread between solo runs of at most 0.6.
4. Agents act in simultaneous rounds, and the prompt states the team size (NOTES.md, decisions 3 and 4).

**During the pilot, 2026-12-25.**

5. Functions are described in free prose from a pool written by Muse Ember and checked by a second call, because agents translated the original template sentences with one program (NOTES.md, Phase 3).
6. The Muse Ember pilot cap rises from $7 to $9, to build the pool for 32-agent teams (reused in the main run) and measure noise at N = 1, 8 and 32. The overall $65 cap is unchanged.

**After Gate 1, 2026-12-25.**

7. m rises from 192 to 208 functions per agent, because solo agents completed 41% of loose work in the pilot, above the 40% limit.
8. DeepSeek repeats C on loose work only, at $0.03 per agent (85 runs, $13.02 allowance). At $0.01 it completed too little to measure, and its linked results were too erratic.

**Change of direction, 2026-12-26.** The owner judged the returns-to-scale question too narrow for readers and approved building a different main experiment: does an AI team need a boss, or just a dice roll? (`PREREGISTRATION.md`.)

9. The main grid of section 6 is replaced by four team types on loose work (blocks E, ET, ED, EK) with 1, 8 and 32 agents. The earlier frozen plan was never run; it is in the git history (commit 7369634).
10. The Muse Ember main run gets its own cap of $14. The overall caps are unchanged.
