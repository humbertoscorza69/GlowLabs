import { type Browser, type BrowserContext, type Page, expect, test } from "@playwright/test";
import { USERS } from "./helpers";
import {
  BRAND,
  authorizeWith,
  clientAuthorize,
  disconnect,
  generateLink,
  linksLoaded,
  openInstagram,
  openLink,
  revokePending,
  startClean,
} from "./instagram-helpers";

/**
 * Client connection link, against the mock stand-in for Meta. Two browser
 * contexts: the agency (signed in as the org owner fixture) and the client (a
 * fresh context with no session). Each test leaves the brand disconnected and
 * no link pending; the brand and its links are shared with the other specs.
 */

test.setTimeout(90_000);

/** A second, empty browser: the person who owns the Instagram account. */
async function newClient(browser: Browser): Promise<{ context: BrowserContext; client: Page }> {
  const context = await browser.newContext();
  return { context, client: await context.newPage() };
}

const firstRow = (page: Page) => page.locator('#instagram [data-testid="client-link-row"]').first();

test("the client connects the brand through a link and the agency sees it used", async ({ page, browser, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await revokePending(page);

  const { url, token } = await generateLink(page, "24");
  // The link is shown once, in a read-only field, with a copy button.
  await expect(instagram.locator('[data-testid="client-link-url"]')).toHaveAttribute("readonly", "");
  await instagram.locator('[data-testid="client-link-copy"]').click();
  await expect(instagram.locator('[data-testid="client-link-copy"]')).toHaveText("Copied");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(url);
  await expect(firstRow(page)).toHaveAttribute("data-status", "pending");

  const { context: clientContext, client } = await newClient(browser);
  try {
    await openLink(client, token);
    await expect(client.locator('[data-testid="connect-ready"]')).toBeVisible();
    // The token is gone from the address bar as soon as it was read.
    await expect(client).toHaveURL(/\/connect$/);
    expect(client.url()).not.toContain(token);
    await expect(client.locator('[data-testid="connect-brand"]')).toHaveText(BRAND);
    await expect(client.locator('[data-testid="connect-organization"]')).toHaveText("Aurora Studio");
    await expect(client.locator('[data-testid="connect-read-only"]')).toContainText("read-only");
    await expect(client.locator('[data-testid="connect-mock-notice"]')).toBeVisible();
    await expect(client.locator("#language-select")).toBeVisible();
    // No sign-in page, no navigation of the signed-in app.
    await expect(client.getByRole("navigation")).toHaveCount(0);

    await clientAuthorize(client, "mock-allow-ok");
    const title = client.locator('[data-testid="connect-connected-title"]');
    await expect(title).toContainText("@cafe.lumen.demo");
    await expect(title).toContainText(BRAND);
    await expect(client.locator('[data-testid="connect-status"]')).toHaveAttribute("data-status", "connected");
    await expect(client.locator('[data-testid="connect-try-again"]')).toHaveCount(0);

    // The agency page notices on its own: connected, and the link is used.
    await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText("@cafe.lumen.demo", { timeout: 20_000 });
    await expect(firstRow(page)).toHaveAttribute("data-status", "used", { timeout: 20_000 });
    await expect(firstRow(page).locator('[data-testid="client-link-outcome"]')).toHaveAttribute("data-outcome", "connected");
    await expect(firstRow(page).locator('[data-testid="client-link-revoke"]')).toHaveCount(0);

    // A used link cannot be used again.
    const second = await clientContext.newPage();
    await openLink(second, token);
    await expect(second.locator('[data-testid="connect-state"]')).toHaveAttribute("data-state", "used");
    await expect(second.locator('[data-testid="connect-continue"]')).toHaveCount(0);
  } finally {
    await clientContext.close();
  }
  await disconnect(page);
});

test("a denial leaves the link pending and the client can try again and succeed", async ({ page, browser }) => {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await revokePending(page);
  const { token } = await generateLink(page);

  const { context: clientContext, client } = await newClient(browser);
  try {
    await openLink(client, token);
    await clientAuthorize(client, "mock-deny");
    const result = client.locator('[data-testid="connect-result"]');
    await expect(result).toHaveAttribute("data-outcome", "denied");
    await expect(client.locator('[data-testid="connect-connected-title"]')).toHaveCount(0);

    // The agency sees the attempt, and the link is still usable.
    await expect(firstRow(page).locator('[data-testid="client-link-outcome"]')).toHaveAttribute("data-outcome", "denied", {
      timeout: 20_000,
    });
    await expect(firstRow(page)).toHaveAttribute("data-status", "pending");
    await expect(instagram.locator("#instagram-connect")).toBeVisible();

    // Try again goes back to the start page; the token is not in the address.
    await client.locator('[data-testid="connect-try-again"]').click();
    await expect(client).toHaveURL(/\/connect$/);
    await expect(client.locator('[data-testid="connect-ready"]')).toBeVisible();
    await clientAuthorize(client, "mock-allow-ok");
    await expect(client.locator('[data-testid="connect-connected-title"]')).toContainText("@cafe.lumen.demo");
    await expect(firstRow(page)).toHaveAttribute("data-status", "used", { timeout: 20_000 });
  } finally {
    await clientContext.close();
  }
  await disconnect(page);
});

test("replaying the callback address is refused and changes nothing", async ({ page, browser }) => {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await revokePending(page);
  const { token } = await generateLink(page);

  const { context: clientContext, client } = await newClient(browser);
  try {
    await openLink(client, token);
    const callback = await clientAuthorize(client, "mock-allow-ok");
    await expect(client.locator('[data-testid="connect-connected-title"]')).toContainText("@cafe.lumen.demo");
    await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText("@cafe.lumen.demo", { timeout: 20_000 });

    // The same state used a second time (same browser, same cookie): invalid_state.
    const replay = await clientContext.request.get(callback, { maxRedirects: 0 });
    expect(replay.status()).toBe(303);
    expect(replay.headers().location).toContain("/connect/result");
    expect(replay.headers().location).toContain("outcome=invalid_state");
    // A browser without the cookie is refused too.
    const stranger = await browser.newContext();
    try {
      const refused = await stranger.request.get(callback, { maxRedirects: 0 });
      expect(refused.status()).toBe(303);
      expect(refused.headers().location).toContain("outcome=invalid_state");
    } finally {
      await stranger.close();
    }
  } finally {
    await clientContext.close();
  }
  // Nothing changed for the agency: still the same account, link still used.
  await page.reload();
  await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText("@cafe.lumen.demo");
  await linksLoaded(page);
  await expect(firstRow(page)).toHaveAttribute("data-status", "used");
  await disconnect(page);
});

test("a revoked link shows as revoked to the client and cannot start", async ({ page, browser }) => {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await revokePending(page);
  const { token } = await generateLink(page);

  const { context: clientContext, client } = await newClient(browser);
  try {
    await openLink(client, token);
    await expect(client.locator('[data-testid="connect-ready"]')).toBeVisible();

    await firstRow(page).locator('[data-testid="client-link-revoke"]').click();
    await expect(firstRow(page)).toHaveAttribute("data-status", "revoked");

    // The page that was already open is refused when it continues...
    await client.locator('[data-testid="connect-continue"]').click();
    await expect(client.locator('[data-testid="connect-state"]')).toHaveAttribute("data-state", "revoked");
    await expect(client).not.toHaveURL(/mock\/dialog/);
    // ...and so is a fresh visit.
    const fresh = await clientContext.newPage();
    await openLink(fresh, token);
    await expect(fresh.locator('[data-testid="connect-state"]')).toHaveAttribute("data-state", "revoked");
  } finally {
    await clientContext.close();
  }
  await expect(instagram.locator("#instagram-connect")).toBeVisible();
});

test("an unknown token is invalid and a link without a token asks for the full link", async ({ browser }) => {
  const { context, client } = await newClient(browser);
  try {
    await openLink(client, "A".repeat(43));
    await expect(client.locator('[data-testid="connect-state"]')).toHaveAttribute("data-state", "invalid");
    await client.goto("/connect");
    await expect(client.locator('[data-testid="connect-state"]')).toHaveAttribute("data-state", "no_token");
    await client.goto("/connect/result");
    await expect(client.locator('[data-testid="connect-result"]')).toHaveAttribute("data-outcome", "none");
  } finally {
    await context.close();
  }
});

test("another organization neither sees the link nor is changed by it", async ({ page, browser }) => {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await revokePending(page);
  const { token } = await generateLink(page);

  const boreal = await browser.newContext();
  const other = await boreal.newPage();
  const { context: clientContext, client } = await newClient(browser);
  try {
    const otherInstagram = await openInstagram(other, USERS.borealOwner, "Fjord Outdoor");
    await linksLoaded(other);
    await expect(otherInstagram.locator('[data-testid="client-link-row"]')).toHaveCount(0);
    await expect(otherInstagram.locator('[data-testid="instagram-username"]')).toHaveCount(0);

    await openLink(client, token);
    await clientAuthorize(client, "mock-allow-ok");
    await expect(client.locator('[data-testid="connect-connected-title"]')).toContainText(BRAND);
    await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText("@cafe.lumen.demo", { timeout: 20_000 });

    // Org B's brand page, reloaded, is exactly as before.
    await other.reload();
    await expect(otherInstagram.locator("#instagram-connect")).toBeVisible();
    await expect(otherInstagram.locator('[data-testid="instagram-username"]')).toHaveCount(0);
    await linksLoaded(other);
    await expect(otherInstagram.locator('[data-testid="client-link-row"]')).toHaveCount(0);
  } finally {
    await clientContext.close();
    await boreal.close();
  }
  await disconnect(page);
});

test("a viewer sees the links but cannot generate or revoke them", async ({ page }) => {
  const instagram = await openInstagram(page, USERS.auroraViewer);
  await linksLoaded(page);
  await expect(instagram.locator('[data-testid="client-link-generate"]')).toHaveCount(0);
  await expect(instagram.locator('[data-testid="client-link-revoke"]')).toHaveCount(0);
});

test("the new controls and the public pages are available in Spanish", async ({ page, browser }) => {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await revokePending(page);
  await page.locator("#language-select").selectOption("es");
  await expect(instagram.locator('[data-testid="client-link-generate"]')).toHaveText("Generar enlace de conexión para el cliente");

  await authorizeWith(page, "mock-allow-ok");
  await expect(instagram.locator("#instagram-sync")).toHaveText("Sincronización rápida (últimas 25)");
  await expect(instagram.locator("#instagram-import-history")).toHaveText("Importar historial");
  await page.locator("#language-select").selectOption("en");
  await expect(instagram.locator("#instagram-sync")).toHaveText("Quick sync (latest 25)");
  await expect(instagram.locator("#instagram-import-history")).toHaveText("Import history");
  await expect(instagram.locator('[data-testid="client-link-generate"]')).toHaveText("Generate client connection link");

  // The client switches the public page to Spanish.
  const { token } = await generateLink(page);
  const { context: clientContext, client } = await newClient(browser);
  try {
    await openLink(client, token);
    await expect(client.locator('[data-testid="connect-ready"]')).toBeVisible();
    await client.locator("#language-select").selectOption("es");
    await expect(client.getByRole("heading", { level: 1 })).toHaveText("Conecta tu cuenta de Instagram");
    await expect(client.locator('[data-testid="connect-read-only"]')).toContainText("solo lectura");
    await expect(client.locator('[data-testid="connect-continue"]')).toHaveText("Continuar a Instagram");
  } finally {
    await clientContext.close();
  }
  await revokePending(page);
  await disconnect(page);
});
