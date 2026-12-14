import { type Page, expect, test } from "@playwright/test";
import { USERS } from "./helpers";
import { authorizeWith, disconnect, openInstagram, startClean } from "./instagram-helpers";

/**
 * History import, against the mock scenarios `history`, `history-rate`,
 * `history-revoked` and `history-slow` (a synthetic account of 137 posts whose
 * profile says 140). Locators use ids and test ids, not the UI language. Each
 * test starts by disconnecting the shared brand and leaves it disconnected.
 */

test.setTimeout(120_000);

const TOTAL = 137;
const status = (page: Page) => page.locator('#instagram [data-testid="history-status"]');
const stored = (page: Page) => page.locator('#instagram [data-testid="history-stored"]');
const rows = (page: Page) => page.locator('#instagram [data-testid="instagram-media"]');
const importButton = (page: Page) => page.locator("#instagram #instagram-import-history");

async function connectWith(page: Page, scenario: string) {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await authorizeWith(page, `mock-allow-${scenario}`);
  await expect(instagram.locator('[data-testid="instagram-username"]')).toBeVisible();
  return instagram;
}

test("the whole history is imported, covered and browsable", async ({ page }) => {
  const instagram = await connectWith(page, "history");
  await expect(instagram.locator('[data-testid="history-never"]')).toBeVisible();
  await importButton(page).click();

  // The progress panel follows the import by itself.
  await expect(instagram.locator('[data-testid="history-progress"]')).toHaveAccessibleName("Import progress");
  await expect(status(page)).toHaveAttribute("data-status", "completed", { timeout: 60_000 });
  await expect(stored(page)).toHaveText(String(TOTAL));
  expect(TOTAL).toBeGreaterThan(25);
  await expect(instagram.locator('[data-testid="history-percent"]')).toContainText("100");
  await expect(instagram.locator('[data-testid="history-provider-count"]')).toHaveText("140");
  await expect(instagram.locator('[data-testid="history-oldest"]')).toContainText(/202[23]/);
  await expect(instagram.locator('[data-testid="history-cancel"]')).toHaveCount(0);

  // The provider says 140 and only 137 exist: one line for that gap.
  const gap = instagram.locator('[data-testid="history-gap"][data-code="provider_count_mismatch"]');
  await expect(gap).toHaveCount(1);
  await expect(gap).toContainText("3");
  // Unavailable numbers are listed with metric, reason and post count.
  const table = instagram.locator('[data-testid="history-unavailable"]');
  await expect(table).toBeVisible();
  await expect(table.locator('[data-testid="history-unavailable-row"]').first()).toBeVisible();
  await expect(table.getByRole("columnheader")).toHaveText(["Metric", "Reason", "Posts"]);

  // The list reports the total and loads 25 more each time.
  await expect(rows(page)).toHaveCount(25);
  await expect(instagram.locator('[data-testid="instagram-media-count"]')).toContainText(`25 of ${TOTAL}`);
  for (const count of [50, 75, 100, 125, TOTAL]) {
    await instagram.locator("#instagram-media-more").click();
    await expect(rows(page)).toHaveCount(count);
  }
  await expect(instagram.locator("#instagram-media-more")).toHaveCount(0);

  // A completed import offers a new import, not a resume.
  await expect(importButton(page)).toBeVisible();
  await expect(instagram.locator("#instagram-history-resume")).toHaveCount(0);
  await disconnect(page);
});

test("a limit pauses the import and Resume finishes it", async ({ page }) => {
  const instagram = await connectWith(page, "history");
  await instagram.locator("#instagram-history-max").fill("50");
  await importButton(page).click();

  await expect(status(page)).toHaveAttribute("data-status", "paused", { timeout: 60_000 });
  await expect(status(page)).toHaveAttribute("data-pause-reason", "item_limit");
  await expect(instagram.locator('[data-testid="history-pause-reason"]')).toBeVisible();
  const partial = Number(await stored(page).innerText());
  expect(partial).toBeGreaterThanOrEqual(50);
  expect(partial).toBeLessThan(TOTAL);
  await expect(instagram.locator('[data-testid="history-gap"][data-code="not_exhausted"]')).toHaveCount(1);

  await instagram.locator("#instagram-history-resume").click();
  await expect(status(page)).toHaveAttribute("data-status", "completed", { timeout: 60_000 });
  await expect(stored(page)).toHaveText(String(TOTAL));
  await expect(instagram.locator('[data-testid="history-gap"][data-code="not_exhausted"]')).toHaveCount(0);
  await disconnect(page);
});

test("a wrong limit is refused before anything is sent", async ({ page }) => {
  const instagram = await connectWith(page, "history");
  await instagram.locator("#instagram-history-max").fill("0");
  await importButton(page).click();
  await expect(instagram.locator("#instagram-history-max")).toHaveAttribute("aria-invalid", "true");
  await expect(instagram.locator('[data-testid="history-status"]')).toHaveCount(0);
  await disconnect(page);
});

test("a slow import can be cancelled and resumed", async ({ page }) => {
  const instagram = await connectWith(page, "history-slow");
  await importButton(page).click();
  const cancel = instagram.locator("#instagram-history-cancel");
  await expect(cancel).toBeVisible();
  await cancel.click();
  await expect(status(page)).toHaveAttribute("data-status", "cancelled", { timeout: 30_000 });
  await expect(instagram.locator('[data-testid="history-cancel"]')).toHaveCount(0);

  await instagram.locator("#instagram-history-resume").click();
  await expect(status(page)).toHaveAttribute("data-status", /queued|running|completed/);
  await expect(status(page)).toHaveAttribute("data-status", "completed", { timeout: 90_000 });
  await expect(stored(page)).toHaveText(String(TOTAL));
  await disconnect(page);
});

test("a rate limit makes the import wait and then finish", async ({ page }) => {
  const instagram = await connectWith(page, "history-rate");
  await importButton(page).click();
  await expect(status(page)).toHaveAttribute("data-status", "completed", { timeout: 90_000 });
  await expect(stored(page)).toHaveText(String(TOTAL));
  await expect(instagram.locator('[data-testid="history-error"]')).toHaveCount(0);
  await disconnect(page);
});

test("revoked access fails the import and asks to authorize again", async ({ page }) => {
  const instagram = await connectWith(page, "history-revoked");
  await importButton(page).click();

  await expect(status(page)).toHaveAttribute("data-status", "failed", { timeout: 60_000 });
  await expect(instagram.locator("#instagram-status")).toContainText(/authorize again/i);
  await expect(instagram.locator("#instagram-connect")).toBeVisible();
  await expect(instagram.locator("#instagram-import-history")).toHaveCount(0);
  await expect(instagram.locator('[data-testid="history-reauthorize"]')).toBeVisible();

  // Leave the brand clean: authorize again with a good account, then disconnect.
  await authorizeWith(page, "mock-allow-ok");
  await expect(instagram.locator("#instagram-disconnect")).toBeVisible();
  await disconnect(page);
});

test("a viewer sees the history but cannot start, cancel or resume it", async ({ page }) => {
  const instagram = await openInstagram(page, USERS.auroraViewer);
  await expect(instagram.locator("#instagram-status")).toBeAttached();
  await expect(instagram.locator("#instagram-import-history")).toHaveCount(0);
  await expect(instagram.locator("#instagram-history-cancel")).toHaveCount(0);
  await expect(instagram.locator("#instagram-history-resume")).toHaveCount(0);
});
