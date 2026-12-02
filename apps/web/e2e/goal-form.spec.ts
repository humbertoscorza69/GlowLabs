import { type Page, type Request, expect, test } from "@playwright/test";
import { USERS, openBrand, section, signIn } from "./helpers";

/**
 * Regression of the owner's report: Metric = Reach with Unit = Money and a
 * currency field. Reach is a number; the form follows the server's rules, and
 * cannot save while those rules are loading or could not be loaded.
 * All data is synthetic.
 */

const RULES = "**/api/v1/goal-rules";
const unique = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;

function goalsOf(page: Page) {
  const goals = section(page, "Goals");
  const units = () =>
    goals.locator("#goal-unit option").evaluateAll((options) => options.map((o) => (o as HTMLOptionElement).value));
  return { goals, units };
}

const isGoalWrite = (method: string) => (request: Request) =>
  request.method() === method && /\/brands\/[^/]+\/goals(\/[^/]+)?$/.test(new URL(request.url()).pathname);

test("create: reach offers Number only, and Revenue to Reach clears money and currency", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await openBrand(page, "Café Lumen");
  const { goals, units } = goalsOf(page);
  await expect(goals.getByRole("button", { name: "Create goal" })).toBeEnabled();

  // The default metric is Reach: Number is the only unit and there is no currency field.
  await expect(goals.locator("#goal-metric")).toHaveValue("reach");
  expect(await units()).toEqual(["count"]);
  await expect(goals.locator("#goal-unit option")).toHaveText(["Number"]);
  await expect(goals.locator("#goal-currency")).toHaveCount(0);

  await goals.locator("#goal-metric").selectOption("engagement_rate");
  await expect(goals.locator("#goal-unit option")).toHaveText(["Percent", "Ratio"]);

  // Revenue is money and asks for a currency...
  await goals.locator("#goal-metric").selectOption("revenue");
  expect(await units()).toEqual(["currency"]);
  await goals.locator("#goal-currency").fill("EUR");

  // ...and going back to Reach drops both, on screen and in what is sent.
  await goals.locator("#goal-metric").selectOption("reach");
  expect(await units()).toEqual(["count"]);
  await expect(goals.locator("#goal-unit")).toHaveValue("count");
  await expect(goals.locator("#goal-currency")).toHaveCount(0);

  const name = `Reach ${unique()}`;
  await goals.locator("#goal-name").fill(name);
  await goals.locator("#goal-baseline_value").fill("1000");
  await goals.locator("#goal-target_value").fill("1500");
  await goals.locator("#goal-starts_on").fill("2027-01-01");
  await goals.locator("#goal-due_on").fill("2027-03-31");
  const sent = page.waitForRequest(isGoalWrite("POST"));
  await goals.getByRole("button", { name: "Create goal" }).click();
  const body = (await sent).postDataJSON();
  expect(body.metric).toBe("reach");
  expect(body.unit).toBe("count");
  expect(body.currency).toBeNull();
  const row = goals.getByRole("row", { name: new RegExp(name) });
  await expect(row).toContainText("1,500");
  await expect(row).not.toContainText("€");

  await goals.getByRole("button", { name: `Archive ${name}` }).click();
  await expect(row).toHaveCount(0);
});

test("edit: a revenue goal changed to Reach is saved as a number without currency", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await openBrand(page, "Café Lumen");
  const { goals, units } = goalsOf(page);

  const name = `Shop revenue ${unique()}`;
  await goals.locator("#goal-name").fill(name);
  await goals.locator("#goal-goal_type").selectOption("sales");
  await goals.locator("#goal-metric").selectOption("revenue");
  await goals.locator("#goal-data_source").selectOption("ecommerce");
  await goals.locator("#goal-currency").fill("EUR");
  await goals.locator("#goal-baseline_value").fill("1000");
  await goals.locator("#goal-target_value").fill("2000");
  await goals.locator("#goal-starts_on").fill("2027-01-01");
  await goals.locator("#goal-due_on").fill("2027-03-31");
  await goals.getByRole("button", { name: "Create goal" }).click();
  const row = goals.getByRole("row", { name: new RegExp(name) });
  await expect(row).toContainText("€");

  await goals.getByRole("button", { name: `Edit ${name}` }).click();
  await expect(goals.locator("#goal-unit")).toHaveValue("currency");
  await expect(goals.locator("#goal-currency")).toHaveValue("EUR");
  await goals.locator("#goal-goal_type").selectOption("awareness");
  await goals.locator("#goal-metric").selectOption("reach");
  expect(await units()).toEqual(["count"]);
  await expect(goals.locator("#goal-unit")).toHaveValue("count");
  await expect(goals.locator("#goal-currency")).toHaveCount(0);

  const sent = page.waitForRequest(isGoalWrite("PATCH"));
  await goals.getByRole("button", { name: "Save changes" }).click();
  const body = (await sent).postDataJSON();
  expect(body.unit).toBe("count");
  expect(body.currency).toBeNull();
  await expect(row).toContainText("Reach");
  await expect(row).not.toContainText("€");

  await goals.getByRole("button", { name: `Archive ${name}` }).click();
  await expect(row).toHaveCount(0);
});

test("while the rules are loading nothing can be saved; then Reach offers Number", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  let release!: () => void;
  const gate = new Promise<void>((resolve) => (release = resolve));
  await page.route(RULES, async (route) => {
    await gate;
    await route.continue();
  });
  await openBrand(page, "Café Lumen");
  const { goals, units } = goalsOf(page);

  // First render, rules pending: Money is not on offer and the form cannot be sent.
  await expect(goals.getByRole("status")).toContainText("Loading the rules that say which units fit each metric");
  await expect(goals.getByRole("button", { name: "Create goal" })).toBeDisabled();
  await expect(goals.locator("#goal-unit")).toBeDisabled();
  expect(await units()).toEqual(["count"]);
  await goals.locator("#goal-metric").selectOption("revenue");
  await expect(goals.getByRole("button", { name: "Create goal" })).toBeDisabled();

  await page.locator("#language-select").selectOption("es");
  await expect(page.locator("#goal-rules-status")).toContainText("Cargando las reglas que indican qué unidades admite cada métrica");
  await page.locator("#language-select").selectOption("en");

  // The rules arrive: the form picked while waiting is corrected.
  release();
  await expect(goals.getByRole("status")).toHaveCount(0);
  expect(await units()).toEqual(["currency"]);
  await expect(goals.locator("#goal-unit")).toHaveValue("currency");
  await goals.locator("#goal-metric").selectOption("reach");
  expect(await units()).toEqual(["count"]);
  await expect(goals.locator("#goal-currency")).toHaveCount(0);
  await expect(goals.getByRole("button", { name: "Create goal" })).toBeEnabled();
});

test("if the rules cannot be loaded the form says so, blocks saving, and recovers on retry", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  await page.route(RULES, (route) => route.fulfill({ status: 503, contentType: "application/json", body: "{}" }));
  await openBrand(page, "Café Lumen");
  const { goals, units } = goalsOf(page);

  // By id: the card heading changes with the language.
  const alert = page.locator("#goal-rules-status");
  await expect(alert).toHaveAttribute("role", "alert");
  await expect(alert).toContainText("could not be loaded, so a goal cannot be saved yet");
  await expect(goals.getByRole("button", { name: "Create goal" })).toBeDisabled();
  await expect(goals.locator("#goal-unit")).toBeDisabled();
  await expect(goals.locator("#goal-currency")).toHaveCount(0);

  // A filled-in form still cannot be sent: no request leaves the page.
  let posted = false;
  page.on("request", (request) => {
    if (isGoalWrite("POST")(request)) posted = true;
  });
  await goals.locator("#goal-name").fill("Must not be saved");
  await goals.locator("#goal-target_value").fill("10");
  await goals.locator("#goal-starts_on").fill("2027-01-01");
  await goals.locator("#goal-due_on").fill("2027-03-31");
  await goals.locator("#goal-name").press("Enter");
  await expect(goals.getByRole("button", { name: "Create goal" })).toBeDisabled();
  expect(posted).toBe(false);

  await page.locator("#language-select").selectOption("es");
  await expect(alert).toContainText("No se pudieron cargar las reglas");
  await expect(page.getByRole("button", { name: "Reintentar" })).toBeVisible();
  await page.locator("#language-select").selectOption("en");

  await page.unroute(RULES);
  await goals.getByRole("button", { name: "Try again" }).click();
  await expect(alert).toHaveCount(0);
  expect(await units()).toEqual(["count"]);
  await expect(goals.getByRole("button", { name: "Create goal" })).toBeEnabled();
});

test("the server refuses Reach as money even if a client sends it", async ({ page }) => {
  await signIn(page, USERS.auroraOwner);
  const origin = new URL(page.url()).origin;
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const org = me.memberships[0].organization_id as string;
  const brands = await (await page.request.get(`/api/v1/orgs/${org}/brands`)).json();
  const brand = brands.items.find((item: { slug: string }) => item.slug === "cafe-lumen");
  const response = await page.request.post(`/api/v1/orgs/${org}/brands/${brand.id}/goals`, {
    headers: { "x-csrf-token": me.csrf_token, origin },
    data: {
      name: "Reach as money", goal_type: "awareness", metric: "reach", data_source: "instagram_insights",
      unit: "currency", currency: "EUR", baseline_value: "1", target_value: "2",
      starts_on: "2027-01-01", due_on: "2027-03-31",
    },
  });
  expect(response.status()).toBe(422);
  expect((await response.json()).error.details).toContainEqual({ field: "unit", code: "unit_not_valid_for_metric" });
});
