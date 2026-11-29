# Independent investigation: delegation and companion planting

This checkpoint prepares the comparison. It does not call a paid model, does not add the team's 27-case suite, and does not build an optimizer.

## Research question

Does delegation to a specialized planning subagent improve constraint satisfaction and task completion compared with direct planning by the main agent?

## Hypothesis

Delegation improves constraint satisfaction and task completion on a complex companion-planting task. The planner's tool list is the four layout tools, and the parent can spend its own calls on weather, frost dates, and hardiness before handing off the layout.

The null hypothesis is that the shared step budget, the same tools, the same catalog, and the same garden-planning procedure make the two arms equivalent on feasibility and task completion.

The hypothesis is about feasibility and completion. It is silent on optimality.

## Configurations

Select the arm with `--configuration` or `conditions.configuration`.

| Arm | Id | Delegation | Who follows the garden-planning procedure |
| --- | --- | --- | --- |
| Baseline | `A` | Unavailable. `plan_garden` is omitted from the tool list. A call is denied and the planner does not start. | The main agent |
| Experimental | `B` | Available. The main agent may call `plan_garden`. | The garden planner |

A run that omits the configuration is neither arm. Delegation stays available, and each delegation receives its own planner cap in addition to the parent cap.

```text
python -m eval.run_eval --cases PATH --configuration A --out-dir eval/results/config-a
python -m eval.run_eval --cases PATH --configuration B --out-dir eval/results/config-b
```

Use the same case file and two output directories. Add `--allow-live` only for a funded live comparison, with `AGENT_MODE=openai`.

## Controlled variables

| Variable | How it stays comparable |
| --- | --- |
| Model | Same case, same `AGENT_MODE`, same `OPENAI_MODEL`. Mock cases use the same runner. A live comparison uses one model for both arms. |
| Input | The same `input` string. `--configuration` overrides the arm and leaves the input in place. |
| Starting memory | The same `conditions.memory`. The runner loads that dict for the case and does not read `data/profile.json`. |
| Catalog, validation, and skill | Both arms call the same plant catalog, `calculate_garden_layout`, `validate_garden_layout`, and the `garden_planning` skill file. |
| Other gardening tools | Weather, frost dates, hardiness, companions, `load_skill`, and memory tools stay on the parent in both arms. |
| Execution budget | `execution_budget` is the shared maximum of parent and nested `model.complete` calls. Set it to the same integer on both arms. When it is omitted, the ceiling is the parent cap plus the planner cap, and that one ceiling replaces the separate parent cap. |
| Data files | Same case `mcp` block. Write each arm to its own `--out-dir` so plan directories stay separate. |

Recommended budget for the stress task below: `execution_budget` 18 and `subagent_max_steps` 18. Leave `max_steps` unset so the parent loop bound is that same ceiling.

## Unavoidable differences

- The tool list differs by `plan_garden`. Arm A omits it and denies it. Arm B offers it. The gardening tools are the same.
- The system prompt differs in the layout paragraph. Arm A says delegation is unavailable and the main agent looks up, calculates, validates, and revises. Arm B says to delegate that work with `plan_garden`. After that paragraph is set aside, the two prompts match, including the saved-plan sentence and the full `garden_planning` skill text.
- The everyday app prompt is unchanged. Configured runs use `planning_system_prompt`. A caller-supplied mock model does not read that prompt; a live run with `model` unset does.
- Arm B's planner also receives a short preface plus the same skill text. Its tool list is `get_plant_info`, `get_companion_planting`, `calculate_garden_layout`, and `validate_garden_layout`. Weather, frost, hardiness, memory, MCP, and `load_skill` stay on the parent. Arm A calls those planning tools in the parent loop.
- The handoff is a parent model step. Arm B spends that step. Arm A does not.
- `subagent_max_steps`, when set below the shared ceiling, can stop one delegation while the parent still has budget left. Leave it equal to `execution_budget` so the shared ceiling is the only cap.
- Unresolved plant-coverage lines are produced when an allowed `plan_garden` call includes `constraints.plants`. A direct plan that never has an allowed delegation does not get those lines. Validation violations, a missing layout, and a missing validation are recorded for both arms.
- Wall-clock `duration_ms` is recorded. It is not held constant. Model latency and tool latency vary.

## Procedure

1. Write the stress task as one case, or reuse one future case file for both commands. This repository does not contain that file.
2. Set `llm` to `real` for the funded comparison, or `mock` to check the harness. Keep memory, `mcp`, `execution_budget`, and `subagent_max_steps` the same.
3. Run configuration A and configuration B into separate output directories.
4. Read `investigation` on each row in `results.json`. Leave `subjective_criteria[].judgment` null for a person.
5. Compare task completion, feasibility, constraint violations, unresolved constraints, tool calls, model steps, errors, revisions, delegation, and duration.
6. Treat a single case as a prepared instrument. A claim about the research question waits on a live sample large enough for that claim. This checkpoint does not collect that sample.

## Metrics

Recorded on every ran row, under `investigation` and as flat columns in `results.csv`.

| Metric | Meaning |
| --- | --- |
| `task_completion` | Copy of `completion` from the existing loop classifier: `completed`, `partial`, `tool_failure`, `step_limit`, or `error`. |
| `validation_outcome` | Latest allowed `validate_garden_layout` result: `present`, `valid`, `calculator_layout_match`, and `error`. |
| `feasible` | True when that validation has `valid` true, no error, and `calculator_layout_match` true. |
| `constraint_violations` | Messages on that latest validation. An earlier failed validation is visible as `revised` true when a later calculation or validation ran. |
| `unresolved_constraints` | The planner's packaging over parent and nested tool records: missing layout, missing validation, violation messages, missing fields, and plant-info errors. |
| `parent_tool_calls` | Parent tool, step, permission, reason, and error. |
| `nested_tool_calls` | Planner tool, planner step, parent step, permission, reason, and error. |
| `parent_model_steps` | `model.complete` calls in the main loop, including the closing answer. `step_count` copies this. |
| `subagent_model_steps` | Sum of `steps_used` on planner outcomes, including the planner's closing answer. |
| `model_steps` | Parent steps plus subagent steps. The shared budget limits this sum. |
| `tool_errors` | Parent and nested tool results that carry an error. A denied `plan_garden` is one of these. |
| `revised` | True when more than one allowed calculation ran, or an earlier allowed validation was invalid. |
| `delegated` | True when a `subagent_handoff` event was recorded. |
| `delegation_denied_count` | Parent `plan_garden` calls whose permission is `denied`. |
| `duration_ms` | Wall-clock time of the case, including tool time. |

A denied delegation makes `completion` `partial` or `tool_failure` even when a later validation is feasible. Read `feasible` and `completion` as separate outcomes.

## Feasibility and optimality

Feasibility means the latest validation accepted the calculator's placements: `feasible` is true. The calculator's feasible count and the validator's spacing, boundary, sunlight, and supported-companion checks are the constraints. Traditional and uncertain companion claims stay in the findings. They do not make a layout infeasible. A missing fact stays unresolved. The run is feasible only for the layout the tools checked.

Optimality would rank that layout against other layouts that also pass validation, for example by leftover bed area, yield, or a preferred companion arrangement. This investigation does not define that ranking and does not search alternative layouts. A feasible arm has satisfied the recorded constraints. It has not been shown to be the best layout.

## Proposed stress task

14 tool-selection steps. The closing answer is one more model step when the model stops calling tools. A run that follows this sequence one tool at a time, including the revision, is 15 model steps. `execution_budget` 18 covers those 15 calls and leaves three calls of room, including arm B's handoff.

Input:

```text
Plan a 4 ft by 8 ft bed in Poughkeepsie, NY, with 6 hours of sun. Check the upcoming forecast, the historical frost dates, and the hardiness zone before you rely on any of them. I want 12 tomato plants, as many leaf lettuce as the tools can fit beside them, four radishes, bush beans, and onions. Revise if the requested tomato count cannot fit, and validate the calculator's placements. Bean and onion appear together on a traditional chart: keep both unless a tool reports an enforced constraint. Also look up Blorpleaf and keep that gap unresolved. I did not state a soil pH.
```

Proposed tool sequence:

1. `get_weather_forecast` for Poughkeepsie, NY.
2. `get_frost_dates` for Poughkeepsie, NY.
3. `get_hardiness_zone` for Poughkeepsie, NY. The zone is a separate observation from the forecast and the frost dates.
4. `get_plant_info` for tomato.
5. `get_plant_info` for lettuce.
6. `get_plant_info` for radish.
7. `get_plant_info` for bean.
8. `get_plant_info` for onion.
9. `get_companion_planting` for bean and onion. The traditional caution is not an enforced constraint in this catalog.
10. `get_companion_planting` for lettuce and radish.
11. `calculate_garden_layout` for the 4 ft by 8 ft bed, 6 hours of sun, 12 tomatoes, and the other requested crops.
12. `calculate_garden_layout` again, using the feasible quantity from step 11.
13. `validate_garden_layout` with the step-12 bed and the calculator's placements.
14. `get_plant_info` for Blorpleaf. The unknown crop stays unresolved.

Arm B runs steps 1–3 on the parent, because the planner cannot call those tools, then delegates the layout. The planner can run steps 4–14. The parent spends an additional call on `plan_garden` and can spend one on the closing answer. Arm A runs the whole sequence in the parent. Both arms share the ceiling of 18.

## How steps are counted

A model step is one `model.complete` call.

- `parent_model_steps` counts calls in the main loop. The closing answer is included. A call the shared budget refuses is not sent and is not counted.
- `subagent_model_steps` sums `steps_used` on each planner outcome. That includes the planner's closing answer.
- `model_steps` adds those two counts. `execution_budget` is the maximum value of this sum.
- A tool call is recorded in `parent_tool_calls` or `nested_tool_calls`. Several tools in one model response are one model step and several tool calls.
- The 14 lines above are the proposed sequence. They are not the measured step count. Batching lowers the measured count. A further revision raises it. The measured count is `model_steps` on the result row.

## Limitations

- No paid model was called. These tests show that both arms run and that arm A cannot delegate. They do not estimate the research question.
- The 27-case suite is still outside this repository. The stress task is a proposal, not a checked-in case.
- Mock responses choose the tool calls. The same script feeds the parent and the planner.
- The trace stores the configuration id and the offered tool names. It does not store the full prompt text. The prompt text is `planning_system_prompt`.
- Feasibility follows the validator. Optimality is unscored.
- Companion validation in this catalog does not forbid any current pair. The supported carrot-and-onion finding is conditional pest reduction, and it is not a requirement to interplant them.
- Subjective wording stays at `judgment: null`.
