// Contract drift check: the generated API types must match the committed
// OpenAPI contract. Run with: pnpm test:unit
import assert from "node:assert/strict";
import { test } from "node:test";
import { isCurrent } from "../tools/gen-api-types.mjs";

test("generated API types match contracts/openapi.json", async () => {
  assert.ok(await isCurrent(), "Run scripts\\contract.ps1 to regenerate src/lib/api-types.gen.ts");
});
