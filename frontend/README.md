# AeroGuard frontend

Run `npm ci` and `npm run dev` from this directory. Vite proxies `/api` and `/ws` to FastAPI at `http://127.0.0.1:8000`. Set `API_PROXY_TARGET` to point the dev or preview proxy elsewhere. For a production build, serve the frontend and proxy those paths from the same origin. The basemap loads from CARTO. Aircraft, routes, and site markers remain visible when tiles are unavailable.

## Backend contract

The frontend validates the REST and WebSocket payloads in `src/services/contract.ts`.

| Endpoint                      | Request and response used by the frontend                                                                                                                                                                                                                                       |
| ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/scenarios`          | Returns `{scenarios, sites, available_modes}`. The catalogue supplies the normal route, planned events, and site locations.                                                                                                                                                     |
| `POST /api/runs`              | Sends `{scenario_id, mode, speed}` and receives `{run_id, model_version?}`. The default selection is `llm`, which uses the backend's Ollama default `gemma3:1b`.                                                                                                                |
| `POST /api/runs/{id}/control` | Sends `{action}` for pause or resume, or `{action: "inject", event}`. Injection uses `site_closed`, `pilot_checkin_ok`, and `battery_low`. The battery event's `pct` is an absolute target, calculated as ten percentage points below the latest reading, with a floor of zero. |
| `WS /ws/run/{id}`             | Streams `{type, t, data}` messages in journal order. On reconnect the server streams the journal from the beginning. Only backend state and `plan_active` messages supply the live route.                                                                                       |
| `GET /api/runs/{id}`          | Checks the run outcome if the socket closes before a terminal message.                                                                                                                                                                                                          |
| `GET /api/runs/{id}/replay`   | Returns `{messages}` in the same format and order as the WebSocket stream.                                                                                                                                                                                                      |
| `POST /api/eval`              | Sends `{modes, scenario_ids}` and receives `{metrics, results}`. Metrics include attempted, completed, and errored counts. The correct-decision rate uses all attempts.                                                                                                         |
| `GET /api/cases?category=…`   | Returns `{cases}` with historical NTSB case fields and narrative excerpts.                                                                                                                                                                                                      |

Evaluation displays backend-reported accepted proposals and fallback resolutions. The **Check execution** action reads the recorded `plan_active` sources to count fallback and watchdog activations separately. Replay opens the same journal in Mission Control for timeline review.

## Verification

- From the repository root, `make demo-check` runs the Python and browser checks after dependency and Chromium setup.
- `npm run build` type-checks the frontend and produces `dist/`.
- Run `npx playwright install chromium` once, then `npm test` for browser tests with mocked REST and WebSocket payloads.
- With FastAPI running, set `AEROGUARD_TEST_LIVE=1` and run `npm test -- tests/live.spec.ts` for a browser smoke test against the backend. The smoke test uses Rules mode to exercise streaming, evaluation, case records, and replay with deterministic decisions.
