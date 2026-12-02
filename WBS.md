# AeroGuard — Work Breakdown Structure

Original implementation budget: 48 h · Roles: P1 Sim · P2 AI · P3 Backend · P4 Frontend
Revision: 2026-11-29 · Author: bibekgupta3333@gmail.com
Current objective: select a live observed aircraft, fork an independent simulated emergency, and execute checked recovery decisions at runtime.
Investigation and design: [Live aircraft plan](docs/LIVE_AIRCRAFT_PLAN.md).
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

Historical milestones M0–M4 describe the existing prototype. They do not establish completion of the live-aircraft fork, notice interpretation, public hosting, or the revised evaluation below.

| ID  | New milestone                  | Exit criteria                                                                                                                              | Status |
| --- | ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ | ------ |
| M5  | Observed aircraft → simulation | Select a fresh report, review proxy assumptions, start a distinct 1× simulated flight, retain the real reference track                     | ✅     |
| M6  | Changing emergency recovery    | Inject pilot and site changes during flight; replan, acknowledge execution, and distinguish landing, handback, unresolved hold and failure | ✅     |
| M7  | Measured AI contribution       | Reviewed notice benchmark compares language interpretation and downstream recovery with deterministic baselines                            | ⬜     |
| M8  | Public submission              | GCP-hosted UI/API/LLM verified externally, open-source license, current documentation and 3–5 minute walkthrough                           | ⬜     |

## WBS

### 1. Data — P2

| ID  | Task                                                          | Deliverable                                                                           | Est | Depends  | Status |
| --- | ------------------------------------------------------------- | ------------------------------------------------------------------------------------- | --- | -------- | ------ |
| 1.1 | Download AeroGround, NTSB, FAA                                | `data/raw/*`, `scripts/download_data.sh`                                              | 1h  | –        | ✅     |
| 1.2 | Process → RAG corpus, NTSB case seeds, FAA stats              | `data/processed/*`, `scripts/prepare_data.py`                                         | 2h  | 1.1      | ✅     |
| 1.3 | Author 5 demo scenarios                                       | `data/scenarios/scenarios.yaml`                                                       | 1h  | 1.2      | ✅     |
| 1.4 | Policy cards (P1..Pn) for scenario rules                      | `data/scenarios/policies.yaml`                                                        | 1h  | 1.3      | ✅     |
| 1.5 | SFT generator + rule oracle (~300 rows, shuffled names/order) | `training/gen_sft.py`, `training/sft/{train,valid}.jsonl`                             | 3h  | 1.3, 3.5 | ✅     |
| 1.6 | Human spot-check 20% of SFT labels                            | `training/review_sample.json` (60 pending; attributed approval enforced by preflight) | 1h  | 1.5      | ⬜     |

### 2. Simulator — P1

| ID  | Task                                                                 | Deliverable                  | Est | Depends  | Status |
| --- | -------------------------------------------------------------------- | ---------------------------- | --- | -------- | ------ |
| 2.1 | `Aircraft` kinematic model (pos, alt, speed, heading, battery drain) | `backend/sim/aircraft.py`    | 3h  | –        | ✅     |
| 2.2 | `SimClock` + `ScenarioRunner` (sim-time event injection, 10 Hz tick) | `backend/runner/`            | 4h  | 2.1, 1.3 | ✅     |
| 2.3 | `PlanGenerator` (route, ETA, energy-at-arrival, reachable) per site  | `backend/planner/`           | 3h  | 2.1      | ✅     |
| 2.4 | `MissionAdapter` interface + `SimMissionAdapter` (ack on accept)     | `backend/sim/adapter.py`     | 2h  | 2.1      | ✅     |
| 2.5 | `Px4MissionAdapter` via MAVSDK                                       | `backend/sim/px4_adapter.py` | 8h  | 2.4      | ⭐     |

### 3. Decision AI — P2

| ID  | Task                                                           | Deliverable                                              | Est | Depends | Status |
| --- | -------------------------------------------------------------- | -------------------------------------------------------- | --- | ------- | ------ |
| 3.1 | `Bm25Retriever` over `rag_corpus.jsonl` + policy cards         | `backend/decision/retriever.py`                          | 2h  | 1.2     | ✅     |
| 3.2 | `PromptBuilder` + pydantic `Proposal` schema                   | `backend/decision/prompt.py`, `schemas.py`               | 2h  | 3.1     | ✅     |
| 3.3 | `OllamaDecider` with wall-clock deadline (3 s), JSON `format`  | `backend/decision/llm.py`                                | 2h  | 3.2     | ✅     |
| 3.4 | `Validator` (6 ordered checks) + `FallbackPolicy`              | `backend/decision/validator.py`, `fallback.py`           | 3h  | 2.3     | ✅     |
| 3.5 | `RuleDecider` baseline (same interface as LLM)                 | `backend/decision/rules.py`                              | 2h  | 3.4     | ✅     |
| 3.6 | LoRA fine-tune: MLX/base prepared; awaiting human review       | `training/train_lora.sh`, audit and completion manifests | 3h  | 1.6     | 🔄     |
| 3.7 | Fuse adapter → GGUF → Ollama Modelfile (`aeroguard-gemma3:1b`) | `training/export_ollama.sh`, `training/Modelfile`        | 2h  | 3.6     | ⬜     |

Fine-tuning execution: [training status and baseline](training/STATUS.md). WBS 3.6–3.7 remain unfinished until an adapter is trained, imported and evaluated. They are now the requested active work, subject to WBS 1.6 human review.

| ID  | Task                                                                                                                        | Deliverable                                                                  | Status |
| --- | --------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | ------ |
| 3.8 | Prepare local MLX/checkpoint/converter, enforce reviewed data, add held-out evaluator and run base diagnostic               | `training/preflight.py`, `training/evaluate_ollama.py`, `training/STATUS.md` | ✅     |
| 3.9 | Compare trained adapter with base on held-out answers and guarded S1–S5; publish failures, latency and fallback attribution | Trained-model benchmark and simulator report                                 | ⬜     |

### 4. Backend API — P3

| ID  | Task                                                                                | Deliverable                      | Est | Depends  | Status |
| --- | ----------------------------------------------------------------------------------- | -------------------------------- | --- | -------- | ------ |
| 4.1 | FastAPI app + REST (`/scenarios`, `/runs`, `/runs/{id}/control`, `/cases`)          | `backend/app.py`, `backend/api/` | 3h  | –        | ✅     |
| 4.2 | WebSocket `/ws/run/{id}` (state, event, proposal, validation, plan_active, run_end) | `backend/api/ws.py`              | 3h  | 4.1, 2.2 | ✅     |
| 4.3 | `RunLogger` (JSONL per run) + replay endpoint                                       | `backend/runner/logger.py`       | 2h  | 2.2      | ✅     |
| 4.4 | Headless batch eval `/eval` (fast-forward clock)                                    | `backend/eval/`                  | 3h  | 3.5, 4.3 | ✅     |

### 5. Frontend (React + Vite + TS) — P4

| ID  | Task                                                                          | Deliverable                                                                 | Est | Depends  | Status |
| --- | ----------------------------------------------------------------------------- | --------------------------------------------------------------------------- | --- | -------- | ------ |
| 5.1 | Scaffold, Tailwind, Zustand store, `useRunSocket` hook                        | `frontend/`                                                                 | 2h  | –        | ✅     |
| 5.2 | `MapView` (react-leaflet: aircraft, route, site markers)                      | `components/map/`                                                           | 4h  | 5.1      | ✅     |
| 5.3 | `AIDecisionCard`, `CandidatePlansTable`, `AircraftStatusCard`                 | `components/panel/`                                                         | 4h  | 5.1      | ✅     |
| 5.4 | `TimelineBar` + inject buttons                                                | `components/timeline/`                                                      | 3h  | 5.1, 4.1 | ✅     |
| 5.5 | `EvaluationPage` (metrics table, scenario grid, NTSB case cards)              | `pages/Evaluation.tsx`                                                      | 4h  | 4.4      | ✅     |
| 5.6 | Opt-in adsb.fi traffic overlay near Orlando                                   | `backend/api/traffic.py`, `LiveTraffic.tsx`                                 | 3h  | 5.2, 4.1 | ✅     |
| 5.7 | Standalone live traffic advisories near Orlando                               | `backend/api/traffic.py`, `LiveTrafficPage.tsx`                             | 3h  | 5.6      | ✅     |
| 5.8 | Refresh dashboard layout, typography and status colors across all three pages | Responsive navigation, mission workspace, aircraft selection and evaluation | 3h  | 5.7, 7.4 | ✅     |

### 6. Evaluation & Demo — All

| ID  | Task                                                                                                                                | Deliverable                                        | Est | Depends  | Status |
| --- | ----------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------- | --- | -------- | ------ |
| 6.1 | Run S1–S5 × {rules, llm} (add llm_lora after 3.7)                                                                                   | `runs/eval_gemma3_1b.json`                         | 1h  | 4.4      | ✅     |
| 6.2 | Metrics: correct-decision rate, unnecessary takeovers, unsupported assumptions, rejections, deadline misses, safe landings, latency | results page                                       | 2h  | 6.1      | ✅     |
| 6.3 | Unit, contract, API, decision, simulator, and training tests (see `docs/TEST_CASES.md`)                                             | `tests/`                                           | 3h  | 3.4      | ✅     |
| 6.4 | Demo script, slides, and rehearsal evidence                                                                                         | `docs/DEMO.md`                                     | 3h  | 6.1, 6.2 | 🔄     |
| 6.5 | Quality tooling: ruff, black, prettier, CI, PR template + judge rubric                                                              | `Makefile`, `.github/`, `docs/PR_REVIEW_RUBRIC.md` | 2h  | –        | ✅     |
| 6.6 | Narrated concept and demo submission video                                                                                          | `submission/AeroGuard-Submission-Full.mp4`, `.srt` | 2h  | 5.7, 6.2 | ✅     |

## Revised delivery backlog

Priority is separate from the P1–P4 role names: **P0** is required for the first credible public trial; **P1** adds realism and broader evidence; **P2** is a later extension. Estimates are person-hours and need confirmation during implementation. Every unfinished item stays open until its acceptance evidence exists.

### 7. Live observation to simulation — Backend + Frontend

| ID  | Priority | Task and acceptance criteria                                                                                                                                                                                                                   | Est  | Depends            | Status |
| --- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---- | ------------------ | ------ |
| 7.0 | P0       | Investigate current architecture, runtime, provider constraints and real-life cases; publish findings and revised plan                                                                                                                         | Done | Existing prototype | ✅     |
| 7.1 | P0       | Preserve observation timestamps, age including cache age, stable identity, ground/unknown flags and units. Validate payloads; selected-ID lookup respects shared provider limits and retry instructions                                        | 3h   | 7.0                | ✅     |
| 7.2 | P0       | Select a marker/list row and inspect freshness, identity and suitability. Explain rejection and missing inputs; selected aircraft survives list refresh/cap                                                                                    | 3h   | 7.1                | ✅     |
| 7.3 | P0       | Immutable snapshot/profile/assumption initializer; convert units centrally, distinguish altitude datum and ground velocity, reject out-of-envelope input. Explicit operator acceptance of generic eVTOL proxy and synthetic energy/pilot state | 4h   | 7.1                | ✅     |
| 7.4 | P0       | Fork API and independent initial mission at observed position; preserve S1–S5. Browser shows separate observed/simulated trajectories at 1×; later ADS-B reports never overwrite sim state                                                     | 4h   | 7.2, 7.3           | ✅     |

### 8. Operational model and continuous recovery — Sim + Backend

| ID  | Priority | Task and acceptance criteria                                                                                                                                                                                                            | Est | Depends  | Status |
| --- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --- | -------- | ------ |
| 8.1 | P0       | Document proxy envelope and conservative turn/descent/landing/hold energy allowances; planner and simulator share profile. Tests cover reserve boundary and unsupported airliner inputs                                                 | 4h  | 7.3      | 🔄     |
| 8.2 | P0       | Scenario corridor constraints and periodic active-plan watchdog; invalidate expired, unreachable or incompatible missions while flight and inference continue independently                                                             | 4h  | 8.1, 8.3 | 🔄     |
| 8.3 | P0       | Versioned site records with capability, profile compatibility, source, confirmation and validity interval. Fictional readiness is visibly labeled; unknown/expired readiness never eligible                                             | 3h  | 7.3      | ✅     |
| 8.4 | P1       | Wind/advisory scenario fixtures and timestamped METAR context with freshness policy. Weather changes affect eligibility only through documented modeled constraints                                                                     | 4h  | 8.1, 8.3 | ⬜     |
| 8.5 | P2       | Aircraft-relative traffic awareness using report age, vertical separation and uncertainty; validate before making proximity/conflict claims                                                                                             | 5h  | 7.1, 7.4 | ⬜     |
| 8.6 | P0       | Interactive lifecycle with ongoing hold monitoring, energy exhaustion, bounded hold budget, stop and pilot handback. Report landing, unresolved emergency and failure separately; no automatic successful completion after 45 s holding | 4h  | 8.2      | ✅     |

### 9. Useful bounded language interpretation — AI + Frontend

| ID  | Priority | Task and acceptance criteria                                                                                                                                                             | Est | Depends  | Status |
| --- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --- | -------- | ------ |
| 9.1 | P0       | Run-scoped notice editor/schema with source text, affected capability and effective/expiry times; UTC-to-sim mapping and provenance retained                                             | 3h  | 7.4, 8.3 | ✅     |
| 9.2 | P0       | Async Gemma notice interpreter extracts bounded site facts and source spans; handles negation, charging vs landing, uncertain times and injection. It has no mission execution authority | 4h  | 9.1      | ✅     |
| 9.3 | P0       | Preview/correct/confirm notice facts; deterministic authority/time/conflict reducer. Evidence must support status; interpretation alone cannot establish operational readiness           | 4h  | 9.2, 8.3 | ✅     |
| 9.4 | P1       | Reviewed profile-specific procedure bundles and relevance tests; preserve full applicable constraints and surface evidence in the UI                                                     | 3h  | 8.1, 9.1 | ⬜     |
| 9.5 | P0       | Bind proposals to plan/state snapshots and wall-clock age; coalesce notice bursts, cancel obsolete work, revalidate latest facts and reachability before adapter execution               | 3h  | 9.3, 8.2 | ✅     |

### 10. Evaluation and evidence — AI + Sim

| ID   | Priority | Task and acceptance criteria                                                                                                                                                                                                   | Est | Depends        | Status |
| ---- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --- | -------------- | ------ |
| 10.1 | P0       | At least 60 reviewed notice cases across 10 families; held-out family/wording splits. Compare regex+rules, Gemma+same controls and structured-facts oracle on identical inputs; publish failures and sample sizes              | 5h  | 9.2, 9.3       | 🔄     |
| 10.2 | P0       | Separate extracted-fact scores, model acceptance, validator/fallback actions, deadline p95, full-run violations, hold and landing outcomes. Attribute successful fallback accurately; no AI improvement claim without evidence | 3h  | 10.1, 8.6, 9.5 | 🔄     |
| 10.3 | P0       | Browser E2E: select → assumptions → fork → pilot emergency → notice confirmation → diversion → later closure → replan → outcome/replay. Deterministic fixtures plus an opt-in live smoke check                                 | 3h  | 7.4, 8.6, 9.5  | 🔄     |

### 11. Public runtime reliability — Backend

| ID   | Priority | Task and acceptance criteria                                                                                                                                                | Est | Depends   | Status |
| ---- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --- | --------- | ------ |
| 11.1 | P0       | Session ownership for run mutations, bounded runs/inference, cancellation, expiry and cleanup. Two-user isolation and overload behavior tested                              | 4h  | 7.4       | ✅     |
| 11.2 | P0       | Incremental journal/checkpoint persistence and interrupted-run outcome. Single-worker polling ownership, rate-limit backoff, health/readiness, reconnect and restart tested | 4h  | 11.1, 7.1 | 🔄     |

### 12. Hosting and submission — All

| ID   | Priority | Task and acceptance criteria                                                                                                                                                                                         | Est | Depends          | Status |
| ---- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --- | ---------------- | ------ |
| 12.1 | P0       | Add owner-selected open-source license; inventory dataset/API/model attribution and allowed public demo/retention use; exclude secrets and sensitive data                                                            | 1h  | 7.0              | 🔄     |
| 12.2 | P0       | GCP deployment artifacts and public HTTPS release hosting UI, API and Ollama. Benchmark Gemma latency/capacity on chosen instance, bound spend and verify on another device. Requires accessible GCP project/credits | 5h  | 11.1, 11.2, 12.1 | 🔄     |
| 12.3 | P0       | Update setup/architecture/WBS and record 3–5 min deployed walkthrough of L1 then L4; rehearse Q&A and future work, verify public repo/URL and event submission details                                               | 3h  | 10.2, 10.3, 12.2 | 🔄     |

## Execution order and scope budget

1. **First vertical slice:** 7.1–7.4, 8.1 and 8.3. Select one suitable report and demonstrate an independent flight with explicit assumptions. Existing typed events can test this milestone.
2. **Runtime recovery:** 8.2 and 8.6. Inject changes while flying and verify invalid approaches are interrupted, including energy loss and site expiry.
3. **Meaningful AI:** 9.1–9.3 and 9.5. Demonstrate interpreted written notices with confirmation and checked simulated execution.
4. **Evidence and public release:** 10–12. Backend reliability and GCP preparation can proceed alongside the AI work after their prerequisites.
5. **After the required slice:** weather, retrieval expansion and aircraft-relative proximity. PX4, airline dynamics and LoRA remain separate extensions.

P0 implementation estimates total **71 person-hours** beyond this investigation, before contingency and human review. P1 adds 7 and P2 adds 5. This exceeds one person's short hackathon window. Use parallel role ownership and checkpoint working slices; do not mark the full backlog complete to fit the deadline. Re-estimate after the first fork works. Prefer a complete narrow scenario over unvalidated aircraft or weather coverage.

The event schedule supplied by the owner lists December 2 at 4 PM submission and December 3 judging. Confirm the event year/time zone, team availability and GCP access before assigning calendar commitments. Existing video and fixed-scenario results remain historical evidence until refreshed for the deployed fork.

## Critical paths

- Fork: `7.1 → 7.2/7.3 → 7.4 → M5`.
- Recovery: `7.3 → 8.1/8.3 → 8.2 → 8.6 → M6`.
- AI and evidence: `7.4/8.3 → 9.1 → 9.2 → 9.3 → 9.5 → 10.1/10.2/10.3 → M7`.
- Hosting: `7.4 → 11.1 → 11.2 → 12.2 → 12.3 → M8`; 12.1 can start immediately.

## Definition of Done (every task)

- Follows `AGENTS.md` conventions (70% OOP / 30% functional).
- Acceptance evidence covers relevant unit, integration and E2E behavior; add test catalogue rows when tests are added.
- Distinguishes observed data, derived values, simulation assumptions and unsupported conditions.
- Preserves supplied-plan selection, validator/fallback, deadlines and independent simulation timing.
- Documentation, `CHANGELOG.md` and `MEMORY.md` reflect actual implementation and limitations.
- Required formatting/checks pass; authored and reviewed PR follows the repository rubric before merge.

WBS 1.6 still needs human review. WBS 2.5 remains optional. WBS 3.6–3.7 are requested work awaiting human-reviewed labels and actual training/export evidence. WBS 6.4 is open, and 6.6 needs a release-specific refresh under 12.3. WBS 7.0–7.4 and M5 are implemented; later operational, notice, evaluation and hosting milestones remain open.

Notice interpretation (9.2) is implemented, but its semantic quality is not established by interface completion. WBS 10.1 remains open for human-reviewed held-out evidence and comparison; base Gemma is still subject to confirmation and fallback.

### Follow-up discovered during publication

| ID   | Priority | Task                                                                              | Evidence                                                   | Status |
| ---- | -------- | --------------------------------------------------------------------------------- | ---------------------------------------------------------- | ------ |
| 11.3 | P0       | Replace the vulnerable Black 24.10.0 development pin and verify formatting/checks | Black 26.10.1; GHSA-3936-cmfr-pm3m and GHSA-cg8m-r9f2-5wm2 | ✅     |
