import { useEffect, useMemo, useState } from "react";
import { divIcon } from "leaflet";
import { Marker, Tooltip } from "react-leaflet";
import type { ApiClient } from "../../services/api";
import type { LiveAircraft, TrafficSnapshot } from "../../services/contract";

export const trafficStatusText = {
  rate_limited: "adsb.fi is limiting requests.",
  unavailable: "Live traffic is temporarily unavailable.",
};

export function useLiveTraffic(api: ApiClient, enabled: boolean) {
  const [snapshot, setSnapshot] = useState<TrafficSnapshot | null>(null);

  useEffect(() => {
    setSnapshot(null);
    if (!enabled) return;

    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function poll() {
      let delay = 10;
      try {
        const latest = await api.traffic(controller.signal);
        if (controller.signal.aborted) return;
        setSnapshot(latest);
        delay = latest.refresh_seconds;
      } catch {
        if (controller.signal.aborted) return;
        setSnapshot({ status: "unavailable", aircraft: [], fetched_at: null, refresh_seconds: 10 });
      }
      timer = setTimeout(() => void poll(), delay * 1000);
    }

    timer = setTimeout(() => void poll(), 0);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [api, enabled]);

  return enabled ? snapshot : null;
}

export function LiveTrafficControls({
  enabled,
  suspended,
  snapshot,
  setEnabled,
}: {
  enabled: boolean;
  suspended: boolean;
  snapshot: TrafficSnapshot | null;
  setEnabled: (enabled: boolean) => void;
}) {
  let message = "";
  if (enabled) {
    if (suspended) message = "Hidden during replay.";
    else if (!snapshot) message = "Loading Orlando traffic…";
    else if (snapshot.status !== "ok") message = trafficStatusText[snapshot.status];
    else {
      const count = snapshot.aircraft.length;
      const time = snapshot.fetched_at && new Date(snapshot.fetched_at).toLocaleTimeString();
      message = count ? `${count} tracked near Orlando` : "No aircraft reported near Orlando";
      if (time) message += ` · ${time}`;
    }
  }
  return (
    <div className="traffic-controls">
      <label>
        <input
          type="checkbox"
          checked={enabled}
          disabled={suspended}
          onChange={(event) => setEnabled(event.currentTarget.checked)}
        />
        Show live traffic
      </label>
      <a href="https://www.adsb.fi/" target="_blank" rel="noreferrer">
        adsb.fi
      </a>
      {message && <span role="status">{message}</span>}
    </div>
  );
}

export function TrafficMarker({
  aircraft,
  highlighted = false,
  onSelect,
}: {
  aircraft: LiveAircraft;
  highlighted?: boolean;
  onSelect?: () => void;
}) {
  const heading = aircraft.track ?? 0;
  const label = aircraft.callsign?.trim() || `Aircraft ${aircraft.id}`;
  const icon = useMemo(
    () =>
      divIcon({
        className: highlighted ? "traffic-icon traffic-highlight" : "traffic-icon",
        html: `<span aria-hidden="true" style="transform:rotate(${heading}deg)">✈</span>`,
        iconSize: [24, 24],
      }),
    [heading, highlighted],
  );
  return (
    <Marker
      position={[aircraft.lat, aircraft.lon]}
      icon={icon}
      alt={`Live traffic: ${label}`}
      title={`Live traffic: ${label}`}
      zIndexOffset={-100}
      eventHandlers={onSelect ? { click: onSelect } : undefined}
    >
      <Tooltip direction="top">
        <strong>{label}</strong>
        {aircraft.alt !== null && <> · {aircraft.alt.toLocaleString()} ft</>}
        {aircraft.gspeed !== null && <> · {aircraft.gspeed} kt</>}
      </Tooltip>
    </Marker>
  );
}
