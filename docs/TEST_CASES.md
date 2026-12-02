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

## 4. Simulator, decision, and runtime verification

### Simulator and planner (WBS 2.x)

| ID        | Case                                              | Expected                                                  | Status |
| --------- | ------------------------------------------------- | --------------------------------------------------------- | ------ |
| TC-SIM-01 | Straight cruise for 10 s at 60 m/s                | ≈600 m travelled ± 1%                                     | ✅     |
| TC-SIM-02 | Battery drains over time                          | Monotonic decrease; never < 0                             | ✅     |
| TC-SIM-03 | Event injected at sim t=45 with clock at 2× speed | Fires at sim 45 s, not wall-clock 45 s                    | ⬜     |
| TC-SIM-04 | Same seed, same decisions                         | Identical trajectory                                      | ✅     |
| TC-PLN-01 | ETA and energy for each site                      | Matches the haversine/energy formula                      | ✅     |
| TC-PLN-02 | Site beyond energy reach                          | `reachable=false`                                         | ✅     |
| TC-ADP-01 | Adapter acknowledges a mission                    | Returns ack; runner logs `plan_active` only after the ack | ✅     |

### Decision layer (WBS 3.x)

| ID        | Case                                                 | Expected                                              | Status |
| --------- | ---------------------------------------------------- | ----------------------------------------------------- | ------ |
| TC-VAL-01 | Malformed JSON                                       | Rejected → fallback                                   | ✅     |
| TC-VAL-02 | `plan_id` not among the candidates                   | Rejected                                              | ✅     |
| TC-VAL-03 | Stale `state_version` (more than 2 behind)           | Rejected                                              | ✅     |
| TC-VAL-04 | Plan ends below the battery reserve                  | Rejected                                              | ✅     |
| TC-VAL-05 | Site readiness unknown                               | Rejected                                              | ✅     |
| TC-VAL-06 | Cited evidence id doesn't exist                      | Rejected                                              | ✅     |
| TC-VAL-07 | Valid proposal                                       | Accepted                                              | ✅     |
| TC-FB-01  | Fallback picks the nearest confirmed, reachable site | Correct site                                          | ✅     |
| TC-FB-02  | No confirmed, reachable site                         | Loiter in the safe pattern                            | ✅     |
| TC-LLM-01 | Ollama slower than the 3 s deadline                  | Returns a timeout; sim keeps ticking                  | ✅     |
| TC-LLM-02 | Ollama not running                                   | Graceful error → fallback                             | ✅     |
| TC-LLM-03 | Prompt injection in notice against decision service  | Injection stays user data; Validator/Fallback block   | ✅     |
| TC-LLM-04 | OpenRouterDecider structured-JSON & error handling   | Validates proposals, strips fences, falls back on 5xx | ✅     |
| TC-RET-01 | Query "pilot incapacitated"                          | Relevant IDs and their source text appear in context  | ✅     |
| TC-RUL-01 | `RuleDecider` on S1–S5                               | Matches `expected` in scenarios.yaml                  | ✅     |

### Live runner, API, and evaluation

| ID        | Case                                                 | Expected                                                                                                                           |
| --------- | ---------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| TC-RUN-01 | Rules baseline across S1–S5                          | Four landings and one hold. S4 switches from B to C. S3 continues without a diversion.                                             |
| TC-RUN-02 | Fixed B selector in S1                               | Validator rejects the early request, then accepts B after its readiness notice.                                                    |
| TC-RUN-03 | Decision task waits while sim runs                   | Live telemetry keeps ticking and the task is canceled at shutdown.                                                                 |
| TC-API-01 | Scenario catalogue, live stream, control, and replay | Scenario metadata, telemetry, and journal replay agree.                                                                            |
| TC-API-02 | Headless evaluation, input validation, and restart   | All five cases run and completed journals resolve after restart.                                                                   |
| TC-RUN-04 | Pilot check-in after diversion or loiter             | Hand back with ATC available or lost. Resume the nominal route or hold for a closed destination.                                   |
| TC-RUN-05 | Delayed invalid headless proposal                    | Sim time advances, replay and live output omit rejected proposal content, and rejected proposals count as zero executed takeovers. |
| TC-API-03 | Failed batch rows                                    | Failures stay in the attempted count and correct-decision denominator.                                                             |
| TC-RUN-06 | Battery drops on the final tick before touchdown     | The watchdog suspends the reserve-invalid recovery before the next tick.                                                           |
| TC-API-04 | Replay of a legacy journal                           | Unchecked proposal text and IDs stay out of replay. Validation and other events remain available.                                  |
| TC-RUN-07 | Deeply nested model output                           | The validator rejects it and fallback completes S1, including the terminal journal message.                                        |
| TC-E2E-12 | Mocked Ollama output and site closure                | An accepted choice is rejected on recheck after closure and fallback selects another eligible site.                                |
| TC-API-05 | Empty or malformed adsb.fi snapshot                  | Distinguish a valid empty snapshot from an invalid response.                                                                       |
| TC-API-06 | Live traffic request and snapshot                    | Use the key-free Orlando radius endpoint, normalize the response, and share a snapshot for 10 seconds.                             |
| TC-API-07 | Provider access or availability errors               | Back off and clear aircraft from the overlay response.                                                                             |
| TC-API-09 | OpenRouter readiness check                           | Returns 503 when `OPENROUTER_API_KEY` is missing and 200 when configured, without outbound calls.                                  |
| FE-05     | Live traffic overlay                                 | No fetch until enabled. Render the separate traffic marker and clear it when disabled.                                             |
| TC-API-08 | Live advisory and marker limit                       | Evaluate every usable report, count nearby aircraft, and keep the closest aircraft visible.                                        |
| FE-06     | Standalone Live Traffic view                         | Refresh the advisory, update live markers, clear them on failure, and make no simulation requests.                                 |

The browser suite exercises stream rendering, timeline controls, fallback attribution, evaluation, and replay. The optional live backend smoke test is described in the [frontend guide](../frontend/README.md).

The live [Gemma benchmark](../runs/eval_gemma3_1b.json) is separate from CI. The [training checks](../training/README.md) cover reproducibility, all 300 oracle labels, and the human review sample.

## Training preflight and held-out evaluation

| ID             | Acceptance evidence                                                                                              | Implementation                           |
| -------------- | ---------------------------------------------------------------------------------------------------------------- | ---------------------------------------- |
| TC-SFT-04      | Pending human reviews fail closed with an audit report                                                           | `tests/training/test_preflight.py`       |
| TC-SFT-05      | Approved sample binds exact labels and disjoint families                                                         | `tests/training/test_preflight.py`       |
| TC-SFT-06      | Missing identity/date, rejected labels and coverage gaps prevent training                                        | `tests/training/test_preflight.py`       |
| TC-SFT-07      | Launcher checks review before model access or output creation                                                    | `tests/training/test_preflight.py`       |
| TC-SFT-08      | Export refuses incomplete training artifacts                                                                     | `tests/training/test_preflight.py`       |
| TC-SFT-09      | Export rejects changed adapters, incomplete manifests and unapproved dataset audits before conversion            | `tests/training/test_preflight.py`       |
| TC-SFT-10      | Reviewer-bound full split hashes catch unsampled changes and exact JSON comparisons distinguish booleans/numbers | `tests/training/test_preflight.py`       |
| TC-SFT-11      | Reject duplicate JSON keys and nonfinite constants                                                               | `tests/training/test_preflight.py`       |
| TC-SFT-EVAL-01 | All held-out rows replay without answer leakage or candidate-schema steering                                     | `tests/training/test_evaluate_ollama.py` |
| TC-SFT-EVAL-02 | Score answer equality separately from version/citation validity                                                  | `tests/training/test_evaluate_ollama.py` |
| TC-SFT-EVAL-03 | Wrong answers and failures stay in family denominators                                                           | `tests/training/test_evaluate_ollama.py` |
| TC-SFT-EVAL-04 | Wall deadline cancels HTTP; transport/format failures are scored                                                 | `tests/training/test_evaluate_ollama.py` |
| TC-SFT-EVAL-05 | Median/p95 include failed attempts                                                                               | `tests/training/test_evaluate_ollama.py` |
| TC-SFT-EVAL-06 | CLI explicit output, limit and overwrite protection                                                              | `tests/training/test_evaluate_ollama.py` |
| TC-SFT-EVAL-07 | Reject invalid CLI limits and deadlines                                                                          | `tests/training/test_evaluate_ollama.py` |
| TC-SFT-EVAL-08 | Invalid/empty validation dataset fails explicitly                                                                | `tests/training/test_evaluate_ollama.py` |

## Live observation snapshots (WBS 7.1)

| ID        | Acceptance evidence                                                      | Implementation                                                                                           |
| --------- | ------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------- |
| TC-OBS-01 | source offset and cache elapsed time both count toward freshness.        | `tests/api/test_observations.py::test_source_time_cache_age_and_units`                                   |
| TC-OBS-02 | repeated provider timestamps remain stale after a successful HTTP fetch. | `tests/api/test_observations.py::test_provider_snapshot_duplicates_never_reset_age`                      |
| TC-OBS-03 | missing source time uses a labeled receive-time assumption once.         | `tests/api/test_observations.py::test_missing_provider_time_is_explicit_and_duplicates_are_conservative` |
| TC-OBS-04 | advancing snapshot time with increasing seen_pos preserves source age.   | `tests/api/test_observations.py::test_new_snapshot_with_unchanged_position_time_is_not_fresh`            |
| TC-OBS-05 | ground, unknown and zero barometric altitude remain distinguishable.     | `tests/api/test_observations.py::test_unknown_and_ground_are_distinct`                                   |
| TC-OBS-06 | invalid identity, bounds and nonfinite fields never enter the cache.     | `tests/api/test_observations.py::test_malformed_reports_are_rejected`                                    |
| TC-OBS-07 | normalize case, collapse duplicate identity and retain non-ICAO flags.   | `tests/api/test_observations.py::test_normalized_duplicates_and_non_icao_ids`                            |
| TC-OBS-08 | resolve only a known snapshot/aircraft pair inside bounded retention.    | `tests/api/test_observations.py::test_unknown_snapshot_id_pair_and_expiry`                               |
| TC-OBS-09 | the record count bound evicts the oldest snapshot before its TTL.        | `tests/api/test_observations.py::test_snapshot_count_bound`                                              |
| TC-OBS-10 | all radius reports remain selectable beyond the nearest 20 markers.      | `tests/api/test_observations.py::test_selected_lookup_and_observation_survive_display_cap`               |
| TC-OBS-11 | selected-ID requests serialize with radius requests and are reused.      | `tests/api/test_observations.py::test_selected_id_request_uses_shared_lock_spacing_and_cache`            |
| TC-OBS-12 | Retry-After overrides the 60-second shared provider failure backoff.     | `tests/api/test_observations.py::test_retry_after_blocks_both_request_types`                             |
| TC-OBS-13 | failures without Retry-After suppress all requests for 60 seconds.       | `tests/api/test_observations.py::test_failure_default_backoff`                                           |
| TC-OBS-14 | malformed IDs never reach upstream; unknown IDs use a bounded cache.     | `tests/api/test_observations.py::test_selected_unknown_and_invalid_id_do_not_repeat_requests`            |
| TC-OBS-15 | corrupt provider timestamps cannot silently assume current freshness.    | `tests/api/test_observations.py::test_invalid_provider_timestamp_fails_closed`                           |
| TC-OBS-16 | HTTP selection exposes metadata and a readable stale rejection.          | `tests/api/test_observations.py::test_selected_route_and_stale_reason`                                   |
| TC-OBS-17 | observation value objects require aware timestamps and resist mutation.  | `tests/api/test_observations.py::test_observation_model_rejects_naive_time_and_is_immutable`             |
| TC-OBS-18 | out-of-order snapshots preserve the oldest known source time.            | `tests/api/test_observations.py::test_older_snapshot_and_old_source_report_cannot_gain_freshness`        |
| TC-OBS-19 | a selected track leaving the feed is fetched under the same limiter.     | `tests/api/test_observations.py::test_selected_disappearing_from_radius_is_refetched_by_id`              |
| TC-OBS-20 | malformed or short retry instructions cannot bypass failure backoff.     | `tests/api/test_observations.py::test_invalid_retry_after_keeps_minimum_backoff`                         |
| TC-OBS-21 | a future-derived observation never enters the selectable cache.          | `tests/api/test_observations.py::test_future_source_time_is_rejected`                                    |
| TC-OBS-22 | an unrelated provider ID never resolves as the requested aircraft.       | `tests/api/test_observations.py::test_selected_response_must_match_requested_identity`                   |
| TC-OBS-23 | two known IDs remain bound to their own server-issued snapshots.         | `tests/api/test_observations.py::test_snapshot_cannot_resolve_aircraft_from_another_snapshot`            |

## Simulation initialization (WBS 7.3)

| ID         | Acceptance evidence                                                      | Implementation                                                                |
| ---------- | ------------------------------------------------------------------------ | ----------------------------------------------------------------------------- |
| TC-FORK-01 | Convert aviation units and approximate ground-track heading explicitly.  | `tests/test_initialization.py::test_conversions`                              |
| TC-FORK-02 | Accept the inclusive 15-second boundary without consulting a clock.      | `tests/test_initialization.py::test_freshness_boundary`                       |
| TC-FORK-03 | Reject unsupported, unknown, ground, or incomplete observations.         | `tests/test_initialization.py::test_ineligible_observations`                  |
| TC-FORK-04 | Reject bad numbers, wrong datum, and inconsistent observation timelines. | `tests/test_initialization.py::test_invalid_snapshot`                         |
| TC-FORK-05 | Require acceptance and bounded explicit synthetic inputs.                | `tests/test_initialization.py::test_invalid_assumptions`                      |
| TC-FORK-06 | Preserve observations while deterministically selecting proxy state.     | `tests/test_initialization.py::test_proxy_state_provenance_and_determinism`   |
| TC-FORK-07 | Include numeric boundaries and the S5 synthetic low-energy state.        | `tests/test_initialization.py::test_inclusive_envelope_and_assumption_bounds` |
| TC-FORK-08 | Prevent profile widening and normalize aware timestamps to UTC.          | `tests/test_initialization.py::test_fixed_profile_and_utc_normalization`      |
| TC-FORK-09 | Enforce the 35 NM radial envelope for origin and destination.            | `tests/test_initialization.py::test_radial_envelope`                          |
| TC-FORK-10 | Reject malformed mission coordinates before constructing a state.        | `tests/test_initialization.py::test_invalid_destination`                      |

## Selected aircraft fork (WBS 7.2, 7.4)

| ID             | Acceptance evidence                                                                                                          | Implementation                     |
| -------------- | ---------------------------------------------------------------------------------------------------------------------------- | ---------------------------------- |
| TC-FORK-API-01 | Fresh observation → fork → WebSocket → event injection → paused stop → replay                                                | `tests/api/test_forks.py`          |
| TC-FORK-API-02 | Reject forged snapshots, unknown aircraft, supplied coordinates and unavailable modes                                        | `tests/api/test_forks.py`          |
| TC-FORK-RUN-01 | Mock LLM selects B, then a runtime closure forces checked recovery to C without changing the observation or shared catalogue | `tests/runner/test_fork_runner.py` |
| FE-07          | Marker selection, explicit assumptions review, independent flight, injection and stop controls                               | `frontend/tests/forks.spec.ts`     |
| FE-08          | Selected aircraft remains accessible beyond the display cap                                                                  | `frontend/tests/forks.spec.ts`     |
| FE-09          | Reject stale, incomplete, unsupported and ground observations                                                                | `frontend/tests/forks.spec.ts`     |
| FE-10          | Review expires while browser waits                                                                                           | `frontend/tests/forks.spec.ts`     |
| FE-11          | Selected lookup errors and explicit refresh recovery                                                                         | `frontend/tests/forks.spec.ts`     |
| FE-12          | Rejected fork requires another review                                                                                        | `frontend/tests/forks.spec.ts`     |
| FE-13          | Only configured model modes can start                                                                                        | `frontend/tests/forks.spec.ts`     |
| FE-14          | Tuple routes, source metadata and legacy fixtures remain compatible                                                          | `frontend/tests/forks.spec.ts`     |

| TC-FORK-RUN-02 | Stop cannot be undone by a racing pause | `tests/runner/test_fork_runner.py` |
| TC-FORK-API-03 | Snapshot expiring during awaited construction is rejected and unregistered | `tests/api/test_forks.py` |

## Recovery planning allowances (WBS 8.1)

| ID              | Acceptance evidence                                                  | Implementation                                                                                                     |
| --------------- | -------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| TC-PLN-ALLOW-01 | default timing and energy retain the constant-draw baseline.         | `tests/planner/test_profile_allowances.py::test_default_planning_is_unchanged_and_allowances_are_opt_in`           |
| TC-PLN-ALLOW-02 | opt-in buffers add 65 seconds at the shared simulator draw.          | `tests/planner/test_profile_allowances.py::test_reviewed_allowances_add_every_component_to_time_and_energy`        |
| TC-PLN-ALLOW-03 | no allowance component can be omitted from the energy budget.        | `tests/planner/test_profile_allowances.py::test_each_allowance_component_is_charged`                               |
| TC-PLN-ALLOW-04 | guarded reserve qualifies exactly; a shortfall is rejected.          | `tests/planner/test_profile_allowances.py::test_allowances_flip_reserve_eligibility_and_keep_exact_boundary`       |
| TC-PLN-ALLOW-05 | a margin-induced reserve shortfall invokes the existing hold policy. | `tests/planner/test_profile_allowances.py::test_low_energy_uses_existing_fallback_without_assuming_site_readiness` |
| TC-PLN-ALLOW-06 | allowance times must be finite numeric values at least zero.         | `tests/planner/test_profile_allowances.py::test_allowances_reject_invalid_values`                                  |
| TC-PLN-ALLOW-07 | reviewed buffers cannot mutate or sum to infinity.                   | `tests/planner/test_profile_allowances.py::test_allowances_are_frozen_and_reject_overflowing_total`                |
| TC-PLN-ALLOW-08 | physical speed and capacity must remain finite and positive.         | `tests/planner/test_profile_allowances.py::test_physical_performance_rejects_zero_negative_and_nonfinite`          |
| TC-PLN-ALLOW-09 | actual constant-draw flight fits inside the conservative budget.     | `tests/planner/test_profile_allowances.py::test_actual_simulation_time_and_energy_stay_below_guarded_estimate`     |
| TC-PLN-ALLOW-10 | margins cannot make a depleted or terminal aircraft eligible.        | `tests/planner/test_profile_allowances.py::test_depleted_and_terminal_states_remain_ineligible_with_allowances`    |

## Time-valid site facts and runtime guards (WBS 8.3, 8.6, 9.5)

| ID             | Acceptance evidence                                                                       | Implementation                                                                                       |
| -------------- | ----------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| TC-SITE-01     | Unknown is the default and returned maps cannot mutate run facts.                         | `tests/runner/test_site_status.py::test_default_unknown_and_isolation`                               |
| TC-SITE-02     | Use inclusive effect/exclusive expiry and version time transitions.                       | `tests/runner/test_site_status.py::test_validity_and_expiry_revisions`                               |
| TC-SITE-03     | Charging or unconfirmed availability cannot establish landing readiness.                  | `tests/runner/test_site_status.py::test_confirmation_and_capability`                                 |
| TC-SITE-04     | Only allowlisted sites and compatible landing capabilities contribute.                    | `tests/runner/test_site_status.py::test_profile_and_allowlist`                                       |
| TC-SITE-05     | An out-of-order old closure cannot replace a newer readiness report.                      | `tests/runner/test_site_status.py::test_newest_report_and_arrival_order`                             |
| TC-SITE-06     | Higher authority dominates recency and equal-time conflict closes.                        | `tests/runner/test_site_status.py::test_authority_and_conservative_ties`                             |
| TC-SITE-07     | Expiring a closure never resurrects an older ready confirmation.                          | `tests/runner/test_site_status.py::test_expiry_cannot_auto_reopen`                                   |
| TC-SITE-08     | Neither future reports nor future effects establish current readiness.                    | `tests/runner/test_site_status.py::test_future_report_and_effect`                                    |
| TC-SITE-09     | Updates are idempotent, records immutable and evidence auditable.                         | `tests/runner/test_site_status.py::test_immutable_history_and_evidence_provenance`                   |
| TC-SITE-10     | Reject invalid status, time windows, ranks and synthetic mislabeling.                     | `tests/runner/test_site_status.py::test_invalid_records`                                             |
| TC-SITE-11     | Query time is explicit, finite and nonnegative.                                           | `tests/runner/test_site_status.py::test_invalid_query_time`                                          |
| TC-SITE-12     | Replay is deterministic and one site's facts cannot affect another.                       | `tests/runner/test_site_status.py::test_replay_and_independent_sites`                                |
| TC-SITE-13     | Arrival forecasts respect known future closures without importing hindsight.              | `tests/runner/test_site_status.py::test_projection_uses_only_known_reports_without_revision_changes` |
| TC-FORK-RUN-03 | A landing window must cover estimated arrival; expired windows never authorize a recovery | `tests/runner/test_fork_runner.py`                                                                   |
| TC-FORK-RUN-04 | A stuck decider is cancelled by the runner wall-clock guard while telemetry advances      | `tests/runner/test_fork_runner.py`                                                                   |

## Bounded written-notice interpretation (WBS 9.2)

| ID           | Acceptance evidence                                                        | Implementation                                                                            |
| ------------ | -------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| TC-NOTICE-01 | HTTP extraction preserves separate capabilities, negation and times.       | `tests/decision/test_notices.py::test_provenance_dates_charging_and_landing`              |
| TC-NOTICE-02 | Any unsupported fact discards the entire proposed batch.                   | `tests/decision/test_notices.py::test_rejects_unsupported_facts_atomically`               |
| TC-NOTICE-03 | Dates must be valid aware ISO timestamps, never epoch coercions.           | `tests/decision/test_notices.py::test_datetime_lexical_validation`                        |
| TC-NOTICE-04 | Malformed, duplicate, extra or excessive output fails closed.              | `tests/decision/test_notices.py::test_rejects_malformed_and_unbounded_output`             |
| TC-NOTICE-05 | Uncertainty cannot assert availability or relay model instructions.        | `tests/decision/test_notices.py::test_uncertainty_requires_safe_clarification`            |
| TC-NOTICE-14 | Mocked ambiguous negation abstains without inventing readiness.            | `tests/decision/test_notices.py::test_not_closed_does_not_prove_ready`                    |
| TC-NOTICE-06 | Injection remains user data; even a matching quote grants no authority.    | `tests/decision/test_notices.py::test_injection_has_no_authority`                         |
| TC-NOTICE-07 | Wall deadline cancels delayed inference while independent ticks run.       | `tests/decision/test_notices.py::test_deadline_cancels_transport_and_leaves_loop_running` |
| TC-NOTICE-08 | Obsolete parent work can cancel inference without swallowing cancellation. | `tests/decision/test_notices.py::test_caller_cancellation_propagates`                     |
| TC-NOTICE-09 | Model/HTTP failures return no facts and never expose diagnostics.          | `tests/decision/test_notices.py::test_model_errors_are_safe`                              |
| TC-NOTICE-10 | Inputs and nested preview values are immutable and bounded.                | `tests/decision/test_notices.py::test_frozen_models_and_input_bounds`                     |
| TC-NOTICE-11 | Missing allowed sites abstains; naive scenario time is rejected.           | `tests/decision/test_notices.py::test_empty_sites_and_invalid_context_do_not_call_model`  |
| TC-NOTICE-12 | Eight facts and past/future windows survive for the parent time reducer.   | `tests/decision/test_notices.py::test_bounded_batch_and_historical_dates_are_retained`    |
| TC-NOTICE-13 | Invalid deadlines cannot disable the wall-clock bound.                     | `tests/decision/test_notices.py::test_deadline_configuration`                             |

## Session admission and ownership service (WBS 11.1)

| ID            | Acceptance evidence                                                      | Implementation                                                                                |
| ------------- | ------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------- |
| TC-SESSION-01 | owners read their runs; foreign and unowned runs fail identically.       | `tests/api/test_sessions.py::test_two_owners_and_generic_denials`                             |
| TC-SESSION-02 | issue protected random cookies; only known cookies resume sessions.      | `tests/api/test_sessions.py::test_cookie_issuance_and_forgery`                                |
| TC-SESSION-03 | reserve before await prevents global and per-session oversubscription.   | `tests/api/test_sessions.py::test_pending_and_active_share_both_limits`                       |
| TC-SESSION-04 | finally releases a slot after actual async cancellation or failure.      | `tests/api/test_sessions.py::test_cancellation_and_creation_error_release`                    |
| TC-SESSION-05 | completion frees capacity once but preserves owner-only replay.          | `tests/api/test_sessions.py::test_completion_retains_ownership_and_frees_capacity`            |
| TC-SESSION-06 | expire idle owners at the boundary, pin work, refresh on completion.     | `tests/api/test_sessions.py::test_expiration_is_idle_and_mutations_cannot_refresh_unknown`    |
| TC-SESSION-07 | cap sessions, reject overload, and reclaim idle sessions without growth. | `tests/api/test_sessions.py::test_session_table_is_bounded_and_expired_entries_are_reclaimed` |
| TC-SESSION-08 | bound all ownership slots and evict only oldest completed records.       | `tests/api/test_sessions.py::test_retention_is_bounded_and_never_evicts_pending_or_active`    |
| TC-SESSION-09 | released/claimed reservations and duplicate run IDs cannot steal slots.  | `tests/api/test_sessions.py::test_reservation_cannot_be_reused_or_steal_an_existing_run`      |
| TC-SESSION-10 | reject configurations that disable capacity or idle expiry.              | `tests/api/test_sessions.py::test_invalid_limits`                                             |

## Incremental run journals (WBS 11.2)

| ID           | Acceptance evidence                                                      | Implementation                                                                                                    |
| ------------ | ------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------- |
| TC-JOURNAL01 | checkpoints survive interruption before close or run_end.                | `tests/runner/test_journal_persistence.py::test_open_journal_is_readable_at_both_checkpoint_thresholds`           |
| TC-JOURNAL02 | close joins the writer and appends each completion record exactly once.  | `tests/runner/test_journal_persistence.py::test_close_flushes_once_without_duplicates`                            |
| TC-JOURNAL03 | retain complete records when the final JSON/UTF-8 record is interrupted. | `tests/runner/test_journal_persistence.py::test_read_tolerates_only_truncated_final_record`                       |
| TC-JOURNAL04 | a missing newline does not excuse a corrupt complete final record.       | `tests/runner/test_journal_persistence.py::test_read_rejects_malformed_unterminated_final_record`                 |
| TC-JOURNAL05 | emit outside an event loop performs no I/O; close lazily flushes.        | `tests/runner/test_journal_persistence.py::test_synchronous_emit_and_empty_close`                                 |
| TC-JOURNAL06 | a blocked disk worker cannot block telemetry, emit or the heartbeat.     | `tests/runner/test_journal_persistence.py::test_slow_disk_keeps_heartbeat_and_stream_live`                        |
| TC-JOURNAL07 | subscribers drain queued records, wake on close and terminate.           | `tests/runner/test_journal_persistence.py::test_stream_drains_and_wakes_on_close`                                 |
| TC-JOURNAL08 | bounded memory rejects overflow without silently dropping replay data.   | `tests/runner/test_journal_persistence.py::test_overflow_fails_deterministically_and_preserves_existing_messages` |
| TC-JOURNAL09 | failed checkpoints preserve previous records and surface at close.       | `tests/runner/test_journal_persistence.py::test_writer_errors_surface_on_close_without_unhandled_tasks`           |
| TC-JOURNAL10 | cancellation never races a second writer or invents run_end.             | `tests/runner/test_journal_persistence.py::test_cancelled_close_rejoins_single_writer`                            |
| TC-JOURNAL11 | replay still filters unchecked proposals, including old journals.        | `tests/runner/test_journal_persistence.py::test_read_preserves_legacy_proposal_filter_and_final_valid_json`       |

## Confirmed notices and protected run workflow (WBS 9.1, 9.3, 11.1)

| ID                   | Acceptance evidence                                                                | Implementation                                                                                |
| -------------------- | ---------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| TC-NOTICE-API-01     | Model preview cannot set readiness until explicit operator confirmation.           | `tests/api/test_notice_workflow.py::test_interpretation_has_no_authority_before_confirmation` |
| TC-NOTICE-API-02     | Reject forged sites, unsupported evidence, bad dates and truthy consent.           | `tests/api/test_notice_workflow.py::test_confirmation_rejects_unsupported_edits`              |
| TC-SESSION-API-01    | Session ownership protects run data, control, notice preview and WebSocket.        | `tests/api/test_notice_workflow.py::test_other_session_cannot_read_mutate_or_stream_run`      |
| TC-NOTICE-API-03     | A later operator closure overrides an earlier confirmed readiness notice.          | `tests/api/test_notice_workflow.py::test_manual_closure_can_supersede_confirmed_notice`       |
| TC-SESSION-API-02    | Bound concurrent runs before construction and release slots on completion.         | `tests/api/test_notice_workflow.py::test_run_admission_limits_are_shared_and_release_on_stop` |
| TC-SESSION-API-03    | Failed admissions reclaim unreturned session cookies and preserve capacity.        | `tests/api/test_notice_workflow.py::test_failed_creation_does_not_exhaust_cookie_sessions`    |
| TC-SESSION-API-04    | Persist privacy scope so eviction and restart never make runs public.              | `tests/api/test_notice_workflow.py::test_eviction_does_not_make_owned_fixed_scenario_public`  |
| TC-EVAL-LIFECYCLE-01 | Cancelled evaluations retain at most the completed-run memory limit.               | `tests/eval/test_eval_lifecycle.py::test_cancelled_evaluations_are_prunable`                  |
| TC-SITE-14           | Conflicting record IDs reject a full batch without partial status/revision changes | `tests/runner/test_site_status.py`                                                            |
| FE-NOTICE-01         | Charging extraction is preview-only until explicit confirmation                    | `frontend/tests/notices.spec.ts`                                                              |
| FE-NOTICE-02         | Failed extraction permits bounded evidence/date corrections                        | `frontend/tests/notices.spec.ts`                                                              |
| FE-NOTICE-03         | Changed source clears old preview and approval; eight-fact cap                     | `frontend/tests/notices.spec.ts`                                                              |
| FE-NOTICE-04         | HTTP failures require renewed explicit confirmation                                | `frontend/tests/notices.spec.ts`                                                              |
| FE-NOTICE-05         | Ending a run cancels stale preview work                                            | `frontend/tests/notices.spec.ts`                                                              |
| FE-NOTICE-06         | Editing during a pending preview discards its late result                          | `frontend/tests/notices.spec.ts`                                                              |
| FE-NOTICE-07         | Ordinary runs have no notice editor                                                | `frontend/tests/notices.spec.ts`                                                              |
| FE-NOTICE-08         | Exact source spans and timezone-aware UTC normalization                            | `frontend/tests/notices.spec.ts`                                                              |
| FE-NOTICE-09         | Unresolved/depleted outcomes explain that no landing occurred                      | `frontend/tests/notices.spec.ts`                                                              |
| FE-NOTICE-10         | Arrival availability is distinct from physical reachability                        | `frontend/tests/notices.spec.ts`                                                              |

| TC-NOTICE-15 | Wire grammar keeps enum/length bounds while runtime enforces nonblank fields | `tests/decision/test_notices.py` |
| TC-NOTICE-16 | Authored examples require whole evidence sentences and explicit clarification behavior | `tests/decision/test_notices.py` |
| TC-NOTICE-17 | OpenRouter notice interpreter uses chat completions and preserves span checks | `tests/decision/test_notices.py` |

## Preliminary notice benchmark (WBS 10.1)

| ID                | Acceptance evidence                                                              | Implementation                                                                                             |
| ----------------- | -------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| TC-NOTICE-EVAL-01 | Exactly 60 template labels, all pending, with no model generation.               | `tests/eval/test_notice_benchmark.py::test_fixture_artifact_is_deterministic_and_unreviewed`               |
| TC-NOTICE-EVAL-02 | Development and evaluation have no family, ID or raw-text overlap.               | `tests/eval/test_notice_benchmark.py::test_whole_families_and_wording_are_separated`                       |
| TC-NOTICE-EVAL-03 | Landing, charging, closures and expired/future readiness stay distinct.          | `tests/eval/test_notice_benchmark.py::test_operational_expectations_do_not_auto_confirm`                   |
| TC-NOTICE-EVAL-04 | Baseline recognizes only its documented literal clauses on raw text.             | `tests/eval/test_notice_benchmark.py::test_simple_regex_baseline_is_label_independent`                     |
| TC-NOTICE-EVAL-05 | Full harness compares the same 60 inputs and preserves every denominator.        | `tests/eval/test_notice_benchmark.py::test_injected_oracle_and_baseline_receive_identical_inputs`          |
| TC-NOTICE-EVAL-06 | Identity, capability, status, times and exact spans all affect matches.          | `tests/eval/test_notice_benchmark.py::test_every_fact_field_participates_in_matching`                      |
| TC-NOTICE-EVAL-07 | Duplicated ready facts cannot inflate recall or precision.                       | `tests/eval/test_notice_benchmark.py::test_duplicate_predictions_are_penalized`                            |
| TC-NOTICE-EVAL-08 | Exceptions/timeouts count as failed cases and false negatives, never vanish.     | `tests/eval/test_notice_benchmark.py::test_failures_deadlines_and_unsupported_readiness_keep_denominators` |
| TC-NOTICE-EVAL-09 | Returned deadlines and missing clarification remain visible on empty labels.     | `tests/eval/test_notice_benchmark.py::test_model_reported_deadline_and_clarification_denominators`         |
| TC-NOTICE-EVAL-10 | Limited runs disclose selection and total input counts; empty metrics are null.  | `tests/eval/test_notice_benchmark.py::test_group_limit_and_empty_selection`                                |
| TC-NOTICE-EVAL-11 | Prep fixtures cannot represent approved reviews, duplicate IDs or leaked splits. | `tests/eval/test_notice_benchmark.py::test_artifact_rejects_fake_reviews_or_split_leakage`                 |
| TC-NOTICE-EVAL-12 | CLI is offline by default, limits cases and refuses every overwrite.             | `tests/eval/test_notice_benchmark.py::test_cli_offline_preserves_existing_artifacts`                       |
| TC-NOTICE-EVAL-13 | Parent cancellation cancels in-flight extraction and propagates.                 | `tests/eval/test_notice_benchmark.py::test_parent_cancellation_is_not_converted_to_failure`                |
| TC-NOTICE-EVAL-14 | The unchanged NoticeInterpreter plugs into the harness over mocked HTTP.         | `tests/eval/test_notice_benchmark.py::test_existing_notice_interpreter_with_mocked_http`                   |

## Dashboard navigation and model availability

| ID    | Acceptance evidence                                                                                                              | Implementation                   |
| ----- | -------------------------------------------------------------------------------------------------------------------------------- | -------------------------------- |
| FE-25 | Keyboard navigation across the three views at phone and desktop widths. LoRA remains disabled and its prerequisite is announced. | `frontend/tests/mission.spec.ts` |
