import { expect, test, type WebSocketRoute } from "@playwright/test";

const scenario = {
  id: "S1_pilot_unresponsive_dest_closed",
  title: "Pilot unresponsive + destination closed",
  normal_route: [
    { lat: 28.456, lon: -81.379 },
    { lat: 28.5383, lon: -81.3792 },
  ],
};
const runId = "0123456789abcdef0123456789abcdef";
const catalog = { scenarios: [scenario], available_modes: ["rules", "llm"] };
const state = (t: number, battery_pct: number) => ({
  type: "state",
  t,
  data: {
    lat: 28.456 + t / 1000,
    lon: -81.379,
    t,
    state_version: 1,
    battery_pct,
    heading_deg: 0,
    alt_m: 240,
    speed_mps: 60,
    pilot_status: "UNRESPONSIVE",
    atc_status: "LOST",
  },
});
const result = {
  type: "run_end",
  t: 51,
  data: { outcome: "landed", landed_site: "site_B", safe_landing: true },
};
const fallback = {
  type: "plan_active",
  t: 50,
  data: { plan_id: "recovery_B", source: "fallback", route: scenario.normal_route },
};

test.beforeEach(async ({ page }) => {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
});

test("FE-01 streams repeated state versions and runs mission controls", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const controls: unknown[] = [];
  let connect: (socket: WebSocketRoute) => void;
  const connected = new Promise<WebSocketRoute>((resolve) => {
    connect = resolve;
  });
  await page.routeWebSocket(`**/ws/run/${runId}`, (socket) => connect(socket));
  await page.route("**/api/scenarios", (route) => route.fulfill({ json: catalog }));
  await page.route("**/api/runs", (route) => {
    expect(route.request().postDataJSON()).toEqual({
      scenario_id: scenario.id,
      mode: "llm",
      speed: 1,
    });
    return route.fulfill({
      status: 201,
      json: { run_id: runId, model_version: "google/gemma-3-4b-it" },
    });
  });
  await page.route(`**/api/runs/${runId}/control`, (route) => {
    controls.push(route.request().postDataJSON());
    return route.fulfill({ json: {} });
  });
  await page.goto("/");
  await expect(page.getByLabel("Decision mode")).toHaveValue("llm");
  await expect(page.getByText("gemma3:1b")).toHaveCount(0);
  await expect(page.getByText("Basemap tiles unavailable")).toBeVisible();
  await expect(page.getByRole("link", { name: "OpenStreetMap" })).toBeVisible();
  await page.getByRole("button", { name: "Start run" }).click();
  const socket = await connected;
  await expect(page.getByText("google/gemma-3-4b-it")).toBeVisible();
  await expect(page.getByText("Stream connected", { exact: true })).toBeVisible();
  for (const message of [state(1, 80), state(2, 70)]) socket.send(JSON.stringify(message));
  await expect(page.getByText("70.0%", { exact: true })).toBeVisible();
  await expect(page.locator(".aircraft-icon")).toBeVisible();

  await page.getByRole("button", { name: "Pause" }).click();
  await page.getByRole("button", { name: "Resume" }).click();
  await page.getByRole("button", { name: "Drop battery 10%" }).click();
  await page.getByRole("button", { name: "Pilot responds" }).click();
  await page.getByRole("button", { name: "Close site B" }).click();
  expect(controls).toEqual([
    { action: "pause" },
    { action: "resume" },
    { action: "inject", event: { type: "battery_low", pct: 60 } },
    { action: "inject", event: { type: "pilot_checkin_ok" } },
    { action: "inject", event: { type: "site_closed", site: "site_B" } },
  ]);

  const send = (message: unknown) => socket.send(JSON.stringify(message));
  send({ type: "event", t: 48, data: { type: "site_ready", site: "site_B" } });
  send({
    type: "decision_request",
    t: 49,
    data: {
      state_version: 2,
      candidate_plans: [
        { plan_id: "recovery_B", site: "site_B", eta_s: 100, energy_end_pct: 40, reachable: true },
      ],
    },
  });
  send({
    type: "proposal",
    t: 49,
    data: {
      decision: "SELECT_PLAN",
      plan_id: "recovery_B",
      state_version: 2,
      rationale: "Pad confirmed.",
      evidence_ids: ["P3", "P4"],
      latency_ms: 120,
      procedures: [{ id: "P3", text: "Confirm pad readiness." }],
    },
  });
  await expect(page.getByText("Pad confirmed.")).toBeVisible();
  await expect(page.getByText("P4 · Source unavailable")).toBeVisible();
  await expect(page.locator(".active-row")).toHaveCount(0);
  send({
    type: "validation",
    t: 50,
    data: { accepted: false, reason: "stale_state", state_version: 4 },
  });
  send(fallback);
  await expect(page.getByText("Validator rejected", { exact: true })).toBeVisible();
  await expect(page.locator(".active-row")).toContainText("recovery_B");
  await expect(page.locator(".site-icon.ready")).toHaveCount(1);
  await expect(page.locator("path.simulated-route")).toHaveAttribute("stroke", "#a0550c");

  const scrubber = page.getByRole("slider", { name: "Review simulation time" });
  await scrubber.fill("2");
  await expect(page.getByText("Pad confirmed.")).toBeHidden();
  await page.getByRole("button", { name: "Back to live" }).click();
  await expect(page.getByText("Pad confirmed.")).toBeVisible();
  send(result);
  await expect(page.getByRole("button", { name: "New run" })).toBeEnabled();
  expect(errors).toEqual([]);
});

test("FE-02 compares evaluation metrics, verifies fallback activation, and opens replay", async ({
  page,
}) => {
  await page.route("**/api/scenarios", (route) => route.fulfill({ json: catalog }));
  await page.route("**/api/cases?**", (route) =>
    route.fulfill({
      json: {
        cases: [
          {
            ev_id: "20080222X00229",
            category: "pilot_incapacitation",
            apt_name: "Hilo International Airport",
            snippet: "Historical case excerpt.",
          },
        ],
      },
    }),
  );
  await page.route("**/api/eval", (route) => {
    expect(route.request().postDataJSON()).toEqual({
      modes: ["rules", "llm"],
      scenario_ids: [scenario.id],
    });
    return route.fulfill({
      json: {
        metrics: {
          llm: {
            total_runs: 1,
            correct_decision_rate: 1,
            safe_landings: 1,
            valid_proposals: 0,
            fallback_uses: 1,
          },
        },
        results: [
          {
            ...result.data,
            run_id: runId,
            scenario_id: scenario.id,
            mode: "llm",
            correct_decision: true,
            metrics: { valid_proposals: 0, fallback_uses: 1 },
          },
        ],
      },
    });
  });
  await page.route(`**/api/runs/${runId}/replay`, (route) =>
    route.fulfill({ json: { messages: [state(1, 80), fallback, result] } }),
  );
  await page.goto("/#evaluation");
  await expect(page.getByText("Hilo International Airport")).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /LoRA/ })).toBeDisabled();
  await page.getByRole("button", { name: "Run evaluation" }).click();
  await expect(page.getByRole("cell", { name: "100.0%", exact: true })).toBeVisible();
  await expect(page.getByText("Expected decision matched", { exact: true })).toBeVisible();
  await expect(page.getByText("Accepted proposals 0")).toBeVisible();
  await expect(page.getByText("Fallback resolutions 1")).toBeVisible();
  await page.getByRole("button", { name: "Check execution" }).click();
  await expect(page.getByText("Fallback activations 1 · Watchdog activations 0")).toBeVisible();
  await page.getByRole("button", { name: "Replay" }).click();
  await expect(page.getByRole("heading", { name: "Mission control" })).toBeVisible();
  await expect(page.getByText("Recorded run")).toBeVisible();
  await page.getByRole("button", { name: "Latest frame" }).click();
  await expect(page.getByText("Landed · site_B")).toBeVisible();
});

test("FE-03 remains usable on a narrow viewport and retries catalogue errors", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  let catalogueReady = false;
  await page.route("**/api/scenarios", (route) => {
    return catalogueReady ? route.fulfill({ json: catalog }) : route.fulfill({ status: 503 });
  });
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("Scenario catalogue unavailable");
  catalogueReady = true;
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("button", { name: "Start run" })).toBeEnabled();
  await expect(page.getByRole("heading", { name: "Flight map" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  await expect(page.getByRole("button", { name: "Close site B" })).toBeDisabled();
});

test("FE-05 displays opt-in adsb.fi traffic separately from the simulation", async ({ page }) => {
  let trafficCalls = 0;
  await page.route("**/api/scenarios", (route) => route.fulfill({ json: catalog }));
  await page.route("**/api/traffic", (route) => {
    trafficCalls += 1;
    return route.fulfill({
      json: {
        status: "ok",
        aircraft: [
          {
            id: "abc123",
            callsign: "TEST01",
            lat: 28.5,
            lon: -81.37,
            track: 45,
            alt: 4200,
            gspeed: 185,
          },
        ],
        fetched_at: "2026-11-29T12:00:00Z",
        refresh_seconds: 10,
      },
    });
  });

  await page.goto("/");
  const toggle = page.getByRole("checkbox", { name: "Show live traffic" });
  await expect(toggle).not.toBeChecked();
  await expect(page.getByRole("link", { name: "adsb.fi" })).toHaveAttribute(
    "href",
    "https://www.adsb.fi/",
  );
  expect(trafficCalls).toBe(0);
  await toggle.check();
  await expect(page.getByText(/1 tracked near Orlando/)).toBeVisible();
  const marker = page.locator(".traffic-icon");
  await expect(marker).toBeVisible();
  await marker.hover();
  await expect(page.getByText("TEST01")).toBeVisible();
  await expect(page.locator(".aircraft-icon")).toHaveCount(0);
  await toggle.uncheck();
  await expect(marker).toHaveCount(0);
});

test("FE-06 updates live advisories without requesting a simulated run", async ({ page }) => {
  let trafficCalls = 0;
  const simulationRequests: string[] = [];
  page.on("request", (request) => {
    if (/\/api\/(scenarios|runs)(?:\/|$)/.test(new URL(request.url()).pathname)) {
      simulationRequests.push(request.url());
    }
  });
  await page.clock.install();
  await page.route("**/api/traffic", (route) => {
    trafficCalls += 1;
    const available = trafficCalls !== 3;
    const near = trafficCalls === 1;
    return route.fulfill({
      json: {
        status: available ? "ok" : "unavailable",
        aircraft: available
          ? [
              {
                id: "abc123",
                callsign: "ORL21",
                lat: near ? 28.52 : 28.67,
                lon: -81.3,
                track: 45,
                alt: 4200,
                gspeed: 185,
              },
            ]
          : [],
        fetched_at: available ? "2026-11-29T12:00:00Z" : null,
        refresh_seconds: 10,
        advisory: {
          decision: !available ? "feed_unavailable" : near ? "review_nearby" : "monitor_area",
          reference_lat: 28.51,
          reference_lon: -81.3,
          watch_radius_nm: 5,
          nearby_count: near ? 1 : 0,
          nearest_id: available ? "abc123" : null,
          nearest_distance_nm: !available ? null : near ? 0.6 : 9.61,
        },
      },
    });
  });

  await page.goto("/#live");
  await expect(page.getByRole("heading", { name: "Live traffic", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Review nearby traffic" })).toBeVisible();
  await expect(page.getByText("ORL21 · 0.60 NM")).toBeVisible();
  await expect(page.locator(".traffic-highlight")).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Start run" })).toBeHidden();
  await page.clock.fastForward(10_010);
  await expect(page.getByRole("heading", { name: "Monitor surrounding area" })).toBeVisible();
  await page.clock.fastForward(10_010);
  await expect(page.getByRole("heading", { name: "Live feed unavailable" })).toBeVisible();
  await expect(page.locator(".traffic-icon")).toHaveCount(0);
  expect(simulationRequests).toEqual([]);
});

test("FE-25 dashboard navigation and LoRA status remain usable at phone and desktop widths", async ({
  page,
}) => {
  await page.route("**/api/scenarios", (route) => route.fulfill({ json: catalog }));
  await page.route("**/api/cases?*", (route) => route.fulfill({ json: { cases: [] } }));
  await page.route("**/api/traffic", (route) =>
    route.fulfill({
      json: { status: "ok", aircraft: [], fetched_at: null, refresh_seconds: 10 },
    }),
  );
  await page.goto("/");
  const navigation = page.getByRole("navigation", { name: "Main navigation" });
  for (const width of [320, 1100]) {
    await page.setViewportSize({ width, height: 900 });
    for (const title of ["Live traffic", "Evaluation", "Mission control"]) {
      const link = navigation.getByRole("link", { name: title });
      await link.focus();
      await page.keyboard.press("Enter");
      await expect(link).toHaveAttribute("aria-current", "page");
      await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    }
  }
  const mode = page.getByLabel("Decision mode");
  await expect(mode).toHaveAccessibleDescription(
    "LoRA mode requires a fine-tuned model in Ollama.",
  );
  await expect(
    mode.getByRole("option", { name: "LLM + RAG + LoRA (unavailable)" }),
  ).toHaveAttribute("disabled", "");
});
