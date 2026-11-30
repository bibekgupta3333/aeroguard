# AeroGuard — Work Breakdown Structure

Hackathon: 48 h · Team: 4 (P1 Sim · P2 AI · P3 Backend · P4 Frontend)
Status: ✅ done · 🔄 in progress · ⬜ todo · ⭐ stretch
Hardware target: Apple M4 Pro, 24 GB RAM (training via **MLX**, inference via **Ollama**)

## Milestones

| ID  | Milestone          | Exit criteria                                                      | Target |
| --- | ------------------ | ------------------------------------------------------------------ | ------ |
| M0  | Data ready         | Raw datasets downloaded, `data/processed/*` generated              | H0 ✅  |
| M1  | Sim on map         | Aircraft flies `normal_route` live in browser over WebSocket       | H12 ✅ |
| M2  | Hardcoded recovery | Selector always returns `recovery_B`; sim re-routes and lands (S1) | H20 ✅ |
| M3  | LLM in the loop    | Ollama + RAG chooses plans; validator + fallback active; S1–S5 run | H30 ✅ |
| M4  | Eval + polish      | Rules vs Gemma metrics page and two technical rehearsal runs       | H44 ✅ |

## WBS

### 1. Data — P2

| ID  | Task                                                          | Deliverable                                                      | Est | Depends  | Status |
| --- | ------------------------------------------------------------- | ---------------------------------------------------------------- | --- | -------- | ------ |
| 1.1 | Download AeroGround, NTSB, FAA                                | `data/raw/*`, `scripts/download_data.sh`                         | 1h  | –        | ✅     |
| 1.2 | Process → RAG corpus, NTSB case seeds, FAA stats              | `data/processed/*`, `scripts/prepare_data.py`                    | 2h  | 1.1      | ✅     |
| 1.3 | Author 5 demo scenarios                                       | `data/scenarios/scenarios.yaml`                                  | 1h  | 1.2      | ✅     |
| 1.4 | Policy cards (P1..Pn) for scenario rules                      | `data/scenarios/policies.yaml`                                   | 1h  | 1.3      | ✅     |
| 1.5 | SFT generator + rule oracle (~300 rows, shuffled names/order) | `training/gen_sft.py`, `training/sft/{train,valid}.jsonl`        | 3h  | 1.3, 3.5 | ✅     |
| 1.6 | Human spot-check 20% of SFT labels                            | `training/review_sample.json` (60 examples pending human review) | 1h  | 1.5      | ⬜     |

### 2. Simulator — P1

| ID  | Task                                                                 | Deliverable                  | Est | Depends  | Status |
| --- | -------------------------------------------------------------------- | ---------------------------- | --- | -------- | ------ |
| 2.1 | `Aircraft` kinematic model (pos, alt, speed, heading, battery drain) | `backend/sim/aircraft.py`    | 3h  | –        | ✅     |
| 2.2 | `SimClock` + `ScenarioRunner` (sim-time event injection, 10 Hz tick) | `backend/runner/`            | 4h  | 2.1, 1.3 | ✅     |
| 2.3 | `PlanGenerator` (route, ETA, energy-at-arrival, reachable) per site  | `backend/planner/`           | 3h  | 2.1      | ✅     |
| 2.4 | `MissionAdapter` interface + `SimMissionAdapter` (ack on accept)     | `backend/sim/adapter.py`     | 2h  | 2.1      | ✅     |
| 2.5 | `Px4MissionAdapter` via MAVSDK                                       | `backend/sim/px4_adapter.py` | 8h  | 2.4      | ⭐     |

### 3. Decision AI — P2

| ID  | Task                                                           | Deliverable                                       | Est | Depends | Status |
| --- | -------------------------------------------------------------- | ------------------------------------------------- | --- | ------- | ------ |
| 3.1 | `Bm25Retriever` over `rag_corpus.jsonl` + policy cards         | `backend/decision/retriever.py`                   | 2h  | 1.2     | ✅     |
| 3.2 | `PromptBuilder` + pydantic `Proposal` schema                   | `backend/decision/prompt.py`, `schemas.py`        | 2h  | 3.1     | ✅     |
| 3.3 | `OllamaDecider` with wall-clock deadline (3 s), JSON `format`  | `backend/decision/llm.py`                         | 2h  | 3.2     | ✅     |
| 3.4 | `Validator` (6 ordered checks) + `FallbackPolicy`              | `backend/decision/validator.py`, `fallback.py`    | 3h  | 2.3     | ✅     |
| 3.5 | `RuleDecider` baseline (same interface as LLM)                 | `backend/decision/rules.py`                       | 2h  | 3.4     | ✅     |
| 3.6 | LoRA fine-tune with `mlx_lm.lora` on Gemma 3 1B IT             | `training/train_lora.sh`, `adapters/`             | 3h  | 1.6     | ⭐     |
| 3.7 | Fuse adapter → GGUF → Ollama Modelfile (`aeroguard-gemma3:1b`) | `training/export_ollama.sh`, `training/Modelfile` | 2h  | 3.6     | ⭐     |

### 4. Backend API — P3

| ID  | Task                                                                                | Deliverable                      | Est | Depends  | Status |
| --- | ----------------------------------------------------------------------------------- | -------------------------------- | --- | -------- | ------ |
| 4.1 | FastAPI app + REST (`/scenarios`, `/runs`, `/runs/{id}/control`, `/cases`)          | `backend/app.py`, `backend/api/` | 3h  | –        | ✅     |
| 4.2 | WebSocket `/ws/run/{id}` (state, event, proposal, validation, plan_active, run_end) | `backend/api/ws.py`              | 3h  | 4.1, 2.2 | ✅     |
| 4.3 | `RunLogger` (JSONL per run) + replay endpoint                                       | `backend/runner/logger.py`       | 2h  | 2.2      | ✅     |
| 4.4 | Headless batch eval `/eval` (fast-forward clock)                                    | `backend/eval/`                  | 3h  | 3.5, 4.3 | ✅     |

### 5. Frontend (React + Vite + TS) — P4

| ID  | Task                                                             | Deliverable                                     | Est | Depends  | Status |
| --- | ---------------------------------------------------------------- | ----------------------------------------------- | --- | -------- | ------ |
| 5.1 | Scaffold, Tailwind, Zustand store, `useRunSocket` hook           | `frontend/`                                     | 2h  | –        | ✅     |
| 5.2 | `MapView` (react-leaflet: aircraft, route, site markers)         | `components/map/`                               | 4h  | 5.1      | ✅     |
| 5.3 | `AIDecisionCard`, `CandidatePlansTable`, `AircraftStatusCard`    | `components/panel/`                             | 4h  | 5.1      | ✅     |
| 5.4 | `TimelineBar` + inject buttons                                   | `components/timeline/`                          | 3h  | 5.1, 4.1 | ✅     |
| 5.5 | `EvaluationPage` (metrics table, scenario grid, NTSB case cards) | `pages/Evaluation.tsx`                          | 4h  | 4.4      | ✅     |
| 5.6 | Opt-in adsb.fi traffic overlay near Orlando                      | `backend/api/traffic.py`, `LiveTraffic.tsx`     | 3h  | 5.2, 4.1 | ✅     |
| 5.7 | Standalone live traffic advisories near Orlando                  | `backend/api/traffic.py`, `LiveTrafficPage.tsx` | 3h  | 5.6      | ✅     |

### 6. Evaluation & Demo — All

| ID  | Task                                                                                                                                | Deliverable                                        | Est | Depends  | Status |
| --- | ----------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------- | --- | -------- | ------ |
| 6.1 | Run S1–S5 × {rules, llm} (add llm_lora after 3.7)                                                                                   | `runs/eval_gemma3_1b.json`                         | 1h  | 4.4      | ✅     |
| 6.2 | Metrics: correct-decision rate, unnecessary takeovers, unsupported assumptions, rejections, deadline misses, safe landings, latency | results page                                       | 2h  | 6.1      | ✅     |
| 6.3 | Unit, contract, API, decision, simulator, and training tests (see `docs/TEST_CASES.md`)                                             | `tests/`                                           | 3h  | 3.4      | ✅     |
| 6.4 | Demo script, slides, and rehearsal evidence                                                                                         | `docs/DEMO.md`                                     | 3h  | 6.1, 6.2 | 🔄     |
| 6.5 | Quality tooling: ruff, black, prettier, CI, PR template + judge rubric                                                              | `Makefile`, `.github/`, `docs/PR_REVIEW_RUBRIC.md` | 2h  | –        | ✅     |
| 6.6 | Narrated concept and demo submission video                                                                                          | `submission/AeroGuard-Submission-Full.mp4`, `.srt` | 2h  | 5.7, 6.2 | ✅     |

## Critical path

`1.3 → 2.1 → 2.2 → 2.4 → (M2 hardcoded) → 3.1 → 3.2 → 3.3 → 3.4 → 4.4 → 6.1 → 6.4`

## Definition of Done (every task)

- Follows `AGENTS.md` conventions (70% OOP / 30% functional)
- Pure functions have unit tests; classes have at least one integration test
- `CHANGELOG.md` updated under `[Unreleased]`
- Committed by the author in `AGENTS.md`, merged via PR

Core implementation and benchmark checks are complete. WBS 1.6 needs a human reviewer. WBS 2.5 is a simulator integration stretch. WBS 3.6–3.7 have scripts ready and require the reviewed dataset, Gemma checkpoint, and MLX/GGUF toolchain. The full timed presenter rehearsal remains open under 6.4.
