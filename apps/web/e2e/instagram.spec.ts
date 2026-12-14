import { type Page, expect, test } from "@playwright/test";
import { USERS, openBrand, signIn } from "./helpers";

/**
 * Read-only Instagram connection, against the mock stand-in for Meta (the e2e
 * stack runs with it enabled). Locators use ids and test ids, not UI language.
 * The tests share one brand, so each one starts by disconnecting it if needed
 * and leaves it disconnected.
 */

async function openInstagram(page: Page, email: string) {
  await signIn(page, email);
  await openBrand(page, "Café Lumen");
  const instagram = page.locator("#instagram");
  await expect(instagram).toBeVisible();
  return instagram;
}

/** Wait for the first state to load, then disconnect if connected. */
async function startClean(page: Page) {
  const instagram = page.locator("#instagram");
  await expect(instagram.locator("#instagram-connect, #instagram-disconnect, #instagram-select-account").first())
    .toBeVisible();
  if (await instagram.locator("#instagram-disconnect").count()) await disconnect(page);
  if (await instagram.locator("#instagram-select-account").count()) {
    // Left over from a half-finished journey: choosing an account allows the disconnect.
    await instagram.locator("#instagram-select-account").click();
    await expect(instagram.locator("#instagram-disconnect")).toBeVisible();
    await disconnect(page);
  }
  await expect(instagram.locator("#instagram-connect")).toBeVisible();
}

async function disconnect(page: Page) {
  const instagram = page.locator("#instagram");
  await instagram.locator("#instagram-disconnect").click();
  await instagram.locator("#instagram-disconnect-confirm").click();
  await expect(instagram.locator("#instagram-connect")).toBeVisible();
  await expect(instagram.locator('[data-testid="instagram-media"]')).toHaveCount(0);
}

/** Connect and choose a button on the mock dialog (GlowLabs' own page). */
async function authorizeWith(page: Page, buttonId: string) {
  await page.locator("#instagram #instagram-connect").click();
  await expect(page).toHaveURL(/\/api\/v1\/meta\/mock\/dialog/);
  await expect(page.locator("#mock-notice")).toContainText("This is not Meta");
  await page.locator(`#${buttonId}`).click();
  await expect(page).toHaveURL(/\/brands\/[0-9a-f-]{36}$/);
  await expect(page.locator("#instagram")).toBeVisible();
}

test("connect with the mock, read profile and posts, and disconnect", async ({ page }) => {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await expect(instagram.locator("#instagram-mock-notice")).toBeVisible();
  await expect(instagram.getByRole("note").first()).toContainText("does not publish, reply or send messages");
  await startClean(page);

  await authorizeWith(page, "mock-allow-ok");
  const status = page.locator("#instagram #instagram-status");
  await expect(status).toContainText("connected");
  await expect(page).not.toHaveURL(/instagram=/); // the outcome is removed from the address
  await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText("@cafe.lumen.demo");

  await instagram.locator("#instagram-sync").click();
  const rows = instagram.locator('[data-testid="instagram-media"]');
  await expect(rows).toHaveCount(3, { timeout: 30_000 });
  await expect(rows.nth(2).locator('[data-metric="likes"]')).toHaveAttribute("data-unavailable", "not_returned_by_api");
  await expect(instagram.locator('[data-testid="instagram-profile-followers"]')).toContainText("1,840");
  await expect(instagram.locator('a[href][target="_blank"]').first()).toHaveAttribute("rel", "noopener noreferrer");

  await disconnect(page);
});

test("denying the authorization connects nothing", async ({ page }) => {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await authorizeWith(page, "mock-deny");
  await expect(instagram.locator("#instagram-status")).toContainText("authorization was not given");
  await expect(instagram.locator("#instagram-connect")).toBeVisible();
  await expect(instagram.locator("#instagram-disconnect")).toHaveCount(0);
});

test("revoked access is reported and asks to authorize again", async ({ page }) => {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await authorizeWith(page, "mock-allow-revoked");
  await instagram.locator("#instagram-sync").click();
  await expect(instagram.locator("#instagram-status")).toContainText(/authorize again/i, { timeout: 30_000 });
  await expect(instagram.locator("#instagram-connect")).toBeVisible();
  await expect(instagram.locator("#instagram-sync")).toHaveCount(0);
  // Leave the brand clean: connecting again with a good authorization, then disconnecting.
  await authorizeWith(page, "mock-allow-ok");
  await expect(instagram.locator("#instagram-disconnect")).toBeVisible();
  await disconnect(page);
});

test("with two accounts the owner chooses the second one", async ({ page }) => {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await authorizeWith(page, "mock-allow-two");
  const choice = instagram.locator("#instagram-account-choice");
  await expect(choice).toBeVisible();
  await expect(choice.locator('input[type="radio"]')).toHaveCount(2);
  await choice.locator('input[type="radio"]').nth(1).check();
  await instagram.locator("#instagram-select-account").click();
  await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText("@cafe.lumen.eventos");
  await disconnect(page);
});

test("a viewer sees the section but cannot connect or read", async ({ page }) => {
  const instagram = await openInstagram(page, USERS.auroraViewer);
  await expect(instagram.locator("#instagram-status")).toBeAttached();
  await expect(instagram.locator("#instagram-mock-notice")).toBeVisible();
  await expect(instagram.locator("#instagram-connect")).toHaveCount(0);
  await expect(instagram.locator("#instagram-sync")).toHaveCount(0);
  await expect(instagram.locator("#instagram-disconnect")).toHaveCount(0);
});
