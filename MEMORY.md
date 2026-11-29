# MEMORY.md — Project memory (decisions, facts, gotchas)

Running notes so any agent or teammate can pick up context. Newest first within each section.

## Current state (2026-11-28)

- M0 done: datasets downloaded and processed. Design pack in `docs/DESIGN.md`. WBS in `WBS.md`.
- Test suite: 65 passing, 2 expected skips (`docs/TEST_CASES.md`). Covers the data pipeline, CLI E2E, scenario contracts and the PR-body gate.
- Quality: `make check` = ruff + black + prettier + pytest. CI runs on GitHub (`bibekgupta3333/aeroguard`, **public** repo).
- PR process: 7-section template + LLM-as-judge rubric (`docs/PR_REVIEW_RUBRIC.md`). The agent self-merges on PASS.
- Next: WBS 2.1 (Aircraft model) and 4.1 (FastAPI skeleton) in parallel → M1.

## Key decisions

| Date       | Decision                                                                              | Why                                                   |
| ---------- | ------------------------------------------------------------------------------------- | ----------------------------------------------------- |
| 2026-11-28 | Python kinematic sim instead of PX4/Gazebo (PX4 is a stretch behind `MissionAdapter`) | Fits a 48 h hackathon on a laptop                     |
| 2026-11-28 | Base model **Qwen3-4B-Instruct-2507** (Apache-2.0); inference through Ollama          | Small, local, permissive licence                      |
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

- Plan/site naming convention: `recovery_X` ↔ `site_X`. The planner and validator must use the same mapping (see `plan_site()` in `tests/test_scenarios.py`).
- Tests import `prepare_data` via `pythonpath = ["scripts"]` in `pyproject.toml`; the fixtures live in `tests/conftest.py` (`mini_project`).
- NTSB ships as an Access `.mdb`. Needs `brew install mdbtools`, then `mdb-export`.
- The NTSB `Occurrences` table is empty in the current export. Use `events` + `narratives`.
- pandas `str.contains` warns on capturing groups. Use `(?:…)`.
- Disk: about 12 GB free. Delete `data/raw/ntsb/avall.mdb` (560 MB) if space is needed; the zip is kept.
- Ollama currently has only `gemma3:1b`. Run `ollama pull qwen3:4b`.

## PR gotchas

- GitHub won't let the PR author approve their own PR (same account), so the judge verdict is posted as a **comment**, not an approval.
- The repo is public, so never commit secrets or raw data.

## Open questions

- Do we have 4 people, or fewer? (WBS assumes P1–P4.)
- Is LoRA in scope for the demo, or a "future work" slide?
