import { z } from "zod";

export const noticeFactSchema = z.object({
  site_id: z.string().min(1),
  capability: z.enum(["landing", "charging"]),
  status: z.enum(["ready", "closed", "unknown"]),
  source_span: z.string(),
  effective_at_utc: z.iso.datetime({ offset: true }).nullable(),
  expires_at_utc: z.iso.datetime({ offset: true }).nullable(),
});
export type NoticeFact = z.infer<typeof noticeFactSchema>;
const interpretationSchema = z.object({
  facts: z.array(noticeFactSchema).max(8),
  clarification: z.string().nullable(),
  error: z.string().nullable(),
  latency_ms: z.number().nonnegative(),
});
const previewEnvelope = z.object({
  preview_id: z.string().min(1),
  model_version: z.string().nullish(),
});
const provenance = z.object({
  notice: z.record(z.string(), z.unknown()),
  scenario_utc: z.iso.datetime({ offset: true }),
  requires_confirmation: z.literal(true),
});
export const noticePreviewSchema = z.union([
  previewEnvelope.extend({ ...provenance.shape, interpretation: interpretationSchema }),
  previewEnvelope
    .extend({ interpretation: interpretationSchema.extend(provenance.shape) })
    .transform((value) => ({
      ...value,
      notice: value.interpretation.notice,
      scenario_utc: value.interpretation.scenario_utc,
      requires_confirmation: value.interpretation.requires_confirmation,
    })),
]);
export type NoticePreview = z.infer<typeof noticePreviewSchema>;
export type NoticeInput = { text: string; source: string; reported_at_utc: string };
export const noticeConfirmationSchema = z.object({ applied: z.array(z.unknown()) });
export type NoticeConfirmation = z.infer<typeof noticeConfirmationSchema>;
export interface NoticeApi {
  previewNotice(runId: string, body: NoticeInput, signal?: AbortSignal): Promise<NoticePreview>;
  confirmNotice(
    runId: string,
    previewId: string,
    facts: NoticeFact[],
    signal?: AbortSignal,
  ): Promise<NoticeConfirmation>;
}

export function normalizeNoticeUtc(value: string): string | null {
  if (!z.iso.datetime({ offset: true }).safeParse(value).success) return null;
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) ? new Date(timestamp).toISOString() : null;
}

export function factProblem(fact: NoticeFact, text: string, siteIds: string[]): string | null {
  if (!siteIds.includes(fact.site_id)) return "Select a site from this scenario's catalog.";
  if (!fact.source_span.trim() || !text.includes(fact.source_span))
    return "Evidence span must be an exact, nonempty substring of the original notice.";
  const effective = normalizeNoticeUtc(fact.effective_at_utc ?? "");
  const expires = normalizeNoticeUtc(fact.expires_at_utc ?? "");
  if (!effective || !expires)
    return "Fill both UTC dates with a timezone (Z or an explicit offset).";
  if (Date.parse(expires) <= Date.parse(effective))
    return "Expiry must be after the effective time.";
  return null;
}
