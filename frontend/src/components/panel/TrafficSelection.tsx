import { useState } from "react";
import { RefreshCw, ScanLine } from "lucide-react";
import { errorMessage, type ApiClient } from "../../services/api";
import {
  forkAssumptions,
  modeLabels,
  modes,
  type ForkResult,
  type LiveAircraft,
  type Mode,
} from "../../services/contract";
import {
  forkRejection,
  observationAge,
  useObservationClock,
} from "../../hooks/useSelectedAircraft";

export function ObservationFacts({ aircraft }: { aircraft: LiveAircraft }) {
  const now = useObservationClock();
  const age = observationAge(aircraft, now);
  return (
    <dl className="live-facts">
      <div>
        <dt>Track identity</dt>
        <dd>
          {aircraft.callsign || "Unknown callsign"} · {aircraft.id}
        </dd>
      </div>
      <div>
        <dt>Observation age</dt>
        <dd>{age === null ? "Unknown" : `${age.toFixed(1)} s`} · maximum 15 s</dd>
      </div>
      <div>
        <dt>Observed at (UTC)</dt>
        <dd>{aircraft.observed_at ?? "Unknown"}</dd>
      </div>
      <div>
        <dt>Received at (UTC)</dt>
        <dd>{aircraft.received_at ?? "Unknown"}</dd>
      </div>
      <div>
        <dt>Position</dt>
        <dd>
          {aircraft.lat.toFixed(4)}°, {aircraft.lon.toFixed(4)}°
        </dd>
      </div>
      <div>
        <dt>Altitude / reference</dt>
        <dd>
          {aircraft.alt == null ? "Unknown" : `${aircraft.alt} ft`} ·{" "}
          {aircraft.altitude_reference ?? aircraft.altitude_datum ?? "Unknown datum"}
        </dd>
      </div>
      <div>
        <dt>Groundspeed / track</dt>
        <dd>
          {aircraft.gspeed ?? "Unknown"} kt · {aircraft.track ?? "Unknown"}°
        </dd>
      </div>
      <div>
        <dt>Airborne / type</dt>
        <dd>
          {aircraft.on_ground == null ? "Unknown" : aircraft.on_ground ? "On ground" : "Airborne"} ·{" "}
          {aircraft.aircraft_type ?? "Unknown type"}
        </dd>
      </div>
      <div>
        <dt>Provider / snapshot</dt>
        <dd>
          {aircraft.provider ?? "Unknown provider"} · {aircraft.snapshot_id ?? "Unknown snapshot"}
        </dd>
      </div>
    </dl>
  );
}

export function TrafficSelection({
  api,
  aircraft,
  selectionError,
  selectedId,
  disabled,
  onStartRun,
  onRefresh,
}: {
  api: ApiClient;
  aircraft?: LiveAircraft;
  selectionError?: string;
  selectedId?: string;
  disabled: boolean;
  onStartRun: (result: ForkResult, mode: Mode) => void;
  onRefresh: () => void;
}) {
  const now = useObservationClock();
  const [review, setReview] = useState<LiveAircraft>();
  const [accepted, setAccepted] = useState(false);
  const [mode, setMode] = useState<Mode>("llm");
  const [available, setAvailable] = useState<Mode[]>([]);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const displayed = review ?? aircraft;
  const rejection = displayed
    ? forkRejection(displayed, now)
    : "Waiting for the selected observation.";
  async function prepare() {
    if (!aircraft || rejection || disabled || working) return;
    setWorking(true);
    setError("");
    try {
      const catalog = await api.scenarios();
      setAvailable(catalog.available_modes ?? modes.slice());
      setReview(aircraft);
      setAccepted(false);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setWorking(false);
    }
  }
  async function start() {
    if (
      !review?.snapshot_id ||
      rejection ||
      selectionError ||
      !accepted ||
      !available.includes(mode) ||
      disabled ||
      working
    )
      return;
    setWorking(true);
    setError("");
    try {
      const result = await api.fork({
        snapshot_id: review.snapshot_id,
        aircraft_id: review.id,
        mode,
        speed: 1,
        assumptions: forkAssumptions,
      });
      onStartRun(result, mode);
    } catch (failure) {
      setError(
        `Fork was not started. ${errorMessage(failure)} Refresh and review the observation again.`,
      );
      setReview(undefined);
      setAccepted(false);
    } finally {
      setWorking(false);
    }
  }
  return (
    <section className="surface" aria-labelledby="selected-aircraft-heading">
      <div className="panel-heading">
        <span className="heading-icon" aria-hidden="true">
          <ScanLine size={17} />
        </span>
        <h2 id="selected-aircraft-heading">Selected aircraft</h2>
      </div>
      <div className="panel-body traffic-selection">
        {!selectedId ? (
          <p className="live-selection-empty">
            Select a marker or aircraft from the list to inspect and fork.
          </p>
        ) : (
          <>
            <p className="live-reference">Observed reference · {selectedId}</p>
            <p
              className="live-observation-status"
              data-tone={
                selectionError ? "danger" : !displayed ? "pending" : rejection ? "warn" : "good"
              }
              role="status"
            >
              {selectionError
                ? `Selected observation unavailable. ${selectionError}`
                : (rejection ?? "Eligible for a generic eVTOL proxy simulation.")}
            </p>
            {displayed && <ObservationFacts aircraft={displayed} />}
            {disabled && (
              <p className="muted-text">Finish the current run before starting a fork.</p>
            )}
            <button
              className="button secondary live-refresh"
              disabled={working}
              onClick={() => {
                setReview(undefined);
                setAccepted(false);
                onRefresh();
              }}
            >
              <RefreshCw size={14} aria-hidden="true" />
              Refresh observation
            </button>
            {!review ? (
              <button
                className="button primary"
                disabled={!aircraft || !!rejection || !!selectionError || disabled || working}
                onClick={() => void prepare()}
              >
                Create simulated scenario
              </button>
            ) : (
              <div className="live-fork-review">
                <h3>Review simulation assumptions</h3>
                <p>
                  Only the reported position and heading seed the fork. The generic eVTOL proxy uses
                  synthetic performance and runs independently of later aircraft reports.
                </p>
                <ul className="live-fork-assumptions">
                  <li>Synthetic battery: 85%</li>
                  <li>Altitude override: 240 m</li>
                  <li>Speed override: 60 m/s</li>
                  <li>Simulated pilot: RESPONSIVE</li>
                  <li>Simulated ATC: CONNECTED</li>
                  <li>Fictional destination: site_A</li>
                </ul>
                <p>All sites and readiness are simulation inputs, not real landing clearance.</p>
                <p>Start at 1×. Supported overrides: altitude 120–500 m, speed 20–70 m/s.</p>
                <label>
                  <span className="field-label">Fork decision mode</span>
                  <select
                    value={mode}
                    disabled={working}
                    onChange={(e) => setMode(e.currentTarget.value as Mode)}
                  >
                    {modes.map((item) => (
                      <option key={item} value={item} disabled={!available.includes(item)}>
                        {modeLabels[item]}
                        {!available.includes(item) && " (unavailable)"}
                      </option>
                    ))}
                  </select>
                </label>
                {!available.includes(mode) && <p>Select an available decision mode.</p>}
                <label className="assumption-accept">
                  <input
                    type="checkbox"
                    checked={accepted}
                    disabled={working}
                    onChange={(e) => setAccepted(e.currentTarget.checked)}
                  />
                  I accept the generic eVTOL proxy and all synthetic assumptions above.
                </label>
                <button
                  className="button primary"
                  disabled={
                    !accepted ||
                    !!rejection ||
                    !!selectionError ||
                    disabled ||
                    working ||
                    !available.includes(mode)
                  }
                  onClick={() => void start()}
                >
                  {working ? "Starting fork…" : "Start simulated fork"}
                </button>
              </div>
            )}
          </>
        )}
        {error && (
          <p className="inline-error" role="alert">
            {error}
          </p>
        )}
      </div>
    </section>
  );
}
