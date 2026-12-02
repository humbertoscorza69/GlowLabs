import { type Page, expect, test } from "@playwright/test";
import { USERS, signIn } from "./helpers";

/**
 * The offline provider slice (F2-01): a structured_summary job run by the
 * deterministic fake provider. There is no button for this kind, so the job
 * is submitted through the API with the signed-in browser session, then read
 * on the job page. The test stack enables the fake (scripts\e2e.ps1).
 * Everything here is synthetic; no AI is called.
 */

const unique = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1e6)}`;

async function submitSummary(page: Page, input: Record<string, unknown>): Promise<string> {
  const origin = new URL(page.url()).origin;
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const org = me.memberships[0].organization_id as string;
  const brands = await (await page.request.get(`/api/v1/orgs/${org}/brands`)).json();
  const brand = brands.items.find((item: { slug: string }) => item.slug === "cafe-lumen");
  const response = await page.request.post(`/api/v1/orgs/${org}/jobs`, {
    headers: { "x-csrf-token": me.csrf_token, "idempotency-key": `e2e-${unique()}`, origin },
    data: { kind: "structured_summary", brand_id: brand.id, input },
  });
  expect(response.status()).toBe(201);
  return (await response.json()).id as string;
}

test("provider job: synthetic result, requested and reported model, in both languages", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  const jobId = await submitSummary(page, { fake_behavior: "ok", requested_model: "anything-1" });

  await page.goto(`/jobs/${jobId}`);
  await expect(page.getByRole("heading", { name: "Structured summary (synthetic, fake provider)" })).toBeVisible();
  await expect(page.getByRole("status")).toContainText("Succeeded", { timeout: 30_000 });

  const result = page.locator("section", { has: page.getByRole("heading", { name: "Result", exact: true }) });
  await expect(result.locator(".notice")).toContainText("Synthetic output from the built-in fake provider");
  await expect(result).toContainText("Café Lumen: Specialty coffee");
  await expect(result).toContainText("structured_summary.v1");

  // Requested and reported model are two separate columns and they differ.
  const usage = page.locator("section", { has: page.getByRole("heading", { name: "Usage and cost", exact: true }) });
  await expect(usage.getByRole("columnheader", { name: "Requested model" })).toBeVisible();
  await expect(usage.getByRole("columnheader", { name: "Reported model" })).toBeVisible();
  const row = usage.locator("tbody tr").first();
  await expect(row).toContainText("fake");
  await expect(row).toContainText("anything-1");
  await expect(row).toContainText("fake-deterministic-1");
  // The cost is unknown and says why; it is not shown as zero.
  await expect(row).toContainText("Unknown: not billed per call (subscription)");

  await page.locator("#language-select").selectOption("es");
  await expect(page.getByRole("heading", { name: "Resumen estructurado (sintético, proveedor simulado)" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Modelo solicitado" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Modelo informado" })).toBeVisible();
  await expect(page.locator(".notice").first()).toContainText("Resultado sintético del proveedor simulado");
  await page.locator("#language-select").selectOption("en");
});

test("provider job: rejected output is discarded and unknown usage is explained", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  const jobId = await submitSummary(page, { fake_behavior: "invalid_json", fake_report_model: false });

  await page.goto(`/jobs/${jobId}`);
  await expect(page.getByRole("status")).toContainText("Failed", { timeout: 30_000 });
  // The fake produced this on purpose: the page says so and asks for nothing.
  await expect(page.locator("main")).toContainText("returned badly formed output on purpose");
  await expect(page.locator("main")).toContainText("Simulated failure.");
  await expect(page.locator("main")).not.toContainText("Sure! Here is");

  const usage = page.locator("section", { has: page.getByRole("heading", { name: "Usage and cost", exact: true }) });
  const row = usage.locator("tbody tr").first();
  await expect(row).toContainText("Not specified");
  await expect(row).toContainText("Not reported");
  await expect(row).toContainText("Unknown: the provider did not report it");
});

test("provider job: a simulated sign-in failure says that no action is needed, in both languages", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  const jobId = await submitSummary(page, { fake_behavior: "auth_required" });

  await page.goto(`/jobs/${jobId}`);
  await expect(page.getByRole("status")).toContainText("Failed", { timeout: 30_000 });
  const main = page.locator("main");
  await expect(main).toContainText("Simulated: the fake provider pretended that a new sign-in was needed.");
  await expect(main).toContainText("You do not need to sign in anywhere.");
  await expect(main.getByRole("note")).toContainText("You do not need to do anything");
  // The actionable wording of a real provider is not shown for a fake run.
  await expect(main).not.toContainText("The AI provider needs to be signed in again.");

  await page.locator("#language-select").selectOption("es");
  await expect(main).toContainText("No tienes que iniciar sesión en ningún sitio.");
  await expect(main.getByRole("note")).toContainText("Fallo simulado.");
  await expect(main).not.toContainText("Hay que volver a iniciar sesión en el proveedor de IA.");
  await page.locator("#language-select").selectOption("en");
});
