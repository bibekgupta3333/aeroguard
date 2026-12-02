import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { factProblem, normalizeNoticeUtc } from "../src/services/noticeContract";

const instant = new Date("2026-11-30T12:00:00Z");
const text = "Site B charging is closed; landing remains available.";
const fact = {
  site_id: "site_B",
  capability: "charging",
  status: "closed",
  source_span: "Site B charging is closed",
  effective_at_utc: "2026-11-30T12:00:00Z",
  expires_at_utc: "2026-11-30T12:10:00Z",
};
const preview = (facts: unknown[] = [fact], error: string | null = null) => ({
  preview_id: "preview-1",
  notice: { text, source: "Operator bulletin", reported_at_utc: instant.toISOString() },
  interpretation: {
    facts,
    error,
    clarification: error ? "Provide source-backed facts and explicit times." : null,
    latency_ms: 520,
  },
  scenario_utc: "2026-11-30T12:00:02Z",
  requires_confirmation: true,
  model_version: "gemma3:1b",
});
const observation = {
  id: "abc123",
  callsign: "NOTICE01",
  lat: 28.5,
  lon: -81.3,
  track: 45,
  alt: 1200,
  gspeed: 110,
  snapshot_id: "snapshot-1",
  observed_at: instant.toISOString(),
  received_at: instant.toISOString(),
  age_s: 0,
  on_ground: false,
  provider: "adsb.fi",
  altitude_datum: "barometric",
};
const initialization = {
  observation,
  assumptions: {
    proxy_accepted: true,
    battery_pct: 85,
    altitude_m: 240,
    speed_mps: 60,
    pilot_status: "RESPONSIVE",
    atc_status: "CONNECTED",
    destination_site: "site_A",
  },
  aircraft_state: { lat: 28.5, lon: -81.3, alt_m: 240, speed_mps: 60, battery_pct: 85 },
  initial_route: [[28.5383, -81.3792]],
  profile: {},
};
const catalog = {
  scenarios: [{ id: "S1", title: "Original" }],
  available_modes: ["rules", "llm"],
  sites: [
    { id: "site_A", lat: 28.5383, lon: -81.3792, status: "ready" },
    { id: "site_B", lat: 28.43, lon: -81.3, status: "ready" },
  ],
};
const panel = (page: Page) =>
  page.getByRole("region", { name: "Written notice · simulation only" });
async function setup(page: Page) {
  await page.clock.install({ time: instant });
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/scenarios", (route) => route.fulfill({ json: catalog }));
  await page.route("**/api/traffic", (route) =>
    route.fulfill({
      json: {
        status: "ok",
        aircraft: [observation],
        fetched_at: instant.toISOString(),
        refresh_seconds: 10,
      },
    }),
  );
  await page.route("**/api/traffic/aircraft/abc123", (route) =>
    route.fulfill({ json: observation }),
  );
  let number = 0;
  const sockets: WebSocketRoute[] = [];
  await page.routeWebSocket("**/ws/run/notice-*", (socket) => sockets.push(socket));
  await page.route("**/api/scenario-forks", (route) =>
    route.fulfill({
      headers: { "Set-Cookie": "aeroguard_session=test-owner; Path=/; HttpOnly; SameSite=Lax" },
      json: { run_id: `notice-${++number}`, initialization },
    }),
  );
  await page.goto("/#live");
  await startFork(page);
  await expect.poll(() => sockets.length).toBe(1);
  sockets[0].send(
    JSON.stringify({
      type: "state",
      t: 1,
      data: {
        ...initialization.aircraft_state,
        state_version: 1,
        site_statuses: { site_A: "ready", site_B: "ready" },
      },
    }),
  );
  await expect(panel(page)).toBeVisible();
  return sockets;
}
async function startFork(page: Page) {
  await page.getByRole("button", { name: "Select NOTICE01 · abc123" }).click();
  await page.getByRole("button", { name: "Create simulated scenario" }).click();
  await page.getByRole("checkbox", { name: /I accept the generic/ }).check();
  await page.getByRole("button", { name: "Start simulated fork" }).click();
}
async function fillSource(page: Page) {
  await panel(page)
    .getByLabel("External reported time (UTC with timezone)")
    .fill(instant.toISOString());
  await panel(page).getByLabel("Original notice text").fill(text);
  await panel(page).getByLabel("Notice source", { exact: true }).fill("Operator bulletin");
}
async function getPreview(page: Page) {
  await fillSource(page);
  await panel(page).getByRole("button", { name: "Preview notice", exact: true }).click();
  await expect(
    panel(page).getByRole("heading", { name: "Interpretation preview · unconfirmed" }),
  ).toBeVisible();
}

test("FE-NOTICE-01 charging preview needs explicit confirmation and never changes landing locally", async ({
  page,
}) => {
  const confirmations: unknown[] = [];
  await page.route("**/api/runs/notice-1/notices/preview", async (route) => {
    expect((await route.request().allHeaders()).cookie).toContain("aeroguard_session=test-owner");
    expect(route.request().postDataJSON()).toEqual({
      text,
      source: "Operator bulletin",
      reported_at_utc: instant.toISOString(),
    });
    return route.fulfill({ json: preview() });
  });
  await page.route("**/api/runs/notice-1/notices/preview-1/confirm", async (route) => {
    expect((await route.request().allHeaders()).cookie).toContain("aeroguard_session=test-owner");
    confirmations.push(route.request().postDataJSON());
    return route.fulfill({
      json: { applied: [{ site_id: "site_B", capability: "charging", status: "closed" }] },
    });
  });
  await setup(page);
  expect(await page.evaluate(() => document.cookie)).not.toContain("aeroguard_session");
  await getPreview(page);
  await expect(panel(page)).toContainText("Model: gemma3:1b");
  await expect(panel(page)).toContainText("Scenario UTC: 2026-11-30T12:00:02Z");
  await expect(panel(page)).toContainText("External reported UTC: 2026-11-30T12:00:00.000Z");
  await expect(panel(page).getByLabel("Capability", { exact: true })).toHaveValue("charging");
  await expect(panel(page)).toContainText(
    "This fact does not confirm or close landing availability.",
  );
  await expect(page.locator(".site-icon.ready")).toHaveCount(2);
  await expect(panel(page).getByRole("button", { name: "Apply confirmed facts" })).toBeDisabled();
  expect(confirmations).toHaveLength(0);
  await panel(page).getByRole("checkbox", { name: "Confirm these simulated facts" }).check();
  await panel(page).getByRole("button", { name: "Apply confirmed facts" }).click();
  await expect(panel(page)).toContainText("1 simulated fact(s) submitted");
  expect(confirmations).toEqual([
    {
      confirmed: true,
      facts: [
        {
          ...fact,
          effective_at_utc: "2026-11-30T12:00:00.000Z",
          expires_at_utc: "2026-11-30T12:10:00.000Z",
        },
      ],
    },
  ]);
  await expect(page.locator(".site-icon.ready")).toHaveCount(2);
});

test("FE-NOTICE-02 model error allows bounded manual corrections with evidence and required UTC dates", async ({
  page,
}) => {
  await page.route("**/api/runs/*/notices/preview", (route) =>
    route.fulfill({ json: preview([], "Model deadline exceeded") }),
  );
  let submitted: unknown;
  await page.route("**/api/runs/*/notices/preview-1/confirm", (route) => {
    submitted = route.request().postDataJSON();
    return route.fulfill({ json: { applied: [{}] } });
  });
  const sockets = await setup(page);
  await getPreview(page);
  await expect(panel(page).getByRole("alert")).toContainText("Model deadline exceeded");
  await expect(panel(page)).toContainText(
    "Clarification: Provide source-backed facts and explicit times.",
  );
  await expect(panel(page)).toContainText("No facts to confirm");
  await panel(page).getByRole("button", { name: "Add manual fact (0/8)" }).click();
  await expect(panel(page).getByLabel("Site", { exact: true }).locator("option")).toHaveCount(3);
  await panel(page).getByLabel("Site", { exact: true }).selectOption("site_B");
  await panel(page).getByLabel("Status", { exact: true }).selectOption("unknown");
  await panel(page).getByLabel("Evidence source span").fill("Invented evidence");
  await expect(panel(page)).toContainText("Evidence span must be an exact, nonempty substring");
  await panel(page).getByLabel("Evidence source span").fill("landing remains available");
  await expect(panel(page)).toContainText("Fill both UTC dates with a timezone");
  await panel(page)
    .getByLabel("Effective time (UTC with timezone)")
    .fill("2026-11-30T13:00:00+01:00");
  await panel(page).getByLabel("Expiry time (UTC with timezone)").fill("2026-11-30T11:00:00Z");
  await expect(panel(page)).toContainText("Expiry must be after the effective time");
  await panel(page).getByLabel("Expiry time (UTC with timezone)").fill("2026-11-30T12:10:00");
  await expect(panel(page)).toContainText("Fill both UTC dates with a timezone");
  await panel(page).getByLabel("Expiry time (UTC with timezone)").fill("2026-11-30T12:10:00Z");
  const accepted = panel(page).getByRole("checkbox", { name: "Confirm these simulated facts" });
  await accepted.check();
  await panel(page).getByLabel("Status", { exact: true }).selectOption("ready");
  await expect(accepted).not.toBeChecked();
  await expect(panel(page).getByRole("button", { name: "Apply confirmed facts" })).toBeDisabled();
  await accepted.check();
  await panel(page).getByRole("button", { name: "Apply confirmed facts" }).click();
  await expect
    .poll(() => submitted)
    .toEqual({
      confirmed: true,
      facts: [
        {
          site_id: "site_B",
          capability: "landing",
          status: "ready",
          source_span: "landing remains available",
          effective_at_utc: "2026-11-30T12:00:00.000Z",
          expires_at_utc: "2026-11-30T12:10:00.000Z",
        },
      ],
    });
  sockets[0].send(
    JSON.stringify({
      type: "state",
      t: 2,
      data: {
        ...initialization.aircraft_state,
        state_version: 2,
        site_statuses: { site_A: "ready", site_B: "closed" },
      },
    }),
  );
  await expect(page.locator(".site-icon.closed")).toHaveCount(1);
});

test("FE-NOTICE-03 changing source clears old interpretation and acceptance; manual facts capped at eight", async ({
  page,
}) => {
  await page.route("**/api/runs/*/notices/preview", (route) => route.fulfill({ json: preview() }));
  await setup(page);
  await getPreview(page);
  await panel(page).getByRole("checkbox", { name: "Confirm these simulated facts" }).check();
  await panel(page).getByLabel("Notice source", { exact: true }).fill("Corrected source");
  await expect(
    panel(page).getByRole("heading", { name: "Interpretation preview · unconfirmed" }),
  ).toHaveCount(0);
  await expect(
    panel(page).getByRole("checkbox", { name: "Confirm these simulated facts" }),
  ).toHaveCount(0);
  await panel(page).getByRole("button", { name: "Preview notice", exact: true }).click();
  for (let count = 1; count < 8; count++)
    await panel(page)
      .getByRole("button", { name: `Add manual fact (${count}/8)` })
      .click();
  await expect(panel(page).getByRole("button", { name: "Add manual fact (8/8)" })).toBeDisabled();
  await expect(panel(page).getByRole("group")).toHaveCount(8);
});

test("FE-NOTICE-04 preview and confirmation HTTP errors remain editable and require renewed acceptance", async ({
  page,
}) => {
  await page.route("**/api/runs/*/notices/preview", (route) =>
    route.fulfill({ status: 503, json: { detail: "Interpreter offline" } }),
  );
  await setup(page);
  await fillSource(page);
  await panel(page).getByRole("button", { name: "Preview notice", exact: true }).click();
  await expect(panel(page).getByRole("alert")).toContainText("Interpreter offline");
  await expect(
    panel(page).getByRole("button", { name: "Preview notice", exact: true }),
  ).toBeEnabled();
  await page.route("**/api/runs/*/notices/preview", (route) => route.fulfill({ json: preview() }));
  await panel(page).getByRole("button", { name: "Preview notice", exact: true }).click();
  await page.route("**/api/runs/*/notices/preview-1/confirm", (route) =>
    route.fulfill({ status: 409, json: { detail: "Preview expired" } }),
  );
  await panel(page).getByRole("checkbox", { name: "Confirm these simulated facts" }).check();
  await panel(page).getByRole("button", { name: "Apply confirmed facts" }).click();
  await expect(panel(page).getByRole("alert")).toContainText("Preview expired");
  await expect(
    panel(page).getByRole("checkbox", { name: "Confirm these simulated facts" }),
  ).not.toBeChecked();
});

test("FE-NOTICE-05 delayed preview is cancelled when its run ends and cannot appear in the next fork", async ({
  page,
}) => {
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/runs/notice-1/notices/preview", async (route) => {
    await held;
    await route.fulfill({ json: preview() }).catch(() => {});
  });
  const sockets = await setup(page);
  await fillSource(page);
  await panel(page).getByRole("button", { name: "Preview notice", exact: true }).click();
  await page.clock.fastForward(5100);
  await expect(panel(page)).toContainText("Still waiting for the server");
  sockets[0].send(JSON.stringify({ type: "run_end", data: { outcome: "operator_stopped" } }));
  await expect(panel(page)).toHaveCount(0);
  await page.getByRole("link", { name: "Live traffic", exact: true }).click();
  await startFork(page);
  await expect(panel(page)).toContainText("Run notice-2");
  release();
  await expect(
    panel(page).getByRole("heading", { name: "Interpretation preview · unconfirmed" }),
  ).toHaveCount(0);
  await expect(panel(page).getByLabel("Original notice text")).toHaveValue("");
});

test("FE-NOTICE-06 editing during pending preview discards its late result", async ({ page }) => {
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/runs/*/notices/preview", async (route) => {
    await held;
    await route.fulfill({ json: preview() }).catch(() => {});
  });
  await setup(page);
  await fillSource(page);
  await panel(page).getByRole("button", { name: "Preview notice", exact: true }).click();
  await panel(page).getByLabel("Original notice text").fill("Changed source text.");
  release();
  await expect(
    panel(page).getByRole("heading", { name: "Interpretation preview · unconfirmed" }),
  ).toHaveCount(0);
  await expect(
    panel(page).getByRole("button", { name: "Preview notice", exact: true }),
  ).toBeEnabled();
});

test("FE-NOTICE-07 notice editor is absent from ordinary runs", async ({ page }) => {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/scenarios", (route) => route.fulfill({ json: catalog }));
  await page.route("**/api/runs", (route) => route.fulfill({ json: { run_id: "ordinary" } }));
  await page.routeWebSocket("**/ws/run/ordinary", () => {});
  await page.goto("/#mission");
  await page.getByRole("button", { name: "Start run", exact: true }).click();
  await expect(page.getByText("Stream connected", { exact: true })).toBeVisible();
  await expect(panel(page)).toHaveCount(0);
});

test("FE-NOTICE-08 UTC normalization rejects local dates and evidence validation is exact", () => {
  expect(normalizeNoticeUtc("2026-11-30T12:00:00")).toBeNull();
  expect(normalizeNoticeUtc("2026-11-30T13:00:00+01:00")).toBe("2026-11-30T12:00:00.000Z");
  expect(
    factProblem(
      {
        ...fact,
        capability: "charging",
        status: "closed",
        source_span: "site b charging is closed",
      },
      text,
      ["site_B"],
    ),
  ).toContain("exact");
});

for (const [outcome, explanation] of [
  ["unresolved", "Recovery remains unresolved. No landing was recorded."],
  ["depleted", "Simulated battery depleted. No landing was recorded."],
] as const) {
  test(`FE-NOTICE-09 ${outcome} outcome explains the absence of a landing`, async ({ page }) => {
    const sockets = await setup(page);
    sockets[0].send(JSON.stringify({ type: "run_end", data: { outcome, safe_landing: false } }));
    await expect(page.getByText(explanation, { exact: true })).toBeVisible();
    const decision = page.getByRole("region", { name: "AI decision" });
    await expect(decision.locator(".decision-result")).toContainText(
      `Outcome ${outcome === "unresolved" ? "Unresolved" : "Depleted"}`,
    );
    await expect(panel(page)).toHaveCount(0);
    await expect(page.getByText(/Landed ·/)).toHaveCount(0);
  });
}

test("FE-NOTICE-10 distinguishes arrival availability from physical reachability and preserves legacy rows", async ({
  page,
}) => {
  const sockets = await setup(page);
  const base = { site: "site_B", eta_s: 120, energy_end_pct: 50, reachable: true };
  sockets[0].send(
    JSON.stringify({
      type: "decision_request",
      data: {
        state_version: 1,
        candidate_plans: [
          {
            ...base,
            plan_id: "expires_before_arrival",
            availability_valid_until_s: 60,
            availability_covered: false,
            eligibility_reason: "availability_expires_before_arrival",
          },
          {
            ...base,
            plan_id: "covered_arrival",
            availability_valid_until_s: null,
            availability_covered: true,
            eligibility_reason: null,
          },
          { ...base, plan_id: "legacy_plan" },
          { ...base, plan_id: "physically_unreachable", reachable: false },
        ],
      },
    }),
  );
  const table = page.getByRole("table", { name: "Candidate recovery plans" });
  const expiry = table.getByRole("row").filter({ hasText: "expires_before_arrival" });
  await expect(expiry).toContainText("Availability expires before arrival");
  await expect(expiry).toContainText("Ready");
  await expect(expiry).not.toContainText("Unreachable");
  for (const name of ["covered_arrival", "legacy_plan"]) {
    const row = table.getByRole("row").filter({ hasText: name });
    await expect(row).toContainText("Ready");
    await expect(row).not.toContainText("Availability expires before arrival");
    await expect(row).not.toContainText("Unreachable");
  }
  await expect(table.getByRole("row").filter({ hasText: "physically_unreachable" })).toContainText(
    "Unreachable",
  );
  await expect(
    page.getByText("Some telemetry messages did not match the run protocol."),
  ).toHaveCount(0);
});
