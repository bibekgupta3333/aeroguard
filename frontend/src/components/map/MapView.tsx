import { useEffect, useMemo, useState } from "react";
import { divIcon, type LatLngTuple } from "leaflet";
import { LocateFixed, MapPinned, Plane, Radio } from "lucide-react";
import { MapContainer, Marker, Polyline, Tooltip, ZoomControl, useMap } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import type { ApiClient } from "../../services/api";
import type { Scenario, Site } from "../../services/contract";
import { humanize, selectFrame, useRunStore } from "../../store/runStore";

import { LiveTrafficControls, TrafficMarker, useLiveTraffic } from "./LiveTraffic";
import {
  useSelectedAircraft,
  useObservationClock,
  observationAge,
} from "../../hooks/useSelectedAircraft";
import { ObservationFacts } from "../panel/TrafficSelection";
import { TileBackdrop } from "./TileBackdrop";

const orlando: LatLngTuple = [28.51, -81.3];
const demoSites: Site[] = [
  { id: "site_A", name: "Vertiport A (destination)", lat: 28.5383, lon: -81.3792 },
  { id: "site_B", name: "Vertiport B (alternate)", lat: 28.4312, lon: -81.3081 },
  { id: "site_C", name: "Hospital pad C", lat: 28.6024, lon: -81.2001 },
];
const siteIcons = {
  ready: divIcon({ className: "site-icon ready", html: "✓", iconSize: [28, 28] }),
  closed: divIcon({ className: "site-icon closed", html: "×", iconSize: [28, 28] }),
  unknown: divIcon({ className: "site-icon unknown", html: "?", iconSize: [28, 28] }),
};

function MapViewport({ points, fit }: { points: LatLngTuple[]; fit: number }) {
  const map = useMap();
  useEffect(() => {
    const container = map.getContainer();
    let fittedCompact: boolean | undefined;
    const layout = () => {
      if (!container.clientWidth || !container.clientHeight) return;
      map.invalidateSize({ pan: false });
      const compact = container.clientWidth < 450;
      if (fittedCompact !== compact) {
        if (points.length) {
          map.fitBounds(points, { padding: compact ? [62, 42] : [70, 60], maxZoom: 13 });
        } else {
          map.setView(orlando, 11);
        }
        fittedCompact = compact;
      }
    };
    layout();
    const resize = new ResizeObserver(layout);
    resize.observe(container);
    return () => resize.disconnect();
  }, [map, points, fit]);
  return null;
}

function AircraftMarker({ lat, lon, heading }: { lat: number; lon: number; heading?: number }) {
  const degrees = Number.isFinite(heading) ? heading : 0;
  const icon = useMemo(
    () =>
      divIcon({
        className: "aircraft-icon",
        iconSize: [40, 40],
        html: `<span class="aircraft-glyph" style="transform:rotate(${degrees}deg)">▲</span>`,
      }),
    [degrees],
  );
  return (
    <Marker position={[lat, lon]} icon={icon} zIndexOffset={1000} alt="Aircraft">
      <Tooltip direction="top" offset={[0, -18]}>
        Simulated eVTOL
      </Tooltip>
    </Marker>
  );
}

export function MapView({
  scenario,
  catalogSites,
  api,
  active,
}: {
  scenario?: Scenario;
  catalogSites?: Site[];
  api: ApiClient;
  active: boolean;
}) {
  const frame = useRunStore(selectFrame);
  const run = useRunStore((state) => state.run);
  const reviewTime = useRunStore((state) => state.reviewTime);
  const connected = useRunStore((state) => state.connection === "connected" && !state.ended);
  const paused = useRunStore((state) => state.paused);
  const [fit, setFit] = useState(0);
  const [trafficEnabled, setTrafficEnabled] = useState(false);
  const trafficSuspended = Boolean(run?.replay || reviewTime !== null);
  const traffic = useLiveTraffic(api, active && trafficEnabled && !trafficSuspended);
  const initialization = run?.initialization;
  const selected = useSelectedAircraft(
    api,
    active && !trafficSuspended ? initialization?.observation.id : undefined,
  );
  const reference = initialization ? (selected.aircraft ?? initialization.observation) : undefined;
  const now = useObservationClock();
  const referenceAge = reference ? observationAge(reference, now) : null;
  const [observedTrail, setObservedTrail] = useState<{ id?: string; points: LatLngTuple[] }>({
    points: [],
  });
  useEffect(() => {
    if (!reference || !run) return;
    setObservedTrail((previous) => {
      const points = previous.id === run.id ? previous.points : [];
      const last = points.at(-1);
      if (last?.[0] === reference.lat && last?.[1] === reference.lon) return previous;
      return { id: run.id, points: [...points.slice(-119), [reference.lat, reference.lon]] };
    });
  }, [reference, run]);
  const activeScenario = run?.scenario ?? scenario;
  const sites = activeScenario?.sites ?? catalogSites ?? demoSites;
  const nominal = activeScenario?.normal_route;
  const route =
    frame.activePlan?.route ?? frame.aircraft?.route ?? (frame.activePlan ? undefined : nominal);
  const points = useMemo(
    () => [...sites, ...(nominal ?? [])].map(({ lat, lon }) => [lat, lon] as LatLngTuple),
    [sites, nominal],
  );
  const aircraft = frame.aircraft;
  const status =
    run?.replay || reviewTime !== null
      ? "Replay"
      : connected
        ? paused
          ? "Paused"
          : "Live telemetry"
        : run
          ? "Telemetry"
          : "Standby";

  return (
    <section className="surface map-panel" aria-labelledby="map-heading">
      <div className="panel-heading">
        <span className="heading-icon">
          <MapPinned size={18} />
        </span>
        <div>
          <h2 id="map-heading">Flight map</h2>
          <p>{activeScenario?.title ?? "Orlando simulation area"}</p>
        </div>
        <span className={`status-tag push ${status === "Live telemetry" ? "tone-good" : ""}`}>
          <Radio size={13} /> {status}
        </span>
      </div>
      <div className="map-canvas">
        <MapContainer
          center={orlando}
          zoom={11}
          zoomControl={false}
          scrollWheelZoom={false}
          aria-label="Simulation flight map"
        >
          <MapViewport points={points} fit={fit} />
          <TileBackdrop />
          <ZoomControl position="topright" />
          {reference && !trafficSuspended && (
            <>
              <TrafficMarker aircraft={reference} highlighted />
              {observedTrail.id === run?.id && (
                <Polyline
                  positions={observedTrail.points}
                  pathOptions={{ color: "#6556ae", weight: 2, dashArray: "3 6" }}
                />
              )}
            </>
          )}
          {traffic?.aircraft
            .filter((aircraft) => aircraft.id !== reference?.id)
            .map((aircraft) => <TrafficMarker key={aircraft.id} aircraft={aircraft} />)}
          {frame.activePlan && nominal && (
            <Polyline
              positions={nominal.map(({ lat, lon }) => [lat, lon])}
              pathOptions={{ color: "#576b80", weight: 2, dashArray: "6 8" }}
            />
          )}
          {route && (
            <Polyline
              positions={route.map(({ lat, lon }) => [lat, lon])}
              pathOptions={{
                className: "simulated-route",
                color: frame.activePlan ? "#a0550c" : "#006e66",
                weight: 4,
                dashArray: frame.activePlan ? undefined : "8 7",
              }}
            />
          )}
          {sites.map((site) => {
            const status = frame.readiness[site.id] ?? site.status ?? "unknown";
            return (
              <Marker
                key={site.id}
                position={[site.lat, site.lon]}
                icon={siteIcons[status]}
                alt={site.name ?? site.id}
              >
                <Tooltip permanent direction="bottom" offset={[0, 13]}>
                  {site.name ?? site.id} · {humanize(status)}
                </Tooltip>
              </Marker>
            );
          })}
          {aircraft && (
            <AircraftMarker lat={aircraft.lat} lon={aircraft.lon} heading={aircraft.heading_deg} />
          )}
        </MapContainer>
        <button
          className="map-reset"
          type="button"
          title="Fit map to scenario"
          aria-label="Fit map to scenario"
          onClick={() => setFit((value) => value + 1)}
        >
          <LocateFixed size={17} />
        </button>
      </div>
      <div className="map-legend">
        <span>
          <i className="legend-dot good" />
          Ready
        </span>
        <span>
          <i className="legend-dot danger" />
          Closed
        </span>
        <span>
          <i className="legend-dot muted" />
          Unknown
        </span>
        <span>
          <i className="legend-line" />
          Planned route
        </span>
        <span>
          <i className="legend-line recovery" />
          Recovery route
        </span>
        {aircraft && (
          <span className="push coordinates">
            <Plane size={13} /> {aircraft.lat.toFixed(4)}°, {aircraft.lon.toFixed(4)}°
          </span>
        )}
      </div>
      {reference && (
        <details className="observed-reference">
          <summary>
            Observed reference · {reference.callsign || reference.id} ·{" "}
            {trafficSuspended
              ? "hidden during replay"
              : selected.error
                ? "unavailable"
                : referenceAge === null
                  ? "age unknown"
                  : `${referenceAge.toFixed(1)} s${referenceAge > 15 ? " · stale" : ""}`}
          </summary>
          <p>
            Purple dashed: observed trajectory. Teal/orange: simulated fork route. Reports never
            steer the simulation.
          </p>
          {selected.error && <p role="status">{selected.error}</p>}
          <ObservationFacts aircraft={reference} />
        </details>
      )}
      <LiveTrafficControls
        enabled={trafficEnabled}
        suspended={trafficSuspended}
        snapshot={traffic}
        setEnabled={setTrafficEnabled}
      />
    </section>
  );
}
