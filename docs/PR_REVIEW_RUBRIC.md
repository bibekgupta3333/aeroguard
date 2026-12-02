# PR Review: Judge Rubric

AeroGuard PRs are reviewed with an **LLM-as-judge** technique: an independent judge scores the PR against a fixed rubric, with evidence for each score. A deterministic gate then decides merge or block. The author's own opinion never decides the outcome.

## Process

```mermaid
flowchart LR
    A["Author opens PR (template)"] --> G1{"Hard gates: CI green, 7 sections, author email"}
    G1 -->|"fail"| X["Blocked: fix and push"]
    G1 -->|"pass"| J1["Judge A: independent agent, sees diff + rubric only"]
    G1 -->|"pass"| J2["Judge B: author agent self-score"]
    J1 --> R["Reconcile: per criterion take the LOWER score; diff > 1 needs a written resolution"]
    J2 --> R
    R --> D{"Weighted score >= 80 and no criterion < 3?"}
    D -->|"yes"| M["Post verdict comment, squash merge"]
    D -->|"no"| X
```

1. **Hard gates (binary, automated):** CI green (ruff, black, prettier, pytest); all 7 PR sections present (`scripts/check_pr_body.py`); every commit authored and committed by an allowlisted address (`bibekgupta3333@gmail.com`, `sirishgurung112@gmail.com`) with no co-author trailers.
2. **Independent judge:** a fresh agent with no author context receives the diff, this rubric and `AGENTS.md`. It must cite `file:line` evidence for every score below 5. It is told to look for problems, not to confirm the PR.
3. **Self-score:** the author agent scores with the same rubric.
4. **Reconcile:** take the lower score for each criterion. Any gap greater than 1 point gets a one-line resolution in the verdict.
5. **Verdict:** posted as a PR comment using the template below. Merge only on PASS.

## Criteria (1–5 each, weighted to 100)

| #   | Criterion                                            | Weight | 5 =                                                                          | 3 =                                | 1 =                              |
| --- | ---------------------------------------------------- | ------ | ---------------------------------------------------------------------------- | ---------------------------------- | -------------------------------- |
| C1  | Correctness                                          | 25     | No defects found; edge cases handled                                         | Minor defect, no impact on outputs | Wrong outputs or crash           |
| C2  | Tests                                                | 20     | New behaviour covered at unit + integration + E2E; TC-IDs in `TEST_CASES.md` | Happy path only                    | No tests                         |
| C3  | Safety invariants                                    | 15     | `AGENTS.md` safety rules upheld or strengthened                              | Not touched                        | Weakened (e.g. validator bypass) |
| C4  | Code style (70% OOP / 30% functional, typed, linted) | 10     | Clear class seams + pure helpers                                             | Mixed                              | Ad-hoc scripts, globals          |
| C5  | Documentation & PR completeness                      | 15     | All 7 sections substantive; CHANGELOG/WBS/MEMORY updated                     | Sections present but thin          | Missing                          |
| C6  | Tooling / reproducibility                            | 10     | One command reproduces lint, tests and data                                  | Manual steps documented            | Can't reproduce                  |
| C7  | Scope discipline                                     | 5      | Only what the WBS task needs                                                 | Small unrelated changes            | Large unrelated changes          |

**Score** = Σ(score × weight) / 5. **PASS** if score ≥ 80 **and** no criterion < 3 **and** all hard gates pass.

## Verdict template

```markdown
### ⚖️ Judge Verdict: PASS | BLOCK (score NN/100)

| Criterion           | Judge A | Self | Final | Evidence |
| ------------------- | ------- | ---- | ----- | -------- |
| C1 Correctness (25) |         |      |       |          |
| ...                 |         |      |       |          |

Hard gates: CI ✅ · Sections ✅ · Author ✅
Findings (must-fix / nice-to-have): ...
Decision: merge / block
```
