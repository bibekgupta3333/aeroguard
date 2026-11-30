import { create } from "zustand";
import type {
  ActivePlan,
  ForkInitialization,
  AircraftState,
  DecisionRequest,
  Mode,
  Proposal,
  RunMessage,
  RunOutcome,
  Scenario,
  SimEvent,
  Site,
  Validation,
} from "../services/contract";
import type { Connection } from "../services/runSocket";

type Readiness = NonNullable<Site["status"]>;

export type FlightFrame = {
  t: number;
  aircraft?: AircraftState;
  request?: DecisionRequest;
  proposal?: Proposal;
  validation?: Validation;
  activePlan?: ActivePlan;
  outcome?: RunOutcome;
  readiness: Record<string, Readiness>;
};

export type TimelineEntry = { key: number; t: number; label: string; kind: RunMessage["type"] };
export type Run = {
  id: string;
  scenario: Scenario;
  mode: Mode;
  model?: string;
  replay?: boolean;
  initialization?: ForkInitialization;
};
const historyLimit = 12000;
const initialFrame: FlightFrame = { t: 0, readiness: {} };

export function humanize(value: string) {
  const words = value.replaceAll("_", " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function eventLabel(event: SimEvent) {
  if (event.message) return event.message;
  if (event.site)
    return `${event.site.replace("site_", "Site ")} · ${humanize(event.type.replace(/^site_/, ""))}`;
  return humanize(event.type);
}

function applyMessage(previous: FlightFrame, message: RunMessage): [FlightFrame, string?] {
  const payloadTime = "t" in message.data ? message.data.t : undefined;
  const frame = { ...previous, t: Math.max(previous.t, message.t ?? payloadTime ?? previous.t) };
  switch (message.type) {
    case "state":
      return [
        {
          ...frame,
          aircraft: { ...message.data, t: message.t ?? message.data.t },
          readiness: { ...frame.readiness, ...message.data.site_statuses },
        },
      ];
    case "event": {
      const { site, type } = message.data;
      if (site && (type === "site_ready" || type === "site_closed")) {
        frame.readiness = {
          ...frame.readiness,
          [site]: type === "site_ready" ? "ready" : "closed",
        };
      }
      return [frame, eventLabel(message.data)];
    }
    case "decision_request":
      return [
        { ...frame, request: message.data, proposal: undefined, validation: undefined },
        "Decision requested",
      ];
    case "proposal":
      return [
        { ...frame, proposal: message.data },
        message.data.plan_id ?? humanize(message.data.decision),
      ];
    case "validation":
      return [
        { ...frame, validation: message.data },
        message.data.accepted ? "Validator accepted" : "Validator rejected",
      ];
    case "plan_active":
      return [{ ...frame, activePlan: message.data }, `${message.data.plan_id} active`];
    case "run_end":
      return [
        { ...frame, outcome: message.data },
        humanize(message.data.outcome ?? "Run complete"),
      ];
  }
}

function olderState(frame: FlightFrame, message: RunMessage) {
  if (message.type !== "state") return false;
  const latest = frame.aircraft?.state_version;
  const incoming = message.data.state_version;
  const time = message.t ?? message.data.t;
  const previousTime = frame.aircraft?.t;
  return (
    (latest !== undefined && incoming !== undefined && incoming < latest) ||
    (time !== undefined && previousTime !== undefined && time < previousTime)
  );
}

type RunData = { frame: FlightFrame; history: FlightFrame[]; entries: TimelineEntry[] };
type RunStore = RunData & {
  run?: Run;
  reviewTime: number | null;
  connection: Connection;
  paused: boolean;
  ended: boolean;
  protocolError: boolean;
  begin: (run: Run) => void;
  loadReplay: (run: Run, messages: RunMessage[]) => void;
  ingest: (id: string, message: RunMessage) => void;
  setConnection: (connection: Connection) => void;
  setProtocolError: () => void;
  resetStream: () => void;
  setPaused: (paused: boolean) => void;
  review: (time: number | null) => void;
};

function initialData(): RunData {
  return { frame: initialFrame, history: [], entries: [] };
}

export const useRunStore = create<RunStore>((set) => ({
  ...initialData(),
  reviewTime: null,
  connection: "idle",
  paused: false,
  ended: false,
  protocolError: false,
  begin: (run) =>
    set({
      ...initialData(),
      run,
      frame: run.initialization
        ? {
            ...initialFrame,
            aircraft: {
              ...run.initialization.aircraft_state,
              pilot_status: run.initialization.assumptions.pilot_status,
              atc_status: run.initialization.assumptions.atc_status,
              route: run.scenario.normal_route,
            },
          }
        : initialFrame,
      reviewTime: null,
      connection: "connecting",
      paused: false,
      ended: false,
      protocolError: false,
    }),
  loadReplay: (run, messages) => {
    const data = initialData();
    messages.forEach((message, index) => {
      if (olderState(data.frame, message)) return;
      const [frame, label] = applyMessage(data.frame, message);
      data.frame = frame;
      data.history.push(frame);
      if (label) data.entries.push({ key: index, t: frame.t, label, kind: message.type });
    });
    set({
      ...data,
      run: { ...run, replay: true },
      reviewTime: data.history[0]?.t ?? 0,
      connection: "idle",
      paused: false,
      ended: true,
      protocolError: false,
    });
  },
  ingest: (id, message) =>
    set((state) => {
      if (state.run?.id !== id || state.ended || olderState(state.frame, message)) return state;
      const [frame, label] = applyMessage(state.frame, message);
      const history = [...state.history.slice(-(historyLimit - 1)), frame];
      const entries = label
        ? [...state.entries, { key: state.entries.length, t: frame.t, label, kind: message.type }]
        : state.entries;
      return { frame, history, entries, ended: message.type === "run_end" };
    }),
  setConnection: (connection) => set({ connection }),
  resetStream: () =>
    set({ ...initialData(), reviewTime: null, protocolError: false, connection: "connecting" }),
  setProtocolError: () => set({ protocolError: true }),
  setPaused: (paused) => set({ paused }),
  review: (reviewTime) => set({ reviewTime }),
}));

export function selectFrame(state: RunStore) {
  const time = state.reviewTime;
  if (time === null) return state.frame;
  return state.history.findLast((frame) => frame.t <= time) ?? state.history[0] ?? initialFrame;
}
