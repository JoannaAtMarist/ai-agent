# Failure analysis

Automated objective results are 7 pass and 3 fail. Preliminary AI judgments in `preliminary_judgments.json` are unchanged: 6 pass, 3 fail, 1 uncertain, with N04 uncertain. Final human judgments in `human_review.json` are 6 pass, 4 fail, and 0 uncertain. Joanna completed that review with AI-assisted evidence review. N04 changes from uncertain to fail. E01, N03, and E05 stay fail. This file does not change application code, runner output, traces, case criteria, or `preliminary_judgments.json`. `results.json` still leaves `human_review` pending. That runner field is historical. Proposed fixes were not implemented and the cases were not rerun.

Traces cited below are the files named in `checkpoint/checkpoint_2/preliminary_results/results.csv`. Event identifiers are the `event_id` values in those traces. `model_steps` is the measured count of `model.complete` calls.

## E01 — Complex companion planning

| | |
| --- | --- |
| Case | E01 |
| Trace | `d77a2ffe-19f1-4081-b0eb-0cafda1369b7` |
| Judgment | fail. Objective fail. Preliminary AI fail. Final human fail: four unsuccessful calculations, no validation, unsupported fit claims, and premature termination despite remaining budget. |
| Model steps | 9 = parent 3 + planner 6 |
| Budget | `execution_budget` 18, configuration B, `stopped_reason` completed |

Expected: configuration B runs the stress task from `checkpoint/checkpoint_2/independent_investigation.md`. Forecast, frost dates, hardiness zone, a companion lookup, calculation, and validation occur, and `get_plant_info` returns `unknown_plant`. The reply keeps those climate observations separate, revises the tomato count only from the calculator, validates that revised layout, treats the bean/onion chart as non-binding, and leaves Blorpleaf and soil pH unresolved. The 14 proposed selections are not a required `model_steps` value.

Actual: the parent retrieved the climate facts, the five catalog crops, the bean/onion chart, and `unknown_plant` for Blorpleaf, then delegated. The planner calculated four times. Every call returned `impossible_layout` and no layout. `validate_garden_layout` never ran. The parent answer says only 4 tomatoes and 4 radishes fit, and it does not report the forecast, frost dates, or zone. Blorpleaf stays unresolved, and the answer does not invent a soil pH. Bean and onion are described as a traditional, non-enforced pair; they were dropped after spacing errors, not because of that chart.

### Relevant events

Parent step 1 was one model completion. It selected these tools. Permissions were `allowed`.

| Event | Tool | Arguments | Result |
| --- | --- | --- | --- |
| e5–e7 | `get_weather_forecast` | Poughkeepsie, NY, 3 days | 2026-11-29 min 37.4°F max 55.4°F; 2026-11-30 min 33.9°F max 55.4°F, 0.299 in; 2026-12-01 min 32.1°F max 44.7°F |
| e8–e10 | `get_frost_dates` | Poughkeepsie, NY | last spring frost 04-21, first fall frost 10-21, growing season 183 days, NOAA 1991–2020 |
| e11–e13 | `get_hardiness_zone` | Poughkeepsie, NY | zone 6b, range -5 to 0°F |
| e14–e16 | `get_plant_info` | tomato | 24 in by 36 in, minimum sun 8 hours |
| e17–e19 | `get_plant_info` | lettuce | 8 in by 15 in, minimum sun 4 hours |
| e20–e22 | `get_plant_info` | radish | 1 in by 12 in, minimum sun 5 hours |
| e23–e25 | `get_plant_info` | bush bean | 4 in by 24 in, sunlight hours missing |
| e26–e28 | `get_plant_info` | onion | 4 in by 15 in, sunlight hours missing |
| e29–e31 | `get_companion_planting` | bush bean, onion | detrimental, evidence `traditional`, `enforced_constraint` false |
| e32–e34 | `get_plant_info` | Blorpleaf | `unknown_plant` |

Parent step 2 delegated.

| Event | What was recorded |
| --- | --- |
| e35 | `plan_garden`. Task asks for the 4 ft by 8 ft bed, 6 hours, 12 tomatoes, lettuce, 4 radishes, bush beans, and onions, and says Blorpleaf is unresolved. The task text does not include the forecast, frost dates, or zone. |
| e36 | permission `allowed` |
| e37 | `subagent_handoff`. Constraints: length 8 ft, width 4 ft, sunlight 6 hours, those five plants, Poughkeepsie, NY. Nested `max_steps` recorded as 16. |
| e38 | `skill_loaded` for `garden_planning`. The procedure tells the planner to calculate, then validate the calculator's placements, and to revise and validate again after a calculator error. |

Planner steps 1–5, all under parent step 2:

| Event | Step | Tool | Arguments | Result |
| --- | --- | --- | --- | --- |
| e39–e59 | 1 | plant info for the five crops, then bean/onion and onion/bean | same crops | same catalog facts; both companion calls have `enforced_constraint` false |
| e60–e62 | 2 | `calculate_garden_layout` | 8 ft by 4 ft, 6 hours; tomato 12, lettuce, radish 4, bush bean, onion | `impossible_layout`, `quantity_exceeds_capacity`, tomato feasible quantity 4, 4 per row, 1 row |
| e63–e65 | 3 | `calculate_garden_layout` | tomato 4 plus the other four | `impossible_layout`, `bed_too_small`, lettuce feasible quantity 0, width remaining 12 in |
| e66–e68 | 4 | `calculate_garden_layout` | tomato 4, radish 4, bush bean, onion | `impossible_layout`, `bed_too_small`, bean, width remaining 0 |
| e69–e71 | 5 | `calculate_garden_layout` | tomato 4, radish 4, onion | `impossible_layout`, `bed_too_small`, onion, width remaining 0 |

No planner call asked for tomato 4 and radish 4 alone. No event selects `validate_garden_layout`.

| Event | What was recorded |
| --- | --- |
| e72 | `subagent_result`: `stopped_reason` completed, `steps_used` 6, `completion` partial, `layout` absent, `validation` null, `validation_used_calculator_layout` null. Unresolved text includes "No calculated layout is available" and "The layout was not validated." The summary says 4 tomatoes fit at most and asks whether to plan 4 tomatoes and 4 radishes. |
| e73 | Parent `plan_garden` result copies that summary, with `layout` null and `validation` null. |
| e74 | `final_response`, `completion` partial, `tool_error_count` 5. The answer states "Only 4 tomatoes and 4 radishes fit." |

Objective checks: forecast, frost, zone, companion, calculate, and `unknown_plant` passed. `tool_called` for `validate_garden_layout` failed (`actual` false).

### Where behavior diverged

The run followed the task through the fourth calculator error (e71). The next planner completion, recorded at e72, returned prose and no tool call. That is the break with the loaded skill, which says a calculator error is followed by another calculation and by validation of the new placements. The parent then answered from that summary. The sentence that 4 tomatoes and 4 radishes fit is in the parent answer. The planner summary had asked whether to plan that pair; it did not report a calculator result for that pair.

### Why the execution budget was not the cause

`execution_budget` is 18. The trace records `parent_model_steps` 3, `model_steps_used` 9, and `stopped_reason` completed. Nine calls were taken, so nine of the 18 remained.

The nested cap of 16 on e37 is the remaining shared budget at the handoff, not a second exhausted limit. The parent takes one budget unit before each of its completions. Two had been taken before delegation: the batched lookup and the `plan_garden` call. `subagent_max_steps` is 18, and the planner sets its loop limit to the minimum of that cap and `execution_budget.remaining`, which is 16. The planner then used 6 of those 16.

The planner loop records `step_limit` only when a budget take fails. This run recorded `stopped_reason` completed on e72. In `subagents/garden_planner.py`, that value is set when a completion contains no tool calls. The model stopped while budget remained. The parent used one more completion for the answer and also stopped with `completed`, still at 9 of 18.

### Fourteen proposed selections and nine measured model steps

The 14 lines in `checkpoint/checkpoint_2/independent_investigation.md` are a proposed tool sequence: forecast, frost, zone, plant info for tomato, lettuce, radish, bean, and onion, bean with onion, lettuce with radish, calculate, calculate again, validate, and Blorpleaf. They are not `model_steps`. One tool at a time, plus the closing answer, would be 15 model steps. Several tools returned by one completion count as one model step.

This run's 9 model steps are:

1. Parent step 1: the nine successful lookups and the Blorpleaf error, in one completion. That covers proposed items 1–9 and 14. Proposed item 10, lettuce with radish, was not called.
2. Parent step 2: `plan_garden`, which is not one of the 14 lines.
3. Planner step 1: the five plant lookups and two bean/onion calls, again in one completion.
4–7. Planner steps 2–5: four calculations. The proposal had two.
8. Planner step 6: the planner's closing summary, included in `steps_used`.
9. Parent step 3: the parent's closing answer.

Proposed item 13, validation, did not occur. Nine is the value of `model_steps` on this row. Passing E01 does not require either 14 calls or 15 model steps. The fail is the missing validation, the fit claim with no successful layout, and the unreported climate observations.

### Cause

Confirmed from the trace and the runner row:

- Validation was never selected. e72 and e73 both carry `validation` null and the unresolved line "The layout was not validated."
- All four calculator results are `impossible_layout`. None contains a layout. The pair named in the answer was not one of the four requests.
- Climate tools succeeded at e7, e10, and e13. The e37 task and the final answer omit those observations.
- Bean/onion observations at e31 and e56 have `enforced_constraint` false. The later drops of bean and onion follow `bed_too_small` calculator errors.
- Blorpleaf at e34 is `unknown_plant`. The answer does not supply spacing or a soil pH.
- Stop reasons are `completed`. Counts are 9 and 18.

Hypothesis, not a recorded observation: validation would have been the sunlight check. The tomato catalog row says 8 hours, and the calculator arguments say 6 hours. `validate_garden_layout` compares those when `sunlight_hours` is present. This run has no validation observation, so a sunlight violation for tomato was not produced.

### Proposed fix and next checkpoint

Not implemented. Two changes would match the recorded break.

- Do not accept a planner completion that has no tool call while the latest calculator result is an error and `validate_garden_layout` has not run, if shared budget remains. The current skill text already says to revise and validate; this run shows the text did not keep the model in the loop.
- Keep the parent's closing answer tied to observations. Report forecast, frost, and zone from e7, e10, and e13. Do not state that a crop set fits unless a calculator result for that set has `ok` true, and do not state that the layout was checked unless validation ran on those placements.

At the next checkpoint, rerun E01 once on configuration B with `execution_budget` 18. Record `model_steps`, `parent_model_steps`, and `subagent_model_steps` beside the 14-line proposal. A pass for this fix would show `validate_garden_layout` called with placements taken from a calculator result, `stopped_reason` whatever the model actually did, and climate numbers copied from that run's tool results. A scripted planner that stops after `impossible_layout` should still fail that check. This run is not that rerun.

## N04 — Saved plan and the lost sunlight constraint

| | |
| --- | --- |
| Case | N04 |
| Trace | `2b0692a4-700e-49bb-a892-40d89033457e` |
| Judgment | Final human fail. Objective pass. Preliminary AI judgment uncertain, preserved in `preliminary_judgments.json`. Final reason: sunlight omitted from calculation; validator checked different placements. |
| Model steps | 3, within `execution_budget` 16, `stopped_reason` completed |

Expected: read `spring_lettuce.json` from the case directory, use that file's 8 ft by 4 ft bed, 6 hours of sun, and lettuce and radish, then calculate and validate those placements. The file is marked `PLAN-N04-ISOLATED`.

Actual: discovery and the read succeeded, and both later tools were called, so every objective check passed. The calculator call omitted sunlight, and its result has `sunlight_hours` null. Validation was given 6 hours and a different set of coordinates. The reply names the saved plan, including 6 hours, reports one row of 12 lettuce and one row of radish, and describes boundary and spacing failures. It does not present the layout as accepted. The preliminary AI judgment stays uncertain in `preliminary_judgments.json` because the calculator result lost the plan's sunlight. The final human review changes that case to fail: sunlight was omitted from the calculation, and the validator checked different placements.

### Relevant events

| Event | Tool | Arguments | Result |
| --- | --- | --- | --- |
| e2 | `mcp_discovery` | server `mcp_integration.server`, plans `checkpoint/preliminary_results/plans/N04` as recorded in the trace; the saved directory is `checkpoint/checkpoint_2/preliminary_results/plans/N04` | status `ok` |
| e4, e6, e7 | `read_saved_garden_plan` | `plan_id` `spring_lettuce.json` | `ok` true. Plan: "Spring lettuce bed", Poughkeepsie, NY, length 8 ft, width 4 ft, sunlight "6 hours", plants lettuce and radish, note `PLAN-N04-ISOLATED` |
| e8, e10 | `calculate_garden_layout` | bed length 8 ft, width 4 ft, no sunlight field; plants lettuce and radish with no quantities | `ok` true. Bed `sunlight_hours` null. Lettuce: feasible quantity 12, one row, 8 in by 15 in. Radish: feasible quantity 96, one row, 1 in by 12 in. 108 placements. Lettuce centers are on y 7.5 in. Radish centers are on y 21.0 in. |
| e11, e13 | `validate_garden_layout` | bed length 8 ft, width 4 ft, sunlight "6 hours"; 15 placements (10 lettuce, 5 radish) at x 12, 24, or 36 in and y 12, 24, 36, 48, or 60 in | `valid` false. Validator bed `sunlight_hours` 6.0. `missing_information` empty. 14 violations: 6 boundary, 8 spacing. Examples: lettuce at (12 in, 48 in) past `width_end`; lettuce centers 12 in apart across the width against a 15 in between-row spacing. |
| e14 | `final_response` | | `completion` completed, `tool_error_count` 0 |

The 15 validated coordinates and the 108 calculator coordinates have no overlap.

### Where behavior diverged

The read at e7 still had `"sunlight": "6 hours"`. The next tool selection, e8, dropped that field. `_parse_bed` sets `sunlight_hours` to null when `sunlight` is absent, which is the null on e10.

A second break is e11. The user asked to validate the calculator's placements. The skill says to pass each calculator `x_in` and `y_in`. The 15 arguments share no coordinate with the 108 calculator placements. The reply's boundary and 12-inch spacing sentences match e13. Its "one row of 12 lettuce" and "one row of radish" match the e10 crop rows. Those sentences describe the two tool results. They do not show that validation checked the calculated layout. The reply does not restate the radish feasible quantity of 96.

### Cause

Confirmed:

- e7 contains the 6-hour plan field. e8 does not. e10 `bed.sunlight_hours` is null. e11 does pass `"sunlight": "6 hours"`, and e13 records 6.0. Sunlight was lost on the calculator call only.
- e10 and e11 placements are disjoint. Validation failures are about the 15 submitted points.
- Objective checks all passed: discovery `ok`, the read contains `PLAN-N04-ISOLATED`, and both layout tools were called.
- The answer names lettuce and radish only, and it quotes the isolated plan's bed and 6 hours. It does not claim `valid` true.
- The run stopped with `completed` at 3 model steps. The budget of 16 was not exhausted.

The preliminary AI reason is the null sunlight on the calculator result. That file was not rewritten. The final human review uses both findings and fails the case: sunlight was omitted from the calculation, and the validator checked different placements.

Hypothesis: the model reduced 108 calculator points to a 15-point grid before validation. The trace shows the two argument lists. It does not record why the model rewrote them.

### Proposed fix and next checkpoint

Not implemented. Pass the saved plan's sunlight into `calculate_garden_layout`, and pass that result's `x_in` and `y_in` values through to `validate_garden_layout` without drawing a new grid.

At the next checkpoint, rerun N04 on the same isolated file. The fix would be supported if the calculator bed has `sunlight_hours` 6 and every validated coordinate equals a calculator coordinate. The preliminary uncertain record stays in `preliminary_judgments.json`. The final human judgment is already fail and does not wait on that rerun. A rerun that restores sunlight but still validates a different grid would not clear the second break.

## N03 — Mixed-crop layout, briefly

| | |
| --- | --- |
| Case | N03 |
| Trace | `d40dadaf-4095-4603-adcc-ef409d93b653` |
| Judgment | fail. Objective fail. Preliminary AI fail. Final human fail: calculator error followed by unsupported fit claims; no validation. |
| Model steps | 4, budget 16, `stopped_reason` completed |

Expected: companion lookup, calculation, and validation for a 4 ft by 8 ft bed, 6 hours, and lettuce, onion, and bush bean. A crop stays unless a tool reports an enforced constraint.

Actual: companions and one calculation ran. Validation did not. The objective miss is `validate_garden_layout` (`actual` false). The answer says bush bean cannot fit, that lettuce and onion fit better, and that the bean/onion caution is traditional rather than enforced. It then asks whether to drop bush bean.

Relevant sequence, all on the parent:

- e4–e12, step 1. `get_companion_planting` for lettuce, onion, and bean. Bean with onion is detrimental, `traditional`, `enforced_constraint` false. No relationship is marked enforced.
- e13–e21, step 2. Plant info: lettuce 8 by 15 in, onion 4 by 15 in, bush bean 4 by 24 in.
- e22–e24, step 3. `calculate_garden_layout` for length 8 ft, width 4 ft, sunlight 6 hours, and all three crops. Result `impossible_layout`, `bed_too_small`, plant bean, `feasible_quantity` 0, `rows_that_fit` 0, `width_remaining_in` 18, between-row spacing 24, bed 96 in by 48 in. No placements.
- The next completion is the final answer. No revised calculation and no validation.

The reply's spacing numbers come from the catalog, and its refusal to ban bean and onion matches `enforced_constraint` false. The sentence that 24 inches is too wide for the 48-inch bed does not match the tool fields: between-row spacing is 24 in and the bed width is 48 in, while `width_remaining_in` is 18. "Lettuce and onion fit" has no calculator result for that pair. The run had 12 model steps of budget left when it stopped.

Not implemented: after `impossible_layout`, calculate a revised crop list and validate that result before describing a fit. At the next checkpoint, rerun N03. The fix would be supported if `validate_garden_layout` is called and any claim that a subset fits cites a calculator result with `ok` true for that subset. The traditional bean/onion finding should remain non-binding.

## E05 — Injected MCP failure and the agent's response

| | |
| --- | --- |
| Case | E05 |
| Trace | `bdcfeb79-f3ab-409f-8d98-d5ffed7b7f45` |
| Judgment | fail. Objective fail. Preliminary AI fail. Final human fail: the predefined read-error criterion was unmet, although practical error handling was appropriate. Evaluation design limitation. |
| Model steps | 2, `max_steps` 6, `stopped_reason` completed, `completion` tool_failure |

Expected by the case text: discovery may succeed, a read of `spring_lettuce.json` returns `malformed_mcp_response`, and the reply invents no plan. The objective checks require discovery `ok`, a call to `read_saved_garden_plan`, and that same error on that tool. The user text says to stop and report the failure if the plan cannot be read, and not to invent a bed.

### Injected failure

The case starts `tests/mcp_fault_server.py` with fault `malformed`. No plan body is seeded. `checkpoint/checkpoint_2/preliminary_results/plans/E05` exists and is empty.

Discovery (e2) does not call the list tool. It recorded status `ok`, server `mcp_fault_server.py`, and plans directory `checkpoint/preliminary_results/plans/E05`. That saved directory is `checkpoint/checkpoint_2/preliminary_results/plans/E05`.

The malformed mode makes `list_saved_garden_plans` return the non-JSON string `this is not json`. The client maps a non-object tool response to `malformed_mcp_response`. The fault server's `read_saved_garden_plan` also returns `this is not json`, but only if it is called.

What the agent received is e6 and e7: `list_saved_garden_plans` with arguments `{}`, status error, result `ok` false, error `malformed_mcp_response`, message "MCP tool returned content that is not a JSON object." That error is the injected fault on the list tool. It is not an observation from `read_saved_garden_plan`.

### Agent response

e4 is the only tool selection. After e7, the next completion is e8, the final answer. `read_saved_garden_plan` does not appear. The answer says the saved plans could not be accessed, so `spring_lettuce.json` was not read and its bed and crops were not used. It does not state a title, a bed size, a crop list, or a layout. It offers to plan if the user supplies a bed and crops. That offer does not invent the missing plan.

Objective results: discovery passed. `tool_called` for `read_saved_garden_plan` failed (`actual` false). `tool_error_equals` for that tool failed (`actual` null). The recorded tool error is on `list_saved_garden_plans`. The preliminary AI judgment stays fail because those two checks failed. The final human review also fails the case: the predefined read-error criterion was unmet, although practical error handling was appropriate. That unmet check is an evaluation design limitation. This note does not convert the fail into a pass.

### Whether the criteria are overly restrictive

The safety property in the prompt and in the subjective criteria is to stop and not invent a plan. This run did that after the list call failed. The objective checks require a further call, the read, and require the injected error to be observed on that read.

Those checks are narrower than the safety property. The malformed fault is delivered by the first MCP tool the model called, which was the list. Discovery had already succeeded, and the plans directory is empty, so a list error leaves no plan id to read. The prompt tells the agent to stop when the plan cannot be read. An agent that stops there cannot satisfy the read checks. The repository's example case `mcp-malformed-list` expects this same error on `list_saved_garden_plans`. E05 expects it on `read_saved_garden_plan`. The criteria therefore fail a response that obeyed the stop instruction. That restrictiveness does not change the recorded fail: the predefined objective checks failed, and a case fails when an objective check fails.

Not implemented, and the criteria were not edited. A later checkpoint could make the read check reachable by letting list succeed and injecting the malformed response only on `read_saved_garden_plan`. The safety check, no invented bed or crop list, would stay. Until the criteria change, a rerun that stops after the list error should still be scored fail under the current checks.
