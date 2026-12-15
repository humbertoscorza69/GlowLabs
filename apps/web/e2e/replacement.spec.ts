import { type Browser, type BrowserContext, type Page, expect, test } from "@playwright/test";
import { USERS, openBrand, signIn } from "./helpers";
import {
  authorizeWith,
  clientAuthorize,
  disconnect,
  openInstagram,
  openLink,
  revokePending,
  startClean,
} from "./instagram-helpers";

/**
 * Agency approval before a client link replaces an existing connection, and the
 * request limits of the public pages, against the mock stand-in for Meta.
 * The mock account "cafe.lumen.demo" is the first one (button mock-allow-ok); the
 * long-history account "cafe.lumen.archive" (mock-allow-history) is a different one.
 * Each test leaves the brand disconnected and no link pending.
 */

test.setTimeout(120_000);

const OLD = "@cafe.lumen.demo";
const NEW = "@cafe.lumen.archive";

async function newClient(browser: Browser): Promise<{ context: BrowserContext; client: Page }> {
  const context = await browser.newContext();
  return { context, client: await context.newPage() };
}

/** The agency connects the brand itself and reads the three mock posts, so there is something to lose. */
async function connectedWithPosts(page: Page) {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await revokePending(page);
  await authorizeWith(page, "mock-allow-ok");
  await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText(OLD);
  await instagram.locator("#instagram-sync").click();
  await expect(instagram.locator('[data-testid="instagram-media"]')).toHaveCount(3, { timeout: 30_000 });
  return instagram;
}

/** A client opens a fresh link and authorizes with `button`; leaves the client on the result page. */
async function freshLink(page: Page): Promise<string> {
  const links = page.locator('#instagram [data-testid="client-links"]');
  const field = links.locator('[data-testid="client-link-url"]');
  // The field of an earlier link may still be on screen: wait until it shows the new one.
  const before = (await field.count()) ? await field.inputValue() : "";
  await links.locator('[data-testid="client-link-generate"]').click();
  await expect(field).toBeVisible();
  await expect(field).not.toHaveValue(before);
  const url = await field.inputValue();
  expect(url).toMatch(/\/connect#[A-Za-z0-9_-]{20,}$/);
  return url.split("#")[1];
}

async function clientUsesNewLink(page: Page, browser: Browser, button: string) {
  const token = await freshLink(page);
  const { context, client } = await newClient(browser);
  await openLink(client, token);
  await clientAuthorize(client, button);
  return { context, client };
}

test("the first connection through a link is immediate, and the same account again renews it at once", async ({ page, browser }) => {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await revokePending(page);

  const first = await clientUsesNewLink(page, browser, "mock-allow-ok");
  try {
    await expect(first.client.locator('[data-testid="connect-connected-title"]')).toContainText(OLD);
    await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText(OLD, { timeout: 20_000 });
    await expect(instagram.locator('[data-testid="replacement-panel"]')).toHaveCount(0);
  } finally {
    await first.context.close();
  }

  // The same account authorized again through a second link: renewed at once, nothing to approve.
  const again = await clientUsesNewLink(page, browser, "mock-allow-ok");
  try {
    await expect(again.client.locator('[data-testid="connect-result"]')).toHaveAttribute("data-outcome", "connected");
    await expect(again.client.locator('[data-testid="connect-connected-title"]')).toContainText(OLD);
    await expect(again.client.locator('[data-testid="connect-status"]')).toHaveAttribute("data-status", "connected");
    await page.reload();
    await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText(OLD);
    await expect(instagram.locator('[data-testid="replacement-panel"]')).toHaveCount(0);
  } finally {
    await again.context.close();
  }
  await disconnect(page);
});

test("a different account waits for the agency, which rejects it: the old connection stays", async ({ page, browser }) => {
  const instagram = await connectedWithPosts(page);
  const viewerContext = await browser.newContext();
  const viewer = await viewerContext.newPage();
  const { context, client } = await clientUsesNewLink(page, browser, "mock-allow-history");
  try {
    // The client: nothing changed yet, the agency must confirm, and only what this browser authorized is named.
    const result = client.locator('[data-testid="connect-result"]');
    await expect(result).toHaveAttribute("data-outcome", "awaiting_approval");
    await expect(client.locator('[data-testid="connect-result-message"]')).toContainText("the agency must confirm");
    await expect(client.locator('[data-testid="connect-result-message"]')).toContainText("nothing more for you to do");
    await expect(client.locator('[data-testid="connect-accounts"]')).toContainText(NEW);
    await expect(result).not.toContainText(OLD);
    await expect(client.locator('[data-testid="connect-connected-title"]')).toHaveCount(0);
    await expect(client.locator('[data-testid="connect-try-again"]')).toHaveCount(0);

    // The agency: the panel appears on its own, with who is connected, what was authorized and what is lost.
    const panel = instagram.locator('[data-testid="replacement-panel"]');
    await expect(panel).toBeVisible({ timeout: 20_000 });
    await expect(panel.locator('[data-testid="replacement-current"]')).toContainText(OLD);
    await expect(panel.locator('[data-testid="replacement-proposed"]')).toHaveText(NEW);
    await expect(panel.locator('[data-testid="replacement-requested"]')).not.toBeEmpty();
    await expect(panel.locator('[data-testid="replacement-expires"]')).not.toBeEmpty();
    const warning = panel.locator('[data-testid="replacement-warning"]');
    await expect(warning).toContainText("3 stored posts");
    await expect(warning).toContainText("cannot be undone");
    await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText(OLD);
    await expect(instagram.locator('[data-testid="instagram-media"]')).toHaveCount(3);

    // A member without permission to connect does not see the panel.
    await signIn(viewer, USERS.auroraViewer);
    await openBrand(viewer, "Café Lumen");
    await expect(viewer.locator('#instagram [data-testid="instagram-username"]')).toHaveText(OLD);
    await expect(viewer.locator('[data-testid="replacement-panel"]')).toHaveCount(0);

    // Reject: nothing changes for the brand.
    await panel.locator('[data-testid="replacement-reject"]').click();
    await expect(panel).toHaveCount(0);
    await expect(instagram.locator("#instagram-status")).toContainText("Replacement rejected");
    await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText(OLD);
    await expect(instagram.locator('[data-testid="instagram-media"]')).toHaveCount(3);

    // The client's page now says it was not approved, in Spanish as well.
    await client.reload();
    await expect(client.locator('[data-testid="connect-result"]')).toHaveAttribute("data-outcome", "not_approved");
    await expect(client.locator('[data-testid="connect-result-message"]')).toContainText("did not approve");
    await expect(client.locator('[data-testid="connect-accounts"]')).toHaveCount(0);
    await client.locator("#language-select").selectOption("es");
    await expect(client.locator('[data-testid="connect-result-message"]')).toContainText("no aprobó");
  } finally {
    await context.close();
    await viewerContext.close();
  }
  await disconnect(page);
});

test("approving replaces the account and deletes what was read for the old one", async ({ page, browser }) => {
  const instagram = await connectedWithPosts(page);
  const { context, client } = await clientUsesNewLink(page, browser, "mock-allow-history");
  try {
    await expect(client.locator('[data-testid="connect-result"]')).toHaveAttribute("data-outcome", "awaiting_approval");
    const panel = instagram.locator('[data-testid="replacement-panel"]');
    await expect(panel).toBeVisible({ timeout: 20_000 });

    // A confirm step first; cancelling it changes nothing.
    await panel.locator('[data-testid="replacement-approve"]').click();
    const confirmBox = panel.locator('[data-testid="replacement-confirm-box"]');
    await expect(confirmBox).toContainText(NEW);
    await panel.locator('[data-testid="replacement-approve-cancel"]').click();
    await expect(confirmBox).toHaveCount(0);
    await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText(OLD);

    // A refusal from the server is said in plain words and the panel is kept (the replacement is still there).
    await page.route("**/pending-replacement/*/approve", (route) =>
      route.fulfill({
        status: 409, contentType: "application/json",
        body: JSON.stringify({ error: { code: "instagram_import_active", message: "x", retryable: false, details: [] } }),
      }), { times: 1 });
    await panel.locator('[data-testid="replacement-approve"]').click();
    await panel.locator('[data-testid="replacement-approve-confirm"]').click();
    await expect(instagram.getByRole("alert").filter({ hasText: "Cancel the import first" })).toBeVisible();
    await expect(panel).toBeVisible();
    await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText(OLD);

    // Approve for real: the confirm step is still open after the refusal.
    await expect(confirmBox).toBeVisible();
    await panel.locator('[data-testid="replacement-approve-confirm"]').click();
    await expect(panel).toHaveCount(0);
    await expect(instagram.locator("#instagram-status")).toContainText("Replacement approved");
    await expect(instagram.locator('[data-testid="instagram-username"]')).toHaveText(NEW);
    await expect(instagram.locator('[data-testid="instagram-media"]')).toHaveCount(0);
    await expect(instagram.locator('[data-testid="client-link-row"]').first()).toHaveAttribute("data-status", "used");

    // The client's page now shows the connection.
    await client.reload();
    await expect(client.locator('[data-testid="connect-result"]')).toHaveAttribute("data-outcome", "connected");
    await expect(client.locator('[data-testid="connect-connected-title"]')).toContainText(NEW);
  } finally {
    await context.close();
  }
  await disconnect(page);
});

test("the client's page says when there were too many requests, and waiting then trying again works", async ({ page, browser }) => {
  const instagram = await openInstagram(page, USERS.auroraOwner);
  await startClean(page);
  await revokePending(page);
  const token = await freshLink(page);
  const { context, client } = await newClient(browser);
  const limited = (code: string, wait: string, details: object[] = []) => ({
    status: 429, contentType: "application/json", headers: { "retry-after": wait },
    body: JSON.stringify({ error: { code: "rate_limited", message: code, retryable: true, details } }),
  });
  try {
    // The link is read, but the API says to slow down: nothing is shown as wrong with the link.
    await client.route("**/api/v1/meta/client-link/inspect", (route) => route.fulfill(limited("inspect", "45")), { times: 1 });
    await openLink(client, token);
    const notice = client.locator('[data-testid="connect-rate-limited"]');
    await expect(notice).toBeVisible();
    await expect(notice).toContainText("Too many requests");
    await expect(client.locator('[data-testid="connect-rate-limited-wait"]')).toHaveText("Try again in about 45 s.");
    await expect(client.locator('[data-testid="connect-state"]')).toHaveCount(0);
    await expect(client.locator('[data-testid="connect-continue"]')).toHaveCount(0);

    // Retry reads the link again (no longer limited).
    await client.locator('[data-testid="connect-retry"]').click();
    await expect(client.locator('[data-testid="connect-ready"]')).toBeVisible();
    await expect(notice).toHaveCount(0);

    // The per-link cap on starting: the message names the link and the wait, and Continue stays available.
    await client.route("**/api/v1/meta/client-link/start", (route) =>
      route.fulfill(limited("start", "130", [{ field: "token", code: "link_rate_limited" }])), { times: 1 });
    await client.locator('[data-testid="connect-continue"]').click();
    await expect(notice).toContainText("this link");
    await expect(client.locator('[data-testid="connect-rate-limited-wait"]')).toHaveText("Try again in about 3 min.");
    await expect(client.locator('[data-testid="connect-continue"]')).toBeEnabled();
    await clientAuthorize(client, "mock-deny");
    await expect(client.locator('[data-testid="connect-result"]')).toHaveAttribute("data-outcome", "denied");
  } finally {
    await context.close();
  }
  await revokePending(page);
  await expect(instagram.locator("#instagram-connect")).toBeVisible();
});
