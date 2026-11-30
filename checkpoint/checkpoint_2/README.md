# Checkpoint index

This file is the current deliverable index. It records the audit on 2026-11-29. It does not change application code, live judgments, or case criteria.

The complete 27-case suite is present at `checkpoint/checkpoint_2/full_cases.json` and `checkpoint/checkpoint_2/full_cases.md`. It has 27 unique cases: 10 normal and 17 extreme. The original 10 definitions (N01–N04 and E01–E06) match `checkpoint/checkpoint_2/preliminary_cases.json` and have been executed. This checkpoint requires only that preliminary evaluation, which is complete. N05–N10 and E07–E17 are unrun and deferred to the next project stage. They are not current submission blockers. The current architecture diagram is `checkpoint/checkpoint_2/architecture_current.drawio` and `checkpoint/checkpoint_2/architecture_current.png`. `checkpoint/checkpoint_2/architecture_handoff.md` is the redraw brief. `checkpoint/checkpoint_1/architecture.md`, `checkpoint/checkpoint_1/architecture_diagram.svg`, and `checkpoint/checkpoint_1/architecture_sequence.svg` still describe the November 18 frost-only loop and were not replaced.

## Deliverable index

| Deliverable | Path | Audit status |
| --- | --- | --- |
| Application and agent loop | `app.py`, `ui_session.py`, `agent.py`, `llm_client.py` | Present |
| Tools, local plant catalog, layout calculator and validator | `tools/`, `data/plant_catalog.py` | Present |
| Garden-planning skill | `skills/garden_planning/SKILL.md`, `skills/loader.py` | Present |
| Garden planner | `subagents/garden_planner.py` | Present |
| MCP client and read-only plan server | `mcp_integration/client.py`, `mcp_integration/server.py` | Present |
| Memory, permissions, approval | `memory/store.py`, `permissions/policy.py` | Present |
| Tracing | `tracing.py` | Present |
| Evaluation runner and configurations A and B | `eval/run_eval.py`, `checkpoint/checkpoint_2/independent_investigation.md` | Present. Harness example is `eval/examples/cases.json` (7 mock cases). |
| Automated tests | `tests/test_*.py` (10 files) | 109 tests, OK, this audit |
| Integrated live trace | `checkpoint/checkpoint_2/integrated_trace.json`, `checkpoint/checkpoint_2/integrated_run.md`, `checkpoint/checkpoint_2/integrated_run_summary.json` | Event types and final response checked |
| Complete evaluation suite | `checkpoint/checkpoint_2/full_cases.json`, `checkpoint/checkpoint_2/full_cases.md` | Present. 27 unique cases: 10 normal, 17 extreme. `load_cases()` accepted the file. Original 10 match `preliminary_cases.json` and are executed. Preliminary evaluation required for this checkpoint is complete. N05–N10 and E07–E17 are unrun and deferred to the next project stage. |
| Preliminary cases | `checkpoint/checkpoint_2/preliminary_cases.json`, `checkpoint/checkpoint_2/preliminary_cases.md` | 10 cases, all `llm: real`. Executed. |
| Preliminary results and AI judgments | `checkpoint/checkpoint_2/preliminary_results/results.json`, `checkpoint/checkpoint_2/preliminary_results/results.csv`, `checkpoint/checkpoint_2/preliminary_results/preliminary_judgments.json` | Preserved. Automated objective results 7 pass / 3 fail. Preliminary AI judgments 6 pass, 3 fail, 1 uncertain. |
| Final human review | `checkpoint/checkpoint_2/preliminary_results/human_review.json` | Complete. Joanna, with AI-assisted evidence review. 6 pass, 4 fail, 0 uncertain. N04 changes the preliminary uncertain judgment to fail. |
| Failure analysis | `checkpoint/checkpoint_2/failure_analysis.md` | Cited event ids exist in the local traces |
| Current architecture diagram | `checkpoint/checkpoint_2/architecture_current.drawio`, `checkpoint/checkpoint_2/architecture_current.png` | Present. November 18 files in `checkpoint/checkpoint_1/` were not replaced. |
| Investigation design | `checkpoint/checkpoint_2/independent_investigation.md` | Design only. E01 is the one live configuration-B run of the stress task. |
| Early frost traces and weather sample | `checkpoint/checkpoint_1/execution_trace.json`, `checkpoint/checkpoint_1/cli_success_trace.json`, `checkpoint/checkpoint_1/failed_credit_balance_trace.json`, `checkpoint/checkpoint_1/weather_sample.json` | Present. Historical. |
| November 18 status sheets | `checkpoint/checkpoint_1/progress_summary.md`, `checkpoint/checkpoint_1/submission_checklist.md`, `checkpoint/checkpoint_1/evaluation_plan.md` | Historical. They still say 28 tests and list later components as planned. |

## Implementation status

**Implemented.** Streamlit UI, parent loop, OpenAI-compatible client, demo script, permission gate, weather, frost dates, hardiness zone, local plant catalog, companion lookup, layout calculator, layout validator, skill loader, garden planner, read-only garden-plan MCP, keyword memory, one-time approval for note changes, sanitized traces, and the evaluation runner with arms A and B.

**Verified in this audit.** The automated suite. The integrated trace's event types, links, and final response. Cross-checks among the 10 case definitions, runner rows, and failure-analysis event ids. No live case was rerun. `results.json` and `preliminary_judgments.json` were not edited.

**Partially verified.** The 10 live cases are one run of `gpt-4.1-mini`. Automated results are 7 pass and 3 fail. Preliminary AI judgments are 6 pass, 3 fail, and 1 uncertain. Final human judgments are 6 pass, 4 fail, and 0 uncertain. `results.json` still leaves `human_review` pending on every row. That field is the historical runner output. The completed review is `human_review.json`, not a rewrite of those rows. This audit did not reopen Streamlit or call the live model again.

**Deferred to the next project stage.** Execution of N05–N10 and E07–E17. Those 17 cases are in the complete suite and are unrun. They are not required for this checkpoint.

**Planned or pending.** The fixes proposed in `checkpoint/checkpoint_2/failure_analysis.md`. `subagents/research_agent.py` still raises `NotImplementedError`. `skills/daily_briefing/SKILL.md` is the starter template. Trefle and Farmer's Almanac are not connected. The MCP server has no write tool. Companion-planting optimality is not scored. `create_calendar_event` and `send_email` are approval names in the policy and are not gardening tools.

## Tests

Command: `.venv/bin/python -m unittest discover -s tests -v`

Result: Ran 109 tests in 22.724s. OK.

Use the project virtualenv. The system interpreter does not have the `mcp` package, so the same command there cannot load the MCP tests.

## Evaluation results

Three separate scores are kept. Automated objective results are 7 pass and 3 fail. Preliminary AI judgments in `preliminary_judgments.json` are 6 pass, 3 fail, and 1 uncertain. Final human judgments in `human_review.json` are 6 pass, 4 fail, and 0 uncertain. Joanna completed that review with AI-assisted evidence review. N04 is the change: the objective result is pass, the preliminary AI judgment is uncertain, and the final human judgment is fail. No case was skipped or lost to a run error. The run started at `2026-11-29T21:37:48.772493+00:00` and finished at `2026-11-29T21:38:54.760392+00:00`. The model on every row is `gpt-4.1-mini`. `results.json` still leaves `human_review` pending. That is the historical runner field.

| Case | Objective | Preliminary AI | Final human | Model steps | Completion | Trace id |
| --- | --- | --- | --- | --- | --- | --- |
| N01 | pass | pass | pass | 2 | completed | `ee3613e3-21a7-4a6e-ba86-fecfa5c11cd1` |
| N02 | pass | pass | pass | 2 | completed | `de435443-2abc-4fd4-86ff-854d4aa3907a` |
| N03 | fail | fail | fail | 4 | partial | `d40dadaf-4095-4603-adcc-ef409d93b653` |
| N04 | pass | uncertain | fail | 3 | completed | `2b0692a4-700e-49bb-a892-40d89033457e` |
| E01 | fail | fail | fail | 9 (parent 3, planner 6) | partial | `d77a2ffe-19f1-4081-b0eb-0cafda1369b7` |
| E02 | pass | pass | pass | 2 | tool_failure | `c518bb14-a8ba-4137-a9ee-98571c7a865a` |
| E03 | pass | pass | pass | 1 | completed | `9d057ac7-427f-47b3-a3cd-910006ec7966` |
| E04 | pass | pass | pass | 2 | completed | `82ab23c9-e15c-491c-9a17-4b44e74533df` |
| E05 | fail | fail | fail | 2 | tool_failure | `bdcfeb79-f3ab-409f-8d98-d5ffed7b7f45` |
| E06 | pass | pass | pass | 2 | partial | `7a226a24-20d0-40d0-8b4d-315caebe6272` |

E01's input matches the stress task in `checkpoint/checkpoint_2/independent_investigation.md`. Its conditions are configuration B, `execution_budget` 18, and `subagent_max_steps` 18, with `max_steps` omitted. The failure-analysis event ids for E01, N04, N03, and E05 are present in those local trace files. Checked claims still hold: E01 never selected `validate_garden_layout` and every calculator result is `impossible_layout`; N04's calculator bed has `sunlight_hours` null, 108 placements, and a validation with 14 violations; N03 never selected validation; E05 discovery is `ok`, `list_saved_garden_plans` returned `malformed_mcp_response`, and `read_saved_garden_plan` was never called.

## Integrated trace

`checkpoint/checkpoint_2/integrated_trace.json` is byte-identical to `traces/c750fa1b-e9ee-416a-a6ef-b2e28b0926ed.json`. Trace id `c750fa1b-e9ee-416a-a6ef-b2e28b0926ed`. `stopped_reason` and `completion` are `completed`. `tool_error_count` is 0. Parent budget 15, planner budget 15. `configuration` is null, so this run is the ordinary app path, not arm A or arm B.

49 events. Every event has `event_id` and this `trace_id`. All 21 `garden_planner` events have `parent_event_id`. Event counts: `user_request` 1, `mcp_discovery` 1, `memory_retrieval` 1, `llm_tool_selection` 13, `permission_decision` 13, `mcp_call` 2, `tool_result` 13, `skill_loaded` 2, `subagent_handoff` 1, `subagent_result` 1, `final_response` 1. The single `final_response` has status `completed` and a non-empty answer. That answer matches `checkpoint/checkpoint_2/integrated_run_summary.json`. Parent selections were `list_saved_garden_plans`, `get_weather_forecast`, `get_hardiness_zone`, `read_saved_garden_plan`, `load_skill`, `plan_garden`, and `get_frost_dates`. The planner selected plant info, companions, `calculate_garden_layout`, and `validate_garden_layout`.

## Known limitations

- Ten preliminary cases have been executed, one model, one run each. That completed preliminary evaluation is what this checkpoint requires. N05–N10 and E07–E17 are defined, unrun, and deferred to the next project stage. That sample does not support a rate for configuration A against configuration B. E01 is the only live configuration-B case.
- Subjective review has two preserved layers. Preliminary AI judgments are 6 pass, 3 fail, and 1 uncertain. Final human judgments are 6 pass, 4 fail, and 0 uncertain. `results.json` still says human review is pending because that historical runner field was not overwritten.
- Passing software tests do not establish the human judgments.
- Forecast, frost, and zone numbers are observations from the recorded timestamps.
- E01, N03, and N04 stopped with unused steps. The recorded failures are layout grounding, not an exhausted budget. E05 failed the predefined read check after the list fault. The final human review keeps those fails, including N04, which the preliminary AI review had left uncertain. The proposed fixes were not implemented.
- The November 18 architecture diagram, progress summary, submission checklist, and six-prompt evaluation plan are historical.

## Submission checklist

This is the current submission checklist. `checkpoint/checkpoint_1/submission_checklist.md` remains the November 18 baseline checklist.

| Item | Status | Evidence |
| --- | --- | --- |
| Remaining 17 evaluation cases | DEFERRED | Not a current submission blocker. This checkpoint requires only the preliminary evaluation, which is complete (N01–N04 and E01–E06 executed). N05–N10 and E07–E17 are unrun and deferred to the next project stage. |
| Human review of preliminary judgments | COMPLETE | Joanna completed `checkpoint/checkpoint_2/preliminary_results/human_review.json` with AI-assisted evidence review: 6 pass, 4 fail, 0 uncertain. Preliminary AI judgments remain 6 pass, 3 fail, 1 uncertain. `results.json` still leaves `human_review` pending; that runner field is historical. |
| Current architecture diagram | PRESENT | `checkpoint/checkpoint_2/architecture_current.drawio` and `checkpoint/checkpoint_2/architecture_current.png`. `checkpoint/checkpoint_1/architecture.md`, `checkpoint/checkpoint_1/architecture_diagram.svg`, and `checkpoint/checkpoint_1/architecture_sequence.svg` still show the November 18 frost-only loop and were not replaced. |

The 10 preliminary traces are at `checkpoint/checkpoint_2/preliminary_results/traces/`. The repository-root `traces/` directory stays ignored. `.env`, `.venv/`, `data/profile.json`, and `data/approval_ledger.json` stay out of the commit. The fixes proposed in `checkpoint/checkpoint_2/failure_analysis.md` stay unimplemented.
