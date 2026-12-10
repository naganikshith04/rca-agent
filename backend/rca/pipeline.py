"""analyze_incident: agent run + citation verification + confidence signals."""
from __future__ import annotations

import json
from pathlib import Path

from .agent import run_agent
from .calibration import apply_calibrator
from .config import Settings
from .models import AnalysisResult, Signals
from .verify import Source, citation_rate, is_unsupported, verify_evidence

LEVEL_RELEVANCE = {"FATAL": 0.95, "ERROR": 0.85, "WARN": 0.55, "INFO": 0.3, "DEBUG": 0.2}


def load_calibrator(settings: Settings) -> dict | None:
    p = Path(settings.calibrator_path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def analyze_incident(*, incident_id: str, db_path, llm, retriever, settings: Settings, seed: int | None = None,
                     calibrator: dict | None = None, deadline: float | None = None,
                     model: str | None = None) -> AnalysisResult:
    run = run_agent(incident_id=incident_id, db_path=db_path, llm=llm, retriever=retriever, settings=settings,
                    seed=settings.seed if seed is None else seed, model=model, deadline=deadline)
    sources: dict[tuple[str, str], Source] = {}
    for h in run.hits:
        sources[("runbook", h.chunk.chunk_id)] = Source(
            "runbook", h.chunk.chunk_id, h.chunk.text, f"{h.chunk.doc_id} / {h.chunk.heading}",
            max(0.0, min(1.0, h.score)))
    for rid, r in run.rows.items():
        sources[("log", rid)] = Source("log", rid, r["message"], f"{r['service']} line {r['line_no']}",
                                       LEVEL_RELEVANCE.get(r["level"], 0.3))
    checked = verify_evidence(run.answer.evidence, sources)
    rate = citation_rate(checked)
    scores = {h.chunk.chunk_id: h.score for h in run.hits}
    cited = [scores[c.ref] for c in checked if c.kind == "runbook" and c.ref in scores]
    pool = cited or list(scores.values())
    ev_score = float(max(pool)) if pool else 0.0
    mc = run.answer.model_conf
    final = apply_calibrator(calibrator, [mc, ev_score, rate]) if calibrator else mc
    threshold = calibrator.get("threshold") if calibrator else None
    unsupported = is_unsupported(checked)
    abstain = run.answer.abstain or run.json_status == "failed" or (threshold is not None and final < threshold)
    warnings = []
    if ev_score < settings.low_evidence:
        warnings.append(f"Low retrieval evidence (best runbook similarity {ev_score:.2f}).")
    if unsupported:
        warnings.append("No cited quote could be verified against its source.")
    return AnalysisResult(
        incident_id=incident_id, root_cause_id=run.answer.root_cause_id, explanation=run.answer.explanation,
        fix=run.answer.fix, abstain=abstain, label="unresolved" if abstain else "resolved",
        failure_reason=run.failure_reason, json_status=run.json_status, evidence=checked, trace=run.trace,
        signals=Signals(model_conf=mc, evidence_score=ev_score, citation_rate=rate, agreement=None,
                        final_conf=final),
        unsupported=unsupported, warning=" ".join(warnings) or None, threshold=threshold,
        calibrated=calibrator is not None)
