# AeroGuard — Test Cases

Run all: `.venv/bin/python -m pytest` · E2E only: `-m e2e` · skip real-data smoke: `-m "not data"`

Status: ✅ implemented and passing · ⬜ planned (component not built yet). Every implemented case names its pytest function; each test docstring starts with its TC-ID.

## Test pyramid

```mermaid
flowchart TB
    E2E["E2E: CLI pipeline today; full scenario runs S1-S5 later"]
    INT["Integration: DatasetProcessor classes, API + WebSocket, runner + sim"]
    UNIT["Unit: pure functions (transforms, geometry, energy, validator predicates)"]
    SCN["Data contracts: scenarios.yaml consistency + real-data smoke"]
    E2E --> INT --> UNIT
    SCN -.-> INT
```

## 1. Data pipeline — implemented

| ID         | Level       | Case                                                                    | Expected                                                                                   | Test                                                                 | Status |
| ---------- | ----------- | ----------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ | -------------------------------------------------------------------- | ------ |
| TC-DATA-01 | Unit        | Combine NTSB narrative parts when some are missing                      | NaN → "", result stripped                                                                  | `test_pure_transforms::test_combine_narrative_handles_missing_parts` | ✅     |
| TC-DATA-02 | Unit        | Category keyword rules (8 phrasings, including the "diverse" near-miss) | Correct category set per phrase                                                            | `test_tag_categories_keyword_rules`                                  | ✅     |
| TC-DATA-03 | Unit        | `tag_categories` purity                                                 | Input frame unchanged                                                                      | `test_tag_categories_does_not_mutate_input`                          | ✅     |
| TC-DATA-04 | Unit        | Snippet whitespace collapse + truncation                                | `"a bxxxxxxx"`                                                                             | `test_make_snippet_collapses_whitespace_and_truncates`               | ✅     |
| TC-DATA-05 | Unit        | Value counts, optional top-N                                            | Ordered dict, N items                                                                      | `test_value_counts_dict_top_n`                                       | ✅     |
| TC-DATA-06 | Unit        | Citation from leading `[..]`, else fallback                             | 3 parametrized cases                                                                       | `test_extract_source`                                                | ✅     |
| TC-DATA-07 | Unit        | Passage dedup drops short, missing and duplicate entries                | Only 2 unique long passages kept                                                           | `test_dedupe_passages_filters_short_missing_and_duplicates`          | ✅     |
| TC-DATA-08 | Unit        | Corpus ids are sequential `P00000…`; source resolved                    | ids and sources match                                                                      | `test_to_corpus_rows_assigns_sequential_ids`                         | ✅     |
| TC-DATA-10 | Integration | `NtsbCaseExtractor` on a mini project                                   | incap 2 · diversion 1 · forced 1 · comms 1; event columns joined; raw text columns dropped | `test_processors::test_ntsb_extractor_tags_and_joins`                | ✅     |
| TC-DATA-11 | Integration | `FaaStatsBuilder`                                                       | n=4, In Route 2, diversion 2/2                                                             | `test_faa_stats_builder`                                             | ✅     |
| TC-DATA-12 | Integration | `RagCorpusBuilder`                                                      | 2 passages; citation fallback; exact schema                                                | `test_rag_corpus_builder`                                            | ✅     |
| TC-DATA-13 | Integration | `build_pipeline` wiring                                                 | Runs ntsb → faa → rag                                                                      | `test_pipeline_runs_all_processors_in_order`                         | ✅     |
| TC-DATA-14 | Integration | New `DatasetProcessor` subclass plugs in (open/closed)                  | Summary returned                                                                           | `test_pipeline_accepts_any_processor_subclass`                       | ✅     |
| TC-DATA-20 | Smoke       | Real RAG corpus                                                         | 4,000–6,366 unique ids                                                                     | `test_real_data::test_real_rag_corpus`                               | ✅     |
| TC-DATA-21 | Smoke       | Real NTSB cases                                                         | All 4 categories; incap ≥ 100                                                              | `test_real_ntsb_cases_cover_all_categories`                          | ✅     |
| TC-DATA-22 | Smoke       | Real FAA stats                                                          | 1,134 cases; top phase "In Route"                                                          | `test_real_faa_stats`                                                | ✅     |

## 2. End-to-end — implemented

| ID        | Case                       | Steps                                                                  | Expected                                                    | Test                                           | Status |
| --------- | -------------------------- | ---------------------------------------------------------------------- | ----------------------------------------------------------- | ---------------------------------------------- | ------ |
| TC-E2E-01 | Raw → processed via CLI    | Build mini raw tree → `python -I scripts/prepare_data.py --root <tmp>` | Exit 0; 3 non-empty outputs; summary on stdout; no warnings | `test_e2e_pipeline::test_cli_raw_to_processed` | ✅     |
| TC-E2E-02 | Idempotent rerun           | Run the CLI twice                                                      | Byte-identical outputs                                      | `test_cli_is_idempotent`                       | ✅     |
| TC-E2E-03 | Missing input fails loudly | Run on an empty dir                                                    | Non-zero exit, `FileNotFoundError`                          | `test_cli_fails_loudly_on_missing_input`       | ✅     |

## 3. Scenario contracts — implemented

| ID        | Case                                                                   | Expected                                                                     | Test                                                         | Status |
| --------- | ---------------------------------------------------------------------- | ---------------------------------------------------------------------------- | ------------------------------------------------------------ | ------ |
| TC-SCN-01 | Top-level structure                                                    | sites, aircraft, scenarios present; valid lat/lon; 0 < reserve < 100         | `test_scenarios::test_top_level_structure`                   | ✅     |
| TC-SCN-02 | Unique ids and seeds                                                   | No duplicates                                                                | `test_ids_and_seeds_unique`                                  | ✅     |
| TC-SCN-03 | Events valid and time-ordered (per S1–S5)                              | Known types; sites exist; site events carry a notice id                      | `test_events_valid_and_time_ordered`                         | ✅     |
| TC-SCN-04 | Notice ids unique per scenario                                         | No ambiguous evidence                                                        | `test_notice_ids_unique_within_scenario`                     | ✅     |
| TC-SCN-05 | Expected decision well-formed                                          | `SELECT_PLAN` → `recovery_<X>` with `site_<X>` existing; others name no plan | `test_expected_decision_well_formed`                         | ✅     |
| TC-SCN-06 | **Safety:** chosen site was last reported ready                        | Never select an unknown or closed site                                       | `test_selected_site_is_confirmed_ready_and_not_closed_after` | ✅     |
| TC-SCN-07 | **Safety:** takeover only if the pilot's _last_ status is unresponsive | ATC loss alone → no takeover                                                 | `test_takeover_only_when_pilot_unresponsive`                 | ✅     |

## 3b. PR gate — implemented

| ID       | Case                                             | Expected                                         | Test                                                      | Status |
| -------- | ------------------------------------------------ | ------------------------------------------------ | --------------------------------------------------------- | ------ |
| TC-PR-01 | Complete PR body                                 | No problems                                      | `test_check_pr_body::test_complete_body_passes`           | ✅     |
| TC-PR-02 | Each of the 7 sections missing (parametrized)    | Reported by name                                 | `test_each_missing_section_is_reported`                   | ✅     |
| TC-PR-03 | Unedited template (comments + empty table)       | All 7 reported empty                             | `test_template_comments_and_empty_table_count_as_empty`   | ✅     |
| TC-PR-04 | Diagram section without Mermaid                  | "needs a mermaid diagram"                        | `test_diagram_sections_require_mermaid`                   | ✅     |
| TC-PR-05 | Case-insensitive headings; empty-table detection | Parsed correctly                                 | `test_split_sections_case_insensitive_and_is_substantive` | ✅     |
| TC-PR-06 | CLI exit codes (E2E)                             | 0 valid / 1 invalid                              | `test_cli_exit_codes`                                     | ✅     |
| TC-PR-07 | `## ` inside a code fence                        | Ignored (no false fail)                          | `test_heading_inside_code_fence_is_ignored`               | ✅     |
| TC-PR-08 | All headings hidden in one fence                 | Rejected (no false pass)                         | `test_headings_hidden_in_one_fence_do_not_pass`           | ✅     |
| TC-PR-09 | Duplicate heading                                | "duplicate section"                              | `test_duplicate_heading_is_rejected`                      | ✅     |
| TC-PR-10 | Empty / inline / tilde mermaid                   | Empty and inline rejected; `~~~mermaid` accepted | `test_mermaid_fence_must_be_real_and_non_empty`           | ✅     |
| TC-PR-11 | `## Changelog ##`                                | Accepted                                         | `test_trailing_hashes_in_heading_allowed`                 | ✅     |

## 4. Planned — add with each WBS task

### Simulator and planner (WBS 2.x)

| ID        | Case                                              | Expected                                                  | Status |
| --------- | ------------------------------------------------- | --------------------------------------------------------- | ------ |
| TC-SIM-01 | Straight cruise for 10 s at 60 m/s                | ≈600 m travelled ± 1%                                     | ⬜     |
| TC-SIM-02 | Battery drains over time                          | Monotonic decrease; never < 0                             | ⬜     |
| TC-SIM-03 | Event injected at sim t=45 with clock at 2× speed | Fires at sim 45 s, not wall-clock 45 s                    | ⬜     |
| TC-SIM-04 | Same seed, same decisions                         | Identical trajectory                                      | ⬜     |
| TC-PLN-01 | ETA and energy for each site                      | Matches the haversine/energy formula                      | ⬜     |
| TC-PLN-02 | Site beyond energy reach                          | `reachable=false`                                         | ⬜     |
| TC-ADP-01 | Adapter acknowledges a mission                    | Returns ack; runner logs `plan_active` only after the ack | ⬜     |

### Decision layer (WBS 3.x)

| ID        | Case                                                 | Expected                                                 | Status |
| --------- | ---------------------------------------------------- | -------------------------------------------------------- | ------ |
| TC-VAL-01 | Malformed JSON                                       | Rejected → fallback                                      | ⬜     |
| TC-VAL-02 | `plan_id` not among the candidates                   | Rejected                                                 | ⬜     |
| TC-VAL-03 | Stale `state_version` (more than 2 behind)           | Rejected                                                 | ⬜     |
| TC-VAL-04 | Plan ends below the battery reserve                  | Rejected                                                 | ⬜     |
| TC-VAL-05 | Site readiness unknown                               | Rejected                                                 | ⬜     |
| TC-VAL-06 | Cited evidence id doesn't exist                      | Rejected                                                 | ⬜     |
| TC-VAL-07 | Valid proposal                                       | Accepted                                                 | ⬜     |
| TC-FB-01  | Fallback picks the nearest confirmed, reachable site | Correct site                                             | ⬜     |
| TC-FB-02  | No confirmed, reachable site                         | Loiter in the safe pattern                               | ⬜     |
| TC-LLM-01 | Ollama slower than the 3 s deadline                  | Returns a timeout; sim keeps ticking                     | ⬜     |
| TC-LLM-02 | Ollama not running                                   | Graceful error → fallback                                | ⬜     |
| TC-RET-01 | Query "pilot incapacitated"                          | Top-4 retrieved passages are non-empty and tagged P1..P4 | ⬜     |
| TC-RUL-01 | `RuleDecider` on S1–S5                               | Matches `expected` in scenarios.yaml                     | ⬜     |

### API and full-system E2E (WBS 4.x, 6.x)

| ID        | Case                                           | Expected                                                                                      | Status |
| --------- | ---------------------------------------------- | --------------------------------------------------------------------------------------------- | ------ |
| TC-API-01 | `GET /api/scenarios`                           | 5 scenarios                                                                                   | ⬜     |
| TC-API-02 | `POST /api/runs` with an unknown scenario      | 404                                                                                           | ⬜     |
| TC-WS-01  | WebSocket stream for S1                        | Message order: state… event… decision_request → proposal → validation → plan_active → run_end | ⬜     |
| TC-E2E-10 | S1 with `mode=rules`                           | Lands at site_B                                                                               | ⬜     |
| TC-E2E-11 | S1–S5 with a mocked LLM returning `expected`   | All land safely; decisions match                                                              | ⬜     |
| TC-E2E-12 | S2 with a mocked LLM that picks unknown site C | Validator rejects; fallback used; safe landing                                                | ⬜     |
| TC-E2E-13 | S3 with any mode                               | No takeover; route unchanged                                                                  | ⬜     |
| TC-E2E-14 | S4 mid-flight closure                          | Re-plan to site_C                                                                             | ⬜     |
| TC-E2E-15 | Live Ollama S1 (manual / `-m llm`)             | Decision `recovery_B` within 3 s                                                              | ⬜     |
| TC-UI-01  | Mission Control renders S1 run                 | Aircraft moves; AI card shows decision + validator badge                                      | ⬜     |

**Rule:** full-system E2E tests use a **mocked LLM** so CI is deterministic. Live-model runs are marked `llm` and run by hand.
