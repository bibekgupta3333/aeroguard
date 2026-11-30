import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { forkAssumptions, forkSchema, trafficSchema } from "../src/services/contract";
const instant = new Date("2026-11-30T12:00:00Z");
const observation = {
  id: "abc123",
  callsign: "PROXY01",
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
  aircraft_type: "H60",
  provider: "adsb.fi",
  altitude_reference: "barometric",
};
const initialization = {
  observation: { ...observation, altitude_datum: "barometric" },
  assumptions: forkAssumptions,
  aircraft_state: {
    lat: 28.5,
    lon: -81.3,
    alt_m: 240,
    speed_mps: 60,
    battery_pct: 85,
    heading_deg: 45,
  },
  initial_route: [[28.5383, -81.3792]],
  profile: { aircraft_type: "generic_evtol" },
};
const catalog = {
  scenarios: [{ id: "S1", title: "Original scenario" }],
  available_modes: ["rules", "llm"],
  sites: [
    { id: "site_A", lat: 28.5383, lon: -81.3792, status: "ready" },
    { id: "site_B", lat: 28.4312, lon: -81.3081, status: "unknown" },
  ],
};
const snapshot = (aircraft: unknown[] = [observation]) => ({
  status: "ok",
  aircraft,
  fetched_at: instant.toISOString(),
  refresh_seconds: 10,
});
async function setup(page: Page, row: unknown = observation) {
  await page.clock.install({ time: instant });
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/scenarios", (route) => route.fulfill({ json: catalog }));
  await page.route("**/api/traffic", (route) => route.fulfill({ json: snapshot([row]) }));
  await page.route("**/api/traffic/aircraft/abc123", (route) => route.fulfill({ json: row }));
  await page.goto("/#live");
}
async function select(page: Page) {
  await page.getByRole("button", { name: "Select PROXY01 · abc123" }).click();
}
async function review(page: Page) {
  await page.getByRole("button", { name: "Create simulated scenario" }).click();
  await expect(page.getByRole("heading", { name: "Review simulation assumptions" })).toBeVisible();
}
const accept = (page: Page) => page.getByRole("checkbox", { name: /I accept the generic/ }).check();

test("FE-07 marker selection, explicit review, independent fork and recovery controls", async ({
  page,
}) => {
  const controls: unknown[] = [];
  let connect!: (socket: WebSocketRoute) => void;
  const connected = new Promise<WebSocketRoute>((resolve) => {
    connect = resolve;
  });
  await page.routeWebSocket("**/ws/run/fork-1", (socket) => connect(socket));
  await page.route("**/api/scenario-forks", (route) => {
    expect(route.request().postDataJSON()).toEqual({
      snapshot_id: "snapshot-1",
      aircraft_id: "abc123",
      mode: "llm",
      speed: 1,
      assumptions: forkAssumptions,
    });
    return route.fulfill({ status: 201, json: { run_id: "fork-1", initialization } });
  });
  await page.route("**/api/runs/fork-1/control", (route) => {
    controls.push(route.request().postDataJSON());
    return route.fulfill({ json: {} });
  });
  await setup(page);
  await page.getByRole("button", { name: "Live traffic: PROXY01" }).click();
  await expect(page.getByText("1200 ft · barometric")).toBeVisible();
  await expect(page.getByText("110 kt · 45°")).toBeVisible();
  await expect(page.getByText("adsb.fi · snapshot-1")).toBeVisible();
  await review(page);
  const start = page.getByRole("button", { name: "Start simulated fork" });
  await expect(start).toBeDisabled();
  await expect(page.getByText(/Synthetic battery: 85%/)).toBeVisible();
  await accept(page);
  await start.click();
  const socket = await connected;
  await expect(page).toHaveURL(/#mission$/);
  await expect(
    page.getByRole("heading", { name: "Simulated fork · independent at 1×" }),
  ).toBeVisible();
  socket.send(
    JSON.stringify({
      type: "state",
      t: 1,
      data: {
        ...initialization.aircraft_state,
        initialization,
        state_version: 1,
        pilot_status: "RESPONSIVE",
        atc_status: "CONNECTED",
        route: [
          { lat: 28.5, lon: -81.3 },
          { lat: 28.5383, lon: -81.3792 },
        ],
      },
    }),
  );
  await expect(page.getByText("85.0%", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Pilot unresponsive", exact: true }).click();
  await page.getByRole("button", { name: "Confirm site B ready", exact: true }).click();
  expect(controls).toEqual([
    { action: "inject", event: { type: "pilot_unresponsive" } },
    { action: "inject", event: { type: "site_ready", site: "site_B" } },
  ]);
  await page.locator(".observed-reference summary").click();
  await page.clock.fastForward(1000);
  const simulatedRoute = page.locator('#mission path[stroke="#63e0d2"]');
  const routeBefore = await simulatedRoute.getAttribute("d");
  const aircraftBefore = await page.locator(".aircraft-icon").getAttribute("style");
  await page.route("**/api/traffic/aircraft/abc123", (route) =>
    route.fulfill({ json: { ...observation, lat: 28.52, lon: -81.28, snapshot_id: "snapshot-2" } }),
  );
  await page.clock.fastForward(10_010);
  await expect(page.locator(".observed-reference")).toContainText("snapshot-2");
  await expect(simulatedRoute).toHaveAttribute("d", routeBefore!);
  await expect(page.locator(".aircraft-icon")).toHaveAttribute("style", aircraftBefore!);
  await expect(page.getByText("85.0%", { exact: true })).toBeVisible();
  await expect(
    page.getByText("Some telemetry messages did not match the run protocol."),
  ).toHaveCount(0);
  await page.getByRole("link", { name: "Live traffic", exact: true }).click();
  await select(page);
  await expect(page.getByRole("button", { name: "Create simulated scenario" })).toBeDisabled();
  await page.getByRole("link", { name: "Mission control", exact: true }).click();
  await page.getByRole("button", { name: "Stop fork", exact: true }).click();
  expect(controls.at(-1)).toEqual({ action: "stop" });
});

test("FE-08 selected endpoint retains aircraft beyond the list cap", async ({ page }) => {
  await setup(page);
  await select(page);
  await expect(page.getByText("adsb.fi · snapshot-1")).toBeVisible();
  await page.route("**/api/traffic", (route) => route.fulfill({ json: snapshot([]) }));
  await page.route("**/api/traffic/aircraft/abc123", (route) =>
    route.fulfill({
      json: {
        ...observation,
        snapshot_id: "beyond-cap",
        age_s: 1,
        observed_at: new Date(instant.getTime() + 9000).toISOString(),
        received_at: new Date(instant.getTime() + 10000).toISOString(),
      },
    }),
  );
  await page.clock.fastForward(10_010);
  await expect(page.getByRole("button", { name: "Select PROXY01 · abc123" })).toHaveCount(0);
  await expect(page.getByText("adsb.fi · beyond-cap")).toBeVisible();
  await expect(page.getByRole("button", { name: "Create simulated scenario" })).toBeEnabled();
  await expect(page.getByRole("button", { name: "Live traffic: PROXY01" })).toBeVisible();
});
for (const [label, patch, message] of [
  ["stale", { age_s: 16 }, "Observation is stale"],
  ["ground", { on_ground: true }, "Ground reports cannot be forked"],
  ["unknown ground", { on_ground: null }, "Airborne status is unknown"],
  ["missing timestamp", { observed_at: null }, "Observation freshness is unknown"],
  ["missing speed", { gspeed: null }, "Missing observed altitude"],
  ["fast", { gspeed: 151 }, "Outside proxy envelope"],
  ["high", { alt: 3001 }, "Outside proxy envelope"],
  ["outside area", { lat: 30 }, "Outside proxy area"],
] as const) {
  test(`FE-09 rejects ${label} observations`, async ({ page }) => {
    let forks = 0;
    await page.route("**/api/scenario-forks", (route) => {
      forks++;
      return route.fulfill({ status: 500 });
    });
    await setup(page, { ...observation, ...patch });
    await select(page);
    await expect(page.getByRole("status").filter({ hasText: message })).toBeVisible();
    await expect(page.getByRole("button", { name: "Create simulated scenario" })).toBeDisabled();
    expect(forks).toBe(0);
  });
}
test("FE-10 accepted review expires while the browser waits", async ({ page }) => {
  await setup(page);
  await select(page);
  await review(page);
  await accept(page);
  await expect(page.getByRole("button", { name: "Start simulated fork" })).toBeEnabled();
  await page.clock.fastForward(16_100);
  await expect(page.getByRole("button", { name: "Start simulated fork" })).toBeDisabled();
  await expect(page.getByRole("status").filter({ hasText: "Observation is stale" })).toBeVisible();
});
for (const status of [409, 404, 422]) {
  test(`FE-11 selected lookup HTTP ${status} and refresh recovery`, async ({ page }) => {
    await setup(page);
    await page.route("**/api/traffic/aircraft/abc123", (route) =>
      route.fulfill({ status, json: { detail: "Observation expired" } }),
    );
    await select(page);
    await expect(page.getByRole("status").filter({ hasText: `HTTP ${status}` })).toContainText(
      "Observation expired",
    );
    await expect(page.getByRole("button", { name: "Create simulated scenario" })).toBeDisabled();
    await page.route("**/api/traffic/aircraft/abc123", (route) =>
      route.fulfill({ json: observation }),
    );
    await page.getByRole("button", { name: "Refresh observation" }).click();
    await expect(page.getByRole("button", { name: "Create simulated scenario" })).toBeEnabled();
  });
}
test("FE-12 rejected fork requires a new review", async ({ page }) => {
  await page.route("**/api/scenario-forks", (route) =>
    route.fulfill({ status: 409, json: { detail: "Snapshot expired" } }),
  );
  await setup(page);
  await select(page);
  await review(page);
  await accept(page);
  await page.getByRole("button", { name: "Start simulated fork" }).click();
  await expect(page.getByRole("alert")).toContainText("Snapshot expired");
  await expect(page).toHaveURL(/#live$/);
  await expect(page.getByRole("button", { name: "Start simulated fork" })).toHaveCount(0);
});
test("FE-13 only configured fork modes can start", async ({ page }) => {
  await setup(page);
  await page.route("**/api/scenarios", (route) =>
    route.fulfill({ json: { ...catalog, available_modes: ["rules"] } }),
  );
  await select(page);
  await review(page);
  await accept(page);
  await expect(page.getByRole("button", { name: "Start simulated fork" })).toBeDisabled();
  await page.getByLabel("Fork decision mode").selectOption("rules");
  await expect(page.getByRole("button", { name: "Start simulated fork" })).toBeEnabled();
});
test("FE-14 legacy fixtures and tuple routes preserve provenance", () => {
  const {
    snapshot_id,
    observed_at,
    received_at,
    age_s,
    on_ground,
    aircraft_type,
    provider,
    altitude_reference,
    ...legacy
  } = observation;
  expect(trafficSchema.parse(snapshot([legacy])).aircraft[0].id).toBe("abc123");
  const parsed = forkSchema.parse({ run_id: "fork-1", initialization });
  expect(parsed.initialization.initial_route).toEqual([{ lat: 28.5383, lon: -81.3792 }]);
  expect(parsed.initialization.observation.altitude_datum).toBe("barometric");
});
