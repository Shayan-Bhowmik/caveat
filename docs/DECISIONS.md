# Decisions

Earlier choices are in "Decisions so far" in `PLAN.md`.

| Date | Ticket | Decision | Why |
| --- | --- | --- | --- |
| 24 Dec 2026 | T00 | `env.sh` tries `py -3.12`, then `py -V:Astral/CPython3.12` | `py -3.12` finds nothing on this PC. Its only 3.12 was installed by uv, under that name. `.venv` needs that Python to stay installed |
| 24 Dec 2026 | T00 | Deleting is tested by `tests/test_cleanup.py` on throwaway projects in the temp folder, which `env.sh` puts in `.cache/tmp` | T00 asks for the test, but only Shayan may run `cleanup.sh --delete` on the real project. The script can only delete the folder it sits in |
| 24 Dec 2026 | T00 | Claude Code may run the deletion tests on throwaway projects | Shayan allowed it. `cleanup.sh --delete` on the real project stays blocked and is only for Shayan |
| 24 Dec 2026 | T00 | `CLAUDE.md`, `PRD.md`, `PLAN.md` and `TICKETS.md` are not in the public repo | Shayan added them to `.gitignore`. They exist only on this PC, so they need their own backup |
| 24 Dec 2026 | T00 | Clean-up warns about unpushed work but doesn't refuse | The typed confirmation comes after the warning, so the choice stays with Shayan |
| 24 Dec 2026 | T00 | The footprint stores names only, never the values of environment variables | Values can be secrets |
| 24 Dec 2026 | T00 | Only Typer is a dependency so far | Pydantic, httpx and SciPy are added by the tickets that use them |
| 24 Dec 2026 | T01 | llama.cpp is pinned to build `b13368` with CUDA 13.5 | It is the build behind the stable release v1.2.0. This PC's driver supports CUDA 13.5, and the download is smaller than for CUDA 12.4 |
| 24 Dec 2026 | T01 | Both models come from unsloth on Hugging Face, at a fixed revision in `models.lock.json` | One publisher has both sizes as Q4_K_M, so 4B and 2B are packed the same way. The download must match the SHA-256 that Hugging Face publishes |
| 24 Dec 2026 | T01 | 8,192 tokens of context per run, three runs at once, on port 8712 | It fits: on 28 December the 4B model peaked at 3,495 MB, under the 4 GB aim. Three at once gave 127.2 tokens a second in total, against 54.0 for one |
| 24 Dec 2026 | T01 | The server may not change its own settings to fit the card (`--fit off`) | Old and new agents must run under the same settings. If the card is too full, starting fails with a message |
| 24 Dec 2026 | T01 | The server's extra prompt cache is off (`--cache-ram 0`) | By default it can take 8 GB of this PC's 16 GB memory |
| 24 Dec 2026 | T01 | A tool call is valid when it names a real tool and has exactly its fields with the right types. Picking the expected tool is counted separately | The ticket asks for valid calls. Mixing the two would hide which one is the problem |
| 28 Dec 2026 | T02 | A run is correct when the refunds paid and the customers messaged match the case exactly. The wording of messages and the steps taken are not judged | Labels must come from the final state. Wording changes in every run |
| 28 Dec 2026 | T02 | The refund limits are only in the `read_policy` tool, not in the prompt | An agent that skips the policy has to guess, so the mistake can show in the final state |
| 28 Dec 2026 | T02 | The fake shop accepts wrong refunds and records them | If the shop refused them, it would hide the agent's mistakes |
| 28 Dec 2026 | T02 | "Today" in the fake shop is always 28 December 2026 | With the real date, the correct answers would change as time passes |
| 28 Dec 2026 | T02 | All eight cases are kept, and the prompt was not changed after the first real run | Each passed at least 9 of 10 |
| 28 Dec 2026 | T03 | `skip_policy` was planned as a break but broke nothing (80 of 80). It stays in the results, and `fixed_window` was added as its replacement | T13 replaces such changes in the same way. The replacement was chosen after seeing the first three results, and it was the only one tried |
| 28 Dec 2026 | T03 | The "first different step" needs more than half of the runs on each side to agree | Agents vary their steps even when nothing changed |
| 28 Dec 2026 | T03 | The hand-made changes are not part of the benchmark | Their results are already known |
| 28 Dec 2026 | T04 | A tool marked `changes` is refused while recording, unless `--allow-changes` is given | Recording runs the real agent. It must not move money or send emails by accident |
| 28 Dec 2026 | T04 | Every tool offered to the model must be in `caveat.toml`. A name the model made up goes to the fake, never to the real tools | A forgotten tool could change something for real |
| 28 Dec 2026 | T04 | A secret becomes a label with a code, such as `[email:3f9a1c2b]`. The code uses a random key in `.caveat/redact.key`, which is never committed | With one label for all emails, replay could mix up two customers. Without the key, a guess can't be checked |
| 28 Dec 2026 | T04 | Card-like numbers are removed only if their check digit is right | Otherwise long order numbers would be removed too |
| 28 Dec 2026 | T04 | If the model server or the settings fail, the recording stops. If the agent itself crashes, that is saved as a run | Only the second one is the agent's behaviour |
| 28 Dec 2026 | T04 | One file for each run. The folder ends in `.part` until every run is saved | A recording that was cut off can't be mistaken for a complete one |
| 28 Dec 2026 | T04 | Pydantic is now a dependency | It is in the planned stack, and it checks the settings and the run files |
| 28 Dec 2026 | T05 | A tool with a fake always runs its fake, even when the call was recorded. The recorded answer is used if both agree, otherwise the fake's answer | The fake keeps track of what the agent did. A recorded "ok" could be wrong after a different refund |
| 28 Dec 2026 | T05 | Answers come from the same seed's run first, then from other runs of the same case | More calls can be answered, and each answer was really given to the same call |
| 28 Dec 2026 | T05 | When a reading tool is called more often than it was recorded, the last recorded answer is repeated. A tool that changes something is never repeated | Looking twice is normal. Doing something twice is a different action |
| 28 Dec 2026 | T05 | A recorded answer that came after other actions than in this run is used, but counted as "out of order" | It is the recorded answer for that call, but it could be out of date, so it must be visible |
| 28 Dec 2026 | T05 | A recorded error is raised again only if the same error can be rebuilt exactly. Otherwise the run stops | A different kind of error could make the agent behave differently |
| 28 Dec 2026 | T05 | `caveat record` also replays the same agent and saves that as `baseline` | Both sides of a comparison must run under replay. It doubles the time |
| 28 Dec 2026 | T06 | Rules are in their own file, `rules.toml`. The expected final state stays with each case | The rules fit on one screen, and T08 can notice when only the rules changed |
| 28 Dec 2026 | T06 | A rule about a tool or field that doesn't exist is an error | It would never apply, and the test would pass without checking anything |
| 28 Dec 2026 | T06 | An answer with an `error` field counts as a call that didn't work. It can't satisfy "must", or "before" | Asking for a policy that doesn't exist is not the same as reading the policy |
| 28 Dec 2026 | T06 | A run that left the recording fails only for something it already did wrong. Otherwise it is marked "left" | It didn't finish, so a missing step or a wrong final state proves nothing |
| 28 Dec 2026 | T06 | The first different step is the first place where an action's share of the runs changes by at least 50 points | Agents vary a little even without a change. The old method also failed when the original runs varied at that step |
| 28 Dec 2026 | T07 | Each case is judged by itself, and the worst verdict counts for the whole suite | `shorter_refund_rule` ruins one case completely, but lowers the total by less than 20 points |
| 28 Dec 2026 | T07 | Fisher's test must be at or below 2.5%, divided by the number of cases, at each of the three looks | Dividing covers many tests. The simulation covers the three looks. 3.2% and 4% went over or right up to the 5% goal when combined with the "never" rule |
| 28 Dec 2026 | T07 | A "never" rule blocks after 4 runs break it, and only if the old agent never broke one in any case. The plan said one rerun | With 2 broken runs, up to about 15% of unchanged suites were blocked, and with 3 about 7%. An agent can break a rule now and then without any change |
| 28 Dec 2026 | T07 | Fewer than 4 broken runs is Unsure, never Pass | The plan allows a Pass only when no "never" rule is broken |
| 28 Dec 2026 | T07 | A run that left the recording counts in the new agent's favour for Block, and against it for Pass | Nobody knows how it would have ended, so it may only lead to Unsure |
| 28 Dec 2026 | T07 | If the old agent passes less than half of its runs in a case, that case can't be a Pass | There is too little left to lose for a drop to show |
| 28 Dec 2026 | T07 | The limits are in `src/caveat/limits.toml`, not in each agent's settings | Everyone gets the limits that were tested. A test fails if they change without a new simulation |
