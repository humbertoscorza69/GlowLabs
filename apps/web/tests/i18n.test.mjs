// Catalog checks: every English key exists in Spanish (and vice versa), no
// empty strings, and placeholders match. Run with: pnpm test:unit
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const load = (locale) =>
  JSON.parse(readFileSync(new URL(`../src/i18n/messages/${locale}.json`, import.meta.url), "utf8"));

const flatten = (catalog) =>
  Object.fromEntries(
    Object.entries(catalog).flatMap(([section, messages]) =>
      Object.entries(messages).map(([key, value]) => [`${section}.${key}`, value]),
    ),
  );

const en = flatten(load("en"));
const es = flatten(load("es"));
const placeholders = (text) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

test("English and Spanish catalogs have the same keys", () => {
  assert.deepEqual(Object.keys(es).sort(), Object.keys(en).sort());
});

test("no message is empty", () => {
  for (const [key, value] of [...Object.entries(en), ...Object.entries(es)]) {
    assert.equal(typeof value, "string", key);
    assert.ok(value.trim().length > 0, key);
  }
});

test("placeholders match between languages", () => {
  for (const key of Object.keys(en)) {
    assert.deepEqual(placeholders(es[key]), placeholders(en[key]), key);
  }
});
