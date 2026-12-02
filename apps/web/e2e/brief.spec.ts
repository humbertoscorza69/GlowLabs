import { expect, test } from "@playwright/test";
import { USERS, openBrand, section, signIn } from "./helpers";

/**
 * Evidence -> Brief, offline: brand -> goal -> brief -> reopen. The brief is
 * built from invented observations and a fixed template by the deterministic
 * fake provider (the test stack switches it on). No AI, nothing real.
 */

const unique = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;

test("brand to goal to brief: generate, read without JSON, reopen; other tenants and viewers", async ({ page, browser }) => {
  await signIn(page, USERS.auroraOwner);
  await openBrand(page, "Café Lumen");
  const brandUrl = page.url();
  const goals = section(page, "Goals");
  const briefs = section(page, "Briefs (synthetic preview)");
  await expect(briefs.getByRole("note")).toContainText("No AI writes it and nothing is researched on Instagram");

  // A bookings goal: counted by hand, never taken from engagement.
  const goalName = `Saturday tasting bookings ${unique()}`;
  await goals.locator("#goal-name").fill(goalName);
  await goals.locator("#goal-goal_type").selectOption("sales");
  await goals.locator("#goal-metric").selectOption("custom");
  await goals.locator("#goal-metric_label").fill("Tasting bookings per month");
  await goals.locator("#goal-data_source").selectOption("manual");
  await goals.locator("#goal-unit").selectOption("count");
  await goals.locator("#goal-baseline_value").fill("12");
  await goals.locator("#goal-target_value").fill("20");
  await goals.locator("#goal-starts_on").fill("2027-01-01");
  await goals.locator("#goal-due_on").fill("2027-03-31");
  await goals.getByRole("button", { name: "Create goal" }).click();
  await expect(goals.getByRole("row", { name: new RegExp(goalName) })).toBeVisible();

  // The new goal is offered for a brief without reloading the page.
  await briefs.locator("#brief-goal").selectOption({ label: goalName });
  await briefs.getByRole("button", { name: "Generate synthetic brief" }).click();
  await expect(page).toHaveURL(/\/jobs\/[0-9a-f-]{36}$/);
  const jobUrl = page.url();
  await expect(page.getByRole("heading", { name: "Brief from evidence (synthetic, fake provider)" })).toBeVisible();
  await expect(page.getByRole("status")).toContainText("Succeeded", { timeout: 30_000 });

  const result = section(page, "Result");
  // Labelled as synthetic, and not as AI or research.
  await expect(result.getByRole("note")).toContainText("Synthetic example.");
  await expect(result.getByRole("note")).toContainText("invented sample data");
  await expect(result.getByRole("note")).toContainText("No AI wrote it.");
  // The chosen goal.
  await expect(result).toContainText(goalName);
  await expect(result).toContainText("Tasting bookings per month · Entered by hand");
  // The synthetic observations that were used.
  await expect(result.getByRole("heading", { name: "Observations used (synthetic)" })).toBeVisible();
  const observations = result.locator("table tbody tr");
  await expect(observations).toHaveCount(6);
  await expect(observations.first()).toContainText("obs-1");
  await expect(observations.first()).toContainText("Reference account A (synthetic)");
  await expect(observations.nth(4)).toContainText("Unknown: too few Reels of that account were sampled");
  // Explanations are marked as hypotheses.
  await expect(result.getByRole("heading", { name: "Hypotheses (not findings)" })).toBeVisible();
  await expect(result.locator("[data-hypothesis]")).toHaveCount(2);
  await expect(result.locator("[data-hypothesis] .badge")).toHaveText(["Hypothesis", "Hypothesis"]);
  await expect(result.locator("[data-hypothesis]").first()).toContainText("Why it may be wrong:");
  await expect(result.getByRole("heading", { name: "What this does not claim" })).toBeVisible();
  // Hook, ordered beats, shots, CTA.
  const draft = result.locator("dl[aria-labelledby='brief-draft-title']");
  await expect(draft).toContainText("Hook");
  await expect(draft).toContainText("Close-up of specialty coffee being made at Café Lumen");
  await expect(draft.locator("ol li")).toHaveCount(5);
  await expect(draft.locator("ol li").first()).toContainText("0-2 s");
  await expect(draft).toContainText("Suggested shots");
  await expect(draft).toContainText("Call to action");
  await expect(draft).toContainText("link in profile");
  // Bookings are measured on their own, apart from engagement.
  await expect(result.getByRole("heading", { name: "How to measure the result" })).toBeVisible();
  await expect(result).toContainText("Tasting bookings per month · a manual count kept by the brand");
  await expect(result).toContainText("They are never reported as Tasting bookings per month.");
  // The usage ledger names the fake provider.
  await expect(section(page, "Usage and cost").locator("tbody tr").first()).toContainText("fake");

  await page.locator("#language-select").selectOption("es");
  await expect(page.getByRole("heading", { name: "Brief a partir de evidencia (sintético, proveedor simulado)" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Hipótesis (no conclusiones)" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Cómo medir el resultado" })).toBeVisible();
  await expect(page.getByRole("note").first()).toContainText("No lo escribió ninguna IA.");
  await page.locator("#language-select").selectOption("en");

  // Reopen it from the brand page.
  await page.goto(brandUrl);
  const earlier = section(page, "Briefs (synthetic preview)").getByRole("row", { name: new RegExp(goalName) });
  await expect(earlier).toContainText("Succeeded");
  await earlier.getByRole("link", { name: `Open the brief for ${goalName}` }).click();
  await expect(page).toHaveURL(jobUrl);
  await expect(section(page, "Result")).toContainText(goalName);

  // A viewer of the same organization can read it but cannot request one.
  const viewerContext = await browser.newContext();
  const viewer = await viewerContext.newPage();
  await signIn(viewer, USERS.auroraViewer);
  await viewer.goto(brandUrl);
  const viewerBriefs = section(viewer, "Briefs (synthetic preview)");
  await expect(viewerBriefs.getByRole("row", { name: new RegExp(goalName) })).toBeVisible();
  await expect(viewerBriefs.getByRole("button", { name: "Generate synthetic brief" })).toHaveCount(0);
  await viewer.goto(jobUrl);
  await expect(section(viewer, "Result")).toContainText(goalName);
  await viewerContext.close();

  // Another tenant can neither read the brief nor request one for this brand or goal.
  const otherContext = await browser.newContext();
  const other = await otherContext.newPage();
  await signIn(other, USERS.borealOwner);
  await other.goto(jobUrl);
  await expect(other.locator("main")).toContainText("Job not found.");
  await expect(other.locator("main")).not.toContainText(goalName);
  const origin = new URL(other.url()).origin;
  const me = await (await other.request.get("/api/v1/auth/me")).json();
  const otherOrg = me.memberships[0].organization_id as string;
  const brandId = brandUrl.split("/").pop();
  const jobId = jobUrl.split("/").pop();
  const auroraOrg = (await (await page.request.get("/api/v1/auth/me")).json()).memberships[0].organization_id;
  const job = await (await page.request.get(`/api/v1/orgs/${auroraOrg}/jobs/${jobId}`)).json();
  const headers = { "x-csrf-token": me.csrf_token, origin };
  const ownBrands = await (await other.request.get(`/api/v1/orgs/${otherOrg}/brands`)).json();
  for (const [brand, expected] of [[brandId, "brand_not_found"], [ownBrands.items[0].id, "goal_not_found"]]) {
    const refused = await other.request.post(`/api/v1/orgs/${otherOrg}/jobs`, {
      headers: { ...headers, "idempotency-key": `e2e-${unique()}-x` },
      data: { kind: "evidence_brief", brand_id: brand, goal_id: job.input.goal_id },
    });
    expect(refused.status()).toBe(404);
    expect((await refused.json()).error.code).toBe(expected);
  }
  expect((await other.request.get(`/api/v1/orgs/${otherOrg}/jobs/${jobId}/result`)).status()).toBe(404);
  await otherContext.close();

  // Leave the brand as it was found (the brief keeps its own copy of the goal).
  await page.goto(brandUrl);
  await section(page, "Goals").getByRole("button", { name: `Archive ${goalName}` }).click();
  await expect(section(page, "Goals").getByRole("row", { name: new RegExp(goalName) })).toHaveCount(0);
  await page.goto(jobUrl);
  await expect(section(page, "Result")).toContainText(goalName);
});
