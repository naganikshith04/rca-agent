// UI smoke test without a browser.
// 1. Offline part: the evidence tiles derive their verified/unverified flags from a recorded response fixture.
// 2. Online part (needs `next start` on WEB_URL; the API check runs only if the API is up): the built page
//    contains the verdict container.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { sag, tileView } from "../web/lib/helpers.js";

const fixture = JSON.parse(readFileSync(new URL("../web/fixtures/analyze.json", import.meta.url)));
for (const ev of fixture.evidence) {
  const view = tileView(ev);
  assert.equal(view.badge, ev.verified ? "verified" : "unverified quote");
}
assert.ok(sag(fixture.evidence) > 0 && sag(fixture.evidence) < 1);
console.log(`fixture ok: ${fixture.evidence.length} evidence tiles carry verified flags`);

const WEB = process.env.WEB_URL || "http://localhost:3000";
const API = process.env.API_URL || "http://127.0.0.1:8000";

async function serve() {
  const { spawn } = await import("node:child_process");
  const child = spawn("npx", ["next", "start", "--hostname", "localhost", "--port", "3000"], {
    cwd: new URL("../web/", import.meta.url), stdio: "ignore", shell: process.platform === "win32",
  });
  return child;
}

let child = null;
try {
  await fetch(WEB, { signal: AbortSignal.timeout(2000) });
} catch {
  child = await serve();
}
let html = null;
for (let i = 0; i < 40 && html === null; i++) {
  try {
    html = await (await fetch(WEB, { signal: AbortSignal.timeout(2000) })).text();
  } catch {
    await new Promise((r) => setTimeout(r, 500));
  }
}
if (child) child.kill();
assert.ok(html !== null, `could not reach ${WEB}; run \`npm run build\` first`);
assert.ok(html.includes('data-testid="verdict"'), "built page is missing the verdict container");
console.log("built page ok: verdict container present");

try {
  const res = await fetch(`${API}/incidents`, { signal: AbortSignal.timeout(2000) });
  const list = await res.json();
  assert.ok(Array.isArray(list) && list.length > 0);
  console.log(`API ok: ${list.length} incidents`);
} catch {
  console.log("API not running; skipped the API check");
}
