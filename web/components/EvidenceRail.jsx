"use client";

import { useState } from "react";
import { findSpan, sag, threadWeight, tileView } from "../lib/helpers.js";

function Quote({ ev }) {
  const span = ev.span || findSpan(ev.source_text, ev.quote);
  if (!span) {
    return (
      <p className="quote-missing" role="note">
        quote not found in source
      </p>
    );
  }
  const [a, b] = span;
  return (
    <pre className="source" tabIndex={0} aria-label="source text with the cited span highlighted">
      {ev.source_text.slice(0, a)}
      <mark>{ev.source_text.slice(a, b)}</mark>
      {ev.source_text.slice(b)}
    </pre>
  );
}

export default function EvidenceRail({ evidence, activeRef, setActiveRef, loading }) {
  const [open, setOpen] = useState(null);
  const droop = sag(evidence);

  if (loading) {
    return <p className="rail-note" role="status">Drawing threads in retrieval order…</p>;
  }
  if (!evidence.length) {
    return <p className="rail-note">No evidence cited yet. The board fills when an answer arrives.</p>;
  }
  return (
    <div className="threads">
      <ol className="tiles">
        {evidence.map((ev, i) => {
          const view = tileView(ev);
          const lit = activeRef === `${ev.kind}:${ev.ref}`;
          const w = threadWeight(ev.relevance, ev.verified);
          const key = `${ev.kind}:${ev.ref}:${i}`;
          return (
            <li key={key} className={`tile ${view.tone} ${lit ? "lit" : ""}`} style={{ "--i": i }}>
              <svg className="thread" viewBox="0 0 40 20" aria-hidden="true" focusable="false">
                <path d="M0 10 C 20 10, 20 10, 40 10" strokeWidth={w} className={lit ? "lit" : ""} />
              </svg>
              <button
                className="tile-btn"
                aria-expanded={open === key}
                aria-label={`${ev.kind} evidence from ${ev.source}, relevance ${Math.round(ev.relevance * 100)} percent, ${view.badge}`}
                onMouseEnter={() => setActiveRef(`${ev.kind}:${ev.ref}`)}
                onMouseLeave={() => setActiveRef(null)}
                onFocus={() => setActiveRef(`${ev.kind}:${ev.ref}`)}
                onBlur={() => setActiveRef(null)}
                onClick={() => setOpen(open === key ? null : key)}
              >
                <span className="tile-head">
                  <span className="tile-source">{ev.source || `${ev.kind} ${ev.ref}`}</span>
                  <span className="num">{Math.round(ev.relevance * 100)}%</span>
                </span>
                <span className="tile-quote">“{ev.quote}”</span>
                <span className={`badge ${view.tone}`}>
                  <svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">
                    {ev.verified ? <path d="M2 6.5l2.5 2.5L10 3" fill="none" stroke="currentColor" strokeWidth="1.8" />
                      : <path d="M6 2v5M6 9.5v.5" fill="none" stroke="currentColor" strokeWidth="1.8" />}
                  </svg>
                  {view.badge}
                </span>
              </button>
              {open === key && <Quote ev={ev} />}
            </li>
          );
        })}
      </ol>
      <svg className="plumb" viewBox="0 0 300 70" role="img"
           aria-label={`Verdict support: ${Math.round((1 - droop) * 100)} percent supported by verified evidence`}>
        <path d={`M10 6 Q150 ${6 + droop * 56} 290 6`} className="sagline" strokeWidth={2 + (1 - droop) * 4} />
        <circle cx="150" cy={6 + droop * 28 + 4} r="6" className="knot" />
      </svg>
    </div>
  );
}
