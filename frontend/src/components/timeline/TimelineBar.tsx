import { BatteryLow, Clock3, Radio, UserCheck, CircleX } from "lucide-react";
import type { SimEvent } from "../../services/contract";
import { useRunStore } from "../../store/runStore";
import "../mission-instrumentation.css";

type TimelineBarProps = {
  durationHint: number;
  canInject: boolean;
  inject: (event: SimEvent) => void;
};

export function TimelineBar({ durationHint, canInject, inject }: TimelineBarProps) {
  const { frame, history, entries, reviewTime, review, run, ended } = useRunStore();
  const battery = frame.aircraft?.battery_pct;
  const earliest = history[0]?.t ?? 0;
  const current = reviewTime === null ? frame.t : Math.max(earliest, reviewTime);
  const span = Math.max(durationHint, frame.t, 1);
  return (
    <section className="surface timeline instrument-timeline" aria-labelledby="timeline-heading">
      <div className="panel-heading">
        <span className="heading-icon">
          <Clock3 size={17} aria-hidden="true" />
        </span>
        <h2 id="timeline-heading">Run timeline</h2>
        <span className="mono capsule timeline-clock">T+{current.toFixed(1)} s</span>
        {reviewTime !== null && (
          <button className="button secondary compact push" onClick={() => review(null)}>
            <Radio size={14} aria-hidden="true" /> {ended ? "Latest frame" : "Back to live"}
          </button>
        )}
      </div>
      <div className="timeline-body">
        <div className="timeline-scrubber">
          <div className="timeline-track" aria-hidden="true">
            <div className="timeline-progress" style={{ width: `${(frame.t / span) * 100}%` }} />
            {entries
              .filter((entry) => entry.t >= earliest)
              .map((entry) => (
                <span
                  key={entry.key}
                  className={`timeline-point ${entry.kind}`}
                  data-reviewed={reviewTime !== null && entry.t === current}
                  style={{ left: `${(entry.t / span) * 100}%` }}
                />
              ))}
          </div>
          <div className="time-axis mono">
            <span>0 s</span>
            <span>{span.toFixed(0)} s</span>
          </div>
          <input
            type="range"
            className="review-slider"
            aria-label="Review simulation time"
            aria-valuetext={`${current.toFixed(1)} seconds`}
            min={earliest}
            max={Math.max(earliest, frame.t)}
            step="any"
            value={current}
            disabled={history.length < 2 || frame.t <= earliest}
            onChange={(event) => review(event.currentTarget.valueAsNumber)}
          />
        </div>
        <div className="timeline-events" aria-label="Run events">
          {entries.length ? (
            entries.map((entry) => (
              <button
                key={entry.key}
                className={`event-chip ${entry.kind}`}
                data-reviewed={reviewTime !== null && entry.t === current}
                title={entry.label}
                disabled={entry.t < earliest}
                onClick={() => review(entry.t)}
              >
                <span className="mono">{entry.t.toFixed(1)} s</span>
                {entry.label}
              </button>
            ))
          ) : (
            <p className="muted-text">Events appear as the simulation runs.</p>
          )}
        </div>
      </div>
      {!run?.replay && (
        <div className="inject-row">
          <span className="field-label">Inject event</span>
          {run?.initialization && (
            <>
              <button
                className="button secondary compact"
                disabled={!canInject}
                onClick={() => inject({ type: "pilot_unresponsive" })}
              >
                Pilot unresponsive
              </button>
              <button
                className="button secondary compact"
                disabled={!canInject}
                onClick={() => inject({ type: "site_ready", site: "site_B" })}
              >
                Confirm site B ready
              </button>
            </>
          )}
          <button
            className="button secondary compact"
            disabled={!canInject}
            onClick={() => inject({ type: "site_closed", site: "site_B" })}
          >
            <CircleX size={14} aria-hidden="true" />
            Close site B
          </button>
          <button
            className="button secondary compact"
            disabled={!canInject}
            onClick={() => inject({ type: "pilot_checkin_ok" })}
          >
            <UserCheck size={14} aria-hidden="true" />
            Pilot responds
          </button>
          <button
            className="button secondary compact"
            disabled={!canInject || battery === undefined}
            onClick={() =>
              battery !== undefined &&
              inject({ type: "battery_low", pct: Math.max(0, battery - 10) })
            }
          >
            <BatteryLow size={14} aria-hidden="true" />
            Drop battery 10%
          </button>
        </div>
      )}
    </section>
  );
}
