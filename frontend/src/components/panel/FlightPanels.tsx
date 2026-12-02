import {
  Activity,
  BatteryMedium,
  BrainCircuit,
  CircleCheck,
  CircleMinus,
  ListChecks,
  ShieldAlert,
} from "lucide-react";
import { modeLabels } from "../../services/contract";
import { humanize, selectFrame, useRunStore } from "../../store/runStore";
import "../mission-instrumentation.css";

export function AircraftStatusCard() {
  const { aircraft } = useRunStore(selectFrame);
  const pilot = aircraft?.pilot_status;
  const atc = aircraft?.atc_status;
  const battery = aircraft?.battery_pct;
  return (
    <section className="surface instrument-panel" aria-labelledby="aircraft-heading">
      <div className="panel-heading">
        <span className="heading-icon">
          <Activity size={17} aria-hidden="true" />
        </span>
        <h2 id="aircraft-heading">Aircraft status</h2>
      </div>
      <div className="panel-body">
        <dl className="status-pairs">
          <div>
            <dt>Pilot</dt>
            <dd className={pilot?.toUpperCase() === "UNRESPONSIVE" ? "tone-danger" : ""}>
              {pilot ? humanize(pilot) : "—"}
            </dd>
          </div>
          <div>
            <dt>ATC comms</dt>
            <dd className={atc?.toUpperCase() === "LOST" ? "tone-warn" : ""}>
              {atc ? humanize(atc) : "—"}
            </dd>
          </div>
        </dl>
        <div
          className={`battery-readout${battery !== undefined && battery <= 20 ? " is-low" : ""}`}
        >
          <div className="battery-label">
            <span>
              <BatteryMedium size={15} aria-hidden="true" /> Battery
            </span>
            <strong>{battery === undefined ? "—" : `${battery.toFixed(1)}%`}</strong>
          </div>
          <div className="battery-meter">
            {battery !== undefined && (
              <progress max={100} value={battery} aria-label="Battery percentage" />
            )}
          </div>
        </div>
        <dl className="telemetry">
          <div>
            <dt>Altitude</dt>
            <dd>
              {aircraft?.alt_m === undefined ? (
                "—"
              ) : (
                <>
                  {aircraft.alt_m.toFixed(0)} <span>m</span>
                </>
              )}
            </dd>
          </div>
          <div>
            <dt>Speed</dt>
            <dd>
              {aircraft?.speed_mps === undefined ? (
                "—"
              ) : (
                <>
                  {aircraft.speed_mps.toFixed(1)} <span>m/s</span>
                </>
              )}
            </dd>
          </div>
          <div>
            <dt>Phase</dt>
            <dd>{aircraft?.phase ? humanize(aircraft.phase) : "—"}</dd>
          </div>
        </dl>
      </div>
    </section>
  );
}

export function AIDecisionCard() {
  const { request, proposal, validation, activePlan, outcome } = useRunStore(selectFrame);
  const mode = useRunStore((state) => state.run?.mode);
  const evidence = [
    ...(request?.notices ?? []),
    ...(proposal?.procedures ?? request?.procedures ?? []),
  ];
  const awaitingProposal = request && !proposal && !validation && !outcome;
  return (
    <section className="surface instrument-panel" aria-labelledby="decision-heading">
      <div className="panel-heading">
        <span className="heading-icon">
          <BrainCircuit size={17} aria-hidden="true" />
        </span>
        <h2 id="decision-heading">AI decision</h2>
        {proposal?.latency_ms !== undefined && (
          <span className="mono capsule push">{proposal.latency_ms.toFixed(0)} ms</span>
        )}
        {proposal?.latency_ms === undefined && mode && (
          <span className="capsule push">{modeLabels[mode]}</span>
        )}
      </div>
      <div className="panel-body decision-body">
        <div
          className={`decision-verdict ${validation ? (validation.accepted ? "tone-good" : "tone-danger") : "muted-text"}`}
        >
          <div className="validator">
            {validation ? (
              validation.accepted ? (
                <CircleCheck size={15} aria-hidden="true" />
              ) : (
                <ShieldAlert size={15} aria-hidden="true" />
              )
            ) : (
              <CircleMinus size={15} aria-hidden="true" />
            )}
            <span>
              {validation
                ? validation.accepted
                  ? "Validator accepted"
                  : "Validator rejected"
                : "Awaiting validation"}
            </span>
          </div>
          {validation?.reason && <p>{humanize(validation.reason)}</p>}
        </div>
        {(activePlan || outcome) && (
          <div className="decision-result">
            {activePlan && (
              <p>
                <span className="decision-result-label">Active plan </span>
                <code>{activePlan.plan_id}</code>
                {activePlan.source && (
                  <span className="capsule">{humanize(activePlan.source)}</span>
                )}
              </p>
            )}
            {outcome && (
              <p>
                <span className="decision-result-label">Outcome </span>
                <span>
                  {humanize(outcome.outcome ?? "Run complete")}
                  {outcome.landed_site ? ` · ${outcome.landed_site}` : ""}
                  {outcome.reason ? ` · ${humanize(outcome.reason)}` : ""}
                </span>
              </p>
            )}
          </div>
        )}
        {outcome?.outcome === "unresolved" && (
          <p className="tone-warn">Recovery remains unresolved. No landing was recorded.</p>
        )}
        {outcome?.outcome === "depleted" && (
          <p className="tone-danger">Simulated battery depleted. No landing was recorded.</p>
        )}
        {!proposal && (
          <p className="muted-text">
            {awaitingProposal
              ? "Waiting for a proposal…"
              : request
                ? "No proposal received."
                : "Awaiting a decision request."}
          </p>
        )}
        {proposal && (
          <div className="decision-proposal">
            <h3>Proposal</h3>
            <div className="decision-title">
              <strong>{humanize(proposal.decision)}</strong>
              {proposal.plan_id && <code>{proposal.plan_id}</code>}
            </div>
            {proposal.rationale && <p>{proposal.rationale}</p>}
            {proposal.evidence_ids.length > 0 && (
              <div className="decision-evidence">
                <h3>Cited evidence</h3>
                <div className="evidence">
                  {proposal.evidence_ids.map((id, index) => {
                    const reference = evidence.find((item) => item.id === id);
                    return reference ? (
                      <details key={`${id}-${index}`}>
                        <summary>{id}</summary>
                        <p>{reference.text}</p>
                      </details>
                    ) : (
                      <span key={`${id}-${index}`}>{id} · Source unavailable</span>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

export function CandidatePlansTable({
  initialStatuses,
}: {
  initialStatuses: Record<string, string | undefined>;
}) {
  const { request, readiness, activePlan } = useRunStore(selectFrame);
  const plans = request?.candidate_plans;
  return (
    <section
      className="surface instrument-panel candidate-panel"
      aria-labelledby="candidate-heading"
    >
      <div className="panel-heading">
        <span className="heading-icon">
          <ListChecks size={17} aria-hidden="true" />
        </span>
        <h2 id="candidate-heading">Candidate plans</h2>
        {request && <span className="capsule push mono">v{request.state_version}</span>}
      </div>
      {plans?.length ? (
        <div className="table-scroll">
          <table aria-label="Candidate recovery plans">
            <thead>
              <tr>
                <th scope="col">Plan</th>
                <th scope="col">ETA</th>
                <th scope="col">Reserve</th>
                <th scope="col">Site</th>
              </tr>
            </thead>
            <tbody>
              {plans.map((plan) => {
                const status = readiness[plan.site] ?? initialStatuses[plan.site] ?? "unknown";
                return (
                  <tr
                    key={plan.plan_id}
                    className={activePlan?.plan_id === plan.plan_id ? "active-row" : undefined}
                  >
                    <th scope="row">
                      <code>{plan.plan_id}</code>
                      {activePlan?.plan_id === plan.plan_id && (
                        <small className="tone-good">Active</small>
                      )}
                      {!plan.reachable && <small className="tone-danger">Unreachable</small>}
                    </th>
                    <td className="mono">{plan.eta_s.toFixed(0)} s</td>
                    <td className="mono">{plan.energy_end_pct.toFixed(1)}%</td>
                    <td
                      className={
                        status === "ready"
                          ? "tone-good"
                          : status === "closed"
                            ? "tone-danger"
                            : "muted-text"
                      }
                    >
                      {humanize(status)}
                      {plan.availability_covered === false && (
                        <small className="tone-warn">Availability expires before arrival</small>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="panel-body muted-text">
          {request
            ? "No candidate plans supplied."
            : "Candidate plans appear with a decision request."}
        </p>
      )}
    </section>
  );
}
