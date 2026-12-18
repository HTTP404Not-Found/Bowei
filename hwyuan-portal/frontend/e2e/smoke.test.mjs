// Frontend web-page test (Playwright + node:test). Run: BASE=https://console.hwyuan.uk node --test e2e/
import test from "node:test";
import assert from "node:assert";
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");
const SHOTS = process.env.SHOTS || "e2e/shots";
const pages = [
  ["console home", process.env.BASE || "https://console.hwyuan.uk", "/"],
  ["console api health", process.env.BASE || "https://console.hwyuan.uk", "/healthz"],
  ["site home", process.env.SITE || "https://cloud.hwyuan.uk", "/"],
];
for (const [name, base, path] of pages) {
  test(`page loads: ${name}`, async () => {
    const b = await chromium.launch(); const p = await b.newPage();
    const r = await p.goto(base + path, { waitUntil: "load", timeout: 30000 });
    assert.ok(r.status() < 400, `status ${r.status()}`);
    assert.ok((await p.content()).length > 50);
    await p.screenshot({ path: `${SHOTS}/${name.replace(/ /g, "-")}.png`, fullPage: true });
    await b.close();
  });
}
test("API Gateway REST endpoint returns JSON", async () => {
  const url = process.env.APIGW || "https://wyq2snqorf.execute-api.us-west-2.amazonaws.com/prod/items";
  const r = await fetch(url); assert.equal(r.status, 200); assert.ok(Array.isArray(await r.json()));
});
