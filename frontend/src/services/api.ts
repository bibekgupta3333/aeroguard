import { z } from "zod";
import {
  casesSchema,
  forkSchema,
  liveAircraftSchema,
  type ForkRequest,
  evaluationSchema,
  replaySchema,
  runSummarySchema,
  scenariosSchema,
  startSchema,
  trafficSchema,
  type Control,
  type Mode,
  type StartRun,
} from "./contract";

import {
  noticePreviewSchema,
  noticeConfirmationSchema,
  type NoticeInput,
  type NoticeFact,
} from "./noticeContract";

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "Unexpected error";
}

export class ApiClient {
  constructor(
    private readonly base = "",
    private readonly request = globalThis.fetch.bind(globalThis),
  ) {}

  private async json<T>(path: string, schema: z.ZodType<T>, options: RequestInit = {}): Promise<T> {
    const response = await this.request(this.base + path, options);
    if (!response.ok) {
      const body = await response.json().catch(() => undefined);
      const detail = typeof body?.detail === "string" ? ` · ${body.detail}` : "";
      throw new Error(`${path} returned HTTP ${response.status}${detail}`);
    }
    const parsed = schema.safeParse(await response.json().catch(() => undefined));
    if (!parsed.success) {
      const field = parsed.error.issues[0]?.path.join(".");
      throw new Error(`Unexpected response from ${path}${field ? ` at ${field}` : ""}.`);
    }
    return parsed.data;
  }

  private post(body: unknown, signal?: AbortSignal): RequestInit {
    return {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    };
  }

  scenarios(signal?: AbortSignal) {
    return this.json("/api/scenarios", scenariosSchema, { signal });
  }

  traffic(signal?: AbortSignal) {
    return this.json("/api/traffic", trafficSchema, { signal });
  }

  selectedAircraft(id: string, signal?: AbortSignal) {
    return this.json(`/api/traffic/aircraft/${encodeURIComponent(id)}`, liveAircraftSchema, {
      signal,
    });
  }

  fork(body: ForkRequest) {
    return this.json("/api/scenario-forks", forkSchema, this.post(body));
  }

  start(body: StartRun) {
    return this.json("/api/runs", startSchema, this.post(body));
  }

  previewNotice(runId: string, body: NoticeInput, signal?: AbortSignal) {
    return this.json(
      `/api/runs/${encodeURIComponent(runId)}/notices/preview`,
      noticePreviewSchema,
      this.post(body, signal),
    );
  }

  confirmNotice(runId: string, previewId: string, facts: NoticeFact[], signal?: AbortSignal) {
    return this.json(
      `/api/runs/${encodeURIComponent(runId)}/notices/${encodeURIComponent(previewId)}/confirm`,
      noticeConfirmationSchema,
      this.post({ confirmed: true, facts }, signal),
    );
  }

  async control(runId: string, body: Control) {
    const path = `/api/runs/${encodeURIComponent(runId)}/control`;
    const response = await this.request(this.base + path, this.post(body));
    if (!response.ok) throw new Error(`Control request returned HTTP ${response.status}.`);
  }

  summary(runId: string, signal?: AbortSignal) {
    return this.json(`/api/runs/${encodeURIComponent(runId)}`, runSummarySchema, { signal });
  }

  replay(runId: string, signal?: AbortSignal) {
    return this.json(`/api/runs/${encodeURIComponent(runId)}/replay`, replaySchema, { signal });
  }

  evaluate(modes: Mode[], scenarioIds: string[], signal?: AbortSignal) {
    return this.json(
      "/api/eval",
      evaluationSchema,
      this.post({ modes, scenario_ids: scenarioIds }, signal),
    );
  }

  cases(category: string, signal?: AbortSignal) {
    const query = new URLSearchParams({ category });
    return this.json(`/api/cases?${query}`, casesSchema, { signal });
  }
}
