# Checkpoint submission checklist

Status values: COMPLETE, NEEDS VERIFICATION, or INCOMPLETE.

Run instructions are in `README.md`. After the successful frost run, `python3 -m unittest discover -s tests -v` reported 28 tests, OK.

| Item | Status | Evidence |
| --- | --- | --- |
| Runnable application | COMPLETE | Streamlit at `http://127.0.0.1:8501` showed mode `openai`, the frost question, a completed answer, and an open execution trace. The page saved `traces/19d7c0bd-e624-4c46-8bc4-c1af40f1dd56.json`. |
| Real LLM API connection | COMPLETE | `AGENT_MODE=openai`, model `gpt-4.1-mini`, base URL `https://api.openai.com/v1`. A probe returned `ok`. The frost run completed. `DemoModel` was not used. The key was not printed. |
| Genuine external weather data | COMPLETE | The primary trace contains an Open-Meteo forecast for Poughkeepsie, New York, retrieved `2026-11-17T04:16:56.618505+00:00`. Lows are 27.1°F, 29.4°F, and 31.2°F. `checkpoint/checkpoint_1/weather_sample.json` remains an earlier direct 14-day fetch. |
| Recorded tool selection | COMPLETE | `llm_tool_selection` names `get_weather_forecast` with `location` `Poughkeepsie, NY` and `days` 3. Tool call id `call_olMsbdaMh8Lq1fKaeKotUn7x`. |
| Tool observation returned to LLM | COMPLETE | `tool_result` is followed by `final_response`. The answer repeats the three observed lows. |
| Final agent answer | COMPLETE | The model lists 27.1°F, 29.4°F, and 31.2°F and says all three nights are below 32°F. Those numbers are the tool values. The covering advice is model wording. |
| Execution trace | COMPLETE | `checkpoint/checkpoint_1/execution_trace.json` matches the Streamlit file `traces/19d7c0bd-e624-4c46-8bc4-c1af40f1dd56.json`, from `2026-11-17T04:16:54.659934+00:00` to `2026-11-17T04:16:58.405768+00:00`, status `completed`. The earlier success is `checkpoint/checkpoint_1/cli_success_trace.json`. The 429 run is `checkpoint/checkpoint_1/failed_credit_balance_trace.json`. |
| Architecture diagram | COMPLETE | `checkpoint/checkpoint_1/architecture.md` matches the code. Implemented and planned nodes are labeled. Mermaid CLI exported `checkpoint/checkpoint_1/architecture_diagram.svg` and `checkpoint/checkpoint_1/architecture_sequence.svg` with no syntax error. |
| Progress summary | COMPLETE | `checkpoint/checkpoint_1/progress_summary.md` describes the completed trace, the preserved 429 trace, the Open-Meteo rows, and the Streamlit check. |
| Six evaluation cases | COMPLETE | `checkpoint/checkpoint_1/evaluation_plan.md` has all six categories. The frost prompt was run live and passed its number check. The other five have not been sent to the live model. |
| Planned future components | COMPLETE | Skill, both garden subagents, USDA, Trefle, layout tools, filesystem MCP, selective memory, write approval, and the companion-planting study are still planned. They are labeled as planned, not built. |
| Exact run instructions | COMPLETE | `README.md` has the PowerShell setup, the environment variable names, `streamlit run app.py`, the frost prompt, and the trace inspection commands. |

## Still not part of this baseline

These are later project work, not missing pieces of the frost-question trace:

- Garden Planning Skill, layout and plant subagents, USDA, Trefle, layout tools, and validation
- File System MCP and a real approval button
- Selective memory
- Live runs of the other five evaluation prompts
- The companion-planting investigation
