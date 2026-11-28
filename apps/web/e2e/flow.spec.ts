import { expect, test } from "@playwright/test";
import { USERS, signIn } from "./helpers";

test("unauthenticated visitors are sent to the login page", async ({ page }) => {
  await page.goto("/brands");
  await expect(page).toHaveURL(/\/login$/);
});

test("login, brand, snapshot job, result, audit and usage", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);

  // Brand list: own brands only.
  await expect(page.getByRole("link", { name: "Café Lumen" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Nido Yoga" })).toBeVisible();
  await expect(page.getByText("Fjord Outdoor")).toHaveCount(0);

  // Brand detail.
  await page.getByRole("link", { name: "Café Lumen" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Café Lumen");
  await expect(page.getByText("cafe-lumen")).toBeVisible();

  // Submit and watch it finish.
  await page.getByRole("button", { name: "Create snapshot" }).click();
  await expect(page).toHaveURL(/\/jobs\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("status")).toHaveText("Succeeded", { timeout: 30_000 });

  // Result.
  await expect(page.locator("dd code", { hasText: "brand_snapshot.v1" })).toBeVisible();
  await expect(page.locator("dd code").filter({ hasText: /^[0-9a-f]{64}$/ })).toBeVisible();
  await page.getByText("Full result (JSON)").click();
  await expect(page.locator("pre.json")).toContainText('"profile_hash"');

  // Audit trail.
  for (const action of ["Job requested", "Job started by a worker", "Job succeeded"]) {
    await expect(page.getByRole("cell", { name: action, exact: true })).toBeVisible();
  }

  // Usage: measured duration, unknown tokens and cost shown as unknown with a reason.
  const usage = page.locator("section", { has: page.getByRole("heading", { name: "Usage and cost" }) });
  await expect(usage.getByText("Unknown: no AI was used")).toBeVisible();
  await expect(usage.getByText("Unknown: local computing is not billed per job")).toBeVisible();
  await expect(usage.getByRole("cell", { name: /^\d+([.,]\d+)?\s?(ms|sec)$/ }).first()).toBeVisible();

  // Organization-wide activity.
  await page.getByRole("link", { name: "Activity" }).click();
  await expect(page.getByRole("heading", { name: "Audit events" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Job succeeded", exact: true }).first()).toBeVisible();

  // Sign out ends the session.
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/brands");
  await expect(page).toHaveURL(/\/login$/);
});

test("a double click creates a single job", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await page.getByRole("link", { name: "Nido Yoga" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nido Yoga");
  const brandId = page.url().split("/").pop()!;
  const orgId = await page.evaluate(async () => {
    const me = await (await fetch("/api/v1/auth/me")).json();
    return me.memberships[0].organization_id as string;
  });
  const countJobs = () =>
    page.evaluate(
      async ([org, brand]) =>
        (await (await fetch(`/api/v1/orgs/${org}/jobs?brand_id=${brand}&limit=200`)).json()).items.length,
      [orgId, brandId],
    );

  const before = await countJobs();
  await page.getByRole("button", { name: "Create snapshot" }).dblclick();
  await expect(page).toHaveURL(/\/jobs\//);
  await expect(page.getByRole("status")).toHaveText("Succeeded", { timeout: 30_000 });
  expect(await countJobs()).toBe(before + 1);
  // This brand has gaps: the result reports them, translated.
  await expect(page.getByText("Valid, with warnings")).toBeVisible();
  await expect(page.getByText("Description: Recommended value is missing")).toBeVisible();
});

test("another organization's brand cannot be opened by URL", async ({ page, browser }) => {
  // Find a brand ID of organization A...
  await signIn(page, USERS.auroraOwner);
  await page.getByRole("link", { name: "Café Lumen" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Café Lumen");
  const auroraBrandUrl = page.url();

  // ...then try it as a user of organization B.
  const context = await browser.newContext();
  const intruder = await context.newPage();
  await signIn(intruder, USERS.borealOwner);
  await expect(intruder.getByRole("link", { name: "Fjord Outdoor" })).toBeVisible();
  await expect(intruder.getByText("Café Lumen")).toHaveCount(0);
  await intruder.goto(auroraBrandUrl);
  await expect(intruder.locator(".alert")).toHaveText("Brand not found.");
  await expect(intruder.getByText("Café Lumen")).toHaveCount(0);
  await context.close();
});

test("a viewer cannot submit jobs or see usage", async ({ page }) => {
  await signIn(page, USERS.auroraViewer);
  await expect(page.getByRole("heading", { name: "New brand" })).toHaveCount(0);
  await page.getByRole("link", { name: "Café Lumen" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Café Lumen");
  await expect(page.getByRole("button", { name: "Create snapshot" })).toHaveCount(0);
  await page.getByRole("link", { name: "Activity" }).click();
  await expect(page.getByText("Your role does not include access to this section.")).toHaveCount(2);
});
