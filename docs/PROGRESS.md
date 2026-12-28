# Progress

**Now:** T02 is done. The refund agent passes all eight cases. Next is T03, breaking it by hand (a checkpoint).

| Ticket | Work | Planned | Status |
| --- | --- | --- | --- |
| T00 | Project setup | 24 Dec | Done |
| T01 | Local model | 25 Dec | Done |
| T02 | Refund agent | 25 to 26 Dec | Done |
| T03 | Break it by hand | 26 Dec | Not started |
| T04 | Recording | 27 Dec | Not started |
| T05 | Replay | 28 to 29 Dec | Not started |
| T06 | Checks | 30 Dec | Not started |
| T07 | Verdicts | 31 Dec to 1 Jan | Not started |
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
| Time per agent run | not measured yet | T03 |
| Estimated time for the whole benchmark | not measured yet | T03 |

T01 numbers were measured on 28 December 2026 and come from `bench/results/speed_Qwen3.5-4B.json` and `speed_Qwen3.5-2B.json`. They use short prompts, so real agent runs may be slower.

T02 numbers come from `bench/results/refund_agent.json`: eight cases, seeds 1 to 10, temperature 0.7.

## To settle later
- **Before T13:** the 20 multi-edit changes are not in the tuning and final split. Decide which are for tuning blame and which are for its final score
