"use client";

import { useMemo, useRef, useState } from "react";
import { DIMS, binsToPath, formatBinSentence, plotPoint, rebucket, ribbonPath } from "../lib/helpers.js";

const ticks = [0, 0.2, 0.4, 0.6, 0.8, 1];
const pct = (x) => `${Math.round(x * 100)}%`;

export default function ReliabilityDiagram({ calib, result, unreachable }) {
  const [t, setT] = useState(0);
  const svgRef = useRef(null);
  const series = calib?.series;
  const stated = useMemo(() => (series ? rebucket(series.model_conf.points, t) : null), [series, t]);
  const final = useMemo(() => (series ? rebucket(series.final_conf.points, t) : null), [series, t]);
  const { w, h, pad } = DIMS;

  const dragTo = (ev) => {
    const r = svgRef.current.getBoundingClientRect();
    const x = ((ev.clientX - r.left) / r.width) * w;
    setT(Math.min(Math.max((x - pad) / (w - 2 * pad), 0), 1));
  };
  const down = plotPoint(t, 0).x;

  return (
    <section className="diagram" aria-labelledby="diag-title">
      <h2 id="diag-title" className="h2">Does stated confidence match reality?</h2>
      {!series ? (
        <p className="muted">
          {unreachable ? "Calibration unavailable: backend unreachable." : "No claims yet to test. Run the evaluation (make eval) to fill this diagram."}
        </p>
      ) : (
        <p className="muted small">
          {calib.model} · {calib.split} split · {calib.n_incidents} incidents, {calib.n_records} answers
        </p>
      )}
      <svg ref={svgRef} viewBox={`0 0 ${w} ${h + 28}`} className="plot" role="img"
           aria-label="Reliability diagram: stated confidence on the horizontal axis, observed accuracy on the vertical axis"
           onPointerMove={(e) => e.buttons === 1 && series && dragTo(e)} onPointerDown={(e) => series && dragTo(e)}>
        {ticks.map((v) => (
          <g key={v} className="grid">
            <line x1={plotPoint(v, 0).x} x2={plotPoint(v, 1).x} y1={plotPoint(v, 0).y} y2={plotPoint(v, 1).y} />
            <line x1={plotPoint(0, v).x} x2={plotPoint(1, v).x} y1={plotPoint(0, v).y} y2={plotPoint(1, v).y} />
            <text x={plotPoint(v, 0).x} y={h - pad + 16} textAnchor="middle">{Math.round(v * 100)}</text>
            <text x={pad - 8} y={plotPoint(0, v).y + 4} textAnchor="end">{Math.round(v * 100)}</text>
          </g>
        ))}
        <line className="diag" x1={plotPoint(0, 0).x} y1={plotPoint(0, 0).y} x2={plotPoint(1, 1).x} y2={plotPoint(1, 1).y} />
        {stated && (
          <>
            <path d={ribbonPath(stated.bins)} className="ribbon claim" />
            <path d={ribbonPath(final.bins)} className="ribbon truth" />
            <path d={binsToPath(stated.bins)} className="curve claim" />
            <path d={binsToPath(final.bins)} className="curve truth" />
            {stated.bins.map((b, i) => b.count > 0 && (
              <g key={i}>
                <line className="whisker" x1={plotPoint(b.mean_conf, 0).x} x2={plotPoint(b.mean_conf, 0).x}
                      y1={plotPoint(0, b.ci_lo).y} y2={plotPoint(0, b.ci_hi).y} />
                <circle cx={plotPoint(b.mean_conf, b.accuracy).x} cy={plotPoint(b.mean_conf, b.accuracy).y} r="4" className="pt claim" />
              </g>
            ))}
            {final.bins.map((b, i) => b.count > 0 && (
              <circle key={i} cx={plotPoint(b.mean_conf, b.accuracy).x} cy={plotPoint(b.mean_conf, b.accuracy).y} r="3.5" className="pt truth" />
            ))}
          </>
        )}
        {(stated?.bins || Array.from({ length: 5 }, (_, i) => ({ lo: i / 5, hi: (i + 1) / 5, count: null }))).map((b, i) => (
          <text key={i} className="count" x={plotPoint((b.lo + b.hi) / 2, 0).x} y={h - pad + 34} textAnchor="middle">
            {b.count == null ? "n=–" : `n=${b.count}`}
          </text>
        ))}
        {result && series && (
          <>
            <circle className="you claim" r="7" cx={plotPoint(result.signals.model_conf, series.model_conf.bins[Math.min(Math.floor(result.signals.model_conf * 5), 4)].accuracy ?? result.signals.model_conf).x}
                    cy={plotPoint(result.signals.model_conf, series.model_conf.bins[Math.min(Math.floor(result.signals.model_conf * 5), 4)].accuracy ?? result.signals.model_conf).y} />
          </>
        )}
        {series && <line className="needle" x1={down} x2={down} y1={pad - 6} y2={h - pad} />}
      </svg>
      {series && (
        <>
          <label className="needle-ctl">
            <span>Confidence needle: only answers at or above <span className="num">{pct(t)}</span></span>
            <input type="range" min="0" max="1" step="0.01" value={t} onChange={(e) => setT(Number(e.target.value))}
                   aria-label="Confidence needle threshold" />
          </label>
          <dl className="readout">
            <div><dt className="claim-t">Stated</dt><dd className="num">ECE {stated.n ? stated.ece.toFixed(3) : "–"} · kept {stated.n}</dd></div>
            <div><dt className="truth-t">Calibrated</dt><dd className="num">ECE {final.n ? final.ece.toFixed(3) : "–"} · kept {final.n}</dd></div>
            <div><dt>Full set</dt><dd className="num">ECE {series.model_conf.ece.toFixed(3)} [{series.model_conf.ece_ci[0].toFixed(2)}, {series.model_conf.ece_ci[1].toFixed(2)}] → {series.final_conf.ece.toFixed(3)} · Brier {series.model_conf.brier.toFixed(3)} → {series.final_conf.brier.toFixed(3)}</dd></div>
          </dl>
          {result && <p className="sentence">{formatBinSentence(result.signals.model_conf, series.model_conf.bins)}</p>}
        </>
      )}
    </section>
  );
}
