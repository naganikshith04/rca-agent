import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { binsToPath, plotPoint, formatBinSentence, rebucket, threadWeight, sag, findSpan, tileView, DIMS } from "../lib/helpers.js";

const fixture = JSON.parse(readFileSync(new URL("../../tests/fixtures/rebucket.json", import.meta.url)));

const bins = [
  { lo: 0, hi: 0.2, count: 0, mean_conf: null, accuracy: null },
  { lo: 0.2, hi: 0.4, count: 2, mean_conf: 0.3, accuracy: 0.5 },
  { lo: 0.4, hi: 0.6, count: 0, mean_conf: null, accuracy: null },
  { lo: 0.6, hi: 0.8, count: 3, mean_conf: 0.7, accuracy: 1 },
  { lo: 0.8, hi: 1.0, count: 7, mean_conf: 0.9, accuracy: 0.6 },
];

test("plotPoint maps the unit square into the plot area", () => {
  const { w, h, pad } = DIMS;
  assert.deepEqual(plotPoint(0, 0), { x: pad, y: h - pad });
  assert.deepEqual(plotPoint(1, 1), { x: w - pad, y: pad });
});

test("binsToPath skips empty bins and starts with M", () => {
  const d = binsToPath(bins);
  assert.ok(d.startsWith("M"));
  assert.equal((d.match(/L/g) || []).length, 2);
  assert.equal(binsToPath([]), "");
});

test("formatBinSentence uses the bin's real numbers", () => {
  assert.equal(
    formatBinSentence(0.9, bins),
    "Says 90%. In test runs, answers like this were right 60% of the time (n=7).",
  );
  assert.match(formatBinSentence(0.5, bins), /No test run landed/);
  assert.equal(formatBinSentence(0.9, null), "");
});

test("rebucket matches the shared Python fixture", () => {
  for (const c of fixture.cases) {
    const r = rebucket(fixture.points, c.threshold);
    assert.equal(r.n, c.expected.n);
    assert.deepEqual(r.bins.map((b) => b.count), c.expected.counts);
    assert.ok(Math.abs(r.ece - c.expected.ece) < 1e-6);
  }
});

test("threadWeight is monotone in relevance and verified threads are thicker", () => {
  assert.ok(threadWeight(0.9, true) > threadWeight(0.4, true));
  assert.ok(threadWeight(0.9, false) > threadWeight(0.4, false));
  assert.ok(threadWeight(0.5, true) > threadWeight(0.5, false));
});

test("sag is maximal with no verified evidence and falls with relevance", () => {
  assert.equal(sag([]), 1);
  assert.equal(sag([{ verified: false, relevance: 0.9 }]), 1);
  assert.ok(sag([{ verified: true, relevance: 0.9 }]) < sag([{ verified: true, relevance: 0.3 }]));
});

test("findSpan and tileView", () => {
  assert.deepEqual(findSpan("abc def", "def"), [4, 7]);
  assert.equal(findSpan("abc", "zzz"), null);
  assert.equal(tileView({ verified: true }).badge, "verified");
  assert.equal(tileView({ verified: false }).badge, "unverified quote");
});
