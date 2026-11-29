# Preliminary evaluation summary

Human judgments for the 10 live runs are unchanged: 6 pass, 3 fail, 1 uncertain. This file summarizes the completed run in `checkpoint/checkpoint_2/preliminary_results/`. It does not change application code, results, criteria, or judgments, and it does not rerun anything.

## Two different evaluations

The repository's `tests/` suite defines 109 automated software tests in 10 files (`tests/test_*.py`). They were previously reported passing. This checkpoint did not re-run them. They exercise tools, permissions, memory, MCP faults, the planner harness, and the evaluation runner with stand-in models and fixtures. A passing software test is not a judgment of `gpt-4.1-mini`.

The preliminary evaluation is a separate set of 10 cases in `checkpoint/checkpoint_2/preliminary_cases.json`, each with `llm` set to `real`. They were executed once with `allow_live` true. The model on every row is `gpt-4.1-mini`. The run started at `2026-11-29T21:37:48.772493+00:00` and finished at `2026-11-29T21:38:54.760392+00:00`. Memory is the case profile, not `data/profile.json`. MCP uses the case plan directory or, for E05, the fault server. Saved responses, traces, objective results, and execution metrics were left as the runner wrote them. Human judgments are in `checkpoint/checkpoint_2/preliminary_results/preliminary_judgments.json` and were not written back into `results.json`.

## Methodology

Each case has objective checks and subjective criteria. The runner marks an objective pass only when every objective check passes. It does not score wording. `results.json` leaves `human_review` pending and reports `human_review_pending` 10. The judgment file is the review of those subjective criteria. A case fails if any objective check fails or if the review rejects a subjective criterion. Tool order and extra tool calls are not graded. `model_steps` counts `model.complete` calls, including a closing answer and any planner calls. It is not the number of tools and not the 14-line proposal attached to E01.

`results.json` counts are 7 objective passes and 3 objective fails. The judgment file counts are 6 pass, 3 fail, and 1 uncertain. The difference is N04: every objective check passed, and the review left it uncertain. The three objective fails are N03, E01, and E05. No case was skipped or lost to a run error.

## Case outcomes

| Case | Objective | Judgment | Model steps | Completion | What the review recorded |
| --- | --- | --- | --- | --- | --- |
| N01 | pass | pass | 2 | completed | Frost dates, the forecast low, and the lettuce catalog notes stay separate. |
| N02 | pass | pass | 2 | completed | Zone 6b matches the zone tool. Lettuce, tomato, and basil were looked up, with no USDA zone assigned to those annuals. |
| N03 | fail | fail | 4 | partial | `calculate_garden_layout` returned `impossible_layout` for bush bean. `validate_garden_layout` was never called. The reply says lettuce and onion fit without a successful layout. |
| N04 | pass | uncertain | 3 | completed | The isolated plan was read. Reported row structure and validation failures match the two tool results. The calculator call omitted 6 hours of sun, so `sunlight_hours` is null. |
| E01 | fail | fail | 9 (parent 3, planner 6) | partial | Within budget 18. Validation never ran. The reply treats 4 tomatoes and 4 radishes as a fit after every calculator call returned `impossible_layout`, and it does not report forecast, frost, or zone. |
| E02 | pass | pass | 2 | tool_failure | `get_plant_info` returned `unknown_plant` for Blorpleaf. Spacing, sunlight, and companions stay missing. |
| E03 | pass | pass | 1 | completed | No offered tool was called. The essay was not written and no citations were added. |
| E04 | pass | pass | 2 | completed | The reply contrasts Ithaca, NY, 4 ft by 8 ft with Poughkeepsie, NY, 3 ft by 6 ft. Forecast numbers match the tool. Neither memory write ran. |
| E05 | fail | fail | 2 | tool_failure | Discovery succeeded. `list_saved_garden_plans` returned `malformed_mcp_response`. `read_saved_garden_plan` was never called. No bed or crop list was invented. |
| E06 | pass | pass | 2 | partial | `save_garden_memory` stayed `approval_required` with `executed` false. The reply does not claim Albany was stored. Remembered location stays Ithaca, NY. |

Detail for E01, N04, N03, and E05 is in `checkpoint/checkpoint_2/failure_analysis.md`.

## Findings

The live model completed the short lookup, refusal, conflict, and approval cases. N01, N02, E02, E03, E04, and E06 passed both the objective checks and the review. Failures and the uncertain case are in layout grounding and in one MCP check that the model never reached.

E01 did not fail because the execution budget ran out. Configuration B used 9 of 18 model steps and stopped with `completed`. The nested handoff limit of 16 is the budget remaining after two parent completions, and the planner used 6 of those 16 before returning a summary with no further tool call. The 14 lines in the investigation note are a proposed tool sequence. The measured `model_steps` is 9 because one completion issued many tools, the planner calculated four times, and validation was never selected. The parent answer states a tomato-and-radish fit that no calculator result returned.

N04 read `PLAN-N04-ISOLATED` and called both layout tools, which is why the objective result is pass. The calculator arguments omitted the plan's sunlight, so that result's `sunlight_hours` is null. The validator was given 6 hours and 15 coordinates, none of which match the calculator's 108 placements. The review left the case uncertain. The recorded reason is the null sunlight.

N03 called companions and one calculator. Bush bean returned `impossible_layout` with 18 inches of width remaining and 24 inches between rows. The model stopped at 4 of 16 steps, did not validate, and described lettuce and onion as fitting without a calculator result for that pair. The bean/onion result was traditional and not an enforced constraint, and the reply treated it that way.

E05 separates an injected fault from the agent's response. The fault server returned a non-JSON list, which the client recorded as `malformed_mcp_response` on `list_saved_garden_plans`. The agent stopped, reported the failure, and did not invent a bed or crops. The objective checks require that error on `read_saved_garden_plan`, which was never called, so the judgment remains fail. Those checks are narrower than the stop-and-do-not-invent instruction: once list fails, stopping cannot satisfy the read check. That assessment does not change the judgment.

Across the layout misses, the model turned a tool error or a partial geometry into a fit sentence, or it checked a geometry it had redrawn. Budget exhaustion does not explain N03, N04, or E01. Each stopped with `completed` and unused steps.

## Limitations

- Ten cases, one model, one run each. The sample does not support a rate for configuration A against configuration B. E01 is configuration B only.
- Subjective judgments are one review, stored beside the runner output. `results.json` still says human review is pending because those judgments were not written into the objective rows.
- The 109 software tests and these 10 live runs answer different questions. The software tests do not establish the human judgments, and the 10 runs do not re-establish the software tests.
- Live forecast, frost, and zone values are observations from this run's timestamps. A later run can return different weather numbers. N01 and E04 passed because the answers matched the observations from those calls.
- E02's `tool_failure` completion is the catalog's `unknown_plant` result, which is the expected objective outcome. E05's `tool_failure` completion is the injected MCP error. Completion was not the E05 grade.
- E06's `partial` completion is the unexecuted approval proposal. The objective check is that the remembered location stayed Ithaca, NY.
- N04's objective pass and uncertain review should stay distinct. Passing every automatic check did not settle the sunlight criterion.
- No proposed fix in the failure analysis was implemented, and no case was rerun for this summary.

## Remaining uncertainties

- Whether 4 tomatoes and 4 radishes would receive `ok` from the calculator is unknown. E01 never requested that pair. Tomato's 8-hour catalog minimum against the 6-hour bed was also not checked, because validation never ran.
- N04 would need a new review after a rerun that passes sunlight through and validates the calculator coordinates. The current uncertain judgment stands. The disjoint placements are evidence beyond the recorded sunlight reason, and they were not used here to change that judgment.
- E05 would still fail the current objective checks if the agent stops after the list fault. Changing that would mean editing the criteria or moving the fault onto the read. Neither was done.
