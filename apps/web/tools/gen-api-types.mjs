// Generate (or check) the TypeScript types of the GlowLabs API from the
// committed OpenAPI contract.
//
//   node tools/gen-api-types.mjs           write src/lib/api-types.gen.ts
//   node tools/gen-api-types.mjs --check   exit 1 if that file is out of date
//
// The contract itself comes from the backend: scripts\contract.ps1 runs both.
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import openapiTS, { astToString } from "openapi-typescript";

const contract = new URL("../../../contracts/openapi.json", import.meta.url);
const output = new URL("../src/lib/api-types.gen.ts", import.meta.url);

const HEADER = `/**
 * Generated from contracts/openapi.json by tools/gen-api-types.mjs.
 * Do not edit by hand: run scripts\\contract.ps1 after changing the API.
 */

`;

export async function render() {
  const ast = await openapiTS(JSON.parse(readFileSync(contract, "utf8")));
  return HEADER + astToString(ast);
}

const normalize = (text) => text.replace(/\r\n/g, "\n");

export async function isCurrent() {
  let committed;
  try {
    committed = readFileSync(output, "utf8");
  } catch {
    return false;
  }
  return normalize(committed) === normalize(await render());
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (process.argv.includes("--check")) {
    if (!(await isCurrent())) {
      console.error("src/lib/api-types.gen.ts is out of date. Run scripts\\contract.ps1.");
      process.exit(1);
    }
    console.log("src/lib/api-types.gen.ts is up to date.");
  } else {
    writeFileSync(output, await render(), "utf8");
    console.log(`Wrote ${fileURLToPath(output)}`);
  }
}
