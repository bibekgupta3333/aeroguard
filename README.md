# AeroGuard

AeroGuard is a research prototype for rehearsing emergency recovery decisions in single-pilot electric aircraft. A local language model proposes a supplied recovery plan using simulated status notices and retrieved procedures. An independent validator checks the current aircraft state and can send the simulator to deterministic fallback.

The dashboard also has a standalone [Live Traffic view](frontend/README.md#live-adsbfi-traffic) with real adsb.fi reports and proximity advisories near Orlando. Select a fresh, supported report to create an independent simulated eVTOL proxy. Subsequent real observations remain a reference layer.

## Run locally

Prerequisites are Python 3.12, Node.js 22, npm, and Ollama. Use the repository root for these commands.

```sh
make install
npm --prefix frontend ci
ollama pull gemma3:1b
```

Start Ollama if it is not already running. To populate the full retrieval and incident datasets, run `make data`. The data preparation step requires `mdbtools` for the NTSB archive. The demo can run with its bundled scenario policies while you set up the optional downloaded corpus.

Start each service in its own terminal.

```sh
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

```sh
npm --prefix frontend run dev
```

Open [Mission Control](http://127.0.0.1:5173/), choose **S1**, select **LLM + RAG**, and click **Start run**. Open [Live Traffic](http://127.0.0.1:5173/#live) for real aircraft reports. Use **Evaluation** to compare Rules and Gemma on the same synthetic scenarios.

## Try a tracked aircraft in the simulator

Open **Live Traffic**, select an aircraft marker or list row, and inspect its age and units.
Choose **Create simulated scenario**, review and accept the generic eVTOL proxy assumptions,
select an available decision mode, and start the fork at 1×. Supported observations are airborne,
no older than 15 seconds, within 35 NM of Orlando, at most 3,000 barometric feet and 150 knots.
If none qualify, the interface explains the missing or unsupported input.

Mission Control shows the observed reference separately from the independent simulated flight.
Inject **Pilot unresponsive**, confirm simulated site readiness or close a site, and inspect the
validator, recovery route and timeline. Use **Written site notice** to interpret a source message,
review/correct its site, capability, evidence and UTC window, then explicitly confirm the simulated facts.
Charging availability stays separate from landing readiness. **Stop fork** ends a run even while paused.
Energy, pilot status, site readiness, altitude and cruise speed are explicit simulation inputs.
The proxy has generic eVTOL dynamics; this does not represent an observed airliner's performance.
A browser session owns each run. Private run access fails closed after server restart; durable session
recovery is still pending. Notice accuracy must be evaluated separately from guarded flight outcomes.

## What to review

- [Demo runbook](docs/DEMO.md) and [demo slides](docs/DEMO_SLIDES.md)
- [System design](docs/DESIGN.md) and [work breakdown](WBS.md)
- [Recorded evaluation](runs/eval_gemma3_1b.json) and [test catalogue](docs/TEST_CASES.md)
- [Frontend contract and traffic feed details](frontend/README.md)

Run `make check` for Python and formatting checks. Install Chromium with `cd frontend && npx playwright install chromium` and run `make demo-check` from the root to include the UI build and browser tests.

Live traffic uses [adsb.fi open data](https://github.com/adsbfi/opendata) under its personal, non-commercial terms. The map credits [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

## Evidence and current limits

The [notice benchmark fixtures](data/scenarios/notice_benchmark.json) contain 60 synthetic cases;
all labels await human review. Run the offline references with
`.venv/bin/python -m backend.eval.notice_benchmark --mode baseline`.
The [revised-prompt evaluation](runs/eval_notices_gemma3_1b_prompt_v2.json) records local Gemma's
held-out-group output. Under strict, unreviewed span/date matching it underperforms the simple
regex reference. Human confirmation remains required; no AI superiority or real-flight safety
claim follows from this prototype. [Training status](training/STATUS.md) distinguishes prepared
tooling from a completed custom model.

## License and deployment

Original source is licensed under [MIT](LICENSE). Models, datasets, maps and provider services
retain the terms in [third-party notices](THIRD_PARTY_NOTICES.md).
The [GCP deployment guide](docs/DEPLOY_GCP.md) includes a single-VM container plan and local
verification evidence. It is **not a public deployment**. GCP project/access, DNS, hosted-service
obligations and public end-to-end verification remain open.
