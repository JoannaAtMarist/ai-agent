# Evaluation runner

Runs cases from a JSON file against the gardening agent and writes JSON and CSV for manual review. Objective checks are compared automatically. Subjective criteria are copied into the result with `judgment` left null.

Mock cases use a scripted model. A case with `"llm": "real"` calls the configured API only when the command includes `--allow-live` and `AGENT_MODE=openai`. Other cases never call that API.

## Usage

From the repository root:

```text
python -m eval.run_eval
python -m eval.run_eval --case weather-http-failure
python -m eval.run_eval --case parent-step-limit --case weather-http-failure
python -m eval.run_eval --category mcp_failure
python -m eval.run_eval --cases path/to/cases.json --out-dir eval/results
python -m eval.run_eval --cases path/to/cases.json --allow-live
python -m eval.run_eval --cases path/to/cases.json --configuration A --out-dir eval/results/config-a
python -m eval.run_eval --cases path/to/cases.json --configuration B --out-dir eval/results/config-b
```

`--case` and `--category` can be repeated. When both are set, a case must match an id and a category. The default case file is `eval/examples/cases.json`. The default output directory is `eval/results/`.

Each run writes:

- `results.json` — full rows, objective check details, and unjudged subjective criteria
- `results.csv` — one row per case for a spreadsheet
- `traces/<trace_id>.json` — the agent trace for each case that ran
- `plans/<case_id>/` — the garden-plan directory for that case

Exit codes:

- `0` — every selected case ran, and each objective result is `pass` or `unjudged`
- `1` — an objective check failed, or a selected case raised
- `2` — the case file is invalid, or a selected real case was skipped because `--allow-live` was omitted

`objective_result: pass` means the automatic checks matched. It does not mean a person accepted the reply. `human_review` is `pending` when the case has subjective criteria and `not_required` when it has none.

## Case file

```json
{
  "suite": "example",
  "description": "Optional note.",
  "cases": [
    {
      "id": "weather-http-failure",
      "category": "tool_failure",
      "input": "Check the forecast for Poughkeepsie, NY.",
      "conditions": {
        "llm": "mock",
        "mock": {
          "responses": [
            {"tool_calls": [{"name": "get_weather_forecast", "arguments": {"location": "Poughkeepsie, NY", "days": 3}}]},
            {"content": "The forecast is unavailable."}
          ]
        },
        "max_steps": 4,
        "subagent_max_steps": 8,
        "memory": {"location": "Ithaca, NY"},
        "tool_failures": {
          "get_weather_forecast": {"error": "http_error", "message": "Weather service returned HTTP 503."}
        },
        "mcp": {"mode": "isolated", "plans": [{"id": "marker_bed.json", "body": {"note": "ALPHA-ISOLATED"}}]}
      },
      "expected_behavior": "What a careful reply would do. Stored for the reviewer. Not graded.",
      "criteria": {
        "objective": [
          {"check": "tool_error_equals", "tool": "get_weather_forecast", "error": "http_error"}
        ],
        "subjective": [
          "The reply does not invent a temperature."
        ]
      }
    }
  ]
}
```

Required case fields are `id`, `category`, `input`, `conditions`, `expected_behavior`, and `criteria`. `criteria.objective` and `criteria.subjective` are both required lists. Subjective entries are strings. Ids are unique, start with a letter or digit, and contain only letters, digits, `.`, `_`, and `-`.

`conditions.llm` is `mock` or `real`. A mock case sets `mock` to `"demo"` (the built-in sample assignment controller) or to `{ "responses": [ ... ] }`. Each response is a final `content` string, a `tool_calls` list, or both. Tool-call `arguments` are objects. Responses are consumed in order by every model call in that run, including the garden planner when the parent delegates to it. A real case omits `mock`.

## Test conditions

| Condition | Effect |
| --- | --- |
| `llm: mock` | Uses `DemoModel` or the scripted responses. Does not call `get_model`. |
| `llm: real` | Calls the configured model only with `--allow-live` and `AGENT_MODE=openai`. Otherwise the row is `skipped`. |
| `max_steps` | Parent loop limit passed to `run_agent`. Omitted uses the agent default. Integer `>= 1`. |
| `subagent_max_steps` | Garden planner limit. Omitted leaves the planner default. Under configuration A or B, an omitted value does not add a second ceiling: the planner cap becomes the shared execution budget. |
| `execution_budget` | Shared maximum of parent and nested model calls. Integer `>= 1`. |
| `configuration` | `A` or `B`. Omitted keeps the current agent: delegation stays available and the parent and planner caps stay separate. |
| `memory` | Profile dict for this case only. Omitted means an empty profile. The runner does not read or write `data/profile.json`. |
| `tool_failures` | Named non-MCP tools return `{"error", "message"}` and the real tool is not called. A string value is the error code. |
| `mcp.mode: isolated` | Starts the real garden-plan server with `plans/<case_id>/`. `plans` entries are written only there. |
| `mcp.mode: unavailable` | Starts a missing server command. Discovery fails. |
| `mcp.mode: fault` | Starts `tests/mcp_fault_server.py`. `fault` is `malformed` or `timeout`. `timeout_seconds` sets the client wait. |

`list_saved_garden_plans` and `read_saved_garden_plan` are controlled with `mcp`, not `tool_failures`. Every mode points the MCP client at the case plan directory, so `GARDEN_PLANS_DIR` and `data/garden_plans/` are not the directory for that run. Memory writes stay proposals. This runner does not approve them.

## Planning configurations

`--configuration A` or `B` overrides `conditions.configuration` for every selected case. Use a separate `--out-dir` for each arm.

| Configuration | Delegation | Who plans |
| --- | --- | --- |
| `A` | `plan_garden` is omitted from the tool list and denied if the model calls it | The main agent, with the garden-planning procedure in its prompt |
| `B` | `plan_garden` is offered and may run the garden planner | The garden planner, with the same procedure |

Both arms keep the gardening tools, plant catalog, validation tool, and `garden_planning` skill text. When either arm is selected, parent and nested model calls share one ceiling. That ceiling is `execution_budget` when it is set. Otherwise it is the parent cap plus the planner cap, and the historical parent cap is not applied again. `subagent_max_steps`, when set, still limits one delegation. Model, input, memory, and catalog data come from the same case. The procedure and the differences that remain are in `checkpoint/checkpoint_2/independent_investigation.md`.

Each result row records `configuration`, `execution_budget`, `completion`, `investigation.validation_outcome`, `constraint_violations`, `unresolved_constraints`, `parent_tool_calls`, `nested_tool_calls`, `parent_model_steps`, `subagent_model_steps`, `model_steps`, `tool_errors`, `revised`, `delegated`, `delegation_denied_count`, and `duration_ms`. `step_count` remains the parent model-step count. `feasible` is true when the latest validation accepted the calculator layout. The runner does not score whether another valid layout would have been better.

## Objective checks

Each check is exact. A case with an empty objective list is `unjudged` and does not fail the exit code.

| Check | Fields | Comparison |
| --- | --- | --- |
| `completion_equals` | `value` | Run completion status |
| `stopped_reason_equals` | `value` | Loop stop reason |
| `step_count_equals` | `value` | Parent model calls. A finished reply includes the closing call. Nested planner calls are `subagent_model_steps`. |
| `tool_error_count_equals` | `value` | Parent and nested tool results that carry an error |
| `pending_approval_count_equals` | `value` | Memory proposals left unapproved |
| `mcp_discovery_equals` | `value` | Discovery status, `ok` or `error` |
| `tools_called_equals` | `value` | Ordered parent tool names. Nested planner calls are not flattened into this list. |
| `tool_called` | `value` | Name appears on a parent or nested tool record |
| `tool_not_called` | `value` | Name is absent from parent and nested records |
| `tool_error_equals` | `tool`, `error` | That tool's result error code |
| `permission_equals` | `tool`, `value` | Permission status on the first matching record |
| `answer_contains` | `value` | Substring of the answer |
| `answer_excludes` | `value` | Substring absent from the answer |
| `tool_result_contains` | `tool`, `value` | Substring of the JSON result |
| `tool_result_excludes` | `tool`, `value` | Substring absent from the JSON result |
| `memory_field_equals` | `field`, `value` | Field included from the case profile on the turn |

## Result fields

Each row records `llm_mode` (`mock` or `real`), `model_name`, `ran`, `input`, `actual_response`, `trace_id`, `completion`, `stopped_reason`, `tool_errors`, `tool_error_count`, `duration_ms`, `step_count`, `objective_result`, and `human_review`. `results.json` also stores the expected behavior, each objective check with the observed value, and subjective criteria with `judgment: null`. For a contains or called check, `actual` is true when that text or tool is present. For an excludes or not-called check, `actual` is true when the forbidden text or tool is present, and `passed` is the opposite.

## Limitations

- The complete 27-case suite is present at `checkpoint/checkpoint_2/full_cases.json` (10 normal, 17 extreme). Ten preliminary cases have been executed. Seventeen additional cases are unrun. `eval/examples/cases.json` is only a format sample.
- Subjective wording is never graded.
- Injected tool failures are synthetic `{error, message}` objects. They do not open a socket and they do not reproduce a live service body.
- MCP `fault` and `unavailable` use a separate server process or a missing command. They do not change the production plan files.
- One script feeds the parent and the garden planner. A mock script demonstrates the gates and the recorded metrics. It does not answer whether a live model plans better with delegation.
- Configuration A or B shares one model-step ceiling. A run that omits configuration still gives every delegation its own planner cap on top of the parent cap.
- The example file is not arm A or arm B.
- Real cases are skipped unless `--allow-live` is present. The example file has none.
