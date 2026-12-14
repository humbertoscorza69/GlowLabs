import { type Page, expect } from "@playwright/test";
import { openBrand, signIn } from "./helpers";

/**
 * Shared steps of the Instagram specs (client link and history). They run on a
 * shared seeded stack, so every test starts by getting the brand disconnected
 * and by revoking leftover pending links, and leaves it that way.
 * Locators use ids and test ids, not the UI language.
 */

export const BRAND = "Café Lumen";

export async function openInstagram(page: Page, email: string, brand = BRAND) {
  await signIn(page, email);
  await openBrand(page, brand);
  const instagram = page.locator("#instagram");
  await expect(instagram).toBeVisible();
  return instagram;
}

export async function disconnect(page: Page) {
  const instagram = page.locator("#instagram");
  await instagram.locator("#instagram-disconnect").click();
  await instagram.locator("#instagram-disconnect-confirm").click();
  await expect(instagram.locator("#instagram-connect")).toBeVisible();
  await expect(instagram.locator('[data-testid="instagram-media"]')).toHaveCount(0);
}

/** Wait for the first state to load, then disconnect if connected. */
export async function startClean(page: Page) {
  const instagram = page.locator("#instagram");
  await expect(instagram.locator("#instagram-connect, #instagram-disconnect, #instagram-select-account").first())
    .toBeVisible();
  if (await instagram.locator("#instagram-disconnect").count()) await disconnect(page);
  if (await instagram.locator("#instagram-select-account").count()) {
    await instagram.locator("#instagram-select-account").click();
    await expect(instagram.locator("#instagram-disconnect")).toBeVisible();
    await disconnect(page);
  }
  await expect(instagram.locator("#instagram-connect")).toBeVisible();
}

/** Connect as a member and press a button of the mock dialog (GlowLabs' own page). */
export async function authorizeWith(page: Page, buttonId: string) {
  await page.locator("#instagram #instagram-connect").click();
  await expect(page).toHaveURL(/\/api\/v1\/meta\/mock\/dialog/);
  await expect(page.locator("#mock-notice")).toContainText("This is not Meta");
  await page.locator(`#${buttonId}`).click();
  await expect(page).toHaveURL(/\/brands\/[0-9a-f-]{36}$/);
  await expect(page.locator("#instagram")).toBeVisible();
}

/** The list of client links is loaded (it may be empty). */
export async function linksLoaded(page: Page) {
  const links = page.locator('#instagram [data-testid="client-links"]');
  await expect(links.locator('[data-testid="client-link-list"], [data-testid="client-link-empty"]').first())
    .toBeVisible();
  return links;
}

/** Revoke every pending link of the brand (at most 5 may be pending at once). */
export async function revokePending(page: Page) {
  const links = await linksLoaded(page);
  const pending = links.locator('[data-testid="client-link-row"][data-status="pending"]');
  for (let guard = 0; guard < 6 && (await pending.count()) > 0; guard += 1) {
    const before = await pending.count();
    await pending.first().locator('[data-testid="client-link-revoke"]').click();
    await expect(pending).toHaveCount(before - 1);
  }
}

/** Generate a link and return the token part of its address (never logged or asserted on). */
export async function generateLink(page: Page, hours?: "24" | "72" | "168"): Promise<{ url: string; token: string }> {
  const links = page.locator('#instagram [data-testid="client-links"]');
  if (hours) await links.locator('[data-testid="client-link-expiry"]').selectOption(hours);
  await links.locator('[data-testid="client-link-generate"]').click();
  const field = links.locator('[data-testid="client-link-url"]');
  await expect(field).toBeVisible();
  const url = await field.inputValue();
  expect(url).toMatch(/\/connect#[A-Za-z0-9_-]{20,}$/);
  return { url, token: url.split("#")[1] };
}

/** The client opens the link: the token travels in the fragment of the address. */
export async function openLink(client: Page, token: string) {
  await client.goto(`/connect#${token}`);
}

/** Client side: Continue, press a button of the mock dialog and land on the result page. Returns the callback address. */
export async function clientAuthorize(client: Page, buttonId: string): Promise<string> {
  await client.locator('[data-testid="connect-continue"]').click();
  await expect(client).toHaveURL(/\/api\/v1\/meta\/mock\/dialog/);
  await expect(client.locator("#mock-notice")).toContainText("This is not Meta");
  const callback = client.waitForRequest((request) => request.url().includes("/api/v1/meta/oauth/callback"));
  await client.locator(`#${buttonId}`).click();
  const address = (await callback).url();
  await expect(client).toHaveURL(/\/connect\/result/);
  return address;
}
