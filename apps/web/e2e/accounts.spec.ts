import { type Browser, type BrowserContext, type Page, expect, test } from "@playwright/test";
import { USERS, signIn } from "./helpers";

/**
 * Members, invitations and account security, end to end. Every test creates
 * the people it needs through the invitation flow with a unique .test address
 * (nothing is e-mailed) and never touches the seeded users' passwords, roles
 * or memberships.
 */

const unique = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;

interface Person {
  email: string;
  name: string;
  password: string;
}

function newPerson(prefix: string): Person {
  const id = unique();
  return { email: `${prefix}-${id}@aurora.test`, name: `Person ${id}`, password: `Pw-${id}-first-long` };
}

async function signInWith(page: Page, email: string, password: string): Promise<void> {
  await page.goto("/login");
  await page.locator("#email").fill(email);
  await page.locator("#password").fill(password);
  await page.locator('button[type="submit"]').click();
}

/** Owner or admin: create an invitation on the Members page; returns the link. */
async function invite(page: Page, email: string, role: string): Promise<string> {
  await page.goto("/members");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Members");
  await page.locator("#invite-email").fill(email);
  await page.locator("#invite-role").selectOption(role);
  await page.getByRole("button", { name: "Create invitation" }).click();
  const field = page.locator("#invitation-link");
  await expect(field).toBeVisible();
  const link = await field.inputValue();
  expect(link).toMatch(/\/invite#[^?#]+$/);
  return link;
}

/** A new person opens the link in a clean browser and creates an account. */
async function register(browser: Browser, link: string, person: Person): Promise<void> {
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.goto(link);
  await page.locator("#display_name").fill(person.name);
  await page.locator("#password").fill(person.password);
  await page.locator("#repeat_password").fill(person.password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Your account was created.")).toBeVisible();
  await context.close();
}

/** Owner invites, the person registers. Returns the new account. */
async function createMember(
  browser: Browser,
  ownerPage: Page,
  role = "viewer",
  prefix = "inv",
): Promise<Person> {
  const person = newPerson(prefix);
  const link = await invite(ownerPage, person.email, role);
  await register(browser, link, person);
  return person;
}

async function signedInContext(browser: Browser, person: Person): Promise<{ context: BrowserContext; page: Page }> {
  const context = await browser.newContext();
  const page = await context.newPage();
  await signInWith(page, person.email, person.password);
  await expect(page).toHaveURL(/\/brands$/);
  return { context, page };
}

test("invitation: link shown once, new person sets a password and joins with the invited role", async ({
  page,
  browser,
}) => {
  await signIn(page, USERS.auroraOwner);
  const person = newPerson("inv");
  const link = await invite(page, person.email, "editor");
  await expect(page.getByText("This link is shown only once.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Copy link" })).toBeVisible();
  // The link row of the table lists it as pending.
  await expect(page.getByRole("row", { name: new RegExp(person.email) })).toContainText("Pending");

  // Gone after a reload: it is never stored.
  await page.reload();
  await expect(page.locator("#invitation-link")).toHaveCount(0);

  const context = await browser.newContext();
  const guest = await context.newPage();
  const token = link.split("#")[1];
  await guest.goto(link);
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("Invitation");
  await expect(guest.getByText("Aurora Studio")).toBeVisible();
  await expect(guest.locator("#invite-email-shown")).toHaveText(person.email);
  // The token left the address bar.
  await expect(guest).toHaveURL(/\/invite$/);
  expect(guest.url()).not.toContain(token);

  // A mismatch is caught before anything is sent.
  await guest.locator("#display_name").fill(person.name);
  await guest.locator("#password").fill(person.password);
  await guest.locator("#repeat_password").fill(`${person.password}-x`);
  await guest.getByRole("button", { name: "Create account" }).click();
  await expect(guest.locator(".alert")).toContainText("the two entries are not the same");
  await guest.locator("#repeat_password").fill(person.password);
  await guest.getByRole("button", { name: "Create account" }).click();
  await expect(guest.getByText("Your account was created.")).toBeVisible();
  await guest.getByRole("link", { name: "Go to sign in" }).click();
  await expect(guest).toHaveURL(/\/login$/);

  await guest.locator("#email").fill(person.email);
  await guest.locator("#password").fill(person.password);
  await guest.locator('button[type="submit"]').click();
  await expect(guest).toHaveURL(/\/brands$/);
  await expect(guest.getByRole("link", { name: "Café Lumen" })).toBeVisible();
  const role = await guest.evaluate(async () => {
    const me = await (await fetch("/api/v1/auth/me")).json();
    return me.memberships.map((m: { organization_name: string; role: string }) => `${m.organization_name}:${m.role}`);
  });
  expect(role).toEqual(["Aurora Studio:editor"]);

  // The same link cannot be used twice.
  const again = await context.newPage();
  await again.goto(link);
  await expect(again.locator(".alert")).toContainText("This invitation was already used.");
  await expect(again).toHaveURL(/\/invite$/);
  await context.close();

  // The owner sees the person as a member and the invitation as accepted.
  await page.goto("/members");
  await expect(page.getByLabel(`Role of ${person.email}`)).toHaveValue("editor");
  await expect(page.getByRole("row", { name: new RegExp(`${person.email}.*Accepted`) })).toBeVisible();
});

test("invitation: a withdrawn invitation stops working", async ({ page, browser }) => {
  await signIn(page, USERS.auroraOwner);
  const person = newPerson("inv");
  const link = await invite(page, person.email, "viewer");
  await page.getByRole("button", { name: `Withdraw invitation for ${person.email}` }).click();
  await expect(page.getByRole("row", { name: new RegExp(`${person.email}.*Withdrawn`) })).toBeVisible();

  const context = await browser.newContext();
  const guest = await context.newPage();
  await guest.goto(link);
  await expect(guest.locator(".alert")).toContainText("This invitation was withdrawn.");
  await expect(guest.locator("#password")).toHaveCount(0);
  await context.close();
});

test("an existing account accepts an invitation by signing in, never by setting a password", async ({
  page,
  browser,
}) => {
  await signIn(page, USERS.auroraOwner);
  const person = await createMember(browser, page);

  // Boreal's owner invites the same person.
  const context = await browser.newContext();
  const boreal = await context.newPage();
  await signIn(boreal, USERS.borealOwner);
  const link = await invite(boreal, person.email, "viewer");

  const guestContext = await browser.newContext();
  const guest = await guestContext.newPage();
  await guest.goto(link);
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("Invitation");
  await expect(guest.getByText("Boreal Media")).toBeVisible();
  await expect(guest.getByText(`Sign in as ${person.email} to accept this invitation.`)).toBeVisible();
  await expect(guest.locator("#password")).toHaveCount(0);
  await expect(guest.locator("#display_name")).toHaveCount(0);
  await expect(guest).toHaveURL(/\/invite$/);

  await guest.getByRole("link", { name: "Sign in" }).click();
  await expect(guest).toHaveURL(/\/login$/);
  await guest.locator("#email").fill(person.email);
  await guest.locator("#password").fill(person.password);
  await guest.locator('button[type="submit"]').click();
  // Back to the invitation, not to the brands.
  await expect(guest).toHaveURL(/\/invite$/);
  await guest.getByRole("button", { name: "Accept invitation" }).click();
  await expect(guest).toHaveURL(/\/brands$/);
  const options = guest.locator("#org-select option");
  await expect(options).toHaveCount(2);
  await expect(options).toContainText(["Aurora Studio", "Boreal Media"]);

  // Their password is the one they chose: it still works.
  await guestContext.close();
  const check = await browser.newContext();
  const checkPage = await check.newPage();
  await signInWith(checkPage, person.email, person.password);
  await expect(checkPage).toHaveURL(/\/brands$/);
  await check.close();
  await context.close();
});

test("an invitation for another address is not accepted by the wrong account", async ({ page, browser }) => {
  await signIn(page, USERS.auroraOwner);
  const person = await createMember(browser, page);
  const context = await browser.newContext();
  const boreal = await context.newPage();
  await signIn(boreal, USERS.borealOwner);
  const link = await invite(boreal, person.email, "viewer");

  const other = await browser.newContext();
  const wrong = await other.newPage();
  await signIn(wrong, USERS.auroraViewer);
  await wrong.goto(link);
  await expect(wrong.getByText(`This invitation is for ${person.email}`)).toBeVisible();
  await expect(wrong.getByRole("button", { name: "Accept invitation" })).toHaveCount(0);
  await other.close();
  await context.close();
});

test("role change and revocation take effect without the member signing in again", async ({ page, browser }) => {
  await signIn(page, USERS.auroraOwner);
  const person = await createMember(browser, page);
  const { context, page: memberPage } = await signedInContext(browser, person);
  await expect(memberPage.getByRole("link", { name: "Members" })).toHaveCount(0);

  await page.goto("/members");
  const role = page.getByLabel(`Role of ${person.email}`);
  await role.selectOption("admin");
  await expect(role).toHaveValue("admin");
  // The member's next page load shows the new permissions.
  await memberPage.reload();
  await expect(memberPage.getByRole("link", { name: "Members" })).toBeVisible();

  await page.getByRole("button", { name: `Revoke access of ${person.email}` }).click();
  await expect(page.getByRole("button", { name: `Restore access of ${person.email}` })).toBeVisible();
  await expect(page.locator("tr", { has: page.getByLabel(`Role of ${person.email}`) })).toContainText(
    "Access revoked",
  );

  // Same session, no new sign-in: the organization is gone.
  await memberPage.reload();
  await expect(memberPage.getByText("Your account does not belong to any organization yet.")).toBeVisible();
  await expect(memberPage.getByRole("link", { name: "Café Lumen" })).toHaveCount(0);

  await page.getByRole("button", { name: `Restore access of ${person.email}` }).click();
  await expect(page.getByRole("button", { name: `Revoke access of ${person.email}` })).toBeVisible();
  await memberPage.reload();
  await expect(memberPage.getByRole("link", { name: "Café Lumen" })).toBeVisible();
  await context.close();
});

test("the last active owner cannot be removed or demoted", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await page.goto("/members");
  const own = page.getByRole("row", { name: new RegExp(USERS.auroraOwner) });
  await expect(own).toContainText("you");

  await page.getByLabel(`Role of ${USERS.auroraOwner}`).selectOption("admin");
  await expect(page.locator(".alert")).toContainText("An organization must keep at least one active owner.");
  await expect(page.getByLabel(`Role of ${USERS.auroraOwner}`)).toHaveValue("owner");

  await page.getByRole("button", { name: `Revoke access of ${USERS.auroraOwner}` }).click();
  await expect(page.locator(".alert")).toContainText("An organization must keep at least one active owner.");
  await expect(page.getByRole("button", { name: `Revoke access of ${USERS.auroraOwner}` })).toBeVisible();

  // Still an owner: the page keeps working after a reload.
  await page.reload();
  await expect(page.getByLabel(`Role of ${USERS.auroraOwner}`)).toHaveValue("owner");
});

test("password change: wrong password refused, new one works, other sessions end", async ({ page, browser }) => {
  await signIn(page, USERS.auroraOwner);
  const person = await createMember(browser, page);
  const next = `${person.password}-changed`;

  const first = await signedInContext(browser, person);
  const second = await signedInContext(browser, person);

  await first.page.getByRole("link", { name: "Account" }).click();
  await expect(first.page.getByRole("heading", { level: 1 })).toHaveText("Account");
  await expect(first.page.locator("#account-email")).toHaveText(person.email);

  // Wrong current password.
  await first.page.locator("#current_password").fill("not-the-password-1");
  await first.page.locator("#new_password").fill(next);
  await first.page.locator("#repeat_password").fill(next);
  await first.page.getByRole("button", { name: "Change password" }).click();
  await expect(first.page.locator(".alert")).toContainText("The current password is not correct.");
  await expect(first.page).toHaveURL(/\/account$/);

  // Repeat does not match: caught before sending.
  await first.page.locator("#current_password").fill(person.password);
  await first.page.locator("#repeat_password").fill(`${next}x`);
  await first.page.getByRole("button", { name: "Change password" }).click();
  await expect(first.page.locator(".alert")).toContainText("the two entries are not the same");

  // Correct: back to the login page with a notice.
  await first.page.locator("#repeat_password").fill(next);
  await first.page.getByRole("button", { name: "Change password" }).click();
  await expect(first.page).toHaveURL(/\/login$/);
  await expect(first.page.getByText("Your password was changed")).toBeVisible();

  await first.page.locator("#email").fill(person.email);
  await first.page.locator("#password").fill(person.password);
  await first.page.locator('button[type="submit"]').click();
  await expect(first.page.locator(".alert")).toHaveText("The e-mail or password is not correct.");

  await first.page.locator("#password").fill(next);
  await first.page.locator('button[type="submit"]').click();
  await expect(first.page).toHaveURL(/\/brands$/);

  // The other browser was signed out as well.
  await second.page.goto("/brands");
  await expect(second.page).toHaveURL(/\/login$/);

  await first.context.close();
  await second.context.close();
});

test("a viewer has no Members link and gets the no-permission notice", async ({ page }) => {
  await signIn(page, USERS.auroraViewer);
  await expect(page.getByRole("link", { name: "Members" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Account" })).toBeVisible();
  await page.goto("/members");
  await expect(page.getByText("Your role does not include access to this section.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Create invitation" })).toHaveCount(0);
});

test("members and account are available in Spanish", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await page.locator("#language-select").selectOption("es");
  await page.getByRole("link", { name: "Miembros" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Miembros");
  await expect(page.getByRole("heading", { name: "Invitaciones", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Crear invitación" })).toBeVisible();
  await expect(page.getByLabel(`Rol de ${USERS.auroraOwner}`)).toBeVisible();
  await page.getByRole("link", { name: "Cuenta" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Cuenta");
  await expect(page.getByRole("heading", { name: "Cambiar contraseña", exact: true })).toBeVisible();
  await page.locator("#language-select").selectOption("en");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Account");
});
