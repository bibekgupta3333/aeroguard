import { z } from "zod";

export const DEFAULT_MODEL = "gemma3:1b";
export const modes = ["rules", "llm", "llm_lora"] as const;
export type Mode = (typeof modes)[number];
export const modeLabels: Record<Mode, string> = {
  rules: "Rules",
  llm: "LLM + RAG",
  llm_lora: "LLM + RAG + LoRA",
};

const id = z.string().min(1);
const seconds = z.number().nonnegative();
const version = z.number().int().nonnegative();
const coordinates = z.object({
  lat: z.number().min(-90).max(90),
  lon: z.number().min(-180).max(180),
});
const liveAircraftSchema = coordinates.extend({
  id,
  track: z.number().min(0).max(360).nullable(),
  alt: z.number().int().nullable(),
  gspeed: z.number().nonnegative().nullable(),
  callsign: z.string().nullable(),
});
export type LiveAircraft = z.infer<typeof liveAircraftSchema>;
const trafficAdvisorySchema = z.object({
  decision: z.enum(["review_nearby", "monitor_area", "no_recent_reports", "feed_unavailable"]),
  reference_lat: z.number().min(-90).max(90),
  reference_lon: z.number().min(-180).max(180),
  watch_radius_nm: z.number().positive(),
  nearby_count: z.number().int().nonnegative(),
  nearest_id: id.nullable(),
  nearest_distance_nm: z.number().nonnegative().nullable(),
});
export const trafficSchema = z.object({
  status: z.enum(["ok", "rate_limited", "unavailable"]),
  aircraft: z.array(liveAircraftSchema),
  fetched_at: z.iso.datetime({ offset: true }).nullable(),
  refresh_seconds: z.literal(10),
  advisory: trafficAdvisorySchema.optional(),
});
export type TrafficSnapshot = z.infer<typeof trafficSchema>;

const route = z.array(coordinates);
const readiness = z.string().transform((value) => {
  const status = value.toLowerCase();
  if (status === "ready" || status === "closed") return status;
  return "unknown";
});
export const siteSchema = coordinates.extend({
  id,
  name: z.string().optional(),
  status: readiness.optional(),
});
export type Site = z.infer<typeof siteSchema>;

const eventSchema = z.object({
  t: seconds.optional(),
  type: id,
  site: id.optional(),
  notice: id.optional(),
  notice_id: id.optional(),
  message: z.string().optional(),
  pct: z.number().optional(),
});
export type SimEvent = z.infer<typeof eventSchema>;

const scenarioSchema = z.object({
  id,
  title: id,
  events: z.array(eventSchema).optional(),
  sites: z.array(siteSchema).optional(),
  normal_route: route.optional(),
  expected: z.object({ decision: id, plan: id.optional() }).optional(),
});
export type Scenario = z.infer<typeof scenarioSchema>;
export const scenariosSchema = z.union([
  z
    .array(scenarioSchema)
    .transform((scenarios) => ({ scenarios, sites: undefined, available_modes: undefined })),
  z.object({
    scenarios: z.array(scenarioSchema),
    sites: z.array(siteSchema).optional(),
    available_modes: z.array(z.enum(modes)).optional(),
  }),
]);

const aircraft = coordinates.extend({
  alt_m: z.number().optional(),
  speed_mps: z.number().nonnegative().optional(),
  heading_deg: z.number().optional(),
  battery_pct: z.number().optional(),
  phase: id.optional(),
});
const stateSchema = aircraft.extend({
  t: seconds.optional(),
  state_version: version.optional(),
  pilot_status: id.optional(),
  atc_status: id.optional(),
  site_statuses: z.record(z.string(), readiness).optional(),
  route: route.optional(),
});

const planSchema = z.object({
  plan_id: id,
  site: id,
  eta_s: seconds,
  energy_end_pct: z.number(),
  reachable: z.boolean(),
});
const evidenceList = z.array(z.object({ id, text: z.string() }));
const requestSchema = z.object({
  t: seconds.optional(),
  state_version: version,
  candidate_plans: z.array(planSchema),
  notices: evidenceList.optional(),
  procedures: evidenceList.optional(),
});
const proposalSchema = z.object({
  decision: z.enum(["SELECT_PLAN", "DEFER_TO_FALLBACK", "CONTINUE_LOST_COMMS_POLICY"]),
  plan_id: id.nullish(),
  state_version: version,
  evidence_ids: z.array(id),
  rationale: z.string(),
  latency_ms: seconds.optional(),
  procedures: evidenceList.optional(),
});
const validationSchema = z.object({
  accepted: z.boolean(),
  reason: z.string().nullish(),
  state_version: version.optional(),
});
const activeSchema = z.object({
  plan_id: id,
  site: id.optional(),
  route: route.optional(),
  source: id.optional(),
});
const outcomeSchema = z.object({
  outcome: id.optional(),
  reason: z.string().nullish(),
  landed_site: id.nullish(),
  safe_landing: z.boolean().optional(),
  correct_decision: z.boolean().optional(),
  run_id: id.optional(),
});

export const streamedMessage = z.discriminatedUnion("type", [
  z.object({ type: z.literal("state"), t: seconds.optional(), data: stateSchema }),
  z.object({ type: z.literal("event"), t: seconds.optional(), data: eventSchema }),
  z.object({ type: z.literal("decision_request"), t: seconds.optional(), data: requestSchema }),
  z.object({ type: z.literal("proposal"), t: seconds.optional(), data: proposalSchema }),
  z.object({ type: z.literal("validation"), t: seconds.optional(), data: validationSchema }),
  z.object({ type: z.literal("plan_active"), t: seconds.optional(), data: activeSchema }),
  z.object({ type: z.literal("run_end"), t: seconds.optional(), data: outcomeSchema }),
]);
export type RunMessage = z.infer<typeof streamedMessage>;
export type AircraftState = z.infer<typeof stateSchema>;
export type CandidatePlan = z.infer<typeof planSchema>;
export type DecisionRequest = z.infer<typeof requestSchema>;
export type Proposal = z.infer<typeof proposalSchema>;
export type Validation = z.infer<typeof validationSchema>;
export type ActivePlan = z.infer<typeof activeSchema>;
export type RunOutcome = z.infer<typeof outcomeSchema>;

export function parseRunMessage(value: unknown): RunMessage {
  return streamedMessage.parse(value);
}

export const startSchema = z.object({ run_id: id, model_version: id.optional() });
export const runSummarySchema = outcomeSchema.extend({
  metrics: z.record(z.string(), z.union([z.number(), z.boolean(), z.null()])).optional(),
});
export const replaySchema = z.union([
  z.array(streamedMessage),
  z.object({ messages: z.array(streamedMessage) }).transform(({ messages }) => messages),
]);

const counts = z.number().int().nonnegative();
const metricSchema = z.object({
  total_runs: counts.optional(),
  completed_runs: counts.optional(),
  errored_runs: counts.optional(),
  correct_decision_rate: z.number().min(0).max(1).nullish(),
  unnecessary_takeovers: counts.optional(),
  unsupported_assumptions: counts.optional(),
  validator_rejections: counts.optional(),
  valid_proposals: counts.optional(),
  fallback_uses: counts.optional(),
  deadline_misses: counts.optional(),
  safe_landings: counts.optional(),
  median_latency_ms: seconds.nullish(),
});
export const evaluationSchema = z.object({
  metrics: z.partialRecord(z.enum(modes), metricSchema),
  results: z.array(
    outcomeSchema.extend({
      scenario_id: id,
      mode: z.enum(modes),
      error: z.string().nullish(),
      metrics: metricSchema.optional(),
    }),
  ),
});
export type Evaluation = z.infer<typeof evaluationSchema>;
export type Metrics = z.infer<typeof metricSchema>;

const caseSchema = z.object({
  ev_id: id,
  category: id,
  ev_date: z.string().nullish(),
  ev_state: z.string().nullish(),
  apt_name: z.string().nullish(),
  ev_highest_injury: z.string().nullish(),
  snippet: z.string().nullish(),
});
export type CaseRecord = z.infer<typeof caseSchema>;
export const casesSchema = z.union([
  z.array(caseSchema),
  z.object({ cases: z.array(caseSchema) }).transform(({ cases }) => cases),
]);

export type StartRun = { scenario_id: string; mode: Mode; speed: number };
export type Control = { action: "pause" | "resume" } | { action: "inject"; event: SimEvent };
