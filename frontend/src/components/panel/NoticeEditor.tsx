import { useEffect, useRef, useState } from "react";
import type { Site } from "../../services/contract";
import { errorMessage } from "../../services/api";
import {
  factProblem,
  normalizeNoticeUtc,
  type NoticeApi,
  type NoticeFact,
  type NoticeInput,
  type NoticePreview,
} from "../../services/noticeContract";
import "./NoticeEditor.css";

type Props = { api: NoticeApi; runId: string; sites: Site[]; disabled?: boolean };

export function NoticeEditor(props: Props) {
  return <RunNoticeEditor key={props.runId} {...props} />;
}

function RunNoticeEditor({ api, runId, sites, disabled = false }: Props) {
  const [input, setInput] = useState<NoticeInput>(() => ({
    text: "",
    source: "",
    reported_at_utc: new Date().toISOString(),
  }));
  const [preview, setPreview] = useState<NoticePreview>();
  const [facts, setFacts] = useState<NoticeFact[]>([]);
  const [accepted, setAccepted] = useState(false);
  const [pending, setPending] = useState<"preview" | "confirm">();
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [delayed, setDelayed] = useState(false);
  const request = useRef<AbortController>();
  const siteIds = [...new Set(sites.map((site) => site.id))];
  const reportedUtc = normalizeNoticeUtc(input.reported_at_utc);
  const problems = facts.map((fact) => factProblem(fact, input.text, siteIds));
  const canPreview =
    !!input.text.trim() && !!input.source.trim() && !!reportedUtc && !disabled && !pending;
  const canConfirm =
    !!preview &&
    facts.length > 0 &&
    facts.length <= 8 &&
    !problems.some(Boolean) &&
    accepted &&
    !disabled &&
    !pending;

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (disabled) {
      request.current?.abort();
      setPending(undefined);
      setAccepted(false);
    }
  }, [disabled]);
  useEffect(() => {
    setDelayed(false);
    if (!pending) return;
    const timer = setTimeout(() => setDelayed(true), 5000);
    return () => clearTimeout(timer);
  }, [pending]);

  function changeInput(field: keyof NoticeInput, value: string) {
    request.current?.abort();
    setPending(undefined);
    setInput((previous) => ({ ...previous, [field]: value }));
    setPreview(undefined);
    setFacts([]);
    setAccepted(false);
    setError("");
    setMessage("");
  }
  function changeFact(index: number, patch: Partial<NoticeFact>) {
    setFacts((previous) =>
      previous.map((fact, position) => (position === index ? { ...fact, ...patch } : fact)),
    );
    setAccepted(false);
    setError("");
    setMessage("");
  }
  async function getPreview() {
    if (!canPreview || !reportedUtc) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setPending("preview");
    setError("");
    setMessage("");
    setAccepted(false);
    setPreview(undefined);
    setFacts([]);
    try {
      const result = await api.previewNotice(
        runId,
        { ...input, reported_at_utc: reportedUtc },
        controller.signal,
      );
      if (controller.signal.aborted) return;
      setPreview(result);
      setFacts(
        (result.interpretation.error ? [] : result.interpretation.facts).map((fact) => ({
          ...fact,
          effective_at_utc: fact.effective_at_utc
            ? normalizeNoticeUtc(fact.effective_at_utc)
            : null,
          expires_at_utc: fact.expires_at_utc ? normalizeNoticeUtc(fact.expires_at_utc) : null,
        })),
      );
    } catch (failure) {
      if (!controller.signal.aborted) setError(`Preview unavailable. ${errorMessage(failure)}`);
    } finally {
      if (!controller.signal.aborted) setPending(undefined);
    }
  }
  async function confirm() {
    if (!canConfirm || !preview) return;
    const controller = new AbortController();
    request.current = controller;
    setPending("confirm");
    setError("");
    setMessage("");
    try {
      const result = await api.confirmNotice(
        runId,
        preview.preview_id,
        facts.map((fact) => ({
          ...fact,
          effective_at_utc: normalizeNoticeUtc(fact.effective_at_utc!),
          expires_at_utc: normalizeNoticeUtc(fact.expires_at_utc!),
        })),
        controller.signal,
      );
      if (controller.signal.aborted) return;
      setMessage(
        `${result.applied.length} simulated fact(s) submitted. Runtime availability updates arrive on the next simulation tick; future facts take effect at their scheduled time.`,
      );
      setPreview(undefined);
      setFacts([]);
      setAccepted(false);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(`Confirmation failed. ${errorMessage(failure)} Review before retrying.`);
        setAccepted(false);
      }
    } finally {
      if (!controller.signal.aborted) setPending(undefined);
    }
  }
  function cancel() {
    const confirming = pending === "confirm";
    request.current?.abort();
    setPending(undefined);
    setAccepted(false);
    setMessage(
      confirming
        ? "Confirmation request cancelled locally. The server may already have received it; check runtime availability before retrying."
        : "Preview request cancelled. You can edit and retry.",
    );
  }
  return (
    <section className="surface notice-editor" aria-labelledby="notice-editor-heading">
      <div className="panel-heading">
        <h2 id="notice-editor-heading">Written notice · simulation only</h2>
      </div>
      <div className="panel-body notice-editor-body">
        <p>
          Run {runId}. Preview, correct and explicitly confirm facts for this simulated fork.
          Interpretation does not establish real operational readiness.
        </p>
        <label>
          Original notice text
          <textarea
            rows={4}
            maxLength={4000}
            value={input.text}
            onChange={(event) => changeInput("text", event.currentTarget.value)}
            disabled={pending === "confirm"}
          />
        </label>
        <div className="notice-fields">
          <label>
            Notice source
            <input
              type="text"
              maxLength={4000}
              value={input.source}
              onChange={(event) => changeInput("source", event.currentTarget.value)}
              disabled={pending === "confirm"}
            />
          </label>
          <label>
            External reported time (UTC with timezone)
            <input
              type="text"
              value={input.reported_at_utc}
              placeholder="2026-11-30T12:00:00Z"
              onChange={(event) => changeInput("reported_at_utc", event.currentTarget.value)}
              disabled={pending === "confirm"}
            />
          </label>
        </div>
        {!reportedUtc && (
          <p role="status">
            Reported time requires an ISO date with Z or an explicit timezone offset.
          </p>
        )}
        <div className="notice-actions">
          <button
            className="button secondary compact"
            disabled={!canPreview}
            onClick={() => void getPreview()}
          >
            {pending === "preview" ? "Interpreting notice…" : "Preview notice"}
          </button>
          {pending && (
            <button className="button secondary compact" onClick={cancel}>
              Cancel {pending === "preview" ? "preview" : "confirmation"} request
            </button>
          )}
        </div>
        {pending && (
          <p role="status">
            {delayed
              ? "Still waiting for the server. The simulation continues; you can cancel this request."
              : pending === "preview"
                ? "Waiting for interpretation. The simulation continues."
                : "Submitting confirmed simulated facts…"}
          </p>
        )}
        {preview && (
          <>
            <div className="notice-provenance">
              <h3>Interpretation preview · unconfirmed</h3>
              <p>
                Model: {preview.model_version || "Not reported"} ·{" "}
                {preview.interpretation.latency_ms.toFixed(0)} ms
              </p>
              <p>
                Scenario UTC: {preview.scenario_utc} · External reported UTC: {reportedUtc}
              </p>
              <p>Source: {input.source}</p>
              <blockquote className="notice-original">{input.text}</blockquote>
              <p>
                Review the source evidence and times. Human corrections are simulated inputs; the UI
                does not certify AI correctness.
              </p>
              {preview.interpretation.error && (
                <p role="alert">Interpreter error: {preview.interpretation.error}</p>
              )}
              {preview.interpretation.clarification && (
                <p role="status">Clarification: {preview.interpretation.clarification}</p>
              )}
              {!facts.length && (
                <p>
                  No facts to confirm. Add a manual correction supported by an exact source span.
                </p>
              )}
            </div>
            {facts.map((fact, index) => (
              <fieldset className="notice-fact" key={index} disabled={!!pending || disabled}>
                <legend>Fact {index + 1}</legend>
                <div className="notice-fields">
                  <label>
                    Site
                    <select
                      aria-label="Site"
                      value={siteIds.includes(fact.site_id) ? fact.site_id : ""}
                      onChange={(event) =>
                        changeFact(index, { site_id: event.currentTarget.value })
                      }
                    >
                      <option value="" disabled>
                        Select catalog site
                      </option>
                      {siteIds.map((id) => (
                        <option value={id} key={id}>
                          {sites.find((site) => site.id === id)?.name ?? id}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Capability
                    <select
                      aria-label="Capability"
                      value={fact.capability}
                      onChange={(event) =>
                        changeFact(index, {
                          capability: event.currentTarget.value as NoticeFact["capability"],
                        })
                      }
                    >
                      <option value="landing">Landing</option>
                      <option value="charging">Charging</option>
                    </select>
                  </label>
                  <label>
                    Status
                    <select
                      aria-label="Status"
                      value={fact.status}
                      onChange={(event) =>
                        changeFact(index, {
                          status: event.currentTarget.value as NoticeFact["status"],
                        })
                      }
                    >
                      <option value="unknown">Unknown</option>
                      <option value="closed">Closed</option>
                      <option value="ready">Ready</option>
                    </select>
                  </label>
                </div>
                <label>
                  Evidence source span
                  <textarea
                    rows={2}
                    value={fact.source_span}
                    onChange={(event) =>
                      changeFact(index, { source_span: event.currentTarget.value })
                    }
                  />
                </label>
                <div className="notice-fields">
                  <label>
                    Effective time (UTC with timezone)
                    <input
                      type="text"
                      value={fact.effective_at_utc ?? ""}
                      placeholder="2026-11-30T12:00:00Z"
                      onChange={(event) =>
                        changeFact(index, { effective_at_utc: event.currentTarget.value || null })
                      }
                    />
                  </label>
                  <label>
                    Expiry time (UTC with timezone)
                    <input
                      type="text"
                      value={fact.expires_at_utc ?? ""}
                      placeholder="2026-11-30T12:10:00Z"
                      onChange={(event) =>
                        changeFact(index, { expires_at_utc: event.currentTarget.value || null })
                      }
                    />
                  </label>
                </div>
                {problems[index] && <p role="status">{problems[index]}</p>}
                {fact.capability === "charging" && (
                  <p>
                    Charging availability only. This fact does not confirm or close landing
                    availability.
                  </p>
                )}
                <button
                  className="button secondary compact"
                  onClick={() => {
                    setFacts((previous) => previous.filter((_, position) => position !== index));
                    setAccepted(false);
                  }}
                >
                  Remove fact {index + 1}
                </button>
              </fieldset>
            ))}
            <button
              className="button secondary compact"
              disabled={facts.length >= 8 || !!pending || disabled || !siteIds.length}
              onClick={() => {
                setFacts((previous) => [
                  ...previous,
                  {
                    site_id: siteIds[0],
                    capability: "landing",
                    status: "unknown",
                    source_span: "",
                    effective_at_utc: null,
                    expires_at_utc: null,
                  },
                ]);
                setAccepted(false);
              }}
            >
              Add manual fact ({facts.length}/8)
            </button>
            <label className="assumption-accept">
              <input
                type="checkbox"
                checked={accepted}
                disabled={!!pending || disabled}
                onChange={(event) => setAccepted(event.currentTarget.checked)}
              />
              Confirm these simulated facts
            </label>
            <button
              className="button primary"
              disabled={!canConfirm}
              onClick={() => void confirm()}
            >
              {pending === "confirm" ? "Applying simulated facts…" : "Apply confirmed facts"}
            </button>
          </>
        )}
        {error && (
          <p className="inline-error" role="alert">
            {error}
          </p>
        )}
        {message && <p role="status">{message}</p>}
      </div>
    </section>
  );
}
