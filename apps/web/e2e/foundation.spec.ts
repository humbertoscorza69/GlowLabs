import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { type Page, expect, test } from "@playwright/test";
import { USERS, signIn } from "./helpers";

/** Goals, budgets and files, end to end. All data is synthetic. */

const unique = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;
const PNG = Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), Buffer.alloc(2048, 7)]);

async function openBrand(page: Page, name: string): Promise<void> {
  await page.getByRole("link", { name }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);
}

function section(page: Page, heading: string) {
  return page.locator("section", { has: page.getByRole("heading", { name: heading, exact: true }) });
}

test("goals: create, reject an inconsistent goal, edit and archive", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await openBrand(page, "Café Lumen");
  const goals = section(page, "Goals");
  const name = `Newsletter sign-ups ${unique()}`;

  // Sales cannot be measured with an engagement metric: likes are not sales.
  await goals.locator("#goal-name").fill(name);
  await goals.locator("#goal-goal_type").selectOption("sales");
  await goals.locator("#goal-metric").selectOption("engagement_rate");
  await goals.locator("#goal-unit").selectOption("percent");
  await goals.locator("#goal-baseline_value").fill("2");
  await goals.locator("#goal-target_value").fill("5");
  await goals.locator("#goal-starts_on").fill("2027-01-01");
  await goals.locator("#goal-due_on").fill("2027-03-31");
  await goals.getByRole("button", { name: "Create goal" }).click();
  await expect(goals.locator(".alert")).toContainText("Sales and leads need an outcome metric");

  // A consistent goal.
  await goals.locator("#goal-goal_type").selectOption("leads");
  await goals.locator("#goal-metric").selectOption("leads");
  await goals.locator("#goal-data_source").selectOption("web_analytics");
  await goals.locator("#goal-unit").selectOption("count");
  await goals.locator("#goal-baseline_value").fill("120");
  await goals.locator("#goal-target_value").fill("200");
  await goals.getByRole("button", { name: "Create goal" }).click();
  const row = goals.getByRole("row", { name: new RegExp(name) });
  await expect(row).toBeVisible();
  await expect(row).toContainText("Web analytics");
  await expect(row).toContainText("200");

  // Edit, with the deadline before the start: rejected with a clear message.
  await goals.getByRole("button", { name: `Edit ${name}` }).click();
  await goals.locator("#goal-due_on").fill("2026-12-01");
  await goals.getByRole("button", { name: "Save changes" }).click();
  await expect(goals.locator(".alert")).toContainText("Deadline: must be after the start date.");
  await goals.locator("#goal-due_on").fill("2027-06-30");
  await goals.locator("#goal-target_value").fill("250");
  await goals.getByRole("button", { name: "Save changes" }).click();
  await expect(row).toContainText("250");

  await goals.getByRole("button", { name: `Archive ${name}` }).click();
  await expect(goals.getByRole("row", { name: new RegExp(name) })).toHaveCount(0);

  // Still a working brand page: the snapshot job is unaffected.
  await expect(page.getByRole("button", { name: "Create snapshot" })).toBeVisible();
});

test("goals: the unit follows the metric, in create and edit", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await openBrand(page, "Café Lumen");
  const goals = section(page, "Goals");
  const units = async () => goals.locator("#goal-unit option").evaluateAll((o) => o.map((e) => (e as HTMLOptionElement).value));
  const fillDates = async () => {
    await goals.locator("#goal-starts_on").fill("2027-01-01");
    await goals.locator("#goal-due_on").fill("2027-03-31");
  };

  // Engagement rate cannot be a plain count; the form never offers it.
  const percentName = `Engagement ${unique()}`;
  await goals.locator("#goal-name").fill(percentName);
  await goals.locator("#goal-goal_type").selectOption("engagement");
  await goals.locator("#goal-unit").selectOption("count");
  await goals.locator("#goal-metric").selectOption("engagement_rate");
  expect(await units()).toEqual(["percent", "ratio"]);
  await expect(goals.locator("#goal-unit")).toHaveValue("percent");
  await expect(goals.locator("#goal-baseline_value-help")).toContainText("Where the number is today");
  await expect(goals.locator("#goal-target_value")).toHaveAttribute("aria-describedby", "goal-target_value-help");
  await goals.locator("#goal-baseline_value").fill("2.5");
  await goals.locator("#goal-target_value").fill("4");
  await fillDates();
  await goals.getByRole("button", { name: "Create goal" }).click();
  const percentRow = goals.getByRole("row", { name: new RegExp(percentName) });
  await expect(percentRow).toBeVisible();

  // Followers is a count again.
  const countName = `Followers ${unique()}`;
  await goals.locator("#goal-name").fill(countName);
  await goals.locator("#goal-goal_type").selectOption("audience_growth");
  await goals.locator("#goal-metric").selectOption("followers");
  expect(await units()).toEqual(["count"]);
  await expect(goals.locator("#goal-unit")).toHaveValue("count");
  await goals.locator("#goal-baseline_value").fill("1200");
  await goals.locator("#goal-target_value").fill("1500");
  await fillDates();
  await goals.getByRole("button", { name: "Create goal" }).click();
  const countRow = goals.getByRole("row", { name: new RegExp(countName) });
  await expect(countRow).toBeVisible();

  // Edit keeps a valid stored unit, then follows the metric.
  await goals.getByRole("button", { name: `Edit ${percentName}` }).click();
  await expect(goals.locator("#goal-unit")).toHaveValue("percent");
  await goals.locator("#goal-metric").selectOption("followers");
  expect(await units()).toEqual(["count"]);
  await expect(goals.locator("#goal-unit")).toHaveValue("count");
  await goals.locator("#goal-metric").selectOption("revenue");
  expect(await units()).toEqual(["currency"]);
  await expect(goals.locator("#goal-unit")).toHaveValue("currency");
  await expect(goals.locator("#goal-currency")).toBeVisible();
  await goals.locator("#goal-metric").selectOption("engagement_rate");
  expect(await units()).toEqual(["percent", "ratio"]);
  await expect(goals.locator("#goal-currency")).toHaveCount(0);
  await goals.getByRole("button", { name: "Cancel" }).click();

  for (const name of [percentName, countName]) {
    await goals.getByRole("button", { name: `Archive ${name}` }).click();
    await expect(goals.getByRole("row", { name: new RegExp(name) })).toHaveCount(0);
  }
});

test("files: upload, download the same bytes, reject a disguised file", async ({ page, browser }) => {
  await signIn(page, USERS.auroraOwner);
  await openBrand(page, "Café Lumen");
  const files = section(page, "Files");
  const name = `logo-${unique()}.png`;

  await files.locator("#asset-file").setInputFiles({ name, mimeType: "image/png", buffer: PNG });
  await files.getByRole("button", { name: "Upload file" }).click();
  const row = files.getByRole("row", { name: new RegExp(name) });
  await expect(row).toBeVisible();
  await expect(row).toContainText("PNG image");
  const sha256 = createHash("sha256").update(PNG).digest("hex");
  await expect(row.locator("code")).toHaveAttribute("title", sha256);

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    files.getByRole("link", { name: `Download ${name}` }).click(),
  ]);
  expect(download.suggestedFilename()).toBe(name);
  expect(readFileSync(await download.path()).equals(PNG)).toBe(true);
  const assetUrl = download.url();

  // A Windows executable renamed to .png is refused: the content decides.
  const fake = Buffer.concat([Buffer.from("MZ"), Buffer.alloc(256, 0)]);
  await files.locator("#asset-file").setInputFiles({ name: `fake-${unique()}.png`, mimeType: "image/png", buffer: fake });
  await files.getByRole("button", { name: "Upload file" }).click();
  await expect(files.locator(".alert")).toContainText("This kind of file is not accepted.");

  // Another organization cannot fetch the file by its address.
  const context = await browser.newContext();
  const intruder = await context.newPage();
  await signIn(intruder, USERS.borealOwner);
  const status = await intruder.evaluate(async (url) => (await fetch(url)).status, assetUrl);
  expect(status).toBe(404);
  const ownOrgStatus = await intruder.evaluate(async (url) => {
    const me = await (await fetch("/api/v1/auth/me")).json();
    const assetId = url.split("/assets/")[1].split("/")[0];
    return (await fetch(`/api/v1/orgs/${me.memberships[0].organization_id}/assets/${assetId}/content`)).status;
  }, assetUrl);
  expect(ownOrgStatus).toBe(404);
  await context.close();
});

test("budgets: owner creates a budget and sees separate amounts", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await page.getByRole("link", { name: "Budgets" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Budgets");
  const provider = `e2e-${unique()}`;

  await page.locator("#category").selectOption("research");
  await page.locator("#provider").fill(provider);
  await page.locator("#period_month").fill("2027-02");
  await page.locator("#currency").fill("usd");
  await page.locator("#limit_amount").fill("20");
  await page.getByRole("button", { name: "Create budget" }).click();

  const row = page.getByRole("row", { name: new RegExp(provider) });
  await expect(row).toBeVisible();
  await expect(row).toContainText("February 2027");
  // Limit and available are 20; actual, reserved and unknown are each zero.
  await expect(row.getByText("$20.00")).toHaveCount(2);
  await expect(row.getByText("$0.00")).toHaveCount(3);
  for (const column of ["Actual charges", "Reserved (estimates)", "Unknown charge (estimates)", "Available"]) {
    await expect(page.getByRole("columnheader", { name: column, exact: true })).toBeVisible();
  }

  // Same scope and month again: refused. (The form was reset after the first one.)
  await page.locator("#category").selectOption("research");
  await page.locator("#provider").fill(provider);
  await page.locator("#period_month").fill("2027-02");
  await page.locator("#currency").fill("USD");
  await page.locator("#limit_amount").fill("5");
  await page.getByRole("button", { name: "Create budget" }).click();
  await expect(page.locator(".alert")).toContainText("already exists");

  await row.getByRole("button").click();
  await expect(page.getByText("No reservations for this budget.")).toBeVisible();
});

test("a viewer can read goals and files but cannot change them or see budgets", async ({ page }) => {
  await signIn(page, USERS.auroraViewer);
  await expect(page.getByRole("link", { name: "Budgets" })).toHaveCount(0);
  await openBrand(page, "Café Lumen");
  await expect(page.getByRole("heading", { name: "Goals", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Files", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Create goal" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Upload file" })).toHaveCount(0);
  await page.goto("/budgets");
  await expect(page.getByText("Your role does not include access to this section.")).toBeVisible();
});

test("the new sections are available in Spanish", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await page.locator("#language-select").selectOption("es");
  await expect(page.getByRole("link", { name: "Presupuestos" })).toBeVisible();
  await openBrand(page, "Café Lumen");
  await expect(page.getByRole("heading", { name: "Objetivos", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Archivos", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Crear objetivo" })).toBeVisible();
  await page.getByRole("link", { name: "Presupuestos" }).click();
  await expect(page.getByRole("heading", { name: "Nuevo presupuesto", exact: true })).toBeVisible();
  await page.locator("#language-select").selectOption("en");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Budgets");
});

test("files: an oversized upload and an expired session get clear answers", async ({ page, context }) => {
  // Needs the small upload limit of the isolated test stack (scripts\e2e.ps1).
  const limit = Number(process.env.GLOWLABS_UPLOAD_MAX_BYTES ?? 0);
  test.skip(limit === 0 || limit > 2 * 1024 * 1024, "upload limit of the running stack is not the test limit");

  await signIn(page, USERS.auroraOwner);
  await openBrand(page, "Café Lumen");
  const files = section(page, "Files");
  const tooBig = Buffer.concat([PNG.subarray(0, 8), Buffer.alloc(limit + 16, 1)]);
  await files.locator("#asset-file").setInputFiles({ name: "big.png", mimeType: "image/png", buffer: tooBig });
  await files.getByRole("button", { name: "Upload file" }).click();
  await expect(files.locator(".alert")).toContainText("The file is larger than the upload limit.");
  await expect(files.getByRole("row", { name: /big\.png/ })).toHaveCount(0);

  // The session ends while the page is open: the upload is refused as such,
  // not reported as a server failure.
  await context.clearCookies({ name: "glowlabs_session" });
  await files.locator("#asset-file").setInputFiles({ name: "late.png", mimeType: "image/png", buffer: PNG });
  await files.getByRole("button", { name: "Upload file" }).click();
  await expect(files.locator(".alert")).toContainText("Your session has ended. Sign in again.");
});
