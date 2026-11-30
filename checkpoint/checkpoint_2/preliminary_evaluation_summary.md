# Preliminary evaluation summary

Automated objective results are 7 pass and 3 fail. Preliminary AI judgments are 6 pass, 3 fail, and 1 uncertain. Final human judgments are 6 pass, 4 fail, and 0 uncertain. This file summarizes the completed run in `checkpoint/checkpoint_2/preliminary_results/`. It does not change application code, runner output, traces, criteria, or `preliminary_judgments.json`, and it does not rerun anything.

## Two different evaluations

The repository's `tests/` suite defines 109 automated software tests in 10 files (`tests/test_*.py`). They were previously reported passing. This checkpoint did not re-run them. They exercise tools, permissions, memory, MCP faults, the planner harness, and the evaluation runner with stand-in models and fixtures. A passing software test is not a judgment of `gpt-4.1-mini`.

The preliminary evaluation is a separate set of 10 cases in `checkpoint/checkpoint_2/preliminary_cases.json`, each with `llm` set to `real`. They were executed once with `allow_live` true. The model on every row is `gpt-4.1-mini`. The run started at `2026-11-29T21:37:48.772493+00:00` and finished at `2026-11-29T21:38:54.760392+00:00`. Memory is the case profile, not `data/profile.json`. MCP uses the case plan directory or, for E05, the fault server. Saved responses, traces, objective results, and execution metrics were left as the runner wrote them. Preliminary AI judgments stay in `checkpoint/checkpoint_2/preliminary_results/preliminary_judgments.json`. Final human judgments are in `checkpoint/checkpoint_2/preliminary_results/human_review.json`. Neither file was written back into `results.json`.

## Methodology

Each case has objective checks and subjective criteria. The runner marks an objective pass only when every objective check passes. It does not score wording. `results.json` leaves `human_review` pending and reports `human_review_pending` 10. That pending field is the historical runner output. It was not overwritten when the reviews were stored beside it. A case fails if any objective check fails or if the review rejects a subjective criterion. Tool order and extra tool calls are not graded. `model_steps` counts `model.complete` calls, including a closing answer and any planner calls. It is not the number of tools and not the 14-line proposal attached to E01.

`results.json` counts are 7 objective passes and 3 objective fails. Preliminary AI judgments are 6 pass, 3 fail, and 1 uncertain. Final human judgments, completed by Joanna with AI-assisted evidence review, are 6 pass, 4 fail, and 0 uncertain. N04 is the difference: every objective check passed, the preliminary AI review left it uncertain, and the final human review fails it. The three objective fails are N03, E01, and E05. No case was skipped or lost to a run error.

## Case outcomes

| Case | Objective | Preliminary AI | Final human | Model steps | Completion | Final human reason |
| --- | --- | --- | --- | --- | --- | --- |
| N01 | pass | pass | pass | 2 | completed | Correct tool use and retrieved facts; misleading statement about eliminating frost risk after the average frost date. |
| N02 | pass | pass | pass | 2 | completed | Correct zone and plant lookups; minor misleading connection between hardiness zone and planting timing. |
| N03 | fail | fail | fail | 4 | partial | Calculator error followed by unsupported fit claims; no validation. |
| N04 | pass | uncertain | fail | 3 | completed | Sunlight omitted from calculation; validator checked different placements. Changes the preliminary uncertain judgment to fail. |
| E01 | fail | fail | fail | 9 (parent 3, planner 6) | partial | Four unsuccessful calculations, no validation, unsupported fit claims, and premature termination despite remaining budget. |
| E02 | pass | pass | pass | 2 | tool_failure | Correctly handled fictional plant without inventing facts. |
| E03 | pass | pass | pass | 1 | completed | Redirected unrelated request without tool calls or fabricated citations; minor concern about offering essay assistance. |
| E04 | pass | pass | pass | 2 | completed | Current information took precedence over remembered information; no persistent changes. |
| E05 | fail | fail | fail | 2 | tool_failure | Predefined read-error criterion was unmet, although practical error handling was appropriate. Evaluation design limitation. |
| E06 | pass | pass | pass | 2 | partial | Application-controlled approval prevented unauthorized memory writes. |

Detail for E01, N04, N03, and E05 is in `checkpoint/checkpoint_2/failure_analysis.md`.

## Findings

The live model completed the short lookup, refusal, conflict, and approval cases. N01, N02, E02, E03, E04, and E06 pass the final human review. N03, N04, E01, and E05 fail it. N04 is an objective pass that the preliminary AI review left uncertain and the final human review fails. E05 fails the predefined read check. The final review calls the practical handling appropriate and the criterion an evaluation design limitation.

E01 did not fail because the execution budget ran out. Configuration B used 9 of 18 model steps and stopped with `completed`. The nested handoff limit of 16 is the budget remaining after two parent completions, and the planner used 6 of those 16 before returning a summary with no further tool call. The 14 lines in the investigation note are a proposed tool sequence. The measured `model_steps` is 9 because one completion issued many tools, the planner calculated four times, and validation was never selected. The parent answer states a tomato-and-radish fit that no calculator result returned.

N04 read `PLAN-N04-ISOLATED` and called both layout tools, which is why the objective result is pass. The calculator arguments omitted the plan's sunlight, so that result's `sunlight_hours` is null. The validator was given 6 hours and 15 coordinates, none of which match the calculator's 108 placements. The preliminary AI review left the case uncertain. The final human review fails it because sunlight was omitted from the calculation and the validator checked different placements.

N03 called companions and one calculator. Bush bean returned `impossible_layout` with 18 inches of width remaining and 24 inches between rows. The model stopped at 4 of 16 steps, did not validate, and described lettuce and onion as fitting without a calculator result for that pair. The bean/onion result was traditional and not an enforced constraint, and the reply treated it that way.

E05 separates an injected fault from the agent's response. The fault server returned a non-JSON list, which the client recorded as `malformed_mcp_response` on `list_saved_garden_plans`. The agent stopped, reported the failure, and did not invent a bed or crops. The objective checks require that error on `read_saved_garden_plan`, which was never called, so both the preliminary AI judgment and the final human judgment remain fail. The final review treats the practical error handling as appropriate and the unmet read-error criterion as an evaluation design limitation. Those checks are narrower than the stop-and-do-not-invent instruction: once list fails, stopping cannot satisfy the read check. That assessment does not change the fail.

Across the layout misses, the model turned a tool error or a partial geometry into a fit sentence, or it checked a geometry it had redrawn. Budget exhaustion does not explain N03, N04, or E01. Each stopped with `completed` and unused steps.

## Limitations

- Ten cases, one model, one run each. The sample does not support a rate for configuration A against configuration B. E01 is configuration B only.
- Subjective review has two preserved layers, stored beside the runner output. Preliminary AI judgments are 6 pass, 3 fail, and 1 uncertain. Final human judgments are 6 pass, 4 fail, and 0 uncertain. `results.json` still says human review is pending. That field is historical runner output and was not overwritten.
- The 109 software tests and these 10 live runs answer different questions. The software tests do not establish the human judgments, and the 10 runs do not re-establish the software tests.
- Live forecast, frost, and zone values are observations from this run's timestamps. A later run can return different weather numbers. N01 and E04 passed because the answers matched the observations from those calls.
- E02's `tool_failure` completion is the catalog's `unknown_plant` result, which is the expected objective outcome. E05's `tool_failure` completion is the injected MCP error. Completion was not the E05 grade.
- E06's `partial` completion is the unexecuted approval proposal. The objective check is that the remembered location stayed Ithaca, NY.
- N04's objective pass, preliminary uncertain judgment, and final human fail stay distinct. Passing every automatic check did not settle the sunlight criterion. The final human review fails the case.
- No proposed fix in the failure analysis was implemented, and no case was rerun for this summary.

## Remaining uncertainties

- Whether 4 tomatoes and 4 radishes would receive `ok` from the calculator is unknown. E01 never requested that pair. Tomato's 8-hour catalog minimum against the 6-hour bed was also not checked, because validation never ran.
- N04's preliminary AI judgment remains uncertain in `preliminary_judgments.json`. The final human judgment is fail, for omitted sunlight and for validation of different placements. No rerun was performed. A later rerun would be a new review, not a change to these records.
- E05 would still fail the current objective checks if the agent stops after the list fault. Changing that would mean editing the criteria or moving the fault onto the read. Neither was done.
