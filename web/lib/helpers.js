// Pure helpers (no React, no DOM) so they can be unit-tested with node --test.

export const DIMS = { w: 480, h: 340, pad: 44 };

export function binIndex(conf, nBins = 5) {
  const c = Math.min(Math.max(conf, 0), 1);
  return Math.min(Math.floor(c * nBins), nBins - 1);
}

export function plotPoint(conf, acc, dims = DIMS) {
  const { w, h, pad } = dims;
  return { x: pad + conf * (w - 2 * pad), y: h - pad - acc * (h - 2 * pad) };
}

const filled = (bins) => bins.filter((b) => b && b.count > 0 && b.mean_conf != null && b.accuracy != null);

export function binsToPath(bins, dims = DIMS) {
  const pts = filled(bins || []).map((b) => plotPoint(b.mean_conf, b.accuracy, dims));
  if (!pts.length) return "";
  return pts.map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
}

// Gap ribbon between the reliability curve and the diagonal.
export function ribbonPath(bins, dims = DIMS) {
  const use = filled(bins || []);
  if (!use.length) return "";
  const fwd = use.map((b) => plotPoint(b.mean_conf, b.accuracy, dims));
  const back = use.slice().reverse().map((b) => plotPoint(b.mean_conf, b.mean_conf, dims));
  return "M" + [...fwd, ...back].map((p) => `${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" L") + " Z";
}

const pct = (x) => Math.round(x * 100);

export function formatBinSentence(conf, bins) {
  if (!bins || !bins.length || conf == null) return "";
  const b = bins[binIndex(conf, bins.length)];
  if (!b || !b.count) {
    return `Says ${pct(conf)}%. No test run landed in this confidence range, so there is nothing to compare it with.`;
  }
  return `Says ${pct(conf)}%. In test runs, answers like this were right ${pct(b.accuracy)}% of the time (n=${b.count}).`;
}

export function wilson(k, n, z = 1.96) {
  if (!n) return [0, 1];
  const p = k / n;
  const d = 1 + (z * z) / n;
  const centre = (p + (z * z) / (2 * n)) / d;
  const half = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / d;
  return [Math.max(0, centre - half), Math.min(1, centre + half)];
}

// Re-bucket the evaluated points above the needle. Same binning as backend/rca/calibration.py.
export function rebucket(points, threshold = 0, nBins = 5) {
  const kept = (points || []).filter((p) => p.conf >= threshold);
  const bins = Array.from({ length: nBins }, (_, i) => ({
    lo: i / nBins, hi: (i + 1) / nBins, count: 0, mean_conf: null, accuracy: null, _c: 0, _y: 0,
  }));
  for (const p of kept) {
    const b = bins[binIndex(p.conf, nBins)];
    b.count += 1; b._c += p.conf; b._y += p.correct;
  }
  let ece = 0;
  for (const b of bins) {
    if (b.count) {
      b.mean_conf = b._c / b.count;
      b.accuracy = b._y / b.count;
      [b.ci_lo, b.ci_hi] = wilson(b._y, b.count);
      ece += (b.count / kept.length) * Math.abs(b.accuracy - b.mean_conf);
    }
    delete b._c; delete b._y;
  }
  const hits = kept.reduce((s, p) => s + p.correct, 0);
  return { n: kept.length, bins, ece, accuracy: kept.length ? hits / kept.length : null };
}

// Evidence threads: thickness follows relevance; unverified threads are thin.
export function threadWeight(relevance, verified) {
  const r = Math.min(Math.max(relevance || 0, 0), 1);
  return verified ? 1 + 5 * r : 1 + 1.5 * r;
}

// 0 = fully supported, 1 = fully sagging (no verified evidence).
export function sag(tiles) {
  if (!tiles || !tiles.length) return 1;
  const support = tiles.reduce((s, t) => s + (t.verified ? Math.min(Math.max(t.relevance || 0, 0), 1) : 0), 0);
  return 1 - support / tiles.length;
}

export function findSpan(sourceText, quote) {
  if (!sourceText || !quote) return null;
  const i = sourceText.indexOf(quote);
  return i < 0 ? null : [i, i + quote.length];
}

export function tileView(ev) {
  return ev.verified
    ? { badge: "verified", tone: "ok" }
    : { badge: "unverified quote", tone: "warn" };
}
