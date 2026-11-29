# AGENTS.md — Rules for AI coding agents (and humans) on AeroGuard

Read this first, then `MEMORY.md` (project state), `WBS.md` (tasks) and `docs/DESIGN.md` (architecture).

## Project in one line

An on-board LLM picks a checked emergency-recovery plan for a single-pilot eVTOL when the pilot is unresponsive. A deterministic validator and fallback guard it, and a kinematic simulator flies the result on a React map. This is a **simulation research prototype**, not flight software.

## Non-negotiable safety design

1. The LLM **only chooses among supplied `plan_id`s** or defers. It never outputs controls, coordinates or new plans.
2. Every proposal goes through `Validator` → `FallbackPolicy`. Never bypass it, even in demos.
3. LLM calls are async with a **wall-clock deadline**. The sim clock never waits on inference.
4. Unknown means unknown: never treat unconfirmed site readiness as ready.

## Git & authorship

- **Author/committer: `bibekgupta3333@gmail.com` only.** Set per repo:
  `git config user.name "Bibek Gupta" && git config user.email "bibekgupta3333@gmail.com"`
- **No `Co-Authored-By` trailers** and no other authors in commits or PRs.
- Branch per WBS task: `feat/<wbs-id>-<slug>` (e.g. `feat/2.1-aircraft-model`), plus `fix/…` and `docs/…`.
- Conventional commits: `feat(sim): add kinematic aircraft model [WBS 2.1]`.
- Agents **may open and merge their own PRs** (squash merge) when the judge verdict is **PASS**.
- Every PR uses `.github/pull_request_template.md`, with 7 required sections: Introduction, Changelog, File Changelog, Architecture, Sequence Diagram, Web Diagram, Conclusion. The diagram sections need Mermaid. CI enforces this with `scripts/check_pr_body.py`.
- Every PR is reviewed with the LLM-as-judge rubric in `docs/PR_REVIEW_RUBRIC.md`: an independent judge agent plus a self-score, taking the lower score per criterion. PASS needs ≥ 80/100 with no criterion < 3. Post the verdict as a PR comment before merging.
- Never commit `data/raw/`, `data/interim/`, `.venv/`, model weights or adapters (see `.gitignore`).

## Code style: 70% OOP / 30% functional

**OOP (about 70%) for anything with identity, state, I/O or a swappable implementation:**

- Services, runners, adapters, simulators, deciders, repositories, API routers.
- Use an `ABC` (or `Protocol`) for each swappable seam: `Decider` (Rule / Ollama / LoRA), `MissionAdapter` (Sim / PX4), `DatasetProcessor`, `Retriever`.
- Inject dependencies through `__init__`; build objects in a `build_*()` factory. No globals or singletons.
- Use `@dataclass(frozen=True)` or pydantic models for value objects (`AircraftState`, `CandidatePlan`, `Proposal`).

**Functional (about 30%) for transforms and math:**

- Pure functions with no I/O and no mutation: geometry, ETA/energy calculation, prompt formatting, validation predicates, data transforms, metrics.
- Prefer comprehensions, generators, `map`/`filter` and `pandas.pipe` chains. Return new objects.
- Keep pure helpers at module level above the classes that use them, under a `# ---------- pure functions ----------` header.

Reference implementation: `scripts/prepare_data.py` (pure transforms + `DatasetProcessor` classes + `DataPipeline`).

**Frontend (React + TS):** function components and hooks (React idiom). The OOP share lives in typed service classes (`RunSocketClient`, `ApiClient`) and the Zustand store slices. Keep the logic in components pure.

## Python conventions

- Python 3.12, type hints everywhere, `from __future__ import annotations`.
- Run data scripts with `.venv/bin/python -I` (isolated mode, so downloaded data can't shadow imports).
- Tests: `pytest` (config in `pyproject.toml`). Pure functions need unit tests, classes need integration tests, and every feature needs an E2E case.
- Each test docstring starts with its TC-ID from `docs/TEST_CASES.md`. Add the row there when you add a test.
- Full-system E2E tests use a **mocked LLM** (deterministic). Live Ollama tests are marked `llm`.
- Never merge with failing tests.
- Lint with **ruff** and format Python with **black** (line length 100, config in `pyproject.toml`). Format Markdown, YAML and JSON (and the future frontend) with **prettier** (`.prettierrc.json`).
- Run `make format` before committing and `make check` before opening a PR. CI runs the same checks.

## Data rules

- AeroGround: use **source passages only** (`input` field). Never train on its generated answers (Llama 3 licence).
- NTSB/FAA: used for scenario design and statistics only. Keep investigators' hindsight out of what the simulated aircraft "knows".
- SFT labels come from the rule oracle plus human review, never from another LLM's output.
- Split train/valid **by scenario family**.

## Stack and commands

| Purpose                          | Command                                                                                           |
| -------------------------------- | ------------------------------------------------------------------------------------------------- |
| Download data                    | `scripts/download_data.sh`                                                                        |
| Process data                     | `.venv/bin/python -I scripts/prepare_data.py`                                                     |
| LLM (inference)                  | `ollama pull qwen3:4b`                                                                            |
| Lint / format / all checks       | `make lint` · `make format` · `make check`                                                        |
| Check a PR body                  | `python scripts/check_pr_body.py body.md`                                                         |
| LoRA (Mac)                       | `mlx_lm.lora --model mlx-community/Qwen3-4B-Instruct-2507-4bit --train --data data/processed/sft` |
| Install deps                     | `make install` (dev deps + prettier)                                                              |
| Tests (all / e2e / no real data) | `.venv/bin/python -m pytest` · `-m e2e` · `-m "not data"`                                         |
| Backend                          | `uvicorn backend.app:app --reload`                                                                |
| Frontend                         | `cd frontend && npm run dev`                                                                      |

## Housekeeping after every task

1. Update `CHANGELOG.md` under `[Unreleased]`.
2. Flip the task's status in `WBS.md`.
3. Record decisions, gotchas and open questions in `MEMORY.md`.
