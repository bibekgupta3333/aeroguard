# MEMORY.md — Project memory (decisions, facts, gotchas)

Running notes so any agent or teammate can pick up context. Newest first within each section.

## Current state (2026-11-28)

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
