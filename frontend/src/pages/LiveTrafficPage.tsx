import { useState } from "react";
import { Check, Crosshair, MapPinned, Plane, Radio } from "lucide-react";
import { Circle, CircleMarker, MapContainer, Tooltip } from "react-leaflet";
import { TrafficMarker, trafficStatusText, useLiveTraffic } from "../components/map/LiveTraffic";
import { TileBackdrop } from "../components/map/TileBackdrop";
import type { ApiClient } from "../services/api";
import { useSelectedAircraft } from "../hooks/useSelectedAircraft";
import { TrafficSelection } from "../components/panel/TrafficSelection";
import type { ForkResult, Mode, TrafficSnapshot } from "../services/contract";
import "./LiveTrafficPage.css";

const defaultCenter: [number, number] = [28.51, -81.3];
const decisionText = {
  review_nearby: "Review nearby traffic",
  monitor_area: "Monitor surrounding area",
  no_recent_reports: "No recent aircraft reports",
  feed_unavailable: "Live feed unavailable",
};

function LiveDecision({ snapshot }: { snapshot: TrafficSnapshot | null }) {
  const advisory = snapshot?.advisory;
  const nearest = snapshot?.aircraft.find((aircraft) => aircraft.id === advisory?.nearest_id);
  const distance = advisory?.nearest_distance_nm;
  const title = advisory ? decisionText[advisory.decision] : "Waiting for live data";
  return (
    <section className="surface live-decision" aria-labelledby="traffic-advisory-heading">
      <div className="panel-heading">
        <span className="heading-icon" aria-hidden="true">
          <Crosshair size={17} />
        </span>
        <h2 id="traffic-advisory-heading">Traffic advisory</h2>
      </div>
      <div className="panel-body" role="status">
        <h3 className={advisory?.decision === "review_nearby" ? "live-attention" : ""}>
          {snapshot && snapshot.status !== "ok" ? decisionText.feed_unavailable : title}
        </h3>
        {snapshot && snapshot.status !== "ok" ? (
          <p>{trafficStatusText[snapshot.status]}</p>
        ) : (
          advisory && (
            <>
              {advisory.decision === "no_recent_reports" ? (
                <p>adsb.fi returned no recent positions in the monitored area.</p>
              ) : (
                <dl className="live-facts">
                  <div>
                    <dt>Reports within {advisory.watch_radius_nm} NM</dt>
                    <dd>{advisory.nearby_count}</dd>
                  </div>
                  <div>
                    <dt>Closest reported aircraft</dt>
                    <dd>
                      {nearest?.callsign || nearest?.id || "—"}
                      {distance != null ? ` · ${distance.toFixed(2)} NM` : ""}
                    </dd>
                  </div>
                </dl>
              )}
            </>
          )
        )}
        <p className="muted-text">Ranges are measured from the Orlando map reference point.</p>
      </div>
    </section>
  );
}

export function LiveTrafficPage({
  api,
  onStartRun,
  forkDisabled,
}: {
  api: ApiClient;
  onStartRun: (result: ForkResult, mode: Mode) => void;
  forkDisabled: boolean;
}) {
  const [selectedId, setSelectedId] = useState<string>();
  const [refresh, setRefresh] = useState(0);
  const selected = useSelectedAircraft(api, selectedId, refresh);
  const snapshot = useLiveTraffic(api, true);
  const aircraftRows = snapshot?.aircraft ?? [];
  const mapAircraft =
    selected.aircraft && !aircraftRows.some((row) => row.id === selectedId)
      ? [...aircraftRows, selected.aircraft]
      : aircraftRows;
  const advisory = snapshot?.advisory;
  const reference: [number, number] = advisory
    ? [advisory.reference_lat, advisory.reference_lon]
    : defaultCenter;
  const fetched = snapshot?.fetched_at ? new Date(snapshot.fetched_at).toLocaleTimeString() : null;

  return (
    <main id="live" className="workspace live-traffic" data-has-selection={!!selectedId}>
      <div className="page-heading">
        <div>
          <h1>Live traffic</h1>
          <p>Live aircraft reports and traffic advisories near Orlando.</p>
        </div>
        <span className={`status-tag ${snapshot?.status === "ok" ? "tone-good" : ""}`}>
          <Radio size={15} aria-hidden="true" />
          {fetched ? `Updated ${fetched}` : snapshot ? "Feed unavailable" : "Connecting to adsb.fi"}
        </span>
      </div>
      <div className="live-traffic-grid">
        <div className="live-traffic-column">
          <section className="surface map-panel" aria-labelledby="live-map-heading">
            <div className="panel-heading">
              <span className="heading-icon" aria-hidden="true">
                <MapPinned size={18} />
              </span>
              <h2 id="live-map-heading">Orlando traffic map</h2>
            </div>
            <div className="map-canvas">
              <MapContainer
                center={reference}
                zoom={9}
                scrollWheelZoom={false}
                aria-label="Live Orlando flight map"
              >
                <TileBackdrop />
                {advisory && (
                  <Circle
                    center={reference}
                    radius={advisory.watch_radius_nm * 1852}
                    pathOptions={{ color: "var(--accent)", fillOpacity: 0.08, dashArray: "4 5" }}
                  />
                )}
                <CircleMarker
                  center={reference}
                  radius={5}
                  pathOptions={{ color: "var(--accent)" }}
                >
                  <Tooltip>Orlando reference point</Tooltip>
                </CircleMarker>
                {mapAircraft.map((aircraft) => (
                  <TrafficMarker
                    key={aircraft.id}
                    aircraft={aircraft}
                    highlighted={
                      selectedId ? aircraft.id === selectedId : aircraft.id === advisory?.nearest_id
                    }
                    onSelect={() => setSelectedId(aircraft.id)}
                  />
                ))}
              </MapContainer>
            </div>
            <div className="traffic-controls">
              <a href="https://www.adsb.fi/" target="_blank" rel="noreferrer">
                adsb.fi
              </a>
              {snapshot?.status === "ok" && <span>{snapshot.aircraft.length} aircraft shown</span>}
            </div>
          </section>
          <section className="surface" aria-label="Aircraft list">
            <div className="panel-heading">
              <h2>Observed aircraft</h2>
            </div>
            <div className="panel-body live-aircraft">
              <p className="muted-text">
                Partial feed coverage. Displayed list may be capped; selection is tracked
                separately.
              </p>
              {aircraftRows.length > 0 && (
                <ul className="live-aircraft-list">
                  {aircraftRows.map((aircraft) => {
                    const isSelected = selectedId === aircraft.id;
                    const callsign = aircraft.callsign || aircraft.id;
                    return (
                      <li key={aircraft.id}>
                        <button
                          className="live-aircraft-option"
                          aria-label={`Select ${callsign} · ${aircraft.id}`}
                          aria-pressed={isSelected}
                          onClick={() => setSelectedId(aircraft.id)}
                        >
                          <Plane size={16} aria-hidden="true" />
                          <span>
                            <strong>{callsign}</strong>
                            {aircraft.callsign && <small>{aircraft.id}</small>}
                          </span>
                          {isSelected && <Check size={16} aria-hidden="true" />}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </section>
        </div>
        <aside className="live-traffic-column" aria-label="Live traffic details">
          <TrafficSelection
            key={selectedId ?? "none"}
            api={api}
            selectedId={selectedId}
            aircraft={selected.aircraft}
            selectionError={selected.error}
            disabled={forkDisabled}
            onStartRun={onStartRun}
            onRefresh={() => setRefresh((value) => value + 1)}
          />
          <LiveDecision snapshot={snapshot} />
        </aside>
      </div>
    </main>
  );
}
