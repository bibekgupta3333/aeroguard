import { expect, test } from "@playwright/test";

test("FE-04 connects Mission Control and Evaluation to FastAPI", async ({ page }) => {
  test.setTimeout(45_000);
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.goto("/");
  await expect(page.getByRole("combobox", { name: /^Scenario/ })).toHaveValue(
    "S1_pilot_unresponsive_dest_closed",
  );
  await expect(page.getByLabel("Decision mode")).toHaveValue("llm");
  await page.getByLabel("Decision mode").selectOption("rules");
  await page.getByLabel("Run speed").selectOption("32");
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page.locator(".aircraft-icon")).toBeVisible();
  await expect(page.getByText("Validator accepted", { exact: true })).toBeVisible({
    timeout: 12_000,
  });
  await expect(page.locator("path.simulated-route")).toHaveAttribute("stroke", "#a0550c");
  await expect(page.getByRole("button", { name: "New run" })).toBeEnabled({ timeout: 18_000 });

  await page.getByRole("link", { name: "Evaluation" }).click();
  await page.getByRole("checkbox", { name: "LLM + RAG", exact: true }).uncheck();
  await page.getByRole("button", { name: "Run evaluation" }).click();
  const scenarios = page.getByRole("table", { name: "Scenario results" });
  await expect(scenarios.getByRole("button", { name: "Replay" })).toHaveCount(5, {
    timeout: 15_000,
  });
  await expect(page.locator(".case-card").first()).toBeVisible();
  await scenarios.getByRole("button", { name: "Check execution" }).first().click();
  await expect(scenarios.getByText(/Fallback activations/).first()).toBeVisible();
  await scenarios.getByRole("button", { name: "Replay" }).first().click();
  await expect(page.getByText("Recorded run")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
