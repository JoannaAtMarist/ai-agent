# Gardening Chatbot architecture

Green nodes are code that runs today. Amber nodes are the proposal. They are not called by `agent.py`. Gray nodes are starter placeholders: the files exist, and they are not the gardening design.

The proposal document itself is not in this repository. The planned boxes below are the components named for the Gardening Chatbot: layout planning, plant planning, troubleshooting, and the companion-planting investigation.

## Diagram

```mermaid
flowchart TD
  user["User input — IMPLEMENTED"]
  ui["Streamlit app.py — IMPLEMENTED"]
  profile["Whole-profile store — IMPLEMENTED"]
  agent["agent.py loop — IMPLEMENTED"]
  model{"Model choice — IMPLEMENTED"}
  openai["OpenAI-compatible LLM — IMPLEMENTED"]
  demo["DemoModel script — IMPLEMENTED, not the gardening LLM"]
  perm["Permission check — IMPLEMENTED"]
  registry["Tool registry — IMPLEMENTED"]
  weather["get_weather_forecast — IMPLEMENTED"]
  meteo["Open-Meteo — IMPLEMENTED"]
  samples["Sample assignment tools — IMPLEMENTED"]
  trace["JSON tracing — IMPLEMENTED"]
  answer["Final response — IMPLEMENTED"]

  skill["Garden Planning Skill — PLANNED"]
  layoutSub["Layout Planning Subagent — PLANNED"]
  plantSub["Plant Planning Subagent — PLANNED"]
  layoutTool["Layout tool — PLANNED"]
  calc["Calculator tool — PLANNED"]
  usda["USDA hardiness tool — PLANNED"]
  trefle["Trefle plant API — PLANNED"]
  validate["Layout validation — PLANNED"]
  mcp["File System MCP — PLANNED"]
  selective["Selective memory — PLANNED"]
  approval["Write approval — PLANNED"]
  researchStub["research_subagent — PLACEHOLDER"]
  skillStub["daily_briefing template — PLACEHOLDER"]
  mcpStub["MCP client — PLACEHOLDER"]

  user -->|"prompt"| ui
  ui -->|"run_agent"| agent
  ui -->|"load or save notes"| profile
  profile -->|"all stored fields"| agent
  agent -->|"messages and tool schemas"| model
  model --> openai
  model --> demo
  openai -->|"tool call, final text, or HTTP error"| agent
  demo -->|"scripted call or sample-data text"| agent
  agent -->|"proposed tool name"| perm
  perm -->|"allowed"| registry
  perm -->|"denied or approval_required"| agent
  registry --> weather
  registry --> samples
  weather -->|"geocode and forecast"| meteo
  meteo -->|"JSON or error"| weather
  weather -->|"observation"| agent
  samples -->|"sample JSON"| agent
  agent -->|"tool message"| openai
  agent -->|"events"| trace
  agent -->|"answer"| answer
  answer --> ui

  agent -.-> skill
  agent -.-> layoutSub
  agent -.-> plantSub
  skill -.-> layoutSub
  skill -.-> plantSub
  layoutSub -.-> layoutTool
  layoutSub -.-> calc
  layoutSub -.-> validate
  plantSub -.-> usda
  plantSub -.-> trefle
  plantSub -.-> weather
  validate -.-> layoutTool
  agent -.-> mcp
  mcp -.-> approval
  perm -.-> approval
  profile -.-> selective
  agent -.-> researchStub
  agent -.-> skillStub
  agent -.-> mcpStub

  classDef implemented fill:#e5f6e5,stroke:#2e7d32,color:#123
  classDef planned fill:#fff6d8,stroke:#b8860b,color:#123,stroke-dasharray: 5 4
  classDef placeholder fill:#f4f4f4,stroke:#777,color:#333,stroke-dasharray: 2 2

  class user,ui,profile,agent,model,openai,demo,perm,registry,weather,meteo,samples,trace,answer implemented
  class skill,layoutSub,plantSub,layoutTool,calc,usda,trefle,validate,mcp,selective,approval planned
  class researchStub,skillStub,mcpStub placeholder
```

Solid arrows are calls the current Python code makes. Dotted arrows are the planned path. `DemoModel` is real code, and it is not the gardening LLM. It only routes the starter assignment and calendar phrases.

The flowchart rendered to `checkpoint/checkpoint_1/architecture_diagram.svg` with no syntax error. The labels `IMPLEMENTED`, `PLANNED`, and `PLACEHOLDER` are in that file.

## Implemented loop

This is the order in `agent.py`. The model reply chooses the next step. The loop does not match keywords.

```mermaid
sequenceDiagram
  actor User
  participant UI as Streamlit
  participant Agent as agent.py
  participant LLM as OpenAI-compatible model
  participant Policy as check_tool
  participant Tool as registry and weather tool
  participant Trace as tracing.py

  User->>UI: question
  UI->>Agent: prompt and saved profile
  Agent->>Trace: user_request
  Agent->>LLM: system prompt, messages, tool schemas
  alt HTTP or network error
    LLM-->>Agent: exception
    Agent->>Trace: model_error
    Agent-->>UI: raised error, status error
  else tool call returned
    LLM-->>Agent: name, arguments, tool_call_id
    Agent->>Trace: llm_tool_selection
    Agent->>Policy: tool name
    Policy-->>Agent: allowed, approval_required, or denied
    Agent->>Trace: permission_decision
    alt status is allowed and arguments parse
      Agent->>Tool: execute_tool
      Tool-->>Agent: result or error object
    else blocked or bad arguments
      Agent->>Agent: error observation, tool not run
    end
    Agent->>Trace: tool_result
    Agent->>LLM: role tool, same tool_call_id
    LLM-->>Agent: another tool call or final text
  else no tool call
    LLM-->>Agent: answer text
  end
  Agent->>Trace: final_response when the model returns
  Agent-->>UI: answer, status, events
```

The sequence diagram rendered to `checkpoint/checkpoint_1/architecture_sequence.svg` with no syntax error.

`checkpoint/checkpoint_1/execution_trace.json` is the completed Streamlit run: the model selected `get_weather_forecast`, the policy allowed it, and the final text came back after the Open-Meteo observation. The earlier command-line success is `checkpoint/checkpoint_1/cli_success_trace.json`. The credit-balance failure is `checkpoint/checkpoint_1/failed_credit_balance_trace.json`. That failure took the error branch and has no tool call.

Hidden model reasoning is not stored. Each tool selection, permission decision, and tool result share a `step` number. The selection and the trace record also share `tool_call_id`. There is no separate `event_id` field yet.

## What each implemented piece does

| Piece | Role |
| --- | --- |
| `app.py` | Text box, local garden notes, answer, and an expandable event list. |
| `llm_client.py` | Gardening system prompt. `AGENT_MODE=openai` calls the chat API with `tool_choice=auto`. Any other mode uses `DemoModel`. |
| `agent.py` | Bounded loop, default 5 steps. Sends the tool JSON back to the model. |
| `permissions/policy.py` | Allows `get_weather_forecast`, `get_assignments`, and `get_events`. Names in `APPROVAL_REQUIRED` are not executed. Unknown names and `execute_shell` are denied. |
| `tools/weather.py` | Open-Meteo geocoding and daily forecast in Fahrenheit. Failures return an error object and no invented temperatures. |
| `memory/store.py` | Saves `location` and `interests` in `data/profile.json`. Retrieval returns the whole profile. The task text is ignored. |
| `tracing.py` | One JSON file per run under `traces/`. Secret-shaped text is redacted. |

`approval_required` does not open an approval dialog. `agent.py` treats every status other than `allowed` as a block and returns that block as the tool observation.

## Component plan

### Tools

**`get_weather_forecast` — implemented**

- Purpose: live daily conditions for frost, heat, and rain questions.
- Inputs: `location` string, optional `days` integer from 1 to 16. Omitted `days` becomes 3.
- Outputs: resolved place, daily date, minimum °F, maximum °F, precipitation, source URLs, and `retrieved_at`. Missing numbers stay null. A bad place, an ambiguous place, or an HTTP failure returns `error` and `message` and does not fill in a forecast.
- Evidence: unit tests with mocked HTTP, plus `checkpoint/checkpoint_1/weather_sample.json`, a direct 14-day call. The live model did not select this tool.

**USDA hardiness zone tool — planned**

- Purpose: map a garden location to a USDA zone so plant choice is not a guess.
- Inputs: ZIP code, or latitude and longitude already resolved by the weather tool.
- Outputs: zone string, source URL, and retrieval time, or an error if the place cannot be zoned. The tool must not invent a zone.
- Why this one next: plant planning depends on zone, and the weather tool already resolves coordinates.

Other planned tools, same registry and permission gate:

| Tool | Inputs | Outputs | Purpose |
| --- | --- | --- | --- |
| Layout tool | Bed length, width, and plant list with spacing | Row and cell placement | Turn a plant list into a bed map. |
| Calculator tool | Spacing, bed size, and count expressions | Numeric result only | Keep area and count math out of the model. |
| Trefle tool | Scientific or common plant name | Sun, water, and growth notes from Trefle, plus the source URL | Plant facts from an external catalog. |
| Layout validation tool | Proposed map, spacing, and sun constraints | Pass, or a list of violated constraints | Check a layout before the answer treats it as confirmed. |

Farmer's Almanac was a source named in the proposal discussion. It is not a tool in this repository.

The sample tools `get_assignments` and `get_events` stay for the offline starter demo. They are not garden data.

### Layout Planning Subagent — planned

`subagents/research_agent.py` raises `NotImplementedError` and is not called. The gardening subagent would be new code with its own short prompt, a step limit, and only the layout, calculator, and validation tools.

Delegated task: "Place lettuce, radishes, and basil in a 4 by 8 foot raised bed in full sun, using the spacing the plant tools returned." The main agent passes the bed size and the confirmed plant facts. The subagent returns a map plus the validation result. The main agent shows that result as the subagent's output, not as its own unchecked layout.

A Plant Planning Subagent would take the location, the weather observation, and the USDA zone, and return a short plant list with reasons. It would not draw the bed.

### Garden Planning Skill — planned

`skills/daily_briefing/SKILL.md` is the starter template for assignments and events. Nothing loads it.

The Garden Planning Skill would be a markdown procedure the agent loads when the user asks what to plant or where to put it. Steps:

1. Record that the skill was loaded.
2. Read the saved garden notes.
3. Call weather and, once it exists, the USDA tool.
4. Delegate layout to the Layout Planning Subagent.
5. Run layout validation.
6. Separate confirmed tool facts from general gardening advice.

The trace would include a `skill_loaded` event tied to the run's `trace_id`.

### File System MCP — planned

`mcp_integration/client.py` raises `NotImplementedError`. A normal Python function will not be described as MCP.

The intended server is a filesystem MCP rooted at `data/garden_plans/`. The agent would list and read plan files through the MCP client. Writing a file would be `approval_required` and would wait for a real button in Streamlit. A sentence in the user prompt would not count as approval. One MCP tool would be added to `TOOL_SCHEMAS` only after `list_mcp_tools()` returns it from the server.

### Memory

Today, Save notes writes the whole profile, and every run inserts that whole profile into the user message. The profile is labeled untrusted data.

Planned retrieval would select notes by place, crop, and season, and log which fields were included and which were left out. That comparison is the assignment's memory experiment. The current function already receives the task string and returns every field.

### Permissions

| Action | Now | Planned |
| --- | --- | --- |
| Read weather, and future zone or plant lookups | Allowed | Stay allowed |
| Sample assignment tools | Allowed | Keep only for the demo |
| `create_calendar_event`, `send_email` | Status `approval_required`, then blocked | Same until an approval button exists |
| Save a garden plan through MCP | Not built | `approval_required`, then execute only after the button |
| `execute_shell`, trades, unknown tool names | Denied | Stay denied |

The model cannot approve itself.

### Tracing and linked IDs

Implemented links:

- `trace_id` ties every event in the file.
- `step` ties `llm_tool_selection`, `permission_decision`, and `tool_result` from the same model step.
- `tool_call_id` ties the model's call to the tool message sent back, and to the record in `trace`.

Planned links, after skills and subagents exist:

- `event_id` on every event.
- `parent_event_id` from a subagent event or a skill event back to the main-agent event that started it.

The primary checkpoint trace links step 1 and tool call id `call_olMsbdaMh8Lq1fKaeKotUn7x` across the selection, the permission decision, and the tool result. The preserved error trace, `failed_credit_balance_trace.json`, has `user_request` and `model_error` only. It has no `tool_call_id` because the model returned no call.

### Interface

Streamlit is the interface: question, garden notes, answer, status, and the event JSON. The page tells the user when mode is not `openai`. It was opened at `http://127.0.0.1:8501` with `AGENT_MODE=openai`. The frost prompt was already in the box. Run agent showed a completed answer and an execution trace that includes `llm_tool_selection` and `get_weather_forecast`. `requirements.txt` lists `streamlit` and `python-dotenv`.
