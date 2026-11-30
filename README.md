# Gardening Chatbot

This is a college final project based on the Intro to GenAI agent starter. The November 18 checkpoint is a small working agent for garden questions.

Cursor is not required. Any machine with Python 3.10 or newer can create a virtual environment, install `requirements.txt`, fill in `.env`, and run `streamlit run app.py`.

The agent can help with garden layouts, plant selection, growing conditions, and troubleshooting. Companion-planting optimization is planned as a later investigation. It can call a live daily forecast from [Open-Meteo](https://open-meteo.com/), historical frost dates, and a USDA hardiness zone.

When `AGENT_MODE=openai`, the configured model chooses the next action. The application does not pick the weather tool with keyword rules. A tool call is checked by the permission policy, executed, sent back to the model as an observation, and the model then writes the final answer. Each run is saved as a sanitized JSON trace.

Saved garden plans are read through a local MCP server. Garden notes persist in a local JSON file. The agent can read the notes that match the question. Saving, updating, or forgetting them requires an Approve or Deny choice in the app, and that choice applies to one proposed change.

## What this checkpoint does

- Gardening system prompt. It tells the model to call a tool for live conditions, to avoid inventing weather, and to keep confirmed tool results separate from general gardening advice.
- `get_weather_forecast(location, days=3)` in `tools/weather.py`, registered in `tools/registry.py`.
- `get_frost_dates(location)` and `get_hardiness_zone(location)`, registered the same way and allowed as read-only lookups.
- Open-Meteo geocoding and forecast requests. Temperatures are requested in Fahrenheit. The result includes daily minimum and maximum temperatures, precipitation, dates, the URLs that were called, and the retrieval time.
- Invalid locations, ambiguous matches, missing fields, HTTP errors, and timeouts return an error object. They do not invent a forecast.
- `get_weather_forecast` is allowed as a read-only tool. Unknown tools stay blocked.
- A trace id, timestamps, the original request, the model's tool selection and arguments, the permission decision, the tool result, and the final answer are saved under `traces/`. Each event also has an event id, the run id, the agent that produced it (`parent`, `garden_planner`, or `application`), and a timestamp. Skill loads and planner events point back at the parent event that started them. `completion` is `completed`, `partial`, `tool_failure`, `step_limit`, or `error`. `stopped_reason` remains how the loop exited.
- Streamlit page with a question box, the answer, and an expandable execution trace.

Offline demo mode is still the scripted assignment/calendar controller from the starter. It is not the gardening LLM. Use it for the original sample-data path. Use `AGENT_MODE=openai` for the checkpoint.

## Setup

Install Python 3.10 or newer. Open a terminal in the project folder (the folder that contains `app.py`). Do not put a real API key in the shell history, the README, or a trace.

### Windows PowerShell

```powershell
py -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
python -m unittest discover -s tests -v
python -m eval.run_eval
streamlit run app.py
```

`Set-ExecutionPolicy` applies only to the current PowerShell window. It lets the virtual-environment activation script run.

### Linux or macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
python -m unittest discover -s tests -v
python -m eval.run_eval
streamlit run app.py
```

The requirements install includes Streamlit, `python-dotenv`, and the official MCP Python SDK (`mcp`). The agent starts and stops the local garden-plan server on its own. No separate MCP process has to be launched, and that server does not use the OpenAI key.

If `.env` already exists, leave it unchanged. Put the real API key only in `.env`. Do not commit `.env`.

## Environment variables

| Name | Role |
| --- | --- |
| `AGENT_MODE` | `openai` calls the configured model. `demo` is the offline scripted assignment controller. |
| `OPENAI_API_KEY` | Key for the OpenAI-compatible API. Leave it empty in `.env.example`. |
| `OPENAI_BASE_URL` | API root. Default `https://api.openai.com/v1`. |
| `OPENAI_MODEL` | Tool-calling model. Default `gpt-4.1-mini`. |
| `MAX_AGENT_STEPS` | Parent loop budget. Default 5. Set 10–15, or use the sidebar control, for a longer run. |
| `MAX_GARDEN_PLANNER_STEPS` | Planner budget. Default 16, which allows 15 tool steps and a summary. |
| `MCP_TIMEOUT_SECONDS` | Per-call wait for the garden-plan server. Default 10. |
| `GARDEN_PLANS_DIR` | Saved-plan directory. Default `data/garden_plans`. |
| `TRACE_DIR` | Trace files. Default `traces`. |
| `GARDEN_PROFILE_FILE` | Stored garden notes. Default `data/profile.json`. |
| `GARDEN_APPROVAL_LEDGER` | One-time approval grants. Default `data/approval_ledger.json`. |

For a live run, set these values in `.env`:

```text
AGENT_MODE=openai
OPENAI_API_KEY=your_key_here
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4.1-mini
MAX_AGENT_STEPS=5
```

`OPENAI_MODEL` must be a model that supports tool calling. `OPENAI_BASE_URL` can point at another OpenAI-compatible endpoint. If `OPENAI_BASE_URL` or `OPENAI_MODEL` is unset, the client uses `https://api.openai.com/v1` and `gpt-4.1-mini`. If `MAX_AGENT_STEPS` is unset, the loop uses 5. If `MAX_GARDEN_PLANNER_STEPS` is unset, the planner uses 16. Open-Meteo, the frost-date source, and the hardiness-zone source do not use an API key. The machine running the app needs outbound HTTPS access to `geocoding-api.open-meteo.com`, `api.open-meteo.com`, `blissgarden.com`, and `phzmapi.org`.

The Streamlit sidebar sets the parent and planner budgets for the next run, from 1 to 30, so a 10–15 step stress test does not require editing `.env`. **Reset session** clears the question, answer, trace, and pending approvals on the page. It does not delete `data/profile.json` or the approval ledger. The page shows the run id, a download for the trace file, tool errors, and whether the outcome was completed, partial, a tool failure, a step limit, or a model error. Approve and Deny still apply to one proposed garden-note change.

`OPENAI_API_KEY` must be a key for an account that still has API credits. An earlier live call was rejected with HTTP 429, code `credit_balance_exhausted`. That file is `checkpoint/checkpoint_1/failed_credit_balance_trace.json`. A later call with the configured key completed. Do not paste the key into the README, the chat, or a trace.

Leave `AGENT_MODE=demo` when you want the offline scripted demo without a key. Demo mode is not evidence that a model selected the weather tool.

## Checkpoint question

In the app, with `AGENT_MODE=openai`, run:

```text
I have a raised garden bed in Poughkeepsie, NY, with lettuce growing in it. Check the weather for the next three days and tell me whether I should be concerned about frost.
```

The saved trace in `traces\<trace-id>.json` should show this order:

1. `user_request` with that question
2. `llm_tool_selection` for `get_weather_forecast`, with the location and day count the model chose
3. `permission_decision` with status `allowed`
4. `tool_result` whose `source_urls` are Open-Meteo URLs and whose `daily` values came from that response
5. `final_response` with the model's answer and status `completed`

The answer should treat the forecast numbers as confirmed tool data and label any lettuce or frost guidance as general gardening advice.

## Repeat the demonstration

With the virtual environment activated and `.env` set to `AGENT_MODE=openai`:

```powershell
streamlit run app.py
```

The question box already contains the Poughkeepsie frost prompt. Click **Run agent**. The page shows the answer, or the provider error, and the execution events.

The same prompt can be run without Streamlit. A failed model call still writes `traces\<trace-id>.json` and then raises:

```powershell
python -c @"
from dotenv import load_dotenv
load_dotenv()
from agent import run_agent
prompt = 'I have a raised garden bed in Poughkeepsie, NY, with lettuce growing in it. Check the weather for the next three days and tell me whether I should be concerned about frost.'
result = run_agent(prompt)
print('status:', result['status'])
print('trace:', result['trace_path'])
print(result['answer'])
"@
```

Inspect the newest trace, and the checkpoint copies:

```powershell
Get-ChildItem .\traces\*.json | Sort-Object LastWriteTime | Select-Object -Last 1 | Get-Content
Get-Content .\checkpoint\checkpoint_1\execution_trace.md
Get-Content .\checkpoint\checkpoint_1\execution_trace.json
Get-Content .\checkpoint\checkpoint_1\weather_sample.json
```

`checkpoint\checkpoint_1\execution_trace.json` is the Streamlit run `19d7c0bd-e624-4c46-8bc4-c1af40f1dd56`. It records `get_weather_forecast` for Poughkeepsie, an allowed permission, the Open-Meteo observation, and the model's answer. The earlier command-line success is `checkpoint\checkpoint_1\cli_success_trace.json`. The failed 429 run is `checkpoint\checkpoint_1\failed_credit_balance_trace.json`. `checkpoint\checkpoint_1\weather_sample.json` is an earlier direct 14-day fetch, not the model-selected call.

A completed live run has `llm_tool_selection`, `permission_decision`, `tool_result`, and `final_response`, and the forecast numbers in the answer match that tool result.

## Frost dates and hardiness zones

These are separate tools. The application does not choose between them with keyword rules, and it does not turn a zone into a frost date.

`get_frost_dates` copies the NOAA NCEI U.S. Climate Normals for 1991–2020: the 50% probability of the last spring and first fall 32°F freeze. [BlissGarden](https://blissgarden.com/methodology) publishes that statistic for a city or ZIP code and names the NOAA station. This client does not recompute the normals from the NOAA bulk files. The result includes the station id, the requested URL, and the retrieval time.

`get_hardiness_zone` reads the zone only from [phzmapi.org](https://phzmapi.org/), a ZIP listing derived from the 2023 USDA Plant Hardiness Zone Map bulk data published by the PRISM Climate Group. It is not the official USDA map viewer. A city is resolved to a representative ZIP through the BlissGarden place index, and that index's own zone and frost fields are ignored. A ZIP code is sent straight to phzmapi.

Coverage and limitations:

- United States only. Pass a city and state, such as `Poughkeepsie, NY`, or a 5-digit ZIP code.
- Frost dates are published for many cities, generally those of about 10,000 people or more with a qualifying NOAA station within 50 km, and for ZIP codes the source recognizes. Other places return an error.
- Hardiness zones cover ZIP codes in the 2023 phzmapi listing, not every ZIP. The zone is for that ZIP area, not one garden bed.
- The city slug is the place name as written. A different spelling can miss a published city. No date or zone is filled in when the source has no record.
- Historical frost dates are not a forecast. The hardiness zone is not a frost date.

`requirements.txt` installs Streamlit, `python-dotenv`, and the official MCP Python SDK (`mcp`). The agent starts and stops a local stdio server itself. No separate MCP process has to be launched, and the garden-plan server does not use the OpenAI key.

## Saved garden plans

The MCP server is `mcp_integration/server.py`. The client in `mcp_integration/client.py` speaks stdio through the MCP SDK. On each agent run it discovers tools, keeps the two read-only tools the permission policy allows, and shuts the server down when the run ends.

Tools:

- `list_saved_garden_plans()` lists plan ids, labels, and titles in the garden-plans directory.
- `read_saved_garden_plan(plan_id)` reads one `*.json` plan. `plan_id` is a single file name such as `sample_raised_bed.json`.

The directory is `data/garden_plans/`, or `GARDEN_PLANS_DIR` when that variable is set. The server reads only a regular file whose name matches the plan id. It rejects nested paths, symlink entries, and files whose resolved path leaves the directory. It has no write tool. `data/garden_plans/sample_raised_bed.json` is labeled `SAMPLE` and includes bed length, bed width, location, sunlight, and plant preferences.

On POSIX the server opens the directory with a directory descriptor and `O_NOFOLLOW`, then reads members through that descriptor. Windows does not provide directory descriptors or `O_NOFOLLOW`. There the server lists the directory by path, rejects any name that is not a single plan id, checks `lstat` without following links, and opens the file with `FILE_FLAG_OPEN_REPARSE_POINT` so a symlink or junction is not followed. The opened file is accepted only when it is a regular file, its file index still matches that `lstat`, and its final path is that plan id inside the garden-plans directory. A check that cannot be proven fails closed.

Unknown tool names stay denied. A server that is down, a timed-out call, a missing plan, or a response that is not the expected JSON object becomes an error in the trace. The agent does not replace that error with a made-up plan. Discovery, the permission decision, the call, its arguments, its result, and its duration are stored in the run trace. The trace sanitizer redacts secret-shaped text.

`MCP_TIMEOUT_SECONDS` is the per-call wait. The default is 10 seconds.

## Tests

```powershell
python -m unittest discover -s tests -v
```

`tests/test_starter.py` covers the original demo loop, permissions, and profile file. `tests/test_weather.py` covers forecast parsing, validation, ambiguous places, service failures, and the trace file. `tests/test_garden_climate.py` covers frost dates, hardiness zones, unsupported places, and a scripted multi-tool trace. `tests/test_mcp_garden_plans.py` covers the local garden-plan MCP server, including one test that starts the stdio client and server. `tests/test_trace_surface.py` covers trace ids, completion status, redaction, the Windows-compatible plan reader, and session reset. Those tests use mocked HTTP responses where a forecast is involved. They do not call a live model and they do not prove that a particular API key works.

`python -m eval.run_eval` runs the example cases in `eval/examples/cases.json` with scripted models and writes `eval/results/results.json` and `results.csv`. See `eval/README.md` for the case schema, subsets, and `--allow-live`. The example file does not call a live model. `--configuration A` plans in the main agent and denies delegation. `--configuration B` can delegate to the garden planner. The comparison protocol is `checkpoint/checkpoint_2/independent_investigation.md`.

## Project layout

- `agent.py`: model, permission, tool, observation loop, and trace assembly
- `llm_client.py`: scripted demo controller, or the OpenAI-compatible client when `AGENT_MODE=openai`
- `tools/registry.py`: tool schemas, including the forecast, frost-date, and hardiness-zone tools
- `tools/weather.py`: Open-Meteo geocoding and forecast calls
- `tools/frost.py`: historical NOAA frost dates via BlissGarden
- `tools/hardiness.py`: 2023 USDA hardiness zone via phzmapi
- `tracing.py`: sanitized JSON trace files
- `permissions/policy.py`: read-only allow list, approval for garden-note changes, and the block rule for unknown tools
- `app.py`: Streamlit interface
- `checkpoint/`: `checkpoint_1/` is the November 18 frost baseline; `checkpoint_2/` is the current integration and evaluation checkpoint. See `checkpoint/README.md`.
- `memory/store.py`: local garden notes. Retrieval keeps the fields that match the question and labels them as remembered.
- `subagents/garden_planner.py`: bounded garden-layout planner
- `subagents/research_agent.py`: unused starter placeholder
- `skills/garden_planning/SKILL.md`: procedure loaded by `load_skill`
- `skills/daily_briefing/SKILL.md`: starter template, not loaded at runtime
- `mcp_integration/client.py`: stdio MCP client for saved garden plans
- `mcp_integration/server.py`: read-only garden-plan MCP server
- `ui_session.py`: reset, step-limit bounds, and trace download helpers
- `data/garden_plans/`: saved plans, including the labeled sample plan
- `eval/run_eval.py`: case runner for mock and live runs. `eval/examples/cases.json` is a format sample. The complete suite is `checkpoint/checkpoint_2/full_cases.json` (10 preliminary cases executed, 17 unrun).
- `tests/`: offline tests

## Safety

Use your own API key and keep it in `.env`. Traces are written to `traces/` and that directory is gitignored. The trace sanitizer redacts common key shapes and the current `OPENAI_API_KEY` value. Do not log hidden model reasoning. Tool output is untrusted data. The weather tool is read-only. Saved garden plans are read through MCP and cannot be written from the agent. Garden-note saves and deletions run only after the application records approval for that exact proposal. The model cannot approve its own request.

## Still open

- Execution of the 17 additional cases in `checkpoint/checkpoint_2/full_cases.json`. The complete suite is present (27 cases: 10 normal, 17 extreme). Ten preliminary cases have been executed. N05–N10 and E07–E17 are unrun.
