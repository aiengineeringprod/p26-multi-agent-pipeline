import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const screenshots = process.env.P26_SCREENSHOT_DIR || fileURLToPath(new URL("../../docs/screenshots", import.meta.url));
const shot = (name: string) => join(screenshots, name);

async function connect(page: import("@playwright/test").Page) {
  const key = process.env.P26_API_KEY;
  if (!key) throw new Error("P26_API_KEY is required for end-to-end testing");
  await page.goto("/");
  await page.getByLabel("API key", { exact: true }).fill(key);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Connected workspace")).toBeAttached();
}

async function runScenario(page: import("@playwright/test").Page, scenario: string) {
  await page.getByLabel("Injected scenario").selectOption(scenario);
  const posted = page.waitForResponse((response) =>
    response.request().method() === "POST" && new URL(response.url()).pathname === "/api/v1/runs");
  await page.getByRole("button", { name: "Run pipeline", exact: true }).click();
  expect((await posted).status()).toBe(201);
}

test("runs the pipeline, shows gates and handoffs, and documents the running application", async ({ page }) => {
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));
  await connect(page);

  // Happy path: every stage passes its gate and the reviewer approves.
  await runScenario(page, "happy");
  await expect(page.getByRole("heading", { name: "Approved draft" })).toBeVisible({ timeout: 15000 });
  for (const stage of ["planner", "researcher", "writer", "reviewer"]) {
    await expect(page.getByTestId(`stage-${stage}`)).toHaveAttribute("data-display", "done");
  }
  await expect(page.getByLabel("Artifacts")).toContainText("Questions and success criteria");
  await page.screenshot({ path: shot("workbench.png"), fullPage: true });

  // Gate repair: a bad citation is rejected by the researcher gate and the second attempt passes.
  await runScenario(page, "researcher_bad_citation");
  const researcher = page.getByTestId("stage-researcher");
  await expect(researcher).toHaveAttribute("data-display", "done", { timeout: 15000 });
  await researcher.getByRole("button", { name: /Inspect input and output/ }).click();
  await expect(researcher.getByText("Input", { exact: true })).toBeVisible();
  await expect(researcher).toContainText("Attempt 2");
  await page.screenshot({ path: shot("stage-inspector.png"), fullPage: true });

  // Gate failure: the writer's output fails its contract on every attempt; later stages do not run.
  await runScenario(page, "writer_schema_violation");
  await expect(page.getByRole("alert")).toContainText("STAGE_GATE_FAILED", { timeout: 15000 });
  await expect(page.getByTestId("stage-reviewer")).toContainText("Skipped");
  await page.screenshot({ path: shot("gate-failure.png"), fullPage: true });

  await page.getByRole("button", { name: "Run History", exact: true }).click();
  await expect(page.locator(".history-table tbody tr")).not.toHaveCount(0);
  await page.screenshot({ path: shot("run-history.png"), fullPage: true });

  await page.getByRole("button", { name: "About this Project", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Gates decide, not prose" })).toBeVisible();
  await page.screenshot({ path: shot("knowledge-base.png"), fullPage: true });

  await page.getByRole("button", { name: "Code Explained", exact: true }).click();
  await expect(page.locator(".source-code")).toContainText("def evaluate_output");
  await page.locator(".tabs").getByRole("button", { name: "orchestrator.py", exact: true }).click();
  await expect(page.locator(".source-code")).toContainText("StateGraph");
  await page.screenshot({ path: shot("code-explained.png"), fullPage: true });

  await page.getByRole("button", { name: "Term Glossary", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Handoff contract" })).toBeVisible();

  await page.getByRole("button", { name: "API Explorer", exact: true }).click();
  await expect(page.locator(".api-list")).toContainText("/api/v1/runs");
  await page.screenshot({ path: shot("api-explorer.png"), fullPage: true });

  await page.getByRole("button", { name: "Check My Understanding", exact: true }).click();
  await page.getByRole("button", { name: "Validation Gates", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Validation Gates|Check My Understanding/ })).toBeVisible();
  await expect(page.locator("article.question")).toHaveCount(7);
  for (let index = 0; index < 7; index += 1) {
    await page.locator("article.question").nth(index).getByRole("button").first().click();
  }
  await page.getByRole("button", { name: "Check all 7 answers" }).click();
  await expect(page.locator(".quiz-score[role='status']")).toContainText("/ 7 correct");
  await page.screenshot({ path: shot("understanding.png"), fullPage: true });

  expect(failures).toEqual([]);
});

test("the pipeline view has no horizontal scroll at phone width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await connect(page);
  await runScenario(page, "happy");
  await expect(page.getByRole("heading", { name: "Approved draft" })).toBeVisible({ timeout: 15000 });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await page.screenshot({ path: shot("mobile.png"), fullPage: true });
});
