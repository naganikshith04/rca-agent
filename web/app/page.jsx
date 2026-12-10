"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../lib/api.js";
import EvidenceRail from "../components/EvidenceRail.jsx";
import Verdict from "../components/Verdict.jsx";
import ReliabilityDiagram from "../components/ReliabilityDiagram.jsx";

export default function Page() {
  const [incidents, setIncidents] = useState([]);
  const [selected, setSelected] = useState("");
  const [paste, setPaste] = useState("");
  const [calib, setCalib] = useState(null);
  const [unreachable, setUnreachable] = useState(false);
  const [status, setStatus] = useState("idle");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const [activeRef, setActiveRef] = useState(null);
  const [railOpen, setRailOpen] = useState(false);
  const last = useRef(null);

  const boot = useCallback(async () => {
    try {
      setIncidents(await api("/incidents", { timeoutMs: 8000 }));
      setUnreachable(false);
    } catch (e) {
      setUnreachable(true);
      setError(e.message);
      setStatus("error");
      return;
    }
    try {
      setCalib(await api("/calibration", { timeoutMs: 8000 }));
    } catch {
      setCalib(null); // no evaluation results yet: the diagram shows its empty state
    }
  }, []);

  useEffect(() => { boot(); }, [boot]);

  useEffect(() => {
    if (status !== "loading") return undefined;
    setElapsed(0);
    const id = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [status]);

  const run = useCallback(async (body) => {
    last.current = body;
    setStatus("loading");
    setResult(null);
    setRailOpen(true);
    try {
      setResult(await api("/analyze", { method: "POST", body }));
      setStatus("done");
    } catch (e) {
      setError(e.message);
      setStatus("error");
    }
  }, []);

  const retry = () => (unreachable || !last.current ? boot().then(() => setStatus("idle")) : run(last.current));

  return (
    <main className="shell">
      <aside className={`rail ${railOpen ? "open" : ""}`} aria-label="Evidence">
        <header>
          <h1 className="brand">Calibration Lab</h1>
          <p className="muted small">Case board: every cited quote is checked against its source.</p>
        </header>
        <div className="picker">
          <label htmlFor="inc">Incident</label>
          <select id="inc" value={selected} disabled={!incidents.length}
                  onChange={(e) => { setSelected(e.target.value); if (e.target.value) run({ incident_id: e.target.value }); }}>
            <option value="">Select a seeded incident…</option>
            {incidents.map((i) => <option key={i.id} value={i.id}>{i.id} · {i.difficulty.replace("_", " ")} · {i.split}</option>)}
          </select>
          <label htmlFor="paste">Or paste logs</label>
          <textarea id="paste" rows={4} value={paste} maxLength={200000} onChange={(e) => setPaste(e.target.value)}
                    placeholder="JSON lines, Loghub-style lines or plain text" />
          <button className="btn" disabled={!paste.trim() || status === "loading"}
                  onClick={() => { setSelected(""); run({ logs: paste }); }}>Analyze pasted logs</button>
        </div>
        <button className="btn ghost drawer-toggle" aria-expanded={railOpen} onClick={() => setRailOpen(!railOpen)}>
          {railOpen ? "Hide evidence" : "Show evidence"}
        </button>
        <div className="rail-body">
          <EvidenceRail evidence={result?.evidence || []} activeRef={activeRef} setActiveRef={setActiveRef}
                        loading={status === "loading"} />
        </div>
      </aside>
      <div className="main">
        <Verdict status={status} result={result} error={error} onRetry={retry} elapsed={elapsed} />
        <ReliabilityDiagram calib={calib} result={status === "done" ? result : null} unreachable={unreachable} />
      </div>
    </main>
  );
}
