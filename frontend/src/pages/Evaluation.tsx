import { useEffect, useState } from "react";
import { BookOpen, ChevronRight, FlaskConical, Play } from "lucide-react";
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
import "./Evaluation.css";

function decisionRate(metrics: Metrics) {
  return metrics.correct_decision_rate == null
    ? undefined
    : `${(metrics.correct_decision_rate * 100).toFixed(1)}%`;
}

function safeLandings(metrics: Metrics) {
  if (metrics.safe_landings === undefined || metrics.total_runs === undefined) {
    return metrics.safe_landings;
  }
  return `${metrics.safe_landings} / ${metrics.total_runs}`;
}

const metricRows: { label: string; value: (metrics: Metrics) => string | number | undefined }[] = [
  { label: "Correct decisions / attempts", value: decisionRate },
  { label: "Attempted runs", value: (m) => m.total_runs },
  { label: "Completed runs", value: (m) => m.completed_runs },
  { label: "Runs with errors", value: (m) => m.errored_runs },
  { label: "Safe landings", value: safeLandings },
  { label: "Accepted proposals", value: (m) => m.valid_proposals },
  { label: "Fallback resolutions (all sources)", value: (m) => m.fallback_uses },
  { label: "Unnecessary takeovers", value: (m) => m.unnecessary_takeovers },
  { label: "Unsupported assumptions", value: (m) => m.unsupported_assumptions },
  { label: "Validator rejections", value: (m) => m.validator_rejections },
  { label: "Watchdog activations", value: (m) => m.watchdog_activations },
  { label: "Adapter rejections", value: (m) => m.adapter_rejections },
  { label: "Deadline misses", value: (m) => m.deadline_misses },
  {
    label: "Median latency",
    value: (m) =>
      m.median_latency_ms == null ? undefined : `${m.median_latency_ms.toFixed(0)} ms`,
  },
];
const caseCategories = ["pilot_incapacitation", "comms_loss", "diversion", "forced_landing"];

function BatchSummary({ report, reportModes }: { report: Evaluation; reportModes: Mode[] }) {
  return (
    <div className="evaluation-summary">
      {reportModes.map((mode) => {
        const metrics = report.metrics[mode] ?? {};
        return (
          <article key={mode} className="evaluation-summary-card">
            <h3>{modeLabels[mode]}</h3>
            <dl>
              <div className="evaluation-summary-lead">
                <dt>Expected decision match</dt>
                <dd>{decisionRate(metrics) ?? "—"}</dd>
              </div>
              <div>
                <dt>Attempted runs</dt>
                <dd>{metrics.total_runs ?? "—"}</dd>
              </div>
              <div>
                <dt>Run errors</dt>
                <dd>{metrics.errored_runs ?? "—"}</dd>
              </div>
              <div>
                <dt>Safe landings</dt>
                <dd>{safeLandings(metrics) ?? "—"}</dd>
              </div>
              <div>
                <dt>Proposals accepted</dt>
                <dd>{metrics.valid_proposals ?? "—"}</dd>
              </div>
              <div>
                <dt>Fallback resolutions</dt>
                <dd>{metrics.fallback_uses ?? "—"}</dd>
              </div>
            </dl>
          </article>
        );
      })}
    </div>
  );
}

function MetricTable({ report, reportModes }: { report: Evaluation; reportModes: Mode[] }) {
  return (
    <div
      className="evaluation-table-scroll"
      role="region"
      aria-label="Comparison metrics"
      tabIndex={0}
    >
      <table className="evaluation-metrics" aria-label="Evaluation metrics">
        <thead>
          <tr>
            <th scope="col">Metric</th>
            {reportModes.map((mode) => (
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
              {reportModes.map((mode) => (
                <td key={mode}>{value(report.metrics[mode] ?? {}) ?? "—"}</td>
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
        <small className="evaluation-journal" role="status">
          Fallback activations {details.fallback} · Watchdog activations {details.watchdog}
        </small>
      ) : (
        <button
          type="button"
          className="evaluation-action"
          disabled={loading}
          onClick={() => void inspect()}
        >
          {loading ? "Checking journal…" : "Check execution"}
        </button>
      )}
      {failure && (
        <small className="evaluation-journal evaluation-error" role="alert">
          {failure}
        </small>
      )}
    </>
  );
}

function ScenarioGrid({
  api,
  report,
  reportModes,
  scenarios,
  onReplay,
  replayDisabled,
}: {
  api: ApiClient;
  report: Evaluation;
  reportModes: Mode[];
  scenarios: Scenario[];
  onReplay: Replay;
  replayDisabled: boolean;
}) {
  return (
    <div
      className="evaluation-table-scroll"
      role="region"
      aria-label="Per-scenario comparison"
      tabIndex={0}
    >
      <table className="evaluation-scenarios" aria-label="Scenario results">
        <thead>
          <tr>
            <th scope="col">Scenario</th>
            {reportModes.map((mode) => (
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
                <span className="evaluation-scenario-id">{scenario.id.split("_")[0]}</span>
                {scenario.title}
              </th>
              {reportModes.map((mode) => {
                const result = report.results.find(
                  (item) => item.scenario_id === scenario.id && item.mode === mode,
                );
                const runId = result?.run_id;
                return (
                  <td key={mode}>
                    {result ? (
                      <>
                        <strong
                          className="evaluation-outcome"
                          data-state={
                            result.error
                              ? "error"
                              : result.correct_decision === false
                                ? "mismatch"
                                : result.correct_decision
                                  ? "match"
                                  : undefined
                          }
                        >
                          {result.error
                            ? "Error"
                            : result.correct_decision === undefined
                              ? "Complete"
                              : result.correct_decision
                                ? "Expected decision matched"
                                : "Expected decision differed"}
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
                          <div className="evaluation-result-actions">
                            <button
                              type="button"
                              className="evaluation-action evaluation-replay"
                              disabled={replayDisabled}
                              onClick={() => void onReplay(runId, scenario, mode)}
                            >
                              Replay <ChevronRight size={14} aria-hidden="true" />
                            </button>
                            <ExecutionDetails key={runId} api={api} runId={runId} />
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
  const reportModes = report
    ? modes.filter(
        (mode) => report.metrics[mode] || report.results.some((result) => result.mode === mode),
      )
    : [];
  const plannedRuns = scenarios.length * batchModes.length;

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
    <main id="evaluation" hidden={!active} className="workspace evaluation-page">
      <header className="evaluation-intro">
        <h1>Evaluation</h1>
        <p>Compare decision modes in the recovery simulator.</p>
      </header>
      <section className="surface" aria-labelledby="batch-heading">
        <div className="evaluation-heading">
          <span className="evaluation-icon">
            <FlaskConical size={18} aria-hidden="true" />
          </span>
          <div>
            <h2 id="batch-heading">Batch evaluation</h2>
            <p>
              {scenarios.length
                ? `${scenarios.length} ${scenarios.length === 1 ? "scenario" : "scenarios"} · ${plannedRuns} planned ${plannedRuns === 1 ? "run" : "runs"}`
                : "Awaiting scenario catalogue"}
            </p>
          </div>
        </div>
        <div className="evaluation-controls">
          <fieldset disabled={busy}>
            <legend>Decision modes</legend>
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
                />
                {modeLabels[mode]}
                {!availableModes.includes(mode) && " (unavailable)"}
              </label>
            ))}
          </fieldset>
          <button
            type="button"
            className="evaluation-action evaluation-run"
            onClick={() => void evaluate()}
            disabled={busy || batchModes.length === 0 || scenarios.length === 0}
          >
            <Play size={16} aria-hidden="true" />
            {busy ? "Evaluating…" : "Run evaluation"}
          </button>
        </div>
        {evalError && (
          <div className="evaluation-notice evaluation-error" role="alert">
            {evalError}
          </div>
        )}
        {busy && (
          <p className="evaluation-notice" role="status">
            Running the selected scenarios. Results will appear when the batch finishes.
          </p>
        )}
      </section>
      <section className="surface" aria-labelledby="summary-heading">
        <div className="evaluation-heading">
          <div>
            <h2 id="summary-heading">Batch summary</h2>
            <p>
              Expected decision match compares the simulator’s final action and plan with the
              scenario’s expected decision. A match can include fallback.
            </p>
          </div>
        </div>
        {report && reportModes.length > 0 ? (
          <>
            <BatchSummary report={report} reportModes={reportModes} />
            <p className="evaluation-note">— indicates an unreported value.</p>
          </>
        ) : (
          !busy && (
            <p className="evaluation-notice" role="status">
              {report ? "The batch returned no results." : "Run an evaluation to see results here."}
            </p>
          )
        )}
      </section>
      {report && reportModes.length > 0 && (
        <>
          <section className="surface" aria-labelledby="metrics-heading">
            <div className="evaluation-heading">
              <h2 id="metrics-heading">Comparison metrics</h2>
            </div>
            <MetricTable report={report} reportModes={reportModes} />
          </section>
          <section className="surface" aria-labelledby="grid-heading">
            <div className="evaluation-heading">
              <div>
                <h2 id="grid-heading">Scenario results</h2>
                {report.results.length > 0 && (
                  <p className="evaluation-scroll-hint">
                    Scroll the table if columns are off-screen.
                  </p>
                )}
              </div>
            </div>
            {report.results.length ? (
              <ScenarioGrid
                api={api}
                report={report}
                reportModes={reportModes}
                scenarios={scenarios}
                onReplay={onReplay}
                replayDisabled={replayDisabled}
              />
            ) : (
              <p className="evaluation-notice">The batch returned no scenario records.</p>
            )}
          </section>
        </>
      )}
      <section className="surface" aria-labelledby="cases-heading">
        <div className="evaluation-heading evaluation-case-heading">
          <span className="evaluation-icon">
            <BookOpen size={17} aria-hidden="true" />
          </span>
          <div className="evaluation-case-title">
            <h2 id="cases-heading">NTSB case records</h2>
            <p>Historical records for scenario design context.</p>
          </div>
          <label className="evaluation-case-filter">
            Case category
            <select value={category} onChange={(event) => setCategory(event.currentTarget.value)}>
              {caseCategories.map((item) => (
                <option key={item} value={item}>
                  {humanize(item)}
                </option>
              ))}
            </select>
          </label>
        </div>
        {caseStatus === "loading" && (
          <p className="evaluation-notice" role="status">
            Loading cases…
          </p>
        )}
        {caseStatus === "error" && (
          <div className="evaluation-notice evaluation-error" role="alert">
            {caseError}
            <button
              type="button"
              className="evaluation-action"
              onClick={() => setRetry((n) => n + 1)}
            >
              Retry
            </button>
          </div>
        )}
        {caseStatus === "ready" &&
          (cases.length ? (
            <div className="evaluation-cases">
              {cases.map((record) => (
                <article key={record.ev_id} className="case-card">
                  <p className="evaluation-case-id">{record.ev_id}</p>
                  <h3>{record.apt_name || record.ev_state || "NTSB case"}</h3>
                  {(record.ev_date || (record.apt_name && record.ev_state)) && (
                    <p className="evaluation-case-meta">
                      {[record.ev_date?.split(" ")[0], record.apt_name && record.ev_state]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                  )}
                  {record.snippet && <p className="evaluation-case-excerpt">{record.snippet}</p>}
                </article>
              ))}
            </div>
          ) : (
            <p className="evaluation-notice" role="status">
              No cases for this category.
            </p>
          ))}
      </section>
    </main>
  );
}
