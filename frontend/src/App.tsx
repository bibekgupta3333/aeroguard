import { useEffect, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import {
  Activity,
  BarChart3,
  Crosshair,
  Pause,
  Play,
  Radio,
  RotateCw,
  ShieldCheck,
} from "lucide-react";
import { MapView } from "./components/map/MapView";
import {
  AIDecisionCard,
  AircraftStatusCard,
  CandidatePlansTable,
} from "./components/panel/FlightPanels";
import { NoticeEditor } from "./components/panel/NoticeEditor";
import { TimelineBar } from "./components/timeline/TimelineBar";
import { useRunSocket } from "./hooks/useRunSocket";
import { EvaluationPage } from "./pages/Evaluation";
import { LiveTrafficPage } from "./pages/LiveTrafficPage";
import { errorMessage, type ApiClient } from "./services/api";
import {
  modes,
  modeLabels,
  type Control,
  type ForkResult,
  type Mode,
  type Scenario,
} from "./services/contract";
import type { RunSocketClient } from "./services/runSocket";
import { useRunStore } from "./store/runStore";

const speeds = [0.5, 1, 2, 4, 8, 16, 32];
const noScenarios: Scenario[] = [];

function usePage() {
  const read = () => {
    if (window.location.hash === "#live") return "live";
    if (window.location.hash === "#evaluation") return "evaluation";
    return "mission";
  };
  const [page, setPage] = useState(read);
  useEffect(() => {
    const update = () => setPage(read());
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return page;
}

export function App({ api, socket }: { api: ApiClient; socket: RunSocketClient }) {
  const page = usePage();
  const live = page === "live";
  const mission = page === "mission";
  const evaluation = page === "evaluation";
  const [catalog, setCatalog] = useState<Awaited<ReturnType<ApiClient["scenarios"]>>>();
  const [scenarioId, setScenarioId] = useState("");
  const [mode, setMode] = useState<Mode>("llm");
  const [speed, setSpeed] = useState(1);
  const [retry, setRetry] = useState(0);
  const [catalogError, setCatalogError] = useState("");
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const run = useRunStore((state) => state.run);
  const { ended, paused, connection, protocolError } = useRunStore(
    useShallow(({ ended, paused, connection, protocolError }) => ({
      ended,
      paused,
      connection,
      protocolError,
    })),
  );
  const reconnect = useRunSocket(socket);

  useEffect(() => {
    if (live) return;
    const controller = new AbortController();
    setCatalogError("");
    api
      .scenarios(controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setCatalog(result);
        setScenarioId((id) =>
          result.scenarios.some((scenario) => scenario.id === id)
            ? id
            : (result.scenarios[0]?.id ?? ""),
        );
        setMode((current) =>
          result.available_modes && !result.available_modes.includes(current)
            ? (result.available_modes[0] ?? current)
            : current,
        );
      })
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) setCatalogError(errorMessage(failure));
      });
    return () => controller.abort();
  }, [api, live, retry]);

  useEffect(() => {
    if (!run || run.replay || ended || connection !== "disconnected") return;
    const controller = new AbortController();
    void api
      .summary(run.id, controller.signal)
      .then((summary) => {
        if (!controller.signal.aborted && summary.outcome && summary.outcome !== "running") {
          useRunStore.getState().ingest(run.id, { type: "run_end", data: summary });
        }
      })
      .catch(() => {
        // A new socket attempt can restore the stream if the backend comes back.
      });
    return () => controller.abort();
  }, [api, run, ended, connection]);

  const scenarios = catalog?.scenarios ?? noScenarios;
  const scenario = scenarios.find((item) => item.id === scenarioId);
  const availableModes = catalog?.available_modes ?? modes;
  const active = Boolean(run && !ended);
  const canControl = active && connection === "connected" && !working;
  const displayScenario = run?.scenario ?? scenario;
  const initialStatuses = Object.fromEntries(
    (displayScenario?.sites ?? catalog?.sites ?? []).map((site) => [site.id, site.status]),
  );
  const durationHint = Math.max(
    60,
    ...(displayScenario?.events ?? []).map((event) => event.t ?? 0),
  );
  const status = run?.replay
    ? "Recorded run"
    : ended
      ? "Run complete"
      : active
        ? connection === "connected"
          ? paused
            ? "Paused"
            : "Stream connected"
          : connection === "connecting"
            ? "Connecting"
            : "Stream disconnected"
        : catalogError
          ? "API unavailable"
          : catalog
            ? "Ready"
            : "Connecting to API";

  function onStartRun(nextRun: Parameters<ReturnType<typeof useRunStore.getState>["begin"]>[0]) {
    useRunStore.getState().begin(nextRun);
    window.location.hash = "#mission";
  }

  function startFork(info: ForkResult, selectedMode: Mode) {
    const init = info.initialization;
    setMode(selectedMode);
    setSpeed(1);
    onStartRun({
      id: info.run_id,
      mode: selectedMode,
      model: info.model_version,
      initialization: init,
      scenario: {
        id: info.run_id,
        title: `Simulated fork · ${init.observation.callsign || init.observation.id}`,
        normal_route: [
          { lat: init.observation.lat, lon: init.observation.lon },
          ...init.initial_route,
        ],
      },
    });
  }

  async function start() {
    if (!scenario || working || active) return;
    setWorking(true);
    setError("");
    try {
      const info = await api.start({ scenario_id: scenario.id, mode, speed });
      onStartRun({ id: info.run_id, scenario, mode, model: info.model_version });
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setWorking(false);
    }
  }

  async function control(action: Control) {
    if (!run || !canControl) return;
    setWorking(true);
    setError("");
    try {
      await api.control(run.id, action);
      if (action.action !== "inject") useRunStore.getState().setPaused(action.action === "pause");
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setWorking(false);
    }
  }

  async function openReplay(id: string, selectedScenario: Scenario, selectedMode: Mode) {
    if (working || active) return;
    setWorking(true);
    setError("");
    try {
      const messages = await api.replay(id);
      if (!messages.length) throw new Error("This run has no recorded messages.");
      useRunStore
        .getState()
        .loadReplay({ id, scenario: selectedScenario, mode: selectedMode }, messages);
      window.location.hash = "#mission";
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setWorking(false);
    }
  }

  return (
    <>
      <header className="topbar">
        <a className="brand" href="#mission">
          <span className="brand-icon">
            <Crosshair size={22} />
          </span>
          <span>
            Aero<span>Guard</span>
          </span>
        </a>
        <nav aria-label="Main navigation">
          <a href="#mission" aria-current={mission ? "page" : undefined}>
            <Activity size={16} /> Mission control
          </a>
          <a href="#live" aria-current={live ? "page" : undefined}>
            <Radio size={16} /> Live traffic
          </a>
          <a href="#evaluation" aria-current={evaluation ? "page" : undefined}>
            <BarChart3 size={16} /> Evaluation
          </a>
        </nav>
        <span className="simulation">
          <ShieldCheck size={16} /> {live ? "Traffic awareness" : "Simulation only"}
        </span>
      </header>
      <div className="dashboard-content">
        <div className="prototype-disclaimer" role="note" aria-label="Prototype disclaimer">
          <div className="workspace">
            <strong>Research prototype only — not flight software.</strong> Simulated eVTOL
            telemetry, fictional landing sites, and AI advisory outputs are not for operational
            aviation use.
          </div>
        </div>
        <div className="workspace global-notices" aria-label="Connection messages" hidden={live}>
          {catalogError && (
            <div className="inline-error" role="alert">
              <span>Scenario catalogue unavailable. {catalogError}</span>
              <button className="button secondary compact" onClick={() => setRetry((n) => n + 1)}>
                <RotateCw size={14} /> Retry
              </button>
            </div>
          )}
          {error && (
            <div className="inline-error" role="alert">
              {error}
            </div>
          )}
          {protocolError && (
            <div className="inline-error" role="alert">
              Some telemetry messages did not match the run protocol.
            </div>
          )}
        </div>
        {live && (
          <LiveTrafficPage api={api} onStartRun={startFork} forkDisabled={active || working} />
        )}
        <main id="mission" hidden={!mission} className="workspace">
          <div className="page-heading">
            <div>
              <h1>Mission control</h1>
              <p>Monitor eVTOL telemetry and emergency recovery decisions.</p>
            </div>
            <div
              className={`status-tag ${connection === "connected" && !ended && !paused ? "tone-good" : ""}`}
              role="status"
            >
              <Radio size={15} />
              {status}
            </div>
          </div>
          <section className="surface run-controls" aria-labelledby="run-controls-heading">
            <div className="control-heading">
              <h2 id="run-controls-heading">Run controls</h2>
              {active && run?.model && (
                <span className="model-line mono">
                  <span>Model</span> {run.model}
                </span>
              )}
            </div>
            <label className="scenario-field">
              <span className="field-label">Scenario</span>
              <select
                value={scenarioId}
                onChange={(event) => setScenarioId(event.currentTarget.value)}
                disabled={working || active || !scenarios.length}
              >
                {!scenarios.length && (
                  <option value="">
                    {catalogError ? "Catalogue unavailable" : "Select a scenario"}
                  </option>
                )}
                {scenarios.map(({ id, title }) => (
                  <option value={id} key={id}>
                    {id.split("_")[0]} · {title}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span className="field-label">Decision mode</span>
              <select
                value={mode}
                aria-describedby={
                  !active && !availableModes.includes("llm_lora") ? "lora-mode-help" : undefined
                }
                onChange={(event) => setMode(event.currentTarget.value as Mode)}
                disabled={working || active}
              >
                {modes.map((item) => (
                  <option key={item} value={item} disabled={!availableModes.includes(item)}>
                    {modeLabels[item]}
                    {!availableModes.includes(item) && " (unavailable)"}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span className="field-label">Run speed</span>
              <select
                value={speed}
                onChange={(event) => setSpeed(Number(event.currentTarget.value))}
                disabled={working || active}
              >
                {speeds.map((value) => (
                  <option key={value} value={value}>
                    {value}×
                  </option>
                ))}
              </select>
            </label>
            <div className="run-actions">
              {run?.initialization && active && (
                <button
                  className="button secondary"
                  disabled={!canControl}
                  onClick={() => void control({ action: "stop" })}
                >
                  Stop fork
                </button>
              )}
              {active && connection === "disconnected" ? (
                <button className="button secondary" disabled={working} onClick={reconnect}>
                  <RotateCw size={16} /> Reconnect
                </button>
              ) : (
                <button
                  className="button secondary"
                  disabled={!canControl}
                  onClick={() => void control({ action: paused ? "resume" : "pause" })}
                >
                  {paused ? <Play size={16} /> : <Pause size={16} />}
                  {paused ? "Resume" : "Pause"}
                </button>
              )}
              <button
                className="button primary"
                disabled={working || active || !scenario || !availableModes.includes(mode)}
                onClick={() => void start()}
              >
                <Play size={16} />
                {ended ? "New run" : "Start run"}
              </button>
            </div>
            {!active && !availableModes.includes("llm_lora") && (
              <p className="mode-help" id="lora-mode-help">
                LoRA mode requires a fine-tuned model in Ollama.
              </p>
            )}
          </section>
          {run?.initialization && (
            <section className="surface fork-provenance" aria-label="Fork provenance">
              <h2>Simulated fork · independent at 1×</h2>
              <p>
                Observed reference:{" "}
                {run.initialization.observation.callsign || run.initialization.observation.id} ·
                snapshot {run.initialization.observation.snapshot_id}. Subsequent observations never
                update this simulation.
              </p>
              <p>
                Generic eVTOL proxy · synthetic battery {run.initialization.assumptions.battery_pct}
                % · altitude {run.initialization.assumptions.altitude_m} m · speed{" "}
                {run.initialization.assumptions.speed_mps} m/s · pilot{" "}
                {run.initialization.assumptions.pilot_status} · ATC{" "}
                {run.initialization.assumptions.atc_status} · fictional destination{" "}
                {run.initialization.assumptions.destination_site}.
              </p>
            </section>
          )}
          <div className="mission-grid">
            <div className="mission-map-stack">
              <MapView
                scenario={scenario}
                catalogSites={catalog?.sites}
                api={api}
                active={mission}
              />
              <TimelineBar
                durationHint={durationHint}
                canInject={canControl}
                inject={(event) => void control({ action: "inject", event })}
              />
            </div>
            <aside className="flight-panels" aria-label="Flight details">
              <AircraftStatusCard />
              <AIDecisionCard />
              <CandidatePlansTable initialStatuses={initialStatuses} />
            </aside>
          </div>
          {mission && run?.initialization && !run.replay && !ended && (
            <NoticeEditor
              api={api}
              runId={run.id}
              sites={displayScenario?.sites ?? catalog?.sites ?? []}
              disabled={!canControl}
            />
          )}
        </main>
        <EvaluationPage
          api={api}
          scenarios={scenarios}
          availableModes={availableModes}
          onReplay={openReplay}
          replayDisabled={working || active}
          active={evaluation}
        />
      </div>
    </>
  );
}
