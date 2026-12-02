# MEMORY.md — Project memory (decisions, facts, gotchas)

Running notes so any agent or teammate can pick up context. Newest first within each section.

## Dashboard redesign (2026-12-02)

- WBS 5.8 gives Mission Control, Live Traffic, and Evaluation a shared light theme and responsive navigation. The flight map and timeline share a column, with telemetry and plan details in the adjacent panel on wide screens.
- Existing scenario, traffic, model, and replay contracts drive the presentation. Mission Control shows the active model reported by the run API. LoRA remains conditional on a configured fine-tuned model.
- Verified the production build, 477 Python tests (2 skipped), 34 standard Playwright tests, and the opt-in Playwright flow against the local FastAPI service. The owner requested a PR that stays open for review.

## Live workflow implementation (2026-11-30)

- Added configurable OpenRouter.ai provider support (`LLM_PROVIDER=openrouter`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `OPENROUTER_BASE_URL`) across `OpenRouterDecider`, `NoticeInterpreter`, `RunManager`, `/api/readiness`, and production `compose.yaml` (moving local `ollama` + `model-init` to `compose.ollama.yaml`), while keeping local Ollama as the default.

- Responsible AI checklist audit (2026-12-02): verified all 10 checklist items against the codebase; added a persistent research-prototype disclaimer banner in `frontend/src/App.tsx` (`.prototype-disclaimer` in `frontend/src/styles.css`) and `TC-LLM-03` in `tests/decision/test_decision.py` covering prompt injection in notices against the main decision service.

- The patched-toolchain rerun exposed a stop/capacity race: `run_end` could arrive before the journal's completion callback released the admission slot. Stop now awaits cleanup asynchronously for up to 5 s, returning 202 while still stopping if necessary; a 200 stop acknowledgement means cleanup finished. Retention pruning also excludes finishing tasks. This fixes the race without sleeping in the regression test.

- GitHub publication reported two existing high-severity Black alerts in the pinned development dependency. Requirements now target Black 26.10.1, covering GHSA-3936-cmfr-pm3m and GHSA-cg8m-r9f2-5wm2. Both current npm audits report zero vulnerabilities. WBS 11.3 records the verified tooling update; the patched formatter leaves all 68 Python files unchanged.
- PR #4 is open with the seven required sections. The independent scoped re-review is PASS 91/100; GitHub CI remains the final PR gate. All commits use the owner identity without co-author trailers.
- The latest Mac backend and built dashboard run at http://127.0.0.1:8000 with local Ollama readiness 200. Temporary Docker verification services have been stopped; named verification volumes are retained. No public deployment occurred.

- Full isolated Compose verification succeeded: model pull/init, run volume initialization, health/readiness/UI over local-CA HTTPS, Secure session cookies, real WSS, owner replay 200/foreign replay 404 and named-volume persistence across backend recreation. No host CA was installed. CPU-only inference recorded 0 accepted proposals and 1 deadline within a 12 s observation before stop; GCP hardware performance is not established. The verification stack is temporary and its volumes are retained for inspection.
- Final scoped independent code review PASS 91/100 after fixing persisted privacy markers, initial stop behavior, watchdog/adapter metrics, unused sessions and interrupted-run retention. Local full checks: 471 Python passed/2 skipped; 33 Playwright passed; production build passed. Cloud/public release and human review gates remain open.

- Hosting/license preparation adds MIT source licensing, third-party/data/model/provider notices, an image excluding raw data/weights/secrets, Compose with internal Ollama/Caddy and persistent volumes, and a print-only GCP plan. No GCP resources were created; gcloud/project/domain access are absent. License inventory explicitly leaves provider public-hosting/retention and Gemma hosted-service obligations unresolved.
- Local Docker build and standalone container smoke pass: UI/health/readiness, owner cookie, rules start/stop, UID 10001 and journal write. Initial image digest/evidence are in `docs/DEPLOY_GCP.md`; full isolated Compose verification is being performed separately. Cloud/public TLS/WSS readiness is not implied.

- WBS 10.1 preparation has 60 deterministic authored-template cases across 10 disjoint development/evaluation families. All human review fields remain pending. The harness scores a deliberately simple regex baseline, a label-reading reference oracle and optional Gemma interpretation on identical inputs; no operational flight advantage is inferred.
- Preliminary model evidence: the original prompt accepted no extracted facts across all 60 cases. Revised prompt was developed on development fixtures; the later 30-case evaluation group has 3 exact fact matches out of 11 expected (10 predicted), while regex matches 9/11 (12 predicted). These are unreviewed strict span/date matches and do not support an AI superiority claim. Both reports disclose denominators, failures and runtime/source identity. Training is still blocked on human SFT review.
- WBS 10.2/10.3 remain in progress: source-specific execution metrics and separate browser/API/runtime tests exist, but reviewed semantic/downstream paired evidence and the complete release-specific walkthrough remain open.

- Prompt debugging: removing wire regex patterns alone did not change the observed no-fact responses. Clearer instructions plus authored examples improved a small development probe; runtime site/span/date/confirmation bounds remain intact. A later held-out-group evaluation is recorded separately. No custom weights or validated AI advantage are claimed.

- WBS 9.1/9.3/11.1 integrated: fork-only written notices have preview and explicit, editable human confirmation APIs/UI. Confirmed facts alone enter the site ledger; charging never implies landing readiness. Source spans, UTC windows and synthetic provenance are retained. Confirmation time defines received simulation chronology; original external reported UTC remains provenance. Manual event buttons and confirmed notice updates have equal operator authority so later closures win.
- All run mutation, live reads and WebSocket paths require the owning browser session. New journals persist `access_scope=session`, including fixed scenarios, so eviction/restart cannot accidentally make them public. Only explicitly allowlisted legacy fixtures lacking privacy markers can be public. Private replay after restart fails closed until durable owner identities are implemented.
- API/eval admission reserves slots before awaited construction, releases failures/cancellation and reclaims unused unreturned sessions. Interrupted evaluations are prunable; only the latest 32 completed/error runners remain in memory. Watchdog and adapter fallback contributions are now counted explicitly, and stop before initial trigger performs no automation.
- Frontend notice/fork tests: 33 Playwright cases and production build passed before final integration checks. API regressions cover preview authority, source edits, expiry, foreign ownership, capacity release, failed sessions and eviction privacy.

- WBS 11.2 partially implemented: one background journal writer coalesces checkpoints at 10 messages/1 simulation second, serializes new records off the event loop and atomically publishes durable batches. Close joins the same writer. Memory is capped at 20,000 messages; replay tolerates only an incomplete final record and still filters unchecked legacy proposals. Durable owner identity after restart and disk retention/quota remain open.

- Session service prepared for WBS 11.1: random HttpOnly SameSite=Strict browser cookies, owner-only run access, bounded session/ownership retention and atomic reservations before awaited construction. Default limits are 8 active globally and 2 per session; completion frees capacity and retains ownership for replay. API integration and its tests follow in the confirmation-workflow commit.

- WBS 9.2 implemented: local Gemma receives untrusted written notices and returns bounded site/capability/status proposals with exact source spans and UTC windows. Interpretation has a wall deadline, body/field bounds and safe errors; malformed IDs, spans, dates and injections grant no execution authority. Semantic entailment still needs human preview/correction/confirmation and benchmark review.

- WBS 8.3/8.6/9.5 implemented: time-valid, profile-compatible synthetic landing records, independent charging capabilities, authority/conflict reduction and read-only arrival forecasts; expiry and known future closures disqualify a plan before arrival. Every flight tick rechecks active approaches. Interactive holding continues with 5 s reviews to the 800 s scenario budget and ends unresolved when no option exists; depletion and explicit stop remain distinct.
- A runner wall-clock guard cancels stuck decisions at 3 s independently of the decider. Changed facts coalesce at the next tick, invalidate obsolete work and revalidate before adapter execution. Legacy manual events retain synthetic validity through the fixed scenario budget. Corridor geometry beyond the Orlando envelope remains open in 8.2.
- Real-feed smoke succeeded: 17 reports, one eligible, server initialized a rules-mode simulated copy at the observed position and accepted stop. No real aircraft commands were sent. A dedicated local verification backend was started on 127.0.0.1:8010.

- WBS 8.1 adds opt-in conservative planning buffers: 15 s turn allowance, 20 s landing allowance and 30 s hold allowance, charged at the same 200 kW draw as the kinematic simulator. Candidate records expose direct airtime and margin. Existing fixed scenarios retain their original default estimates. Bank-limited turn dynamics and phase-specific power are still open; these buffers do not establish aircraft fidelity.

- WBS 7.2/7.4 implemented: selection/review in Live Traffic calls `POST /api/scenario-forks`, creates an independent 1× run and displays real reference versus simulated trajectory. Freshness is revalidated server-side. Synthetic state and fictional sites are visible. Stop wakes paused runs, cancels pending inference, writes a terminal result and supports replay.
- The fork API and deterministic mocked-model rerun pass: B is selected, B closes during runtime, C is selected through the same validator/adapter, and the fork lands at C. Global catalogue and original observations remain unchanged. Fork runs have no benchmark expected label and mark `benchmark_applicable=false`; interactive holds continue to the simulation limit instead of ending after 45 seconds.
- Frontend verification for the fork slice: production build and 22 Playwright cases pass. Human notice interpretation and stronger public-runtime controls are the next layer; no real aircraft controls are connected.

- WBS 7.3 implemented as frozen observation/profile/assumption/initialization records, unit conversions and a deterministic initializer. Eligible snapshots must be confirmed airborne, no older than 15 seconds, within 35 NM of Orlando, at most 3000 barometric feet and 150 knots. Generic proxy acceptance is explicit; synthetic altitude, speed and energy remain distinct from observed quantities. 51 initializer tests pass.

- WBS 7.1 implemented: server-issued observation snapshots retain timestamps, age including cache time, aircraft identity/type and explicit aviation units. Selected-ID lookup retains access beyond the nearest 20 reports, with shared request spacing/backoff and Retry-After.
- Snapshot-to-aircraft resolution rejects forged/expired pairs and observations older than 15 seconds. Repeated source reports cannot gain freshness through HTTP success. Public track availability and profile eligibility remain variable.
- Existing traffic response fields remain compatible; cached observation age now advances as required. New deterministic observation tests and the updated legacy cache assertions pass.
- Earlier investigation, training preparation and Finder metadata cleanup are committed in separate groups using the sole owner identity. Human training-label review remains pending.

## Fine-tuning preparation (2026-11-29)

- Final checks: `make check` passes (175 passed, 2 skipped). Independent review led to full split/review/base/adapter fingerprints, strict JSON comparisons and completion checks. All actual human review statuses remain pending.

- User requested completed fine-tuning. Prepared MLX environment, downloaded pinned MLX Gemma 3 1B 4-bit conversion, loaded on GPU, and checked all 300 examples fit (382–730 tokens). Converter environment is separate because its Transformers requirement differs from MLX. Versions and commands are in `training/README.md` and `training/STATUS.md`.
- Human review remains pending for all 60 entries. An asynchronous question asked whether review already happened. Do not invent approvals: AGENTS.md requires oracle plus human review. The new training preflight enforces sample coverage, attribution, exact label binding and family separation before weights are updated.
- Training script snapshots inputs, checks context, logs training/checkpoints and writes a hash-bound completion manifest only on success. Export rejects partial/changed artifacts. Actual adapter training, fusion/import and trained comparison remain incomplete under WBS 1.6, 3.6, 3.7 and 3.9; tooling/base diagnostic is 3.8.
- Base Ollama diagnostic on all 75 held-out examples with raw JSON formatting produced 75 invalid proposals, no deadlines/HTTP errors, median 1480 ms/p95 1641 ms. Inspected responses echoed input and exhausted 200 tokens. This is separate from the guarded runtime's restricted output schema and successful fallback outcomes; do not claim tuning improved anything yet.
- Local evidence is ignored under `training/artifacts/`. A failed MLX test-loss attempt required an adapter path; no MLX loss result was obtained or claimed.

## Investigation update (2026-11-29)

- Audited baseline `90188b3` for the requested live-aircraft simulation workflow. Findings and proposed contracts, architecture, realistic cases and evaluation are in `docs/LIVE_AIRCRAFT_PLAN.md`; WBS 7–12 track implementation. This task changes planning documents only.
- Live Traffic and Mission Control currently remain independent. The next milestone selects a fresh observed track and creates an independent simulated copy with explicitly accepted generic eVTOL assumptions. Energy, pilot state and site readiness are synthetic inputs; tracked airline dynamics are unsupported.
- New priorities: observation age/units, immutable fork initialization, compatible time-valid sites, periodic plan checks, ongoing hold outcomes, bounded notice interpretation with confirmation, held-out AI contribution evaluation, session isolation/persistence and public GCP hosting/license.
- Baseline verification: 145 tests passed, 2 skipped. Existing S1–S5 outcomes do not establish an AI advantage; separate model and fallback credit. Human SFT review remains pending.
- Planning estimates exceed one person's short delivery window; WBS separates required scope from later realism work. Confirm actual team availability, GCP project/credits and event schedule before calendar commitments.

## Current state (2026-11-28)

- The 4:20 submission MP4 and SRT are in `submission/` with the `-Full` suffix. The 1:33 preview is also available. The video uses original local dashboard footage and Video Studio's local render and caption tools.
- The demo runs through FastAPI, WebSocket telemetry, and the React Mission Control and Evaluation views. Local Ollama uses the installed `gemma3:1b`.
- Rules and Gemma completed S1–S5. Both modes matched all five planned outcomes, with four landings and a hold with squawk 7700. Use the recorded benchmark for accepted proposal counts and fallback resolutions. Headless simulation continues advancing while proposals are pending. A correct simulated outcome can include fallback, so the report also counts accepted proposals.
- The generated dataset contains 225 training and 75 validation rows across disjoint families. All 300 labels replay against the deterministic rule policy. The 60-row packet is ready for human review under WBS 1.6.
- GitHub CI checks Python, frontend, formatting, PR body, and commit identity. The PR judge rubric gates the merge.

## Key decisions

| Date       | Decision                                                                              | Why                                                   |
| ---------- | ------------------------------------------------------------------------------------- | ----------------------------------------------------- |
| 2026-11-28 | Python kinematic sim instead of PX4/Gazebo (PX4 is a stretch behind `MissionAdapter`) | Fits a 48 h hackathon on a laptop                     |
| 2026-11-28 | Base model **Gemma 3 1B** via local Ollama                                            | Uses the model installed on the demo laptop           |
| 2026-11-28 | Fine-tune with **MLX LoRA**, not TRL/CUDA                                             | Dev machine is an Apple M4 Pro with 24 GB and no CUDA |
| 2026-11-28 | We **adapt** an LLM (RAG + optional LoRA); we do **not** train one from scratch       | Cost and time; honest pitch framing                   |
| 2026-11-28 | LLM picks a plan_id or defers; validator + fallback have final say                    | Safety: model can't invent plans or facts             |
| 2026-11-28 | Code style 70% OOP / 30% functional                                                   | Team convention (see `AGENTS.md`)                     |
| 2026-11-28 | Commits authored only by bibekgupta3333@gmail.com; agents may merge their own PRs     | Owner instruction                                     |

## Dataset facts

- AeroGround `train.jsonl`: 6,366 rows; domains: regulations 4,429 · mixed 997 · powerplant 571 · aerodynamics 369. After dedup: **4,590** passages.
- NTSB `avall.mdb`: 31,453 events, 28,671 narratives. Tagged: forced_landing 4,562 · diversion 573 · pilot_incapacitation 258 · comms_loss 22.
- FAA incapacitation: 1,134 cases; 581 "In Route"; 304 diversions; 483 incapacitation vs 642 impairment.

## Gotchas

- The live traffic overlay is off by default. The key-free adsb.fi feed shares 10-second snapshots across tabs. The Live Traffic page evaluates observed reports within 5 NM of a fixed Orlando reference point and remains separate from simulation and replay.

- CARTO raster tiles now watermark unauthenticated requests. Mission Control uses standard OpenStreetMap tiles and retains flight overlays when tiles fail.

- Plan/site naming convention: `recovery_X` ↔ `site_X`. The planner and validator must use the same mapping (see `plan_site()` in `tests/test_scenarios.py`).
- Tests import `prepare_data` via `pythonpath = ["scripts"]` in `pyproject.toml`; the fixtures live in `tests/conftest.py` (`mini_project`).
- NTSB ships as an Access `.mdb`. Needs `brew install mdbtools`, then `mdb-export`.
- The NTSB `Occurrences` table is empty in the current export. Use `events` + `narratives`.
- pandas `str.contains` warns on capturing groups. Use `(?:…)`.
- Disk: about 12 GB free. Delete `data/raw/ntsb/avall.mdb` (560 MB) if space is needed; the zip is kept.
- If the local model is missing, run `ollama pull gemma3:1b`. Optional adapter inference uses `AEROGUARD_LORA_MODEL`.

## PR gotchas

- GitHub won't let the PR author approve their own PR (same account), so the judge verdict is posted as a **comment**, not an approval.
- The repo is public, so never commit secrets or raw data.

## Open questions

- Do we have 4 people, or fewer? (WBS assumes P1–P4.)
- Complete the human label review and full timed presenter rehearsal. Optional MLX training needs an accessible Gemma 3 1B IT checkpoint.
