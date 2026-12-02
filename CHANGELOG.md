# Changelog

All notable changes to AeroGuard. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: [SemVer](https://semver.org/).

## [Unreleased]

### Added

- Add a GitHub Actions GCP auto-deploy workflow (`.github/workflows/deploy.yml`) triggered after `CI` passes on `main` (or manually via `workflow_dispatch`).
- Add configurable OpenRouter.ai LLM provider support (`LLM_PROVIDER=openrouter`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`) across `OpenRouterDecider`, `NoticeInterpreter`, `RunManager`, `/api/readiness`, and production `compose.yaml` (with optional `compose.ollama.yaml` override for local Docker Ollama).
- Add a persistent research-prototype disclaimer banner across all dashboard views (`frontend/src/App.tsx`) and `TC-LLM-03` prompt-injection tests for the main decision service (`tests/decision/test_decision.py`).

### Fixed

- CI on PR #5: black/prettier formatting; TC-LLM-03 called `proposal_rationale()` with an extra argument, so `tests/decision/test_decision.py` failed to load; the OpenRouter readiness test reused TC-API-08 and is now TC-API-09.
- CI author gate is an exact-match allowlist (owner + teammate `sirishgurung112@gmail.com`), so look-alike addresses are rejected, and it runs even when the PR-section check fails.

- Add MIT source licensing and a primary-source inventory of separate third-party terms. Prepare single-VM GCP packaging with non-root UI/API, internal Ollama, Caddy TLS, persistent volumes and a print-only infrastructure plan; public deployment remains pending.

- Add a 60-case, family-separated notice benchmark with pending human review, regex/oracle references, failure-inclusive metrics and preliminary local Gemma reports. Publish limitations and model identity without claiming AI superiority.

- Add editable written-notice previews and explicit confirmation before synthetic facts can alter recovery. Protect run reads, controls, notices and WebSocket streams with session ownership and bounded admission.

- Add bounded browser-session ownership and run admission reservations for public-runtime preparation.

- Add bounded local-LLM interpretation of site notices with exact evidence spans, separate landing/charging capabilities, UTC validity windows and mandatory confirmation marking.

- Add time-valid, profile-compatible site records with separate charging capability, conservative conflict resolution and arrival forecasts. Recheck approaches every simulation tick and bound stuck decision workers independently.
- Keep interactive holds under monitoring until recovery, depletion, stop or an explicit unresolved scenario limit.

- Add conservative recovery planning allowances and expose their time/energy margins without changing the fixed-scenario defaults.

- Select a live aircraft, review explicit proxy assumptions and start an independent 1× simulated scenario with checked event-driven recovery, stop and replay. Show the observed reference separately from the simulated trajectory.

- Add immutable simulation-fork initialization with explicit eVTOL proxy assumptions, original observation provenance, aviation-unit conversions and a bounded Orlando eligibility envelope.

- Preserve traffic observation provenance and advancing source ages; add bounded server snapshots and selected-aircraft lookup beyond the map display limit with coordinated provider requests/backoff.

- Prepare the local Gemma QLoRA toolchain and pinned base checkpoint; document GPU/tokenizer checks and the held-out base diagnostic in `training/STATUS.md`.
- Add dataset/review preflight and a held-out Ollama evaluator with per-family scores, deadline handling and failure-inclusive metrics.

- Investigate the live-aircraft simulation fork and document observation contracts, scenario lifecycle, realistic emergency cases, bounded notice interpretation, evaluation and public-hosting gaps in `docs/LIVE_AIRCRAFT_PLAN.md`.
- Extend WBS with prioritized tasks 7–12, acceptance criteria, dependencies and estimates; preserve historical completion and keep proposed functionality open.

- Add an opt-in adsb.fi overlay for live traffic near Orlando, with a key-free feed and shared refresh.
- Add a standalone Live Traffic view with 10-second snapshots, nearby-report advisories, and closest-aircraft evidence.
- Export a captioned 4:20 submission video with a live walkthrough, simulated recovery cases, evaluation, and future work.

- React Mission Control with telemetry, route updates, decision and fallback status, scenario controls, batch comparison, and replay.
- 10 Hz kinematic flight simulator, plan ETA and energy estimates, mission acknowledgement, five scenario runs, and JSONL journals.
- Local `gemma3:1b` through Ollama, BM25 retrieval, six policy cards, structured proposals, independent validation, and deterministic fallback.
- FastAPI endpoints for the scenario catalogue, live control, timeline streaming, replay, batch evaluation, and incident context.
- Family-split synthetic SFT data, pending human review packet, and optional MLX/GGUF export scripts.
- Live baseline results, verification tests, and a three-minute demo runbook with slides.

- Test suite (53 tests): unit tests for pure transforms, integration tests for `DatasetProcessor` classes, CLI end-to-end tests (raw → processed, idempotency, missing-input failure), `scenarios.yaml` contract and safety-invariant checks, real-data smoke tests.
- `docs/TEST_CASES.md`: test-case catalogue with IDs (implemented and planned).
- `pyproject.toml` (pytest config, `e2e`/`data` markers), `requirements.txt`.
- `prepare_data.py --root DIR` option.

- Code quality tooling: **ruff** (lint), **black** (Python format), **prettier** (Markdown/YAML/JSON); `Makefile` targets `lint`, `format`, `test`, `check`; `requirements-dev.txt`, `package.json`.
- GitHub Actions CI: ruff, black --check, pytest, prettier --check, and a PR-body section gate.
- `.github/pull_request_template.md` with 7 required sections; `scripts/check_pr_body.py` enforces them (+ 12 tests, TC-PR-01..06).
- `docs/PR_REVIEW_RUBRIC.md`: LLM-as-judge PR review (hard gates + 7 weighted criteria, PASS ≥ 80).
- CI author gate (single author, no co-author trailers); PR-body gate re-runs on description edits.
- PR checker is fence-aware and rejects duplicates and empty Mermaid blocks (TC-PR-07..11, from judge review).
- Scenario tests are parametrized from the YAML; TC-SCN-07 respects event order.

### Changed

- Refresh all three dashboard views with a light workspace, slate navigation, teal actions, clearer status colors, and more readable decision and evaluation panels. The decision selector explains the LoRA prerequisite when the mode is unavailable.

- Persist coalesced run-journal checkpoints during execution, bound buffered messages, and recover replay up to an incomplete final record.

- Stop tracking macOS Finder metadata and ignore it throughout the project.

- Bind training to a reviewed input snapshot, record configuration/checksums/logs/completion, and verify artifact integrity before GGUF export. Human review remains pending; no custom adapter is claimed.
- Keep converter dependencies separate from MLX and exclude local training artifacts from formatting.

- Repo reformatted with black and prettier; tests read JSONL without leaking file handles (ruff SIM115).

### Fixed

- Acknowledge stop after bounded asynchronous cleanup so new runs do not race journal finalization or unreleased capacity; exclude finishing tasks from retention eviction.

- Upgrade Black to 26.10.1 for the two published development-tool advisories; rerun formatting and repository checks with the patched version.

- Clarify notice extraction with authored examples, distinguish review from uncertainty, and preserve runtime validation while simplifying wire grammar constraints.

- Keep run journals private after eviction/restart, reclaim failed admissions and interrupted evaluations, prevent initial automation after stop, and count watchdog/adapter fallback sources.

- Use standard OpenStreetMap tiles for the demo basemap so it loads without a CARTO key.

- End simulated recovery and hand back control on a pilot check-in.
- Keep headless simulation ticking during inference and derive proposal explanations from checked facts.
- Include failed runs in the evaluation denominator and count unnecessary takeovers only on execution.
- Suspend active recovery before touchdown when a battery update breaches the reserve.
- Reject oversized or excessively nested model replies through deterministic fallback.
- Enforce decision-specific reason values at parse time and keep unchecked proposal content out of live telemetry and legacy replay.
- Use a Playwright-supported Ubuntu image for Chromium CI.

- `DatasetProcessor` now creates `data/processed/` itself; using a processor outside `build_pipeline()` previously raised `FileNotFoundError`.

## [0.1.0] - 2026-11-28

### Added

- `scripts/download_data.sh`: downloads AeroGround SFT, the NTSB `avall` archive and the FAA Pilot Incapacitation registry; exports NTSB `events` and `narratives` to CSV.
- `scripts/prepare_data.py`: builds `rag_corpus.jsonl` (4,590 passages), `ntsb_emergency_cases.csv` (5,415 tagged cases) and `faa_incap_stats.json`. Uses pure transforms plus `DatasetProcessor` classes.
- `data/scenarios/scenarios.yaml`: 5 demo scenarios (S1–S5).
- `docs/DESIGN.md`: data flow, WBS, architecture, ER schema, API/system design, sequence diagram, LLM architecture, React wireframes, demo script, risks.
- `WBS.md`, `AGENTS.md`, `MEMORY.md`, `CHANGELOG.md`, `CLAUDE.md`, `.gitignore`.
