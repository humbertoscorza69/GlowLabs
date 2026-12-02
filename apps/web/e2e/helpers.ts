import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { type Page, expect } from "@playwright/test";

/** Password of the synthetic fixture users, read from the local .env. */
export function seedPassword(): string {
  if (process.env.GLOWLABS_SEED_PASSWORD) return process.env.GLOWLABS_SEED_PASSWORD;
  const env = readFileSync(resolve(__dirname, "../../../.env"), "utf8");
  const match = env.match(/^GLOWLABS_SEED_PASSWORD=(.+)$/m);
  if (!match) throw new Error("GLOWLABS_SEED_PASSWORD not found in .env; run scripts\\bootstrap.ps1");
  return match[1].trim();
}

export const USERS = {
  auroraOwner: "owner@aurora.test",
  auroraViewer: "viewer@aurora.test",
  borealOwner: "owner@boreal.test",
};

export async function openBrand(page: Page, name: string): Promise<void> {
  await page.getByRole("link", { name }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);
}

/** The card whose heading is exactly `heading`. */
export function section(page: Page, heading: string) {
  return page.locator("section", { has: page.getByRole("heading", { name: heading, exact: true }) });
}

export async function signIn(page: Page, email: string): Promise<void> {
  await page.goto("/login");
  await page.locator("#email").fill(email);
  await page.locator("#password").fill(seedPassword());
  await page.locator('button[type="submit"]').click();
  await expect(page).toHaveURL(/\/brands$/);
}
