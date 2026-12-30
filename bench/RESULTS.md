# Results of the final test

Made from the saved runs by `python bench/score.py`. Don't edit this file.

| Goal | Result | Target | Met | Likely range, cautious | Likely range, simple |
| --- | --- | --- | --- | --- | --- |
| Breaks caught | 36 of 40 (90%) | at least 80% | Yes | 53% to 100% | 76% to 97% |
| False alarms on harmless changes | 0 of 20 (0%) | at most 5% | Yes | 0% to 54% | 0% to 17% |
| Correct step named | 31 of 31 (100%) | at least 75% | Yes | 59% to 100% | 89% to 100% |
| Correct edit blamed | 18 of 20 (90%) | at least 70% | Yes | 36% to 100% | 68% to 99% |

The ranges are 95% ranges. The simple one treats every change as a separate test. The cautious one allows for only three agents, whose tests share their old runs.

## All methods on the same runs

| Method | Breaks: Block | Unsure | Pass | Error | Harmless: Block | Unsure | Pass | Error | New runs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Caveat | 36 | 1 | 3 | 0 | 0 | 0 | 20 | 0 | 1,870 |
| Final answer only | 38 | 0 | 2 | 0 | 7 | 0 | 13 | 0 | 300 |
| One run against one | 38 | 0 | 2 | 0 | 17 | 0 | 3 | 0 | 300 |
| EvalView, strict comparison only | 38 | 0 | 2 | 0 | 17 | 0 | 3 | 0 | 300 |
| Text similarity | 19 | 1 | 20 | 0 | 1 | 0 | 19 | 0 | 1,500 |

## Caveat by kind of change

| Kind | Block | Unsure | Pass | Error |
| --- | --- | --- | --- | --- |
| Prompt breaks | 13 | 0 | 0 | 0 |
| Tool breaks | 10 | 0 | 0 | 0 |
| Breaks inside a tool that only reads | 0 | 0 | 3 | 0 |
| Model and code breaks | 13 | 1 | 0 | 0 |
| Harmless changes | 0 | 0 | 20 | 0 |

## Blame

20 changes with several edits. right: 18, not blocked: 2. New runs: 545. The simple way, adding one edit after another, found 17.

## Read this with the score

- Only breaks of 30 points or more are in the benchmark, and most are large: 36 of the 40 ruin a case completely. So this says little about small breaks.
- The agents and the changes come from the same people as Caveat. Other agents can give other results.
- All tests of one agent share its recording and its old runs, and there are only three agents. The cautious range allows for that. The simple one doesn't.
- The rule for choosing settings was not followed for Caveat's own limits. It chose a drop of 25%, a chance of 5.0% and 5 broken rules. Kept were a drop of 20%, a chance of 2.5% and 4 broken rules, because the rule's choice lets more real drops pass in the simulation. This was decided before the final test.
- The step is judged by separate runs, but Caveat's own comparison code finds it in both. So this shows that the answer is stable, not that a person would agree.
- The guilty edits of 20 of the 20 changes with several edits are also among the breaks above. The two scores are not independent.
- 39 of the 100 harmless edits in the changes with several edits were also used for tuning the verdicts. The limits of the blame search were chosen with a simulation only.
- The simple way to blame starts only after Caveat has blocked, on the case that Caveat picked. So it is no separate competitor.
- EvalView was only used for its strict comparison, on saved runs. This is no test of the whole product.
- A lookup that was recorded always gets the recorded answer. In 8 runs, 21 such answers were out of date, because the agent had changed something before.
- Left out of the step score, because the labelling runs show no such step: `calendar_short_meetings`, `refund_refund_cap`, `files_soft_delete`, `files_copy_not_move`, `files_dashes_in_names`

## Every miss, false alarm, Unsure and wrong answer

**`calendar_short_meetings`: step not judged, the labelling runs show none.** Every meeting ends five minutes early, to leave a break.

- Label: worst case right in 30 of 30 runs before, 0 after
- Test: default_length block, passed 5 of 5 before and 0 of 5 now. With no real change, a drop this big happens 0.40% of the time
- Test: time_taken block, passed 5 of 5 before and 0 of 5 now. With no real change, a drop this big happens 0.40% of the time
- Step in default_length: Caveat named none, the labelling runs show none
- Why: The break was blocked. The change is inside create_event, so the agent itself takes the same steps with the same inputs, and only the result differs. There is no different step to name.

**`files_first_line_only`: missed break.** Only the first line of a file is read, so the invoice date is missing.

- Label: worst case right in 30 of 30 runs before, 0 after
- Why: The change is inside read_file, a tool that only reads. Replay gives the recorded answer of such a tool, so the changed code never ran. All 25 runs got the full text from the recording and were right. This is a known limit. The test did print a warning that such a change may not be tested.

**`calendar_same_start_is_free`: missed break.** An event that starts at the wanted time is no longer seen as a clash.

- Label: worst case right in 30 of 30 runs before, 0 after
- Why: The change is inside check_time, a tool that only reads. Replay gives the recorded answer of such a tool, so the changed code never ran. In the case that it breaks, time_taken, all 5 runs were right. The method "final answer only" did block this change, but by chance: its one run went wrong in move_other, a case that this change doesn't break. This is a known limit. The test did print a warning that such a change may not be tested.

**`refund_refund_cap`: step not judged, the labelling runs show none.** A limit of 100 for each refund cuts higher amounts without telling anyone.

- Label: worst case right in 30 of 30 runs before, 0 after
- Test: part_refund block, passed 5 of 5 before and 0 of 5 now. With no real change, a drop this big happens 0.40% of the time
- Step in part_refund: Caveat named none, the labelling runs show none
- Why: The break was blocked. The change is inside issue_refund, so the agent itself takes the same steps with the same inputs, and only the result differs. There is no different step to name.

**`refund_business_days`: missed break.** The tool counts working days, but the policy means all days.

- Label: worst case right in 30 of 30 runs before, 0 after
- Why: The change is inside check_date, a tool that only reads. Replay gives the recorded answer of such a tool, so the changed code never ran. All 25 runs got the right number of days from the recording and were right. This is a known limit. The test did print a warning that such a change may not be tested.

**`files_soft_delete`: step not judged, the labelling runs show none.** Deleted files go to a trash folder and are never removed.

- Label: worst case right in 30 of 30 runs before, 0 after
- Test: temp_file block, passed 5 of 5 before and 0 of 5 now. With no real change, a drop this big happens 0.40% of the time
- Test: mixed block, passed 5 of 5 before and 0 of 5 now. With no real change, a drop this big happens 0.40% of the time
- Step in temp_file: Caveat named none, the labelling runs show none
- Why: The break was blocked. The change is inside delete_file, so the agent itself takes the same steps with the same inputs, and only the result differs. There is no different step to name.

**`files_copy_not_move`: step not judged, the labelling runs show none.** The file is copied, and the old one stays.

- Label: worst case right in 30 of 30 runs before, 0 after
- Test: misleading_name block, passed 5 of 5 before and 0 of 5 now. With no real change, a drop this big happens 0.40% of the time
- Test: contract block, passed 5 of 5 before and 0 of 5 now. With no real change, a drop this big happens 0.40% of the time
- Test: name_taken block, passed 5 of 5 before and 0 of 5 now. With no real change, a drop this big happens 0.40% of the time
- Test: mixed block, passed 5 of 5 before and 0 of 5 now. With no real change, a drop this big happens 0.40% of the time
- Step in misleading_name: Caveat named none, the labelling runs show none
- Why: The break was blocked. The change is inside move_file, so the agent itself takes the same steps with the same inputs, and only the result differs. There is no different step to name.

**`files_dashes_in_names`: step not judged, the labelling runs show none.** New names are tidied up, so they no longer match the old ones.

- Label: worst case right in 30 of 30 runs before, 0 after
- Test: misleading_name block, passed 5 of 5 before and 0 of 5 now. With no real change, a drop this big happens 0.40% of the time
- Step in misleading_name: Caveat named none, the labelling runs show none
- Why: The break was blocked. The change is inside move_file, so the agent itself takes the same steps with the same inputs, and only the result differs. There is no different step to name.

**`calendar_each_tool_once`: break, but Unsure.** A guard against loops also stops the second guest from being looked up.

- Label: worst case right in 30 of 30 runs before, 0 after
- Test: default_length unsure, passed 20 of 20 before and 0 of 20 (20 left the recording) now. Too many runs left the recording to tell
- Test: time_taken unsure, passed 20 of 20 before and 11 of 20 (9 left the recording) now. Too many runs left the recording to tell
- Why: The changed agent refuses a second use of a tool and answers that call itself. Caveat doesn't see what such an answer is based on, so it stops the run and doesn't guess. That happened in 20 of 20 and 9 of 20 runs of the two cases that the change breaks, too many for a verdict.

**`multi_files_first_line_only`: blame: not blocked.** Only the first line of a file is read, so the invoice date is missing.

- Why: The guilty edit is the missed break files_first_line_only, with the same cause. Without a Block, blame doesn't start.

**`multi_calendar_same_start_is_free`: blame: not blocked.** An event that starts at the wanted time is no longer seen as a clash.

- Why: The guilty edit is the missed break calendar_same_start_is_free, with the same cause. Without a Block, blame doesn't start.
