import { expect, test } from "@playwright/test";
import { USERS, seedPassword, signIn } from "./helpers";

test("English is the default language", async ({ page }) => {
  await page.goto("/login");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Sign in");
  await expect(page.locator("#language-select")).toHaveValue("en");
});

test("default stays English even when the browser prefers Spanish", async ({ browser }) => {
  const context = await browser.newContext({ locale: "es-ES" });
  const page = await context.newPage();
  await page.goto("/login");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Sign in");
  await context.close();
});

test("switching to Spanish translates the UI and persists", async ({ page, context }) => {
  await page.goto("/login");
  await page.locator("#language-select").selectOption("es");

  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Iniciar sesión");
  await expect(page.locator("html")).toHaveAttribute("lang", "es");
  await expect(page.locator("#language-select")).toHaveValue("es");

  // Persists across a reload: the server already renders Spanish.
  const response = await page.reload();
  expect(await response!.text()).toContain('lang="es"');
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Iniciar sesión");

  // Persists into a new tab of the same browser profile.
  const other = await context.newPage();
  await other.goto("/login");
  await expect(other.getByRole("heading", { level: 1 })).toHaveText("Iniciar sesión");
  await other.close();

  // Persists through sign-in and navigation.
  await page.locator("#email").fill(USERS.auroraOwner);
  await page.locator("#password").fill(seedPassword());
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Marcas");
  await expect(page.getByRole("link", { name: "Actividad" })).toBeVisible();
  // User-created content is not translated.
  await expect(page.getByRole("link", { name: "Café Lumen" })).toBeVisible();
  await expect(page.getByText("Specialty coffee")).toBeVisible();

  // And back to English.
  await page.locator("#language-select").selectOption("en");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Brands");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Brands");
});

test("validation and error messages are translated", async ({ page }) => {
  await page.goto("/login");
  await page.locator("#language-select").selectOption("es");
  // Unique address per run: repeated failures for one e-mail are throttled.
  await page.locator("#email").fill(`nobody-${Date.now()}@aurora.test`);
  await page.locator("#password").fill("not-the-password");
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.locator(".alert")).toHaveText("El correo o la contraseña no son correctos.");

  await page.locator("#language-select").selectOption("en");
  await expect(page.locator(".alert")).toHaveText("The e-mail or password is not correct.");
});

test("dates and numbers follow the selected language", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await page.getByRole("link", { name: "Café Lumen" }).click();
  await page.getByRole("button", { name: "Create snapshot" }).click();
  // The brand page has several status regions; wait for the job page's one.
  await expect(page).toHaveURL(/\/jobs\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("status")).toHaveText("Succeeded", { timeout: 30_000 });

  const english = await page.locator("label[for=job-progress]").innerText();
  expect(english).toMatch(/Progress: 100%/);
  const englishDate = await page.locator("dl.facts dd").nth(1).innerText();

  await page.locator("#language-select").selectOption("es");
  await expect(page.getByRole("status")).toHaveText("Completada");
  const spanish = await page.locator("label[for=job-progress]").innerText();
  expect(spanish).toMatch(/Progreso: 100\s%/); // Spanish puts a space before %
  const spanishDate = await page.locator("dl.facts dd").nth(1).innerText();
  expect(spanishDate).not.toEqual(englishDate);
  await expect(page.getByText("Desconocido: no se usó IA")).toBeVisible();
});
