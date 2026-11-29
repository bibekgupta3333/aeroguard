# Changelog

All notable changes to AeroGuard. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: [SemVer](https://semver.org/).

## [Unreleased]
### Added
- Test suite (53 tests): unit tests for pure transforms, integration tests for `DatasetProcessor` classes, CLI end-to-end tests (raw → processed, idempotency, missing-input failure), `scenarios.yaml` contract and safety-invariant checks, real-data smoke tests.
- `docs/TEST_CASES.md`: test-case catalogue with IDs (implemented and planned).
- `pyproject.toml` (pytest config, `e2e`/`data` markers), `requirements.txt`.
- `prepare_data.py --root DIR` option.

### Fixed
- `DatasetProcessor` now creates `data/processed/` itself; using a processor outside `build_pipeline()` previously raised `FileNotFoundError`.

## [0.1.0] - 2026-11-28
### Added
- `scripts/download_data.sh`: downloads AeroGround SFT, the NTSB `avall` archive and the FAA Pilot Incapacitation registry; exports NTSB `events` and `narratives` to CSV.
- `scripts/prepare_data.py`: builds `rag_corpus.jsonl` (4,590 passages), `ntsb_emergency_cases.csv` (5,415 tagged cases) and `faa_incap_stats.json`. Uses pure transforms plus `DatasetProcessor` classes.
- `data/scenarios/scenarios.yaml`: 5 demo scenarios (S1–S5).
- `docs/DESIGN.md`: data flow, WBS, architecture, ER schema, API/system design, sequence diagram, LLM architecture, React wireframes, demo script, risks.
- `WBS.md`, `AGENTS.md`, `MEMORY.md`, `CHANGELOG.md`, `CLAUDE.md`, `.gitignore`.
