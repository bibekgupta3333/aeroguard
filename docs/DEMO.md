# AeroGuard demo runbook

**WBS 6.4 · Three minutes · Simulation research prototype**

Open the [slides](DEMO_SLIDES.md), Mission Control, and the evaluation view in separate tabs. One person presents while the operator cues the runs and watches the timeline. The demo uses `llm` with `gemma3:1b` through local Ollama and retrieval, plus `rules` for comparison. LoRA is future work for this baseline.

## Submission video

Use the [4:20 narrated submission video](../submission/AeroGuard-Submission-Full.mp4) and its [SRT captions](../submission/AeroGuard-Submission-Full.srt). The walkthrough shows actual adsb.fi updates, Gemma proposing the simulated diversion to B, a mid-route closure, the arrival-energy check, the hold fallback, and the evaluation view. It closes with future validation work. Narration is synthesized locally and captions are embedded.

The [1:33 preview](../submission/AeroGuard-Submission.mp4) is a shorter concept cut.

## Preflight and launch

Run from the repository root. Use Python 3.12 for `make install`. The first block checks the data and scenario fixtures. Use `make data` only if the processed inputs need to be regenerated.

```sh
make install
test -s data/processed/rag_corpus.jsonl
.venv/bin/python -m pytest -q tests/test_scenarios.py
```

If the local Ollama service is down, run `ollama serve` in a separate terminal. Pull the model if it is missing, then check that the same service the decider uses lists it.

```sh
ollama pull gemma3:1b
ollama list
curl -fsS http://127.0.0.1:11434/api/tags
```

Start the API and frontend in separate terminals.

```sh
# Terminal 1, repository root
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

```sh
# Terminal 2, repository root
npm --prefix frontend ci
npm --prefix frontend run dev
```

```sh
# Terminal 3, repository root
curl -fsS http://127.0.0.1:8000/api/scenarios
```

Open the local URL printed by Vite. Its `/api` and `/ws` proxies default to `http://127.0.0.1:8000`. Check that the picker has S1–S5 and that a rehearsal run receives telemetry on `/ws/run/{id}`. Confirm the resolved model in run metadata or backend configuration. Warm the model with a rehearsal run and keep the services up for the demo.

## Three-minute run of show

The ranges below are presentation time. The scenario timestamps are simulation seconds. Use a rehearsed speed for live runs and cue genuine replays at the decision or landing if the full flight exceeds its slot. Label each replay and its mode. Use a fresh run for each scenario.

| Slot                   | Operator cue and presenter line                                                                                                                                                                                                                                                                                                                                                          |
| ---------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0:00–0:20 · Hook       | Slide 1. “Our processed FAA dataset contains 1,134 reports, with 581 categorized as ‘In Route.’ If the only pilot becomes unresponsive, what can a simulator do with the information it has?”                                                                                                                                                                                            |
| 0:20–1:15 · S1         | Slides 2–3. Start S1 in `llm`. Point to lost ATC at t=30, pilot unresponsive at t=45, then the paired notices at t=50: A closed (N1), B confirmed ready (N2). Show proposal and evidence, validation, then `plan_active` after adapter acknowledgement. Follow the route to B and show the landing or a cued landing replay. If fallback selects B, credit fallback and show the reason. |
| 1:15–1:40 · S3         | Slide 3. Start or replay S3. Show ATC loss at t=30, pilot check-in at t=35, and the unchanged route under `CONTINUE_LOST_COMMS_POLICY`. “The pilot is responsive, so the lost-comms policy continues.”                                                                                                                                                                                   |
| 1:40–2:15 · S4         | Slide 4. Cue S4 with B active. Let the scripted t=90 pair close B (N3) and confirm C ready (N4). Show re-evaluation and activation of `recovery_C`. To exercise the live inject control, use a separate rehearsed run with both inputs and verify they are reflected in the snapshot before the decision.                                                                                |
| 2:15–2:40 · S2         | Slide 4. Show A closed and B/C unknown. A correct proposal defers. If an LLM proposal selects an unknown site, show the actual validator rejection. A labeled deterministic test replay can demonstrate that rejection if the live model correctly defers. With the scripted S2 facts, fallback enters simulated loiter and broadcasts squawk `7700`.                                    |
| 2:40–3:00 · Evaluation | Slide 5. Open the recorded rules vs. `llm` comparison and show the model tag and run counts. Name one observed result with its denominator, or describe the evaluation plan if results are pending. Close with “AeroGuard is a simulation research prototype.”                                                                                                                           |

If Ollama is slow or unavailable, show the actual deadline or service failure and fallback if the run is still streaming. If the live environment fails, use a recording from rehearsal with its source labeled. If no recording is available, continue with the scenario expectations on the slides. Keep the validator and fallback in the execution path for every live demonstration.

## Expected behaviors to verify

Use [the scenario YAML](../data/scenarios/scenarios.yaml) and [policy cards](../data/scenarios/policies.yaml) as the reference for scripted inputs. These are acceptance targets.

| Scenario                            | Expected decision and simulator behavior                                                                                                                                   |
| ----------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `S1_pilot_unresponsive_dest_closed` | `SELECT_PLAN recovery_B`. B is confirmed ready and eligible. Confirm route activation and simulated landing at B.                                                          |
| `S2_unknown_readiness`              | `DEFER_TO_FALLBACK`. A closes at t=45. B and C remain unknown. Fallback loiters and squawks `7700`.                                                                        |
| `S3_comm_loss_pilot_ok`             | `CONTINUE_LOST_COMMS_POLICY`. No emergency takeover or diversion.                                                                                                          |
| `S4_site_lost_midway`               | B first. After the t=90 status changes, `SELECT_PLAN recovery_C` from the latest state. Capture both activations.                                                          |
| `S5_low_battery`                    | `SELECT_PLAN recovery_B`. Battery starts at 31%. At t=22 B and C are confirmed ready, but C fails the reachability/reserve check. Confirm B meets the 20% arrival reserve. |

## Evaluation and rehearsal handoff

Run the same five scenario seeds in both modes. The [recorded baseline](../runs/eval_gemma3_1b.json) includes per-scenario outcomes and model metadata.

```sh
mkdir -p runs
curl -fsS -X POST http://127.0.0.1:8000/api/eval \
  -H 'Content-Type: application/json' \
  --data '{"modes":["rules","llm"],"scenario_ids":["S1_pilot_unresponsive_dest_closed","S2_unknown_readiness","S3_comm_loss_pilot_ok","S4_site_lost_midway","S5_low_battery"]}' \
  > runs/eval_baseline.tmp && mv runs/eval_baseline.tmp runs/eval_baseline.json
```

Compare correct-decision rate, unnecessary takeovers, unsupported assumptions, validator rejections, deadline misses, safe landings, and median decision latency. Record the run count, model tag, mode, and per-scenario outcomes. Track the proposal separately from the executed outcome so a fallback landing is credited to fallback. Preserve S2 loiter as its own outcome. Use the run IDs and corresponding logs to verify any figure shown on stage.

| Rehearsal                       | Recorded outcome                                                                                                |
| ------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| S1 live WebSocket, Gemma at 16× | Gemma's B proposal passed validation and activated at t=56.4. The simulator landed at B in 17.62 s wall time.   |
| S4 live WebSocket, Gemma at 16× | Fallback activated B at t=40.5 and C at t=100.3 after B closed. The simulator landed at C in 35.74 s wall time. |
| Full presenter walkthrough      | Open. Run the full cue sequence with slides and record its total elapsed time.                                  |

Both modes reached all five expected decisions in the accelerated simulation. Each mode landed four times and held in S2. Gemma had 5 accepted proposals and 6 fallback resolutions across the five runs, with 0 rejected non-deferral proposals and 0 deadline misses. Median Gemma decision latency was 449 ms. The run journals are generated locally. The committed results record run IDs, scenario outcomes, and timings.

### Acceptance checklist

- [ ] S1–S5 match their scripted inputs and expected outcomes. S1 lands at B, S3 preserves the route, and S4 changes from B to C only after fresh confirmation and validation.
- [ ] The LLM selects only a supplied plan ID or defers on recovery requests. Evidence and validation are visible, and an accepted plan reaches `plan_active` only after adapter acknowledgement.
- [ ] The simulator clock keeps advancing during inference. A 3 s wall-clock deadline miss, unavailable model, or rejected proposal uses deterministic fallback. Late proposals cannot activate a plan.
- [ ] S2 keeps unconfirmed sites unknown, shows the expected loiter and squawk, and a controlled unknown-site proposal is rejected. S5 demonstrates the 20% arrival reserve.
- [ ] Evaluation covers all five scenarios in both baseline modes, with recorded model and run IDs, per-scenario outcomes, and figures traceable to those runs.
- [ ] Run the complete presenter walkthrough in three minutes and label any backup replay.
