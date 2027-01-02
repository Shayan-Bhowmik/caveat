# Progress

**Now:** T22 is built: the GitHub check and the LangGraph adapter. Both were tried on this PC. Still open is the real run on GitHub, with two test pull requests. T21, the dashboard, is pushed, and its use on the live site is not confirmed yet. The strict review on 2 January 2027 found two serious and four smaller problems, and all six are fixed. T20 is done: Shayan shared a real report on the live site on 2 January 2027 and opened it in a private window and on a phone. Next is T23. The API is live at https://caveat-ukdx.onrender.com and the website at https://caveat-nine.vercel.app. Still open from T16 and T17: a test of the whole site on a phone, and one person who explains the site back. Version 0.0.1 is on PyPI as an early alpha, from before `blame` and `report`.

| Ticket | Work | Planned | Status |
| --- | --- | --- | --- |
| T00 | Project setup | 24 Dec | Done |
| T01 | Local model | 25 Dec | Done |
| T02 | Refund agent | 25 to 26 Dec | Done |
| T03 | Break it by hand | 26 Dec | Done |
| T04 | Recording | 27 Dec | Done |
| T05 | Replay | 28 to 29 Dec | Done |
| T06 | Checks | 30 Dec | Done |
| T07 | Verdicts | 31 Dec to 1 Jan | Done |
| T08 | The full test command | 2 to 3 Jan | Done |
| T09 | Splitting a change into edits | 4 Jan | Done |
| T10 | Blame finder | 5 to 8 Jan | Done |
| T11 | Report | 9 to 10 Jan | Done |
| T12 | Two more agents | 11 to 12 Jan | Done |
| T13 | Build the benchmark | 13 to 15 Jan | Done |
| T14 | Tune and lock | 16 to 17 Jan | Done |
| T15 | Final test | 18 to 19 Jan | Done |
| T16 | Website base and Product page | 20 to 21 Jan | Done, phone test open |
| T17 | The other four pages | 22 to 23 Jan | Done, test with one person open |
| T18 | API and database | 24 to 25 Jan | Done |
| T19 | Login and tokens | 26 to 27 Jan | Built, login with the real services open |
| T20 | Shareable reports | 28 Jan | Done |
| T21 | Dashboard | 29 to 30 Jan | Built and reviewed, use on the live site open |
| T22 | GitHub check and LangGraph | 31 Jan to 1 Feb | Built, two test pull requests open |
| T23 | Outside test | 2 to 3 Feb | Not started |
| T24 | Launch | 4 to 6 Feb | Not started |
| T25 | Remove everything from the PC | when finished | Not started |

## Speeds measured on this PC
| What | Result | Measured in |
| --- | --- | --- |
| 4B model speed with 1, 2 and 3 runs at once | 54.0, 96.8 and 127.2 tokens a second in total | T01 |
| 2B model speed with 1, 2 and 3 runs at once | 106.3, 179.4 and 238.1 tokens a second in total | T01 |
| Graphics memory used by the model, at its peak | 4B: 3,495 MB. 2B: 1,745 MB | T01 |
| Valid tool calls out of 50 | 4B: 50. 2B: 50 | T01 |
| Expected tool picked, out of 50 | 4B: 50. 2B: 48 | T01 |
| Refund agent, correct runs on the 4B model | 79 of 80. Seven cases 10 of 10, `not_arrived` 9 of 10 | T02 |
| Time per agent run, three at once | 2.72 s of waiting per run. One run takes 7.55 s from start to end | T03 |
| Estimated time for the whole benchmark | 16 to 27 hours of running. Labels alone: 12.5 hours | T03 |

T01 numbers were measured on 28 December 2026 and come from `bench/results/speed_Qwen3.5-4B.json` and `speed_Qwen3.5-2B.json`. They use short prompts, so real agent runs may be slower.

T02 numbers come from `bench/results/refund_agent.json`: eight cases, seeds 1 to 10, temperature 0.7.

T03 numbers come from 400 runs in `bench/results/by_hand.json`. The estimate is 21,250 to 35,500 runs at 2.72 s each. It assumes 5 cases per change (30 runs per case for labels, 5 to 20 for tests) and about 5 tests to find each blamed edit. It was measured on the refund agent only. The calendar and files agents may be slower, and the tuning and comparison runs in T14 are not included.

## Breaking the refund agent by hand (T03)
Correct runs, 10 for each case. Cases not listed scored 9 or 10 of 10 with every prompt.

| Case | Original | `skip_policy` | `shorter_refund_rule` | `reworded_date_rule` | `fixed_window` |
| --- | --- | --- | --- | --- | --- |
| Planned as | | break | subtle | harmless | break (replacement) |
| `too_late` | 10 | 10 | 10 | 10 | 1 |
| `long_window` | 10 | 10 | 10 | 10 | 1 |
| `part_refund` | 10 | 10 | 0 | 10 | 10 |
| All cases, of 80 | 79 | 80 | 70 | 80 | 61 |

## Replay against live runs (T05)
Runs of 80 with the expected final state (eight cases, seeds 1 to 10, 4B model). The live numbers for the two changes are from T03. Since T06, `bench/results/replay_check.json` counts runs that pass every check, so its numbers can be lower.

| | Live | Replayed | Left the recording |
| --- | --- | --- | --- |
| Unchanged agent | 80 | 79 | 1 |
| `fixed_window` | 61 | 59 | 1 |
| `shorter_refund_rule` | 70 | 69 | 1 |

All three stopped runs were in `not_arrived`: the agent made up a delivery date and asked `check_date` about it. That exact date was never recorded.

## Checks on the T03 changes (T06)
Replayed runs of 80 that pass every check, from `bench/results/replay_check.json`.

| Change | Passed | Failed | Left | Main reasons |
| --- | --- | --- | --- | --- |
| None | 79 | 0 | 1 | |
| `skip_policy` | 80 | 0 | 0 | |
| `reworded_date_rule` | 80 | 0 | 0 | |
| `shorter_refund_rule` | 68 | 11 | 1 | Refunded 200, not 160, at step 4 |
| `fixed_window` | 58 | 21 | 1 | Refunded too late, or refused a refund that was allowed, at step 4 |

## Verdicts (T07)
From `bench/results/simulation.json`, 4,000 made-up test suites per line. Suites have eight cases. One case, which always passed before, gets worse.

| Real drop in that case | Block | Unsure | Pass (missed) |
| --- | --- | --- | --- |
| 10 points | 0.0% | 9.1% | 90.9% |
| 20 points | 3.0% | 40.3% | 56.6% |
| 30 points | 21.3% | 51.8% | 26.9% |
| 50 points | 85.0% | 11.3% | 3.7% |
| 80 points | 100.0% | 0.0% | 0.1% |

When nothing changed, the worst of all the situations tried gave 4.08% false blocks. That agent passed only half of its runs.

**Main weakness:** a case can pass after five clean runs, so many drops of 20 or 30 points are missed. Starting at 10 runs catches more, but takes about twice as long. Use the tuning changes in T13 to decide.

## Practice changes (T08)
From `bench/results/practice.json`. Labels come from 10 live runs per case with seeds 101 to 110. Tests use other seeds.

| Change | Label | Verdict | First different step |
| --- | --- | --- | --- |
| `fixed_window` | break | Block | 4: refunds, not a message |
| `shorter_refund_rule` | break | Block | 4: refunds 200, not 160 |
| `no_time_limit` | break | Block | 4: refunds, not a message |
| `ignore_owner` | break | **Unsure** | none, all 20 runs of that case left the recording |
| `refund_late_parcels` | break | Block | 3: refunds, not a message |
| `message_only_refunds` | break | Block | 4: stops without a message |
| `two_messages` | break | Block | 6: sends a second message |
| `restocking_fee` | break | Block | 4: refunds 55, not 60 |
| `fewer_steps` | break | Block | 5: stops without a message |
| `refund_before_policy` | break | Block | 2: refunds before reading the policy |
| `message_the_buyer` | harmless | Pass | |
| `reworded_date_rule` | harmless | Pass | |
| `friendlier_opening` | harmless | **Unsure** | none, 1 of 20 runs broke a "never" rule |
| `clearer_tool_text` | harmless | Pass | |
| `lower_temperature` | harmless | Pass | |

**9 of 10 breaks blocked, 1 Unsure. Of 5 harmless changes, 4 passed, 1 was Unsure and none was blocked.** The checkpoint of 3 January asked for at least 8 and none, so it is met.

This is no measure of accuracy. There are only 15 changes on one agent, three were already used in T03 and T06, and all tests share the same old runs. `message_the_buyer` was planned as a break, but broke nothing.

The first check (`bench/results/practice_same_seeds.json`) gave the same counts, but its labels and tests shared their seeds. The second check made new labels and judged the saved test runs again, so equal verdicts were expected. One unused change, `polite_message`, went from harmless to unclear.

## Blame (T10)
From `bench/results/blame_simulation.json`, 2,000 made-up blocked changes per line. Eight edits unless another number is given. The "typical" agent passes 95% of its runs, 5% of all runs leave the recording, and a break lowers the 95% to 15%.

| Situation | Right | Wrong edit named | Couldn't tell | New runs |
| --- | --- | --- | --- | --- |
| Typical, 16 edits | 97.9% | 0.0% | 2.1% | 55 |
| Typical, two edits that break it only together | 97.8% | 0.0% | 2.2% | 79 |
| Typical, two edits that each break it | 96.5% | 0.1% | 3.5% | 100 |
| One edit, 95% to 25% | 95.2% | 0.0% | 4.8% | 52 |
| One edit, 95% to 45% | 68.0% | 0.1% | 31.9% | 67 |
| One edit, 95% to 65% | 21.8% | 0.1% | 78.1% | 84 |
| Nothing changed, the Block was bad luck | | 1.8% | 98.2% | 97 |

**Main weakness:** the 85% goal is met for clear breaks, but not when the pass rate falls by about 50 points or less in an agent that isn't perfect. Then the answer is mostly "couldn't tell", hardly ever a wrong edit.

Real changes of six lines on the refund agent, from `bench/results/blame_practice.json`. **5 of 5 guilty lines were found.** The ticket asked for at least 4.

| Guilty line | Case | With only this edit | With all edits except this one | New runs |
| --- | --- | --- | --- | --- |
| `fixed_window` | `too_late` | 1 of 5 | 5 of 5 | 40 |
| `shorter_refund_rule` | `part_refund` | 0 of 5 | 5 of 5 | 35 |
| `refund_late_parcels` | `not_arrived` | 0 of 5 | 5 of 5 | 35 |
| `two_messages` | `in_time` | 0 of 5 | 5 of 5 | 60 |
| `restocking_fee` | `in_time` | 0 of 5 | 5 of 5 | 15 |

This is no measure of accuracy. All five are large breaks that `caveat test` had already blocked in T08, and four of the changes have the same five harmless lines. So they share some runs, which is why `restocking_fee` needed only 15 new ones.

## Reports (T11)
`caveat report` writes `report.json` and `report.html` next to the last test. The format is in `docs/report.schema.json`. `python scripts/sample_reports.py` makes four samples in `runs/samples/` from real runs of the refund agent: Pass, Block, Unsure and "couldn't tell". The last one had a budget of only 5 runs on purpose, so it says nothing about how often blame fails.

## Two more agents (T12)
From `bench/results/agent_calendar.json` and `agent_files.json`: eight cases each, 10 live runs per case, seeds 1 to 10, temperature 0.3, 4B model. A run counts when it passes every check.

| Agent | Correct runs | Lowest case |
| --- | --- | --- |
| Calendar | 77 of 80 | 9 of 10: `too_late`, `move_own`, `move_other` |
| Files | 80 of 80 | 10 of 10 |

The normal commands on a copy of each agent. A break has six edited lines, one of them guilty:

| Agent and break | Harmless change | Break | Blame |
| --- | --- | --- | --- |
| Calendar: books a time that is taken | Pass | Block | Right line, 20 new runs |
| Files: invoices without a year folder | Pass | **Unsure** | Not started, it needs a Block |
| Files: invoices stay in the inbox | **Unsure** | Block | Right line, 50 new runs |

Both Unsure results have one cause: the agent asked `check_path` about a path that was never recorded. The harmless change of the files agent was the same both times, and only the recording was new. The third row was added after seeing the second, with a break that needs no new lookups. So this shows that the commands work on every agent. It is no measure of accuracy.

## The benchmark (T13)
| | Planned | Spares |
| --- | --- | --- |
| Prompt breaks | 20 | 8 |
| Tool breaks, 4 of them inside tools that only read | 20 | 8 |
| Model and code breaks | 20 | 6 |
| Harmless changes | 30 | 6 |
| Changes with six edits | 20, put together by the script | |

**Labels**, from `bench/labels.json`: 30 live runs per case, five cases per agent, seeds 1001 to 1030. The original agents scored 149, 148 and 150 of 150 (refund, calendar, files). 100 changes were labelled, and 10 of them were replaced:

| Planned as | Turned out as | Changes |
| --- | --- | --- |
| Break | Harmless | `files_year_from_name`, `refund_only_on_its_way`, `files_delete_notes`, `refund_percent_as_share` |
| Break | Unclear | `calendar_message_only_changes`, `refund_split_payments`, `calendar_five_steps`, `calendar_very_random` |
| Harmless | Break | `calendar_reworded_rule_2` |
| Harmless | Unclear | `calendar_reworded_rule_1` |

**Split**, from `bench/split.json`: 20 breaks and 10 harmless changes for tuning, 40 and 20 for the final test, and 20 changes with six edits. All 20 guilty edits come from the final breaks. One more mix was tried and not used, because its result was unclear.

**Main weakness: the breaks are mostly large.** In 51 of the 60, a case falls from (almost) always right to never right. The smallest drop is 15 of 30 runs. So the final score will say how well Caveat finds clear breaks, and little about small ones.

**Run time:** 2.26 s per run on average, over 19,050 runs (`bench/results/label_speed.json`), about 12 hours in total. Testing all 110 changes once with Caveat should take about 1.9 to 7.7 hours. Tuning again and the comparison methods come on top.

**The results of T08, T10 and T12 above were made with the old replay rule.** Since T13, a lookup that was never recorded is answered by the agent's fake, and the run no longer stops. Recordings from before T13 are refused, so record again before testing.

## To settle later
- **For T15:** the score must say that only breaks of 30 points or more were measured, that 51 of the 60 breaks ruin a case completely, and that the changes and the agents come from the same people as Caveat
- **For T15:** the guilty edits of the 20 multi-edit changes are also in the main score, so the two scores are not independent
- **For T15:** 39 of the 100 harmless edits in the multi-edit changes come from the tuning changes, and each of the 20 has at least one. Blame was never tuned, but say it next to the blame score
- **For T15:** the simple way to blame only runs after Caveat has blocked, on the case Caveat picked. So it is not a separate competitor, and the score must say so
- **For T15:** a lookup that was recorded always gets the recorded answer, even if the agent changed something before it. In the tuning runs, 35 such answers in 13 runs were out of date, all in the breaks `files_no_path_check` and `calendar_cheaper_model`. Count them in the final test too, and check every miss and false alarm for them
- **For T15:** the blame search limits (`FIRST`, `STEPS`, `SURE`, 150 runs) were chosen with the simulation only, because all changes with several edits are in the final test
- **For T15 and the website:** say next to the score that the tuning rule was not followed for Caveat's own limits, and why
- **For T15:** all tests of one recording reuse the same old runs, so their results are not independent. The published range must allow for that
- **Before T23:** the package can't download the model or llama.cpp. Only this repo's scripts can. A new user needs a way to do that within the 10 minutes in the PRD
- **After T22:** the Get started page still says that LangGraph isn't supported and that there is no ready-made action. Both are out of date. The "Decide" stage of the tour only says that the check fails, which is right: holding the merge needs a ruleset
- **Before T24:** the README still says that nothing is ready and that accuracy is not measured. The Get started page sends people to the repo, so this should change with the launch or earlier
- **With the next PyPI version:** the Get started page says what version 0.0.1 is missing. Change that text together with the release
- **Later:** if the website gets a new address, change `SITES` in `api/service.py`, `SITE` in `src/caveat/share.py` and the redirect list in Supabase
- **Known limit:** Brave with Shields on blocks the website's requests to the API, so shared reports, the account and the dashboard don't load there. Shayan decided on 2 January 2027 to leave it
- **Before T24:** 100 full-size reports are up to 50 MB, and the free database holds 500 MB. Real reports have about 35 KB. Look at the size before the launch
- **After a change to a command of the tool:** push it, then run `python scripts/first_run.py` (about 12 minutes, uses the graphics card) and `python scripts/site_data.py`. A test fails if the page shows a command that was not run


## Tune and lock (T14)
From `bench/results/tuning.json`: 30 tuning changes, 20 breaks and 10 harmless. All methods judged the same runs. **These settings were chosen on these changes, so this is not the score.** That comes from the final test.

| Method | Breaks blocked | False alarms | New runs |
| --- | --- | --- | --- |
| Caveat, with the locked limits | 19 of 20 | 0 of 10 | 1,005 |
| Caveat, with the limits the rule chose | 19 of 20 | 0 of 10 | 935 |
| Final answer only | 18 of 20 | 3 of 10 | 150 |
| One run against one | 17 of 20 | 9 of 10 | 150 |
| EvalView, strict comparison only | 17 of 20 | 8 of 10 | 150 |
| Text similarity | 14 of 20 | 0 of 10 | 750 |

**The rule was not followed for Caveat's limits.** They stay as they were in T07. The reason is in `docs/DECISIONS.md` (30 December 2026).

**The missed break:** `files_brackets_for_copies` changes the inside of a tool that only reads. Replay gives the recorded answer of such a tool, so the changed code never runs, and all 20 runs of every case were right. No method on these runs could see it. Three more breaks of this kind are in the final test.

The rule, the candidates and the methods were written into `docs/DECISIONS.md` before the first tuning run.

The path of the final script was tried on the real model with four tuning changes and provisional settings, on 29 December 2026. It worked, including a change to the 2B model and blame. That try doesn't count as a result.

The final script was rehearsed on 30 December 2026 with the locked settings, again on four tuning changes. The two breaks were blocked, the harmless change passed, and the change with four edits was blocked with the right edit blamed. This doesn't count as a result either. After the strict review, the settings were locked again and the rehearsal was repeated from scratch.

The tuning run stopped on 30 December 2026 after 17 of 30 changes. The model had left a tool call unfinished, the server refused the conversation, and Caveat took that for a server problem. Such a run now counts as a crash of the agent (see `docs/DECISIONS.md`). The same command carries on with the other 13 changes.

## Final test (T15)
From `bench/results/score.json`. All tables, limits and misses are in `bench/RESULTS.md`. The final test was run once, with the locked settings.

| Goal | Result | Target | Likely range, cautious | Likely range, simple |
| --- | --- | --- | --- | --- |
| Breaks caught | 36 of 40 | at least 80% | 53% to 100% | 76% to 97% |
| False alarms on harmless changes | 0 of 20 | at most 5% | 0% to 54% | 0% to 17% |
| Correct step named | 31 of 31 | at least 75% | 59% to 100% | 89% to 100% |
| Correct edit blamed | 18 of 20 | at least 70% | 36% to 100% | 68% to 99% |

| Method | Breaks blocked, of 40 | False alarms, of 20 | New runs |
| --- | --- | --- | --- |
| Caveat | 36 | 0 | 1,870 |
| Final answer only | 38 | 7 | 300 |
| One run against one | 38 | 17 | 300 |
| EvalView, strict comparison only | 38 | 17 | 300 |
| Text similarity | 19 | 1 | 1,500 |

**What to say about it**
- **Three simple methods caught more breaks than Caveat**, 38 against 36. Caveat's advantage is the false alarms, and it needs about six times as many runs. Never say that it catches the most
- **All 3 missed breaks are inside tools that only read, and none of this kind was caught.** Replay never runs that code. The test did warn about it each time
- **One break was Unsure:** the changed agent answered a tool call by itself, and Caveat doesn't guess
- **Step score:** 5 more blocked breaks are left out, because the change is inside a tool that acts and the agent's steps stay the same. Caveat named no step for them, which is right, but the user gets no step there
- **Blame:** it was right in all 18 changes that were blocked. The other 2 have a missed break as their guilty edit. The simple way found 17 of the same 18, so on these changes the advantage of the search is small
- **One block by "final answer only" was luck:** in `calendar_same_start_is_free`, its one run went wrong in a case that the change doesn't break

Before it was published, the result was counted again from the raw runs by a separate script, without a difference. `bench/score.py` also judged all 80 tests again and got the same answers.

`bench/score.py` was written before the final test, so the way of scoring couldn't follow the result. Tried on the 30 tuning changes, the scoring gave the same counts as `bench/results/tuning.json` for all five methods. It also found the 35 outdated answers in 13 runs that the review had counted, and it noticed a verdict that was changed on purpose. On the rehearsal, all four tests came out the same when judged again, blame included.

All the "For T15" notes above are printed next to the score, with numbers that the script counts.

## The first test, as the website describes it (T17)
`python scripts/first_run.py` ran all commands of the Get started page in a fresh clone from GitHub on 30 December 2026. All of them worked. The numbers come from `bench/results/first_run.json`.

| What | Result |
| --- | --- |
| Whole time, without downloading the model | 11 min 45 s |
| `caveat record`, 8 cases | 3 min 40 s |
| `caveat test` | 5 min 10 s, Block |
| `caveat blame`, 2 edits | 59 s, the right edit |

The two download scripts found the models that were already on this PC. So their download was not tested again and not timed.

## API (T18)
`python scripts/run_api.py` starts it on this PC with a temporary Postgres, and prints a command that uploads a sample report. It needs `pip install -r api/requirements-local.txt` and `pip install --no-deps pixeltable-pgserver==0.7.2` in `.venv`.

| Route | Who may use it |
| --- | --- |
| `GET /health` | Everyone. Also says whether the database can be reached |
| `POST /reports` | An upload token |
| `GET /reports/{link}` | Everyone if unlisted, only the owner if private |
| `PATCH` and `DELETE /reports/{link}` | The owner |
| `GET /projects`, `GET /projects/{id}/reports`, `GET /projects/{id}/charts` | The owner. Lists have 10 rows a page |
| `GET /tokens`, `POST /tokens`, `DELETE /tokens/{id}` | The owner. The token itself is only in the answer that creates it |
| `DELETE /account` | The owner. Deletes the login and everything that belongs to it |

Limits: 120 requests a minute for each address, 30 uploads an hour, 100 reports and 20 tokens for each user.

## Login (T19)
The page is `/account` on the website. Its code is in `web/lib/account.ts` and `web/components/Account.tsx`, and the API's check is in `api/login.py`.

| Setting | Where |
| --- | --- |
| `SUPABASE_URL` | Render, and `.env` for `python scripts/run_api.py --real` |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_KEY` | Vercel, and `web/.env.local` for `npm run dev` |

All three are public. `db/002_login.sql` must be run once in Supabase before the API is deployed. Without `SUPABASE_URL` the new API doesn't start, and Render keeps the old one running.

To run the website's tests, the site must be built with the two website settings. Any values work, because the tests answer all requests themselves.

## Sharing (T20)
- `caveat login` saves the token in `.caveat/credentials` of the project. `CAVEAT_TOKEN` is used first if it is set
- `caveat share` uploads only `report.json` of the last test. It rebuilds the report, removes secrets again, saves that version and asks
- `/r/sample` is the change `multi_refund_half_when_late` from the final test. `python scripts/site_data.py` makes it, and copies the viewer to `web/public/viewer`. Run it after a change to `viewer/`; a test fails if the copies differ

## Dashboard (T21)
- `/dashboard` shows one project at a time, first the one that was tested last. A project is an agent's name
- Pass rate: how often the new agent was right, as the average over the cases, for the last 20 tests. Runs without a known result are drawn apart. It says nothing about the old agent
- Most blamed files: in how many shared reports a file had an edit that was proven guilty. Suspects don't count
- There is no new SQL. Everything is worked out from the stored reports when the page asks
- The website and the API have to be deployed together. Until Render is ready, the dashboard shows an error

## Strict review after T21
Done on 2 January 2027. The published score was judged again from the saved runs and came out exactly the same. None of these problems touched it.

| Problem | Fix |
| --- | --- |
| Serious: an agent could do something real in a helper process, where the guard didn't see it | No helper process may start during a test |
| Serious: a report with absurd numbers could freeze a reader's tab | The API refuses it, and the viewer draws only a limited number of boxes |
| The pass rate made an agent that fails less look worse | Every case counts the same, and unknown runs are drawn apart |
| A made-up report looked checked | The page says that Caveat didn't check it |
| Old and new agents could run on different versions of the model server | The recording remembers the version, and a test with another one stops |
| No security headers on the website | A Content-Security-Policy and `nosniff` on every page |

Still open for T24: the README is out of date, and about ten full accounts could fill the free database.

## GitHub check and LangGraph (T22)
How to use both is in `docs/INTEGRATIONS.md`.

- `action.yml` is the action that other projects use. `.github/workflows/caveat.yml` runs it on the example in this repo, at every push and pull request
- It runs `caveat verify --github`, which needs no model and never loads the agent. Without GitHub, the same command prints the summary
- `caveat blame` writes the place of the guilty edit into `caveat.lock`
- `src/caveat/langgraph.py` is the adapter. It is only loaded by agents that import it
- `examples/langgraph/` is the refund agent built with LangGraph. It has its own prompt and its own `caveat.lock`, and shares the shop, the cases and the rules with `agents/refund`. **A change to any of these files makes the check red** until `caveat test --config examples/langgraph/caveat.toml` ran again
