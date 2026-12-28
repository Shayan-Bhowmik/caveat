# Progress

**Now:** T07 is done. Caveat turns checked runs into Pass, Block or Unsure, with limits tested on made-up agents. Next is T08.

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
| T08 | The full test command | 2 to 3 Jan | Not started |
| T09 | Splitting a change into edits | 4 Jan | Not started |
| T10 | Blame finder | 5 to 8 Jan | Not started |
| T11 | Report | 9 to 10 Jan | Not started |
| T12 | Two more agents | 11 to 12 Jan | Not started |
| T13 | Build the benchmark | 13 to 15 Jan | Not started |
| T14 | Tune and lock | 16 to 17 Jan | Not started |
| T15 | Final test | 18 to 19 Jan | Not started |
| T16 | Website base and Product page | 20 to 21 Jan | Not started |
| T17 | The other four pages | 22 to 23 Jan | Not started |
| T18 | API and database | 24 to 25 Jan | Not started |
| T19 | Login and tokens | 26 to 27 Jan | Not started |
| T20 | Shareable reports | 28 Jan | Not started |
| T21 | Dashboard | 29 to 30 Jan | Not started |
| T22 | GitHub check and LangGraph | 31 Jan to 1 Feb | Not started |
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

## To settle later
- **For T08:** `decide()` may need 20 runs of the old agent for a case, but recordings so far have 10
- **For T08:** show the first different step only for a case that is Block. When one or two runs fail, it can be normal variation
- **Before T13:** labels use only the final state, but checks also look at steps, inputs and output. A run can end correctly and still fail a check, for example after trying a refund of 0. Decide how to score that, so a correct catch isn't counted as a false alarm
- **For T08:** a recording must be refused when the cases or tools changed after it was made. Replay doesn't notice that yet
- **For T08:** `caveat init` must add `runs/` and `.caveat/` to the user's `.gitignore`
- **Before T08:** a harmless edit can still change the usual steps. `reworded_date_rule` made most `already_refunded` runs one step longer. A different step alone must not count as a break
- **Before T13:** the 20 multi-edit changes are not in the tuning and final split. Decide which are for tuning blame and which are for its final score
