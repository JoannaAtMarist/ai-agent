# Progress summary

## 1. Project overview

Gardening Chatbot is a class agent for three jobs: decide what goes where in a bed, choose plants from sunlight, soil, and season, and change that advice when new facts show up. The independent investigation is how an agent can carry a long companion-planting plan across several steps.

The code started from the professor's loop: model, permission check, tool, observation, model again. Gardening changes so far are the system prompt, one live weather tool, tracing of those steps, and a Streamlit page. The proposal file is not in this repository.

## 2. What currently works

`python3 -m unittest discover -s tests -v` was run again after the live frost run. Result: 28 tests, OK.

The live path also works. With `AGENT_MODE=openai`, model `gpt-4.1-mini`, and base URL `https://api.openai.com/v1`, the model selected `get_weather_forecast`. A short probe before that run returned the word `ok` and did not print the key.

Streamlit was opened at `http://127.0.0.1:8501`. The page showed mode `openai`, the frost question, a completed answer, and the execution trace.

Those tests show:

- The weather tool rejects bad input, unknown places, ambiguous places, Celsius payloads, short forecasts, timeouts, and HTTP errors without inventing temperatures.
- A stand-in model, not a live LLM, can select `get_weather_forecast`. The loop checks permission, stores the mocked observation, and saves a trace. A gardening question does not force that tool if the model returns no call.
- A denied tool name does not reach Open-Meteo. `place_trade` is denied. Invalid tool arguments are not executed.
- The demo script still answers assignment and calendar questions from sample data.
- Profile save and load works. Retrieval returns the entire profile.
- Trace text redacts secret-shaped values. A mocked model HTTP 429 records the provider code `credit_balance_exhausted` and does not record the key.

`eval/run_eval.py` scores only the scripted demo tools. It is not a gardening evaluation, and it was not re-run for this summary. The page code is in `app.py`.

## 3. Real external data source used

Open-Meteo is the only live external source in the project.

`checkpoint/weather_sample.json` is a direct call to `get_weather_forecast("Poughkeepsie, NY", 14)`, not a model tool call. Retrieved at `2026-11-17T04:01:59.915355+00:00`. The service resolved Poughkeepsie, New York, at latitude 41.70037 and longitude -73.92097. It returned 14 daily rows in Fahrenheit, with precipitation in inches. The forecast URL is on `api.open-meteo.com`. A second GET of that URL matched the saved rows. The file says the rows were not edited.

USDA, Trefle, and Farmer's Almanac are not connected.

## 4. What our execution trace demonstrates

`checkpoint/execution_trace.json` is a copy of `traces/c8fee28c-cfc5-4e4c-844c-df2f62c2d920.json`. `DemoModel` was not used.

| Field | Recorded value |
| --- | --- |
| Trace id | `c8fee28c-cfc5-4e4c-844c-df2f62c2d920` |
| Started | `2026-11-17T04:15:03.676612+00:00` |
| Finished | `2026-11-17T04:15:07.619517+00:00` |
| Status | `completed` |
| Tool | `get_weather_forecast` |
| Arguments | `Poughkeepsie, NY`, `days` 3 |
| Permission | `allowed`, `Read-only weather lookup` |
| Observation | Open-Meteo lows 27.1°F, 29.4°F, and 31.2°F on November 16, 17, and 18 |
| Final answer | Those three lows, plus frost-protection advice |

The event order is `user_request`, `llm_tool_selection`, `permission_decision`, `tool_result`, `final_response`. The answer's temperatures are the tool's minimums. The lettuce advice is the model's wording, not a field from Open-Meteo. That answer names November 16 and possibly November 17. The observation also has 31.2°F on November 18.

The failed run is preserved as `checkpoint/failed_credit_balance_trace.json` (`f7473070-93d4-42af-973c-ec0f4e384f42`). Its status is `error`, and its only events are `user_request` and `model_error` for HTTP 429 `credit_balance_exhausted`.

Streamlit produced a second completed run, `traces/19d7c0bd-e624-4c46-8bc4-c1af40f1dd56.json`, with the same tool, the same three lows, and an answer that treats all three nights as below 32°F. The checkpoint file remains the first completed run.

## 5. What is planned but not implemented

- Garden Planning Skill. The daily-briefing file is a template and is not loaded.
- Layout Planning Subagent and Plant Planning Subagent. `research_subagent` raises `NotImplementedError`.
- Layout tool, calculator, USDA zone tool, Trefle tool, and layout validation.
- File System MCP. The MCP client raises `NotImplementedError`.
- Selective memory. The current code returns every profile field.
- A real approval step. Write-like starter names are blocked, not approved in the UI.
- Companion-planting search.

## 6. Our next development steps

1. Add the USDA zone tool beside the weather tool, with the same rule: errors stay errors.
2. Load a Garden Planning Skill and record `skill_loaded` on a layout question.
3. Add the Layout Planning Subagent with a step limit and the validation tool.
4. Connect one filesystem MCP read, and require a button before any write.
5. Turn the remaining prompts in `checkpoint/evaluation_plan.md` into runnable cases, including the failures. The frost prompt now has a completed live trace.

## 7. Independent investigation: companion-planting optimization

The question is how an agent can finish a long layout without skipping a constraint or inventing a pairing.

The planned way to study that, after the missing pieces exist:

- Give the main agent the Garden Planning Skill.
- Let it delegate the bed map to the Layout Planning Subagent.
- Require weather, USDA zone, and Trefle notes before a plant is treated as confirmed.
- Require the calculator for spacing math and the validation tool before the final answer.
- Compare a run that stops at the 5-step limit with a run that uses the subagent for the long part.
- Score whether every plant in the answer was checked, whether a tool error was reported instead of filled in, and whether the validation result agrees with the map.

That investigation has not been run. The current agent has one live tool and no planting rules.
