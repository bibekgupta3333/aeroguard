# AeroGuard

AeroGuard is a research prototype for rehearsing emergency recovery decisions in single-pilot electric aircraft. A local language model proposes a supplied recovery plan using simulated status notices and retrieved procedures. An independent validator checks the current aircraft state and can send the simulator to deterministic fallback.

The dashboard also has a standalone [Live Traffic view](frontend/README.md#live-adsbfi-traffic) with real adsb.fi reports and proximity advisories near Orlando. It runs separately from simulated recovery.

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

## What to review

- [Demo runbook](docs/DEMO.md) and [demo slides](docs/DEMO_SLIDES.md)
- [System design](docs/DESIGN.md) and [work breakdown](WBS.md)
- [Recorded evaluation](runs/eval_gemma3_1b.json) and [test catalogue](docs/TEST_CASES.md)
- [Frontend contract and traffic feed details](frontend/README.md)

Run `make check` for Python and formatting checks. Install Chromium with `cd frontend && npx playwright install chromium` and run `make demo-check` from the root to include the UI build and browser tests.

Live traffic uses [adsb.fi open data](https://github.com/adsbfi/opendata) under its personal, non-commercial terms. The map credits [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
