import { expect, test } from "@playwright/test";
import { USERS, openBrand, signIn } from "./helpers";

/**
 * Offline Instagram conversation workflow. Everything is simulated: an invented
 * comment goes through a fixed flow; the reply is only recorded, never sent.
 * Locators use ids and test ids so they do not depend on the UI language.
 */

const unique = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;

test("simulate a comment, read its trace, resend it, and see a denied reply", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await openBrand(page, "Café Lumen");
  const conversations = page.locator("#conversations");
  await expect(conversations.getByRole("note")).toContainText("No message is sent");
  await expect(conversations.getByRole("note")).toContainText("no Instagram account is connected");

  // Defaults: "What is the PRICE?" from ana.cliente, messaging allowed, 1 hour old.
  const username = `ana.${unique()}`;
  await conversations.locator("#conversation-username").fill(username);
  await expect(conversations.locator("#conversation-text")).toHaveValue("What is the PRICE?");
  await expect(conversations.locator("#conversation-messaging")).toBeChecked();
  await expect(conversations.locator("#conversation-age")).toHaveValue("1");
  await expect(conversations.locator("#conversation-resend")).toBeDisabled();
  await conversations.locator("#conversation-simulate").click();

  const row = conversations.locator('[data-testid="conversation-event"]', { hasText: username });
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("Reply recorded", { timeout: 30_000 });

  // The trace, top to bottom.
  await row.getByRole("link").click();
  await expect(page).toHaveURL(/\/conversations\/[0-9a-f-]{36}$/);
  await expect(page.locator("#conversation-trace-notice")).toContainText("This is a simulation");
  await expect(page.locator("#trace-outcome")).toContainText("Reply recorded", { timeout: 30_000 });
  await expect(page.locator("main")).toContainText(username);
  await expect(page.locator("main")).toContainText("What is the PRICE?");
  await expect(page.locator('[data-testid="conversation-step"]').first()).toBeVisible();
  await expect(page.locator('[data-testid="trace-policy-decision"]')).toContainText("Allowed");
  await expect(page.locator('[data-testid="trace-reply"]')).toContainText("Simulated");
  await expect(page.locator('[data-testid="trace-reply"]')).toContainText("fake");
  await expect(page.locator('[data-testid="trace-lead"]')).toContainText(username);
  await expect(page.locator('[data-testid="trace-handoff"]')).toContainText("price_inquiry");
  await expect(page.locator('[data-testid="trace-reply-none"]')).toHaveCount(0);

  // Sending the same event again records nothing new.
  await page.goBack();
  await expect(conversations).toBeVisible();
  // Count only once the list has loaded again.
  await expect(conversations.locator('[data-testid="conversation-event"]', { hasText: username })).toHaveCount(1);
  const eventsBefore = await conversations.locator('[data-testid="conversation-event"]').count();
  await conversations.locator("#conversation-username").fill(username);
  await conversations.locator("#conversation-simulate").click();
  await expect(conversations.locator('[data-testid="conversation-event"]', { hasText: username })).toHaveCount(2);
  await expect(conversations.locator("#conversation-resend")).toBeEnabled();
  await conversations.locator("#conversation-resend").click();
  await expect(conversations.locator("#conversation-status")).toContainText("Already received");
  await expect(conversations.locator('[data-testid="conversation-event"]')).toHaveCount(eventsBefore + 1);

  // Messaging not allowed: the policy denies the reply.
  const denied = `bea.${unique()}`;
  await conversations.locator("#conversation-username").fill(denied);
  await conversations.locator("#conversation-messaging").uncheck();
  await conversations.locator("#conversation-simulate").click();
  const deniedRow = conversations.locator('[data-testid="conversation-event"]', { hasText: denied });
  await expect(deniedRow).toContainText("Reply denied", { timeout: 30_000 });
  await deniedRow.getByRole("link").click();
  await expect(page.locator('[data-testid="trace-policy-decision"]')).toContainText("Denied");
  await expect(page.locator('[data-testid="trace-reply-none"]')).toBeVisible();
});

test("a viewer sees the simulation notice but cannot simulate", async ({ page }) => {
  await signIn(page, USERS.auroraViewer);
  await openBrand(page, "Café Lumen");
  const conversations = page.locator("#conversations");
  await expect(conversations).toBeVisible();
  await expect(conversations.locator("#conversation-simulate")).toHaveCount(0);
});
