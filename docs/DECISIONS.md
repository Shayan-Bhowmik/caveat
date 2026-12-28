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
| 28 Dec 2026 | T08 | `caveat record` saves a copy of the agent. `caveat test` compares with that copy, or with a Git version if `--against` is given | Works without Git, and the old agent can run again when a case needs more runs |
| 28 Dec 2026 | T08 | Each version runs in its own process, from a copy of its files | Two versions have modules with the same names. It also means edits during a test don't matter |
| 28 Dec 2026 | T08 | The new version's cases, expected results and rules judge both agents | Otherwise the two sides would be measured differently |
| 28 Dec 2026 | T08 | A recording is refused if a case, a tool's type, the secret patterns or the model file changed. New expected results are allowed | Recorded answers belong to one situation. Expected results only matter when a run is checked |
| 28 Dec 2026 | T08 | The test stops if the agent loads project code that isn't in the tested files | Both versions would share that code, so a change in it would be missed |
| 28 Dec 2026 | T08 | If code changed, a note says which tools answered from the recording | A change inside a tool that only reads can't be seen in a replay. Staying silent about that would be misleading |
| 28 Dec 2026 | T08 | The first different step is shown only for a Block | A different step alone is not a break |
| 28 Dec 2026 | T08 | `caveat verify` exits with 3 if anything changed after the test, and otherwise with the tested verdict | An old result is not a verdict about the files as they are now |
| 28 Dec 2026 | T08 | Fingerprints treat Windows and Linux line endings as the same | Git changes them, so GitHub would reject a file that nobody edited |
| 28 Dec 2026 | T08 | A crash in Caveat or a mistyped option exits with 3 | The usual codes, 1 and 2, mean Block and Unsure here |
| 28 Dec 2026 | T08 | Practice changes are labelled from 10 live runs per case, by final state, before Caveat tests them. A break needs a case that falls from at least 9 to at most 5 | In T03, a planned break broke nothing. The benchmark itself uses 30 runs |
| 28 Dec 2026 | T08 | Renaming files is tried again for a few seconds | Windows refused a rename right after the files were written, which could end a long run |
| 28 Dec 2026 | T08 | The practice check runs a second time. Labels now use seeds 101 to 110, and tests use 1 to 20. The first result stays in `bench/results/practice_same_seeds.json` | Both used seeds 1 to 10, so Caveat mostly judged the runs that had decided the label. The first result was 9 of 10 breaks blocked and none of 5 harmless changes |
| 28 Dec 2026 | T08 | `caveat test` stops with an error if a recorded case is gone, or a recorded rule is gone or different. New rules are fine. To change one on purpose, record again | Without its check, a break got a Pass and nobody was told. A stricter rule needs a new recording too, because Caveat can't tell stricter from looser for every kind of rule |
| 28 Dec 2026 | T08 | During a replay, Caveat stops network connections, other programs and changes to files outside the test's own folders. It starts after the agent's code is loaded | An agent could call a real tool without `session.tools()`. This catches mistakes, but it isn't a sandbox |
| 28 Dec 2026 | T08 | A replayed run leaves the recording if the agent answers a tool call without `session.tools()`, unless the recorded agent did that too in the same case | Nobody knows what such a call did |
| 28 Dec 2026 | T08 | The first replays of the old agent run in the saved copy, like every later test. If only the copy crashes, `caveat record` stops and says why | The old agent ran in the project and the new one in a copy without hidden files, so an unchanged agent could be blocked |
| 28 Dec 2026 | T09 | An edit is a replacement at a place in the old text, and edits never overlap | All edits give the new version and none the old one by design, and nearby edits can't move each other |
| 28 Dec 2026 | T09 | Prompts are split by line, also inside Python code. An old and a new line are the same line, edited, if they are at least half alike | The PRD promises "your edit to line 14" |
| 28 Dec 2026 | T09 | In Python, changed lines next to each other are one edit. If only texts and numbers changed, each is its own edit | Half of a code block rarely runs. A tool description or a temperature can always change alone |
| 28 Dec 2026 | T09 | Lines that touch are joined if one of them alone would make the file unreadable, or `caveat.toml` invalid | Otherwise most mixes would be skipped and blame would learn nothing |
| 28 Dec 2026 | T09 | Cases and rules are edits labelled `test` | They judge the agent, so they can't have broken it. They still count as edits, so that all edits give exactly the new version |
| 28 Dec 2026 | T09 | Before a mix is used, it must be readable, load in its own process, and use no name that doesn't exist | Half of a code change would crash, and blame would name the wrong edit. Finding this out first takes about a second, and a test takes minutes |
| 28 Dec 2026 | T10 | Blame looks at one case: the blocked one with the biggest drop. The other blocked cases are tested once more without the guilty edit | Halving with all cases would take several times as many runs. If another case stays broken, the answer says so |
| 28 Dec 2026 | T10 | During the search, a mix gets 5 to 20 runs, until it fits the old or the new agent 50 times better than the other | It is much cheaper than a full verdict for every mix. Mistakes here are caught by the confirmations |
| 28 Dec 2026 | T10 | The two confirmations use the limits of a normal Block. They always go up to 20 runs before giving up | They decide what is presented as the cause. Stopping after five clean runs missed many partial breaks in the simulation |
| 28 Dec 2026 | T10 | The old and the new agent need a clear Block with at least 10 runs before the search starts | A Block can be bad luck, and then no edit is guilty |
| 28 Dec 2026 | T10 | Two edits that each break the agent alone are reported too, not only pairs that break it together | Removing one of them doesn't fix the agent, so naming one would be misleading. Three or more end with "couldn't tell" |
| 28 Dec 2026 | T10 | A mix that crashes, or that Caveat refuses to run, counts as unknown if neither the old nor the new agent does that | It is half of a change, not the break |
| 28 Dec 2026 | T10 | Edits that can't run without each other are joined before the search and blamed as one | Otherwise most mixes would be skipped |
| 28 Dec 2026 | T10 | More than eight edits are allowed. The plan said at most eight | Halving 16 edits takes one more step. In the simulation it was about as reliable. Above 16 the answer has a note, because that was not measured |
| 28 Dec 2026 | T10 | The budget is 150 new runs, and only new runs count. `--budget` changes it | In the simulation a clear break needed about 40 to 60 runs, and a pair up to 100. Finished runs are kept and used again |
| 28 Dec 2026 | T10 | The search limits are in `src/caveat/search.py`, not in `limits.toml` | They don't change any verdict. T14 locks both |
| 28 Dec 2026 | T10 | The five real changes were fixed in `scripts/blame_check.py` before blame was run on any of them | Choosing them after seeing results would make the score meaningless |
| 28 Dec 2026 | T11 | `caveat report` is made from saved results and needs no model | It can be made again at any time, and it can't change a verdict |
| 28 Dec 2026 | T11 | The report has a strict format with a version. `docs/report.schema.json` is made from the code, and a test fails if they differ | T18 can check uploads with it, and the documentation can't go out of date |
| 28 Dec 2026 | T11 | The report shows the edits, and up to three lines around a guilty or suspected one. The rest of the agent's files stays out | The PRD wants the guilty edit in context, but a report will be shared later and a prompt can be private |
| 28 Dec 2026 | T11 | Secrets are removed again when the report is made, before long texts are cut at 2,000 characters. An edit that is part of a longer secret is hidden | Edits and cases come straight from the user's files. Half of a key, or one line of it, can't be recognised |
| 28 Dec 2026 | T11 | Each case shows one real run per side, chosen as the most usual one. For a Block it is a failed run that shows the first difference. The page says how many runs used the same tools | All runs would be too long to read, and one hand-picked run could mislead |
| 28 Dec 2026 | T11 | The page builds everything as text. Its browser policy allows only its own script and style, by their hash, and no network | Agent text could contain a script. If one check fails, the other still holds |
| 28 Dec 2026 | T11 | "Couldn't tell" shows the suspects without red | Red means that something is proven to be broken |
| 28 Dec 2026 | T11 | `caveat test` now saves which old runs it used, and removes an earlier blame result when the same test is compared again | The report needs the right old agent, and must not mix a new test with an old answer. Tests from before T11 have to be run again to get a report |
