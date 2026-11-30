import { useEffect, useState } from "react";
import { BarChart3, BookOpen, ChevronRight, FlaskConical, Play } from "lucide-react";
import { type ApiClient, errorMessage } from "../services/api";
import {
  modes,
  modeLabels,
  type CaseRecord,
  type Evaluation,
  type Metrics,
  type Mode,
  type Scenario,
} from "../services/contract";
import { humanize } from "../store/runStore";

const metricRows: { label: string; value: (metrics: Metrics) => string | number | undefined }[] = [
  {
    label: "Correct decisions / attempts",
    value: (m) =>
      m.correct_decision_rate == null
        ? undefined
        : `${(m.correct_decision_rate * 100).toFixed(1)}%`,
  },
  { label: "Attempted runs", value: (m) => m.total_runs },
  { label: "Completed runs", value: (m) => m.completed_runs },
  { label: "Runs with errors", value: (m) => m.errored_runs },
  { label: "Unnecessary takeovers", value: (m) => m.unnecessary_takeovers },
  { label: "Unsupported assumptions", value: (m) => m.unsupported_assumptions },
  { label: "Accepted proposals", value: (m) => m.valid_proposals },
  { label: "Fallback resolutions (all sources)", value: (m) => m.fallback_uses },
  { label: "Watchdog activations", value: (m) => m.watchdog_activations },
  { label: "Adapter rejections", value: (m) => m.adapter_rejections },
  { label: "Validator rejections", value: (m) => m.validator_rejections },
  { label: "Deadline misses", value: (m) => m.deadline_misses },
  {
    label: "Safe landings",
    value: (m) =>
      m.safe_landings === undefined
        ? undefined
        : m.total_runs === undefined
          ? m.safe_landings
          : `${m.safe_landings} / ${m.total_runs}`,
  },
  {
    label: "Median latency",
    value: (m) =>
      m.median_latency_ms == null ? undefined : `${m.median_latency_ms.toFixed(0)} ms`,
  },
];
const caseCategories = ["pilot_incapacitation", "comms_loss", "diversion", "forced_landing"];

function MetricTable({ report }: { report: Evaluation | null }) {
  return (
    <div className="table-scroll">
      <table aria-label="Evaluation metrics">
        <thead>
          <tr>
            <th scope="col">Metric</th>
            {modes.map((mode) => (
              <th scope="col" key={mode}>
                {modeLabels[mode]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {metricRows.map(({ label, value }) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              {modes.map((mode) => (
                <td key={mode} className="mono">
                  {value(report?.metrics[mode] ?? {}) ?? "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

type Replay = (runId: string, scenario: Scenario, mode: Mode) => Promise<void>;

function ExecutionDetails({ api, runId }: { api: ApiClient; runId: string }) {
  const [details, setDetails] = useState<{ fallback: number; watchdog: number }>();
  const [failure, setFailure] = useState("");
  const [loading, setLoading] = useState(false);

  async function inspect() {
    if (details || loading) return;
    setFailure("");
    setLoading(true);
    try {
      const messages = await api.replay(runId);
      if (!messages.some((message) => message.type === "run_end"))
        throw new Error("Incomplete journal.");
      let fallback = 0;
      let watchdog = 0;
      for (const message of messages) {
        if (message.type !== "plan_active") continue;
        if (message.data.source === "fallback") fallback += 1;
        if (message.data.source === "watchdog") watchdog += 1;
      }
      setDetails({ fallback, watchdog });
    } catch (error) {
      setFailure(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      {details ? (
        <small>
          Fallback activations {details.fallback} · Watchdog activations {details.watchdog}
        </small>
      ) : (
        <button className="text-button" disabled={loading} onClick={() => void inspect()}>
          {loading ? "Checking journal…" : "Check execution"}
        </button>
      )}
      {failure && (
        <small className="tone-danger" role="alert">
          {failure}
        </small>
      )}
    </>
  );
}

function ScenarioGrid({
  api,
  report,
  scenarios,
  onReplay,
  replayDisabled,
}: {
  api: ApiClient;
  report: Evaluation | null;
  scenarios: Scenario[];
  onReplay: Replay;
  replayDisabled: boolean;
}) {
  return (
    <div className="table-scroll">
      <table aria-label="Scenario results">
        <thead>
          <tr>
            <th scope="col">Scenario</th>
            {modes.map((mode) => (
              <th scope="col" key={mode}>
                {modeLabels[mode]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {scenarios.map((scenario) => (
            <tr key={scenario.id}>
              <th scope="row">
                <span className="scenario-id">{scenario.id.split("_")[0]}</span> {scenario.title}
              </th>
              {modes.map((mode) => {
                const result = report?.results.find(
                  (item) => item.scenario_id === scenario.id && item.mode === mode,
                );
                const runId = result?.run_id;
                return (
                  <td key={mode}>
                    {result ? (
                      <>
                        <strong
                          className={
                            result.error || result.correct_decision === false
                              ? "tone-danger"
                              : result.correct_decision
                                ? "tone-good"
                                : ""
                          }
                        >
                          {result.error
                            ? "Error"
                            : result.correct_decision === undefined
                              ? "Complete"
                              : result.correct_decision
                                ? "Correct"
                                : "Incorrect"}
                        </strong>
                        {(result.error || result.outcome) && (
                          <small>{result.error ?? humanize(result.outcome ?? "")}</small>
                        )}
                        {result.metrics?.valid_proposals !== undefined && (
                          <small>Accepted proposals {result.metrics.valid_proposals}</small>
                        )}
                        {result.metrics?.fallback_uses !== undefined && (
                          <small>Fallback resolutions {result.metrics.fallback_uses}</small>
                        )}
                        {runId && !result.error && (
                          <div className="result-actions">
                            <ExecutionDetails key={runId} api={api} runId={runId} />
                            <button
                              className="text-button"
                              disabled={replayDisabled}
                              onClick={() => void onReplay(runId, scenario, mode)}
                            >
                              Replay <ChevronRight size={13} />
                            </button>
                          </div>
                        )}
                      </>
                    ) : (
                      <span className="muted-text">—</span>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function EvaluationPage({
  api,
  scenarios,
  availableModes,
  onReplay,
  replayDisabled,
  active,
}: {
  api: ApiClient;
  scenarios: Scenario[];
  availableModes: readonly Mode[];
  onReplay: Replay;
  replayDisabled: boolean;
  active: boolean;
}) {
  const [selectedModes, setModes] = useState<Mode[]>(["rules", "llm"]);
  const [report, setReport] = useState<Evaluation | null>(null);
  const [busy, setBusy] = useState(false);
  const [evalError, setEvalError] = useState("");
  const [category, setCategory] = useState(caseCategories[0]);
  const [cases, setCases] = useState<CaseRecord[]>([]);
  const [caseStatus, setCaseStatus] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [caseError, setCaseError] = useState("");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    setCaseStatus("loading");
    setCases([]);
    api
      .cases(category, controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return;
        setCases(items);
        setCaseStatus("ready");
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setCaseError(errorMessage(error));
        setCaseStatus("error");
      });
    return () => controller.abort();
  }, [api, category, retry, active]);

  const batchModes = modes.filter(
    (mode) => selectedModes.includes(mode) && availableModes.includes(mode),
  );

  async function evaluate() {
    setBusy(true);
    setEvalError("");
    setReport(null);
    try {
      setReport(
        await api.evaluate(
          batchModes,
          scenarios.map((scenario) => scenario.id),
        ),
      );
    } catch (error) {
      setEvalError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main id="evaluation" hidden={!active} className="workspace">
      <div className="page-heading">
        <div>
          <p className="eyebrow">Simulation research</p>
          <h1>Evaluation</h1>
          <p>Compare decision modes across the demo scenarios.</p>
        </div>
      </div>
      <section className="surface evaluation-controls" aria-labelledby="batch-heading">
        <div className="panel-heading">
          <span className="heading-icon">
            <FlaskConical size={18} />
          </span>
          <div>
            <h2 id="batch-heading">Batch evaluation</h2>
            <p>
              {scenarios.length
                ? `${scenarios.length} scenarios selected`
                : "Awaiting scenario catalogue"}
            </p>
          </div>
        </div>
        <div className="batch-actions">
          <fieldset disabled={busy}>
            <legend className="field-label">Decision modes</legend>
            {modes.map((mode) => (
              <label key={mode}>
                <input
                  type="checkbox"
                  disabled={!availableModes.includes(mode)}
                  checked={batchModes.includes(mode)}
                  onChange={(event) => {
                    setModes(
                      event.currentTarget.checked
                        ? [...selectedModes, mode]
                        : selectedModes.filter((item) => item !== mode),
                    );
                  }}
                />{" "}
                {modeLabels[mode]}
                {!availableModes.includes(mode) && " (unavailable)"}
              </label>
            ))}
          </fieldset>
          <button
            className="button primary"
            onClick={() => void evaluate()}
            disabled={busy || batchModes.length === 0 || scenarios.length === 0}
          >
            <Play size={16} />
            {busy ? "Evaluating…" : "Run evaluation"}
          </button>
        </div>
        {evalError && (
          <div className="inline-error" role="alert">
            {evalError}
          </div>
        )}
        {busy && (
          <p className="panel-body muted-text" role="status">
            Running the selected scenarios. Results will appear when the batch finishes.
          </p>
        )}
      </section>
      <section className="surface" aria-labelledby="metrics-heading">
        <div className="panel-heading">
          <span className="heading-icon">
            <BarChart3 size={17} />
          </span>
          <h2 id="metrics-heading">Comparison metrics</h2>
        </div>
        <MetricTable report={report} />
      </section>
      <section className="surface" aria-labelledby="grid-heading">
        <div className="panel-heading">
          <span className="heading-icon">
            <FlaskConical size={17} />
          </span>
          <h2 id="grid-heading">Scenario results</h2>
        </div>
        {scenarios.length > 0 ? (
          <ScenarioGrid
            api={api}
            report={report}
            scenarios={scenarios}
            onReplay={onReplay}
            replayDisabled={replayDisabled}
          />
        ) : (
          <p className="panel-body muted-text">Scenario results appear here after an evaluation.</p>
        )}
      </section>
      <section className="surface" aria-labelledby="cases-heading">
        <div className="panel-heading wrap-heading">
          <span className="heading-icon">
            <BookOpen size={17} />
          </span>
          <div>
            <h2 id="cases-heading">NTSB case records</h2>
            <p>Historical cases that informed scenario design</p>
          </div>
          <select
            className="push"
            aria-label="Case category"
            value={category}
            onChange={(event) => setCategory(event.currentTarget.value)}
          >
            {caseCategories.map((item) => (
              <option key={item} value={item}>
                {humanize(item)}
              </option>
            ))}
          </select>
        </div>
        {caseStatus === "loading" && (
          <p className="panel-body muted-text" role="status">
            Loading cases…
          </p>
        )}
        {caseStatus === "error" && (
          <div className="inline-error" role="alert">
            {caseError}
            <button className="button secondary compact" onClick={() => setRetry((n) => n + 1)}>
              Retry
            </button>
          </div>
        )}
        {caseStatus === "ready" &&
          (cases.length ? (
            <div className="case-grid">
              {cases.map((record) => (
                <article key={record.ev_id} className="case-card">
                  <p className="eyebrow mono">{record.ev_id}</p>
                  <h3>{record.apt_name || record.ev_state || "NTSB case"}</h3>
                  <p className="muted-text">
                    {[record.ev_date?.split(" ")[0], record.ev_state].filter(Boolean).join(" · ")}
                  </p>
                  {record.snippet && <p>{record.snippet}</p>}
                </article>
              ))}
            </div>
          ) : (
            <p className="panel-body muted-text">No cases for this category.</p>
          ))}
      </section>
    </main>
  );
}
