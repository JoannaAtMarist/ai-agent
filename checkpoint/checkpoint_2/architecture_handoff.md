# Architecture diagram handoff

Use this note to read the current diagram against the November 18 files. The current diagram is `checkpoint/checkpoint_2/architecture_current.drawio` and `checkpoint/checkpoint_2/architecture_current.png`. `checkpoint/checkpoint_1/architecture.md`, `checkpoint/checkpoint_1/architecture_diagram.svg`, and `checkpoint/checkpoint_1/architecture_sequence.svg` still show the November 18 frost-only loop: one weather tool, a whole-profile dump, and skill, planner, USDA, Trefle, layout, MCP, selective memory, and approval drawn as planned. Those November 18 files were not replaced.

This file is the brief for that comparison. The complete suite defines 27 cases. 10 preliminary cases have been executed. 17 are deferred to the next stage.

Draw two pictures. The first is the running application. The second is the evaluation runner and arms A and B. The runner calls the same agent. It is not a second product inside the chat loop.

## What to change from the old diagram

| Old node | Current name | Draw it as |
| --- | --- | --- |
| Garden Planning Skill — PLANNED | `skills/garden_planning/SKILL.md`, loaded by `skills/loader.py` | Implemented |
| Layout Planning Subagent — PLANNED | `subagents/garden_planner.py` (`garden_planner`) | Implemented. One planner. There is no separate plant-planning subagent. |
| Plant Planning Subagent — PLANNED | `get_plant_info` and `get_companion_planting` | Implemented tools. The parent or the planner calls them. |
| Layout tool and calculator — PLANNED | `calculate_garden_layout` in `tools/garden_layout.py` | Implemented |
| Layout validation — PLANNED | `validate_garden_layout` | Implemented |
| USDA hardiness tool — PLANNED | `get_hardiness_zone` in `tools/hardiness.py` | Implemented. A city lookup uses BlissGarden for ZIP resolution only. Zone data comes from phzmapi.org, a ZIP listing derived from the 2023 USDA map. |
| Trefle plant API — PLANNED | `data/plant_catalog.py` via `tools/garden_plants.py` | Local catalog is implemented. Trefle is still planned and has no client. |
| File System MCP — PLANNED | `mcp_integration/client.py` and `mcp_integration/server.py` | Implemented for list and read. A write tool is still planned. |
| MCP client — PLACEHOLDER | `GardenPlansSession` | Implemented stdio client. Remove the placeholder node. |
| Selective memory — PLANNED | `memory/store.py` keyword retrieval | Implemented |
| Write approval — PLANNED | Approve and Deny in `app.py`, grants in `permissions/policy.py` | Implemented for garden-note changes. A prompt sentence does not approve a write. |
| `research_subagent` — PLACEHOLDER | `subagents/research_agent.py` | Still planned. The function raises `NotImplementedError` and the agent does not call it. |
| `daily_briefing` template — PLACEHOLDER | `skills/daily_briefing/SKILL.md` | Still a starter template. The planner does not load it. |

Keep `get_weather_forecast`, Open-Meteo, the demo model, the sample assignment tools, and JSON tracing. Add `get_frost_dates` (BlissGarden copy of NOAA 1991–2020 normals) beside the forecast. Add the permission statuses `approval_required` and `denied` as outcomes the loop already records.

## Running application

### Components

| Component | Responsibility |
| --- | --- |
| User | Sends a question. Approves or denies one proposed note change. Edits the garden-notes form. |
| `app.py` | Streamlit page: question, answer, trace, step limits, notes form, Approve, Deny, reset. |
| `ui_session.py` | Clears page state, clamps step limits, labels completion, builds the trace download. Reset leaves the profile file in place. |
| `agent.py` `run_agent` | Bounded parent loop. Builds turn context, discovers MCP tools, asks the model, checks permission, runs the chosen tool or delegation, returns the answer and the trace. |
| `llm_client.py` | `AGENT_MODE=openai` uses `OpenAICompatibleModel` (`tool_choice=auto`). Any other mode uses `DemoModel`, the scripted assignment and calendar controller. |
| `permissions/policy.py` `check_tool` | Returns `allowed`, `approval_required`, or `denied`. |
| `tools/registry.py` | Schemas and `execute_tool` for local tools. MCP tools and memory writes are handled in the agent loop. `plan_garden` returns `delegation_required` if called through `execute_tool`. |
| `tools/weather.py` | Open-Meteo geocode and daily forecast in Fahrenheit. |
| `tools/frost.py` | Historical last-spring and first-fall 32°F dates. |
| `tools/hardiness.py` | Zone data comes from phzmapi.org. A city lookup uses BlissGarden for ZIP resolution only. BlissGarden's own zone is ignored. |
| `tools/garden_plants.py` | `get_plant_info`, `get_companion_planting`, from `data/plant_catalog.py`. |
| `tools/garden_layout.py` | `calculate_garden_layout`, `validate_garden_layout`. |
| `skills/loader.py` | Reads `skills/<id>/SKILL.md`. Unknown names return `unknown_skill`. |
| `subagents/garden_planner.py` | Bounded planner. Loads `garden_planning`, calls only its four tools, returns a structured outcome. |
| `mcp_integration/client.py` | Starts one stdio server per run, discovers tools, calls the two read tools, stops the process. |
| `mcp_integration/server.py` | FastMCP server `garden-plans`. Reads `GARDEN_PLANS_DIR` or `data/garden_plans/`. |
| `memory/store.py` | Loads and saves `data/profile.json`. Keyword retrieval. Turn context labels remembered notes, the current message, and conflicts. |
| `tracing.py` | One sanitized JSON file per run under `TRACE_DIR` (default `traces/`). |

Profile fields are `location`, `bed_length`, `bed_width`, `sunlight`, `preferred_plants`, `preferences`, and `interests`.

### Connections

Arrows point in the direction of the call. The return path carries the data named in the last column.

| From | To | Data sent | Data returned |
| --- | --- | --- | --- |
| User | `app.py` | Question text. Approve or Deny for one proposal. Note-form edits. | Answer, status, event list. |
| `app.py` | `run_agent` | Prompt, loaded profile, parent step limit, planner step limit. | Answer, completion, events, trace path, pending proposals. |
| `run_agent` | `build_turn_context` | Stored profile and the user text. | Included fields, omitted field names, conflicts, working facts. |
| `run_agent` | `GardenPlansSession.start` | Plan directory, timeout, optional server command. | `mcp_discovery` status and the offered tool schemas. |
| `run_agent` | `model.complete` | Messages and the offered tool schemas. | Tool calls with ids and arguments, or final text. |
| `OpenAICompatibleModel` | OpenAI-compatible API | Chat request. The key stays in the client. | Tool calls, text, or an HTTP error. Hidden reasoning is not stored. |
| `DemoModel` | `run_agent` |  | Scripted sample-data call or sample text. |
| `run_agent` | `check_tool` | Tool name. | Status and reason. |
| `run_agent` | `execute_tool` | Name and arguments, only when status is `allowed` and arguments parse. | Tool JSON, or an error object. |
| Weather, frost, and zone tools | Open-Meteo for the forecast. BlissGarden for frost dates, and for ZIP resolution only on a hardiness city lookup. phzmapi.org for zone data. | Location. No API key. | Observation with source URLs and retrieval time, or an error. No invented forecast, date, or zone. |
| Plant and layout tools | `data/plant_catalog.py` | Plant names, bed, placements. | Catalog rows, calculator layout, or validation findings. |
| `run_agent` | `load_skill` | Skill id from the model. | Name, source, instructions. A `skill_loaded` event follows a successful load. |
| `run_agent` | `run_garden_planner` | Task, constraints, context, shared model, remaining budget. | Outcome, nested tool records, planner events. |
| `run_agent` | `session.call_tool` | `list_saved_garden_plans` or `read_saved_garden_plan` and arguments. | Plan listing or one plan JSON, or an MCP error. An `mcp_call` event is stored. |
| MCP client | MCP server | Stdio MCP list or read. The server process does not receive `OPENAI_API_KEY`, `OPENAI_BASE_URL`, or `OPENAI_MODEL`. | Tool result text. |
| MCP server | Plan directory | Plan id, a single file name. | File bytes, or a containment error. Nested paths and symlinks are rejected. |
| `run_agent` | `TraceLog` | Each event. | Sanitized `traces/<trace_id>.json`. |
| `app.py` Approve | `approve_and_commit` | The pending proposal. | One consumed grant, the profile write, and appended `approval_decision` and `memory_operation` events. |
| `app.py` Deny | `deny_memory_change` | The pending proposal. | Denial event. The profile file is not written. |

`save_garden_memory` and `forget_garden_memory` stop at `memory_change_proposed` with `executed` false until the application records approval. The model has no grant tool.

### Main agent tool access

Offered on an ordinary run, after MCP discovery succeeds:

| Tool | Permission | Who executes it |
| --- | --- | --- |
| `get_assignments`, `get_events` | allowed | Registry. Sample course data. |
| `get_weather_forecast`, `get_frost_dates`, `get_hardiness_zone` | allowed | Registry, then the external source. |
| `get_plant_info`, `get_companion_planting` | allowed | Registry and the local catalog. |
| `calculate_garden_layout`, `validate_garden_layout` | allowed | Registry. |
| `load_skill` | allowed | `skills/loader.py`. |
| `plan_garden` | allowed | `run_garden_planner`. Not `execute_tool`. |
| `recall_garden_memory` | allowed | `memory/store.py` inside the agent loop. |
| `list_saved_garden_plans`, `read_saved_garden_plan` | allowed | MCP client. Schemas come from discovery, not from `TOOL_SCHEMAS`. |
| `save_garden_memory`, `forget_garden_memory` | approval_required | Application approval, then `apply_operation`. |
| `create_calendar_event`, `send_email` | approval_required | No gardening implementation. The loop blocks them. |
| `execute_shell`, `place_trade`, any unknown name | denied | Not executed. |

### Garden planner tool access

`PLANNER_TOOL_NAMES` is `get_plant_info`, `get_companion_planting`, `calculate_garden_layout`, and `validate_garden_layout`. `check_subagent_tool` allows only those four.

The planner denies `plan_garden`, `load_skill`, weather, frost, hardiness, memory, MCP, and the sample tools even when the parent policy would allow them. A second delegation returns `recursive_delegation` and does not start another loop.

On handoff the planner loads `garden_planning` itself and records `subagent_handoff`, `skill_loaded`, its own selections, permission decisions, tool results, and `subagent_result`. Those events use `agent` `garden_planner` and `parent_event_id` of the parent `plan_garden` selection.

### Skill loading

The parent can call `load_skill` independently. That call reads `skills/<id>/SKILL.md`. The gardening procedure is `garden_planning`. The planner loads that same skill automatically at the start of every delegation and puts the text in its system message. Configurations A and B append that same text in `planning_system_prompt`. The everyday app prompt does not embed the skill until `load_skill` runs or a configured evaluation prompt is selected.

### MCP

The client speaks stdio through the MCP SDK to `python -m mcp_integration.server`. Discovery is an `mcp_discovery` event (`transport` `stdio`, server label, plans directory, status, tool list). Each later call is an `mcp_call` event with arguments, duration, status, and result, linked to the parent selection. A down server, a timeout, a missing plan, or a non-object payload stays an error. The agent does not invent a plan. There is no write tool and no approval step on this path.

### Memory, permission, and approval

At the start of a turn, `build_turn_context` keeps stored fields whose values match the question and records the omitted names in `memory_retrieval`. `recall_garden_memory` does the same for an explicit query. Conflicts between remembered notes and facts stated in the current message are labeled. The current message wins for that reply and does not write the file.

A note change is a proposal with a `proposal_id`. Approve writes one matching unused grant in the approval ledger, applies that change, and consumes the grant. Deny writes nothing. A second use of the same grant fails. The LLM cannot approve its own memory changes.

### Tracing

Every event gets `event_id`, `trace_id`, `agent` (`parent`, `garden_planner`, or `application`), and a timestamp. Planner events and approval follow-ups also get `parent_event_id`. Tool selection, permission, and result share `step` and `tool_call_id`. `stopped_reason` is how the loop exited. `completion` is `completed`, `partial`, `tool_failure`, `step_limit`, or `error`. The sanitizer redacts the live key and secret-shaped text. Hidden model reasoning is not stored.

The integrated example of this path is trace `c750fa1b-e9ee-416a-a6ef-b2e28b0926ed` in `checkpoint/checkpoint_2/integrated_trace.json`. It includes `user_request`, `mcp_discovery`, `memory_retrieval`, `llm_tool_selection`, `permission_decision`, `mcp_call`, `skill_loaded`, `subagent_handoff`, `subagent_result`, `tool_result`, and `final_response`.

## Evaluation runner, drawn separately

`eval/run_eval.py` loads a case file, runs `run_agent`, and writes `results.json` and `results.csv`. It is not inside the Streamlit loop.

| Piece | Role |
| --- | --- |
| Case file | Input, `llm` `mock` or `real`, memory dict, MCP mode, objective checks, subjective criteria. |
| `eval/examples/cases.json` | Seven mock cases for the harness. |
| `checkpoint/checkpoint_2/preliminary_cases.json` | Ten real cases already run. |
| Remaining 17 cases | Defined in the 27-case suite. Deferred to the next stage. Not executed. |
| `--configuration A` | Baseline. `plan_garden` is omitted and a call is denied. The parent follows the garden-planning procedure with the layout tools. |
| `--configuration B` | Experimental. The parent may call `plan_garden`. The planner follows the procedure with the four layout tools. |
| `execution_budget` | Shared ceiling of parent and planner `model.complete` calls when a configuration is set. |
| `investigation` | Task completion, feasibility, violations, unresolved constraints, tool calls, model steps, errors, revision, delegation, duration. |
| `--allow-live` | Required before a case with `llm: real` calls the configured model. |

Arm A and arm B share the model, the case input, the case memory, the catalog, the calculator, the validator, and the skill text. They differ by whether `plan_garden` is offered and by one paragraph of `planning_system_prompt`. Configurations A and B share a total model-step budget. An ordinary app run sets no configuration, so delegation stays available and the parent cap and the planner cap are separate.

The recorded live comparison is not a paired sample. E01 is the one preliminary case that set configuration B. Configurations A and B have automated harness tests. They do not yet have a live head-to-head result.

## Implemented and planned

**Draw as implemented:** the components and arrows in the first diagram, plus the evaluation runner and arms A and B in the second diagram.

**Draw as planned, with dashed nodes and no solid arrow from `agent.py`:** `research_subagent`, a Trefle client, an MCP write tool, and an optimality search. `daily_briefing` can stay as an unloaded template. `create_calendar_event` and `send_email` can stay as policy names with no tool behind them. The other 17 evaluation cases are defined and deferred to the next stage. They are not missing components on this diagram.

**Leave out of the "current code" drawing:** the failure-analysis proposals for E01, N04, N03, and E05. They were not implemented.

## Reference diagram

This matches the code the audit read. Solid arrows are calls the application makes. The evaluation diagram is separate.

```mermaid
flowchart TD
  user["User"]
  ui["app.py and ui_session.py"]
  agent["agent.py run_agent"]
  memory["memory/store.py"]
  profile["profile.json"]
  policy["permissions/policy.py"]
  ledger["approval ledger"]
  model["llm_client.py"]
  openai["OpenAI-compatible API"]
  demo["DemoModel"]
  registry["tools/registry.py"]
  external["Open-Meteo, BlissGarden, phzmapi.org"]
  catalog["plant catalog and layout tools"]
  skill["skills/loader.py garden_planning"]
  planner["garden_planner"]
  mcpClient["MCP client"]
  mcpServer["MCP server garden-plans"]
  plans["garden plan JSON files"]
  trace["tracing.py"]

  user -->|"question, Approve, Deny"| ui
  ui -->|"prompt, profile, step limits"| agent
  ui -->|"form approval"| policy
  agent -->|"profile and question"| memory
  memory -->|"included, omitted, conflicts"| agent
  memory -->|"read or approved write"| profile
  agent -->|"messages and schemas"| model
  model -->|"chat request"| openai
  model -->|"scripted sample"| demo
  openai -->|"tool calls, text, or HTTP error"| agent
  demo -->|"scripted call or text"| agent
  agent -->|"tool name"| policy
  policy -->|"allowed, approval_required, or denied"| agent
  policy -->|"one-time grant"| ledger
  policy -->|"approved note change"| profile
  agent -->|"allowed local tool"| registry
  registry -->|"location"| external
  external -->|"observation or error"| registry
  registry -->|"catalog, layout, validation"| catalog
  agent -->|"skill id"| skill
  skill -->|"instructions"| agent
  agent -->|"task and constraints"| planner
  planner -->|"garden_planning text"| skill
  planner -->|"four layout tools"| registry
  planner -->|"outcome"| agent
  agent -->|"list or read"| mcpClient
  mcpClient -->|"stdio"| mcpServer
  mcpServer -->|"plan file"| plans
  mcpServer -->|"plan JSON or error"| mcpClient
  mcpClient -->|"result"| agent
  agent -->|"events"| trace
  agent -->|"answer and events"| ui
```

```mermaid
flowchart LR
  cases["Case file"]
  runner["eval/run_eval.py"]
  arm{"configuration"}
  parentA["Arm A: parent plans, plan_garden denied"]
  parentB["Arm B: parent may call plan_garden"]
  agent["run_agent"]
  report["results.json and results.csv"]

  cases -->|"input, memory, mcp, budget"| runner
  runner --> arm
  arm -->|"A"| parentA
  arm -->|"B"| parentB
  parentA --> agent
  parentB --> agent
  agent -->|"trace and investigation metrics"| report
```
