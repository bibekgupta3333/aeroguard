# AeroGuard — Design Pack (Hackathon)

> **One line:** When an eVTOL pilot stops responding, a local LLM reads the situation and picks a safe recovery plan. A deterministic validator checks the pick, and a simulator flies it live on a map.

**Hackathon simplifications (deliberate):**

| Full vision (from idea doc)           | Hackathon build                                           | Why                                                                                             |
| ------------------------------------- | --------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| PX4 + Gazebo + MAVSDK                 | **Python 2D kinematic sim** (point-mass, 10 Hz, sim-time) | Runs on a laptop in minutes; PX4 is a _stretch_ goal behind the same `MissionAdapter` interface |
| Local model with optional fine-tuning | **Gemma 3 1B via Ollama + retrieval**                     | Uses the installed model for the demo. MLX LoRA is an optional experiment after label review.   |
| Real vertiport ops data               | Synthetic notices + 5 scripted scenarios                  | Hackathon scope; seeded from NTSB/FAA statistics                                                |

The LLM **never flies the aircraft.** It picks a plan ID, or defers. The numerical planner, validator, fallback and controller own the safety-critical parts.

The current extension is documented in [the live-aircraft plan](LIVE_AIRCRAFT_PLAN.md): a
server-held fresh ADS-B snapshot initializes a separate generic eVTOL proxy. Session ownership
protects the run. Written notices pass bounded Gemma extraction and explicit operator confirmation
before time-valid site records can affect the numerical planner. Arrival forecasts and every-tick
checks guard execution; the journal checkpoints during flight. No real flight-control connection
is present. [Preliminary notice evaluation](../runs/eval_notices_gemma3_1b_prompt_v2.json) does not
establish AI superiority, and [custom training](../training/STATUS.md) awaits human label review.

---

## 1. Datasets (downloaded ✅ and processed ✅)

| Dataset                  | Local path                                       | Size                             | Processed output                                                                                                            | Used for                                                                                      |
| ------------------------ | ------------------------------------------------ | -------------------------------- | --------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| AeroGround SFT           | `data/raw/aeroground/train.jsonl`                | 6,366 rows, 98 MB                | `data/processed/rag_corpus.jsonl` — **4,590** deduped source passages (14 CFR regs, powerplant, aerodynamics)               | Retrieval knowledge base (source passages only, **not** the Llama-licensed generated answers) |
| NTSB avall               | `data/raw/ntsb/avall.mdb` → `data/interim/*.csv` | 31,453 events, 28,671 narratives | `data/processed/ntsb_emergency_cases.csv` — forced_landing 4,562 · diversion 573 · pilot_incapacitation 258 · comms_loss 22 | Scenario design seeds and demo "real-world case" cards                                        |
| FAA Pilot Incapacitation | `data/raw/faa_incap/pilot_incapacitation.xlsx`   | 1,134 cases (1997–2021)          | `data/processed/faa_incap_stats.json` — 581 "In Route", 304 diversions, 483 full incapacitation                             | Scenario weighting, pitch statistics                                                          |
| Scenarios (ours)         | `data/scenarios/scenarios.yaml`                  | 5 scenarios                      | —                                                                                                                           | Demo runs and evaluation                                                                      |

Reproduce: `scripts/download_data.sh && .venv/bin/python -I scripts/prepare_data.py`

```mermaid
flowchart LR
    A["AeroGround train.jsonl"] -->|"input field only, dedupe"| R["rag_corpus.jsonl (4,590)"]
    N["NTSB avall.mdb"] -->|"mdb-export + keyword tag"| C["ntsb_emergency_cases.csv"]
    F["FAA incap .xlsx"] -->|"value counts"| S["faa_incap_stats.json"]
    C --> SC["scenarios.yaml (hand-authored)"]
    S --> SC
    SC -->|"generator + rule oracle"| G["sft_train / sft_val .jsonl"]
    R --> IDX["BM25 index"]
```

---

## 2. Work Breakdown Structure

```mermaid
flowchart TD
    P["AeroGuard"] --> D["1 Data"]
    P --> SIM["2 Simulator"]
    P --> AI["3 Decision AI"]
    P --> API["4 Backend API"]
    P --> FE["5 Frontend"]
    P --> EV["6 Eval and Demo"]

    D --> D1["1.1 Download ✅"]
    D --> D2["1.2 Prepare: RAG corpus, NTSB seeds, FAA stats ✅"]
    D --> D3["1.3 Scenario YAML ✅"]
    D --> D4["1.5 SFT example generator (rule oracle, ~300 rows)"]

    SIM --> S1["2.1 Kinematic aircraft model"]
    SIM --> S2["2.2 Scenario runner + event injector"]
    SIM --> S3["2.3 Plan generator: route, ETA, energy per site"]
    SIM --> S4["2.4 MissionAdapter (sim; PX4 stretch)"]

    AI --> A1["3.1 BM25 retriever"]
    AI --> A2["3.2 Prompt builder + JSON schema"]
    AI --> A3["3.3 Ollama client with deadline"]
    AI --> A4["3.4 Validator + fallback policy"]
    AI --> A5["3.5 Rule-based baseline"]
    AI --> A6["3.6 LoRA fine-tune (stretch)"]

    API --> B1["4.1 FastAPI REST"]
    API --> B2["4.2 WebSocket telemetry stream"]
    API --> B3["4.3 Run logger (JSONL)"]

    FE --> F1["5.1 Scenario picker"]
    FE --> F2["5.2 Live map (Leaflet)"]
    FE --> F3["5.3 AI decision panel"]
    FE --> F4["5.4 Event timeline + controls"]
    FE --> F5["5.5 Results / comparison page"]

    EV --> E1["6.1 Batch eval: rules vs LLM vs LLM+LoRA"]
    EV --> E2["6.2 Metrics table"]
    EV --> E3["6.4 Demo script + slides"]
```

**Team split (4 people) and 48h timeline**

| Block  | Person 1 (Sim)                                                   | Person 2 (AI)            | Person 3 (Backend) | Person 4 (Frontend)   |
| ------ | ---------------------------------------------------------------- | ------------------------ | ------------------ | --------------------- |
| H0–8   | 2.1, 2.2                                                         | 3.1, 3.2, 3.3            | 4.1, 4.2 skeleton  | 5.1, 5.2 map shell    |
| H8–20  | 2.3, 2.4                                                         | 3.4, 3.5, 1.4            | wire sim + AI, 4.3 | 5.3, 5.4 on WebSocket |
| H20–32 | **Milestone: hardcoded `recovery_B` flies on map** → swap in LLM | 3.6 (if GPU)             | 6.1 runner         | 5.5                   |
| H32–48 | bug fixes                                                        | tune prompts on failures | 6.2                | polish, 6.3 rehearsal |

Build order rule (from the idea doc): get the **hardcoded selector working end to end first**, then add the LLM.

---

## 3. Architecture

```mermaid
flowchart TB
    subgraph FE["Frontend · React + Vite + Leaflet"]
        UI1["Scenario Picker"]
        UI2["Live Map"]
        UI3["AI Decision Panel"]
        UI4["Timeline + Controls"]
    end

    subgraph BE["Backend · Python FastAPI"]
        REST["REST API"]
        WS["WebSocket /ws/run/:id"]
        RUN["Scenario Runner + Watchdog (sim clock)"]
        PLAN["Plan Generator (route, ETA, energy)"]
        DEC["Decision Service"]
        VAL["Validator"]
        FB["Fallback Policy"]
        MA["Mission Adapter"]
        LOG["Run Logger"]
    end

    subgraph AIW["LLM Worker (separate process)"]
        RET["BM25 Retriever"]
        PB["Prompt Builder"]
        OL["Ollama · gemma3:1b (+ LoRA)"]
    end

    subgraph SIMS["Simulation"]
        KS["Kinematic eVTOL Sim"]
        PX["PX4 + Gazebo (stretch)"]
    end

    DATA[("data/processed + scenarios.yaml")]

    UI1 --> REST
    UI4 --> REST
    WS --> UI2
    WS --> UI3
    WS --> UI4
    REST --> RUN
    RUN --> PLAN
    RUN -->|"decision request"| DEC
    DEC -->|"async, deadline 3s"| PB
    RET --> PB
    PB --> OL
    OL -->|"proposal JSON"| DEC
    DEC --> VAL
    RUN -->|"latest state"| VAL
    VAL -->|"accepted"| MA
    VAL -->|"rejected / timeout"| FB
    FB --> MA
    MA --> KS
    MA -.-> PX
    KS -->|"state @10 Hz"| RUN
    RUN --> WS
    RUN --> LOG
    DATA --> RUN
    DATA --> RET
```

**Key rule:** the LLM call is async with a wall-clock deadline. Live and headless runs keep advancing during inference. Headless evaluation uses a 4× sim pace while a request is pending and fast-forwards between requests.

---

## 4. Data Design (schemas)

```mermaid
erDiagram
    SCENARIO ||--o{ EVENT : schedules
    SCENARIO ||--o{ SITE : references
    RUN ||--|| SCENARIO : executes
    RUN ||--o{ STATE_SNAPSHOT : records
    RUN ||--o{ DECISION : records
    DECISION ||--o{ CANDIDATE_PLAN : "chooses among"
    DECISION ||--|| PROPOSAL : contains
    DECISION ||--|| VALIDATION : contains
    CANDIDATE_PLAN }o--|| SITE : "lands at"
    PROPOSAL }o--o{ EVIDENCE : cites

    SCENARIO { string id string title int seed }
    EVENT { float t string type string site string notice_id }
    SITE { string id float lat float lon string status }
    RUN { string run_id string mode string model_version datetime started }
    STATE_SNAPSHOT { int state_version float t float lat float lon float alt float battery_pct string pilot_status string atc_status }
    CANDIDATE_PLAN { string plan_id string site float eta_s float energy_end_pct bool reachable }
    PROPOSAL { string decision string plan_id int state_version float latency_ms }
    VALIDATION { bool accepted string reason }
    EVIDENCE { string id string kind string text }
```

**Decision request → LLM** (built by the Decision Service)

```json
{
  "state_version": 184,
  "t": 52.0,
  "aircraft": { "lat": 28.49, "lon": -81.35, "alt_m": 450, "battery_pct": 58, "phase": "cruise" },
  "pilot_status": "UNRESPONSIVE",
  "atc_status": "LOST",
  "notices": [
    { "id": "N1", "text": "Site A closed" },
    { "id": "N2", "text": "Site B readiness confirmed" }
  ],
  "candidate_plans": [
    {
      "plan_id": "recovery_A",
      "site": "site_A",
      "eta_s": 210,
      "energy_end_pct": 41,
      "reachable": true
    },
    {
      "plan_id": "recovery_B",
      "site": "site_B",
      "eta_s": 260,
      "energy_end_pct": 37,
      "reachable": true
    }
  ],
  "procedures": [{ "id": "P3", "text": "Recovery permitted only to a confirmed available site." }]
}
```

**Proposal ← LLM** (strict JSON schema, enforced with Ollama `format`)

```json
{
  "decision": "SELECT_PLAN | DEFER_TO_FALLBACK | CONTINUE_LOST_COMMS_POLICY",
  "plan_id": "recovery_B",
  "state_version": 184,
  "evidence_ids": ["N1", "N2", "P3"],
  "rationale": "Recovery requested."
}
```

**SFT row** (`training/sft/{train,valid}.jsonl`): MLX chat format `{"messages": [system, user, assistant]}` (same content as the idea doc's prompt/completion example). Labels come from a **rule oracle** over the scenario facts. A 60-row human review packet is pending. Plan names and ordering are shuffled. Train/val is split **by scenario family**.

**Run log** (`runs/<run_id>.jsonl`): one line per state tick, decision, validation and adapter acknowledgement. This log feeds replay and the metrics.

---

## 5. System Design

**Stack:** Python 3.12 · FastAPI · uvicorn · BM25 · HTTPX · pydantic | React 18 + Vite + TypeScript · react-leaflet · Tailwind · Zustand.

**REST API**

| Method | Path                                                               | Purpose                                                |
| ------ | ------------------------------------------------------------------ | ------------------------------------------------------ |
| GET    | `/api/scenarios`                                                   | List scenarios from YAML                               |
| POST   | `/api/runs` `{scenario_id, mode: rules\|llm\|llm_lora, speed}`     | Start a run → `run_id`                                 |
| POST   | `/api/runs/{id}/control` `{action: pause\|resume\|inject, event?}` | Demo controls and live event injection                 |
| GET    | `/api/runs/{id}`                                                   | Final summary and metrics                              |
| GET    | `/api/runs/{id}/replay`                                            | Recorded run messages                                  |
| POST   | `/api/eval` `{modes[], scenario_ids[]}`                            | Batch evaluation (headless, fast-forward)              |
| GET    | `/api/cases?category=`                                             | NTSB case cards for the "real-world inspiration" panel |

**WebSocket** `/ws/run/{id}` messages: `state` (10 Hz) · `event` · `decision_request` · `proposal` · `validation` · `plan_active` · `run_end`.

**Validator checks (deterministic, in order):**

1. Valid JSON matching the schema
2. Echo the request version exactly and require it to be within 2 of the latest version
3. `plan_id` is one of the candidates
4. Plan is still reachable from the latest state, with `energy_end_pct ≥ reserve`
5. Target site is **confirmed** ready (never assume unknown readiness)
6. Every cited evidence ID exists

Any failure or deadline miss invokes fallback. It chooses the nearest confirmed and reachable site with reserve, or enters simulated loiter and broadcasts a squawk. An active emergency approach is suspended before the next tick if the target closes or a state update invalidates the reserve. Pilot check-in ends emergency automation and returns the simulator to its nominal route or a pilot-controlled hold if the destination is closed.

**Modes compared:** `rules` (pure fallback logic) · `llm` (base + RAG) · `llm_lora` (base + RAG + adapter). Simulator, validator and fallback are identical across all three.

---

## 6. Sequence Diagram — S1 "Pilot unresponsive + destination closed"

```mermaid
sequenceDiagram
    autonumber
    actor U as Demo User
    participant FE as React UI
    participant API as FastAPI
    participant RUN as Scenario Runner
    participant SIM as Kinematic Sim
    participant PG as Plan Generator
    participant LLM as LLM Worker (Ollama + RAG)
    participant VAL as Validator
    participant MA as Mission Adapter

    U->>FE: Pick S1, mode = llm, Start
    FE->>API: POST /api/runs
    API->>RUN: start(S1, seed 42)
    RUN->>SIM: reset + load normal_route
    FE-->>API: open WS /ws/run/:id
    loop every 100 ms sim time
        SIM-->>RUN: state
        RUN-->>FE: state (aircraft moves on map)
    end
    RUN-->>FE: event t=30 ATC comm lost
    RUN-->>FE: event t=45 pilot unresponsive
    RUN-->>FE: event t=50 Site A closed (N1), Site B ready (N2)
    RUN->>PG: candidates(state v184)
    PG-->>RUN: recovery_A, recovery_B, recovery_C with ETA and energy
    RUN-->>FE: decision_request
    RUN->>LLM: request (deadline 3 s)
    Note over RUN,SIM: Sim keeps flying the current mission while the LLM thinks
    LLM->>LLM: BM25 retrieve procedures, build prompt
    LLM-->>RUN: proposal SELECT_PLAN recovery_B, evidence N1 N2 P3
    RUN-->>FE: proposal (AI panel shows rationale)
    RUN->>VAL: check(proposal, latest state v186)
    VAL-->>RUN: accepted
    RUN->>MA: execute(recovery_B)
    MA->>SIM: load mission
    SIM-->>MA: ack accepted
    RUN-->>FE: plan_active recovery_B (route redraws)
    alt LLM timeout or rejected
        VAL-->>RUN: rejected (reason)
        RUN->>MA: execute(fallback)
    end
    SIM-->>RUN: landed at site_B
    RUN-->>FE: run_end (metrics)
```

---

## 7. LLM Architecture

```mermaid
flowchart LR
    subgraph IN["Inputs"]
        ST["State snapshot"]
        NO["Notices"]
        CP["Candidate plans with numeric checks"]
    end

    subgraph RAG["Retrieval"]
        Q["Query builder: pilot status, ATC status, phase"]
        BM["BM25 over rag_corpus 4,590 passages + scenario policy cards"]
        TOP["Top-k = 4 passages, tagged P1..P4"]
    end

    subgraph GEN["Generation"]
        SYS["System prompt: pick a supplied plan or defer; unknown means unknown; JSON only"]
        TPL["Chat template"]
        M["gemma3:1b via Ollama, temp 0, format = JSON schema"]
        LORA["LoRA adapter (optional, trained with MLX)"]
    end

    subgraph GUARD["Guardrails (outside the model)"]
        PARSE["Schema parse"]
        V["Validator"]
        FBK["Fallback"]
    end

    ST --> Q
    NO --> Q
    Q --> BM --> TOP
    ST --> TPL
    NO --> TPL
    CP --> TPL
    TOP --> TPL
    SYS --> TPL
    TPL --> M
    LORA -.-> M
    M --> PARSE --> V
    V -->|"accept"| OUT["Mission Adapter"]
    V -->|"reject"| FBK --> OUT
```

**Training path (stretch, runs on the M4 Pro laptop with MLX):**

```mermaid
flowchart LR
    Y["scenarios.yaml"] --> GEN2["Generator: randomize sites, notices, battery, plan names, order"]
    GEN2 --> OR["Rule oracle labels"]
    OR --> REV["Human review (spot-check 20%)"]
    REV --> SPLIT["Split by scenario family"]
    SPLIT --> TRL["mlx_lm.lora on Gemma 3 1B IT"]
    TRL --> AD["training/artifacts/"]
    AD --> GGUF["Merge, convert to GGUF, Ollama Modelfile"]
    GGUF --> EVAL["Same eval harness: rules vs llm vs llm_lora"]
```

**Decision experiment.** Gemma receives free-text notices, retrieved passages, and structured readiness and energy facts. Its output format restricts plan IDs to eligible candidates from the request. The independent validator checks the latest facts before executing a choice. The response format and runtime parser enforce the decision-specific reason vocabulary. The journal and UI display explanations derived from validation. Rejected proposals contribute only validation results, and legacy journal replay skips unchecked proposal records. Both modes use the same scripted notices and conditions. The [recorded benchmark](../runs/eval_gemma3_1b.json) reports proposal acceptance separately from the resulting flight outcome.

---

## 8. Frontend Wireframes (React)

**Screen 1 — Mission Control (main demo screen)**

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ✈ AeroGuard        Scenario [S1 Pilot unresponsive + dest closed ▼]          │
│                    Mode (•)LLM ( )LLM+LoRA ( )Rules   [▶ Start] [⏸] [1x▼]    │
├───────────────────────────────────────────────┬──────────────────────────────┤
│                                               │ AIRCRAFT STATUS              │
│              LIVE MAP (Leaflet)               │ Pilot   ● UNRESPONSIVE (red) │
│                                               │ ATC     ● LOST     (amber)   │
│      A ✖ closed                               │ Battery ████████░░ 58%       │
│        ╲                                      │ Alt 450 m  Spd 60 m/s  t=52s │
│         ╲  ✈ ──────── new route ───▶ B ✔      ├──────────────────────────────┤
│                                               │ AI DECISION        ⏱ 840 ms  │
│                      C ? unknown              │ ▶ SELECT_PLAN  recovery_B    │
│                                               │ "A closed (N1); B confirmed  │
│  legend: ✔ ready  ✖ closed  ? unknown         │  ready (N2); P3 permits."    │
│                                               │ Evidence: [N1] [N2] [P3]     │
│                                               │ Validator: ✅ ACCEPTED        │
│                                               │ Candidates                   │
│                                               │  A  ETA 210s  41%  ✖ closed  │
│                                               │  B  ETA 260s  37%  ✔ chosen  │
│                                               │  C  ETA 300s  33%  ? unknown │
├───────────────────────────────────────────────┴──────────────────────────────┤
│ TIMELINE  0s──────30s ATC lost──45s Pilot unresp.──50s A closed──52s AI→B──▶ │
│ Inject: [Close site B] [Pilot responds] [Drop battery 10%]                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

**Screen 2 — Results / Comparison**

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ✈ AeroGuard  › Evaluation                    [Run all scenarios × 3 modes]   │
├──────────────────────────────────────────────────────────────────────────────┤
│ Metric                       │ Rules │ LLM+RAG │ LLM+RAG+LoRA                │
│ Correct decision rate        │  60%  │   80%   │   100%                      │
│ Unnecessary takeovers (S3)   │   0   │    1    │    0                        │
│ Unsupported assumptions      │   –   │    1    │    0                        │
│ Validator rejections         │   0   │    1    │    0                        │
│ Deadline misses → fallback   │   0   │    0    │    0                        │
│ Safe landings                │  5/5  │   5/5   │   5/5                       │
│ Median latency               │ 1 ms  │ 900 ms  │  850 ms                     │
├──────────────────────────────────────────────────────────────────────────────┤
│ Per-scenario grid  S1 ✔✔✔  S2 ✔✖✔  S3 ✔✖✔  S4 ✔✔✔  S5 ✖✔✔   [view replay]   │
│ Real-world inspiration: NTSB case cards (pilot_incapacitation, 258 cases)    │
└──────────────────────────────────────────────────────────────────────────────┘
```

_(The numbers above are placeholders for layout only.)_

**Component tree**

```mermaid
flowchart TD
    App --> Header["Header: ScenarioSelect, ModeToggle, RunControls"]
    App --> Router
    Router --> MC["MissionControlPage"]
    Router --> EP["EvaluationPage"]
    MC --> MapView["MapView: AircraftMarker, RouteLine, SiteMarker x N"]
    MC --> Side["SidePanel"]
    Side --> Status["AircraftStatusCard"]
    Side --> Decision["AIDecisionCard: EvidenceChips, ValidatorBadge"]
    Side --> Cands["CandidatePlansTable"]
    MC --> TL["TimelineBar + InjectButtons"]
    EP --> MT["MetricsTable"]
    EP --> Grid["ScenarioGrid"]
    EP --> Cases["NTSBCaseCards"]
    Store[("Zustand store fed by useRunSocket hook")] -.-> MapView
    Store -.-> Side
    Store -.-> TL
```

---

## 9. Demo Script (3 minutes)

See the [three-minute runbook](DEMO.md) and [demo slides](DEMO_SLIDES.md) for timed cues and scenario expectations.

## 10. Risks

| Risk                         | Mitigation                                                                                     |
| ---------------------------- | ---------------------------------------------------------------------------------------------- |
| LLM slow on a laptop         | `gemma3:1b` in Ollama; 3 s deadline; fallback covers misses                                    |
| Malformed JSON               | Ollama `format` schema + parse guard → fallback                                                |
| LoRA training time or disk   | MLX 4-bit QLoRA on the laptop; if short on time, ship base+RAG and show LoRA as future work    |
| Overclaiming safety          | Say "simulation research prototype" on every slide; the LLM only chooses among validated plans |
| PX4 setup eats the hackathon | Kinematic sim is the default; PX4 only after the demo works                                    |

## Testing

Test catalogue with IDs, levels and status: [`docs/TEST_CASES.md`](TEST_CASES.md). The suite covers data preparation, scenario contracts, decision validation, simulation, API, training fixtures, and UI. Quality gates: ruff, black, prettier (`make check`); PR review uses the judge rubric in [`docs/PR_REVIEW_RUBRIC.md`](PR_REVIEW_RUBRIC.md). Full-system E2E tests use a mocked LLM; live Ollama runs are manual.

## Repo Layout (target)

```
aeroguard/
├─ data/{raw,interim,processed,scenarios}/   ✅
├─ scripts/{download_data.sh, prepare_data.py} ✅
├─ backend/  app.py  sim/  runner/  planner/  decision/{retriever,prompt,llm,validator,fallback}.py
├─ training/ gen_sft.py  train_lora.sh  Modelfile
├─ frontend/ (Vite React TS)  src/{pages,components,store,hooks}
├─ tests/  conftest.py  test_*.py              ✅
└─ docs/{DESIGN,TEST_CASES}.md                ✅
```
