# Checkpoint submission checklist

Status values: COMPLETE, NEEDS VERIFICATION, or INCOMPLETE.

Run instructions are in `README.md`. After the successful frost run, `python3 -m unittest discover -s tests -v` reported 28 tests, OK.

| Item | Status | Evidence |
| --- | --- | --- |
| Runnable application | COMPLETE | Streamlit at `http://127.0.0.1:8501` showed mode `openai`, the frost question, a completed answer, and an open execution trace. The page saved `traces/19d7c0bd-e624-4c46-8bc4-c1af40f1dd56.json`. |
| Real LLM API connection | COMPLETE | `AGENT_MODE=openai`, model `gpt-4.1-mini`, base URL `https://api.openai.com/v1`. A probe returned `ok`. The frost run completed. `DemoModel` was not used. The key was not printed. |
| Genuine external weather data | COMPLETE | The completed trace contains an Open-Meteo forecast for Poughkeepsie, New York, retrieved `2026-11-17T04:15:05.413668+00:00`. Lows are 27.1°F, 29.4°F, and 31.2°F. `checkpoint/weather_sample.json` remains an earlier direct 14-day fetch. |
| Recorded tool selection | COMPLETE | `llm_tool_selection` names `get_weather_forecast` with `location` `Poughkeepsie, NY` and `days` 3. Tool call id `call_KanRnAJ970x4E2wK0zq4LoIi`. |
| Tool observation returned to LLM | COMPLETE | `tool_result` is followed by `final_response`. The answer repeats the three observed lows. |
| Final agent answer | COMPLETE | The model says the lows are 27.1°F, 29.4°F, and 31.2°F and advises protecting the lettuce. Those numbers are the tool values. The lettuce sentence is model advice. |
| Execution trace | COMPLETE | `checkpoint/execution_trace.json` matches `traces/c8fee28c-cfc5-4e4c-844c-df2f62c2d920.json`, from `2026-11-17T04:15:03.676612+00:00` to `2026-11-17T04:15:07.619517+00:00`, status `completed`. The 429 run is kept as `checkpoint/failed_credit_balance_trace.json`. |
| Architecture diagram | COMPLETE | `checkpoint/architecture.md` matches the code. Implemented and planned nodes are labeled. The diagram text now points at the completed trace and the preserved failure. |
| Progress summary | COMPLETE | `checkpoint/progress_summary.md` describes the completed trace, the preserved 429 trace, the Open-Meteo rows, and the Streamlit check. |
| Six evaluation cases | COMPLETE | `checkpoint/evaluation_plan.md` has all six categories. The frost prompt was run live and passed its number check. The other five have not been sent to the live model. |
| Planned future components | COMPLETE | Skill, both garden subagents, USDA, Trefle, layout tools, filesystem MCP, selective memory, write approval, and the companion-planting study are still planned. They are labeled as planned, not built. |
| Exact run instructions | COMPLETE | `README.md` has the PowerShell setup, the environment variable names, `streamlit run app.py`, the frost prompt, and the trace inspection commands. |

## Still not part of this baseline

These are later project work, not missing pieces of the frost-question trace:

- Garden Planning Skill, layout and plant subagents, USDA, Trefle, layout tools, and validation
- File System MCP and a real approval button
- Selective memory
- Live runs of the other five evaluation prompts
- The companion-planting investigation
