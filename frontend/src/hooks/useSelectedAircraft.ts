import { useEffect, useState } from "react";
import { errorMessage, type ApiClient } from "../services/api";
import type { LiveAircraft } from "../services/contract";

export function useSelectedAircraft(api: ApiClient, id?: string, refresh = 0) {
  const [result, setResult] = useState<{ aircraft?: LiveAircraft; error?: string; id?: string }>(
    {},
  );
  useEffect(() => {
    setResult({ id });
    if (!id) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const aircraft = await api.selectedAircraft(id!, controller.signal);
        if (!controller.signal.aborted) {
          if (aircraft.id !== id) throw new Error("Selected aircraft identity changed.");
          setResult({ id, aircraft });
        }
      } catch (failure) {
        if (!controller.signal.aborted)
          setResult((previous) => ({
            id,
            aircraft: previous.id === id ? previous.aircraft : undefined,
            error: errorMessage(failure),
          }));
      }
      if (!controller.signal.aborted) timer = setTimeout(() => void poll(), 10_000);
    }
    void poll();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [api, id, refresh]);
  return result.id === id ? result : {};
}

export function useObservationClock() {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return now;
}

// Observation age includes time spent in the server cache and browser.
export function observationAge(aircraft: LiveAircraft, now: number): number | null {
  if (!aircraft.observed_at || !aircraft.received_at || aircraft.age_s == null) return null;
  const observed = Date.parse(aircraft.observed_at);
  const received = Date.parse(aircraft.received_at);
  if (observed > received || observed > now + 1000 || received > now + 1000) return null;
  return Math.max(0, (now - observed) / 1000, aircraft.age_s);
}

export function forkRejection(aircraft: LiveAircraft, now: number): string | null {
  if (!aircraft.snapshot_id) return "Missing server snapshot ID. Refresh the observation.";
  const age = observationAge(aircraft, now);
  if (age === null) return "Observation freshness is unknown. Timestamp and age are required.";
  if (age > 15) return "Observation is stale (maximum age 15 s). Refresh the observation.";
  if (aircraft.on_ground !== false)
    return aircraft.on_ground
      ? "Ground reports cannot be forked. Select an airborne aircraft."
      : "Airborne status is unknown. An explicit airborne report is required.";
  if (aircraft.alt == null || aircraft.gspeed == null || aircraft.track == null)
    return "Missing observed altitude, groundspeed or ground track.";
  if (aircraft.altitude_reference !== "barometric" && aircraft.altitude_datum !== "barometric")
    return "Observed barometric altitude reference is required.";
  if (aircraft.gspeed > 150 || aircraft.alt < 0 || aircraft.alt > 3000)
    return "Outside proxy envelope: maximum 150 kt groundspeed and 3,000 ft altitude.";
  const radians = Math.PI / 180;
  const a =
    Math.sin(((aircraft.lat - 28.51) * radians) / 2) ** 2 +
    Math.cos(28.51 * radians) *
      Math.cos(aircraft.lat * radians) *
      Math.sin(((aircraft.lon + 81.3) * radians) / 2) ** 2;
  const distance = 3440.065 * 2 * Math.asin(Math.sqrt(Math.min(1, a)));
  if (distance > 35) return "Outside proxy area: select a report within 35 NM of Orlando.";
  return null;
}
