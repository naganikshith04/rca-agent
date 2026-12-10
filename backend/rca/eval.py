"""Evaluation harness: python -m rca.eval --split test --model qwen2.5:7b --runs 3"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date as _date

import numpy as np

from .agent import build_query, request_answer, run_agent
from .baselines import bm25_rank, majority_class, retrieval_metrics
from .calibration import (FEATURES, accuracy, apply_calibrator, bootstrap_ci, brier, calibration_block, ece,
                          fit_calibrator)
from .chunking import chunk_runbooks  # noqa: F401  (kept for callers that inspect the corpus)
from .config import Settings, load_settings
from .data.load import load_incidents, load_split, runbook_meta
from .index import corpus_hash
from .logdb import digest_rows, open_ro
from .pipeline import analyze_incident


def _query_for(settings: Settings, incident_id: str) -> str:
    conn = open_ro(settings.logs_db)
    try:
        return build_query(digest_rows(conn, incident_id, 8))
    finally:
        conn.close()


def collect(settings, llm, retriever, ids, runs, incidents, model) -> list[dict]:
    recs = []
    for run in range(runs):
        for iid in ids:
            res = analyze_incident(incident_id=iid, db_path=settings.logs_db, llm=llm, retriever=retriever,
                                   settings=settings, seed=settings.seed + run, model=model)
            spec = incidents[iid]
            cited = next((c.ref.split("#")[0] for c in res.evidence if c.kind == "runbook" and c.verified), None)
            recs.append({
                "incident_id": iid, "run": run, "difficulty": spec["difficulty"], "gold_cause": spec["gold_cause"],
                "gold_runbook": spec["gold_runbook"], "pred_cause": res.root_cause_id,
                "correct": res.root_cause_id == spec["gold_cause"], "model_conf": res.signals.model_conf,
                "evidence_score": res.signals.evidence_score, "citation_rate": res.signals.citation_rate,
                "json_status": res.json_status, "model_abstain": res.abstain, "cited_runbook": cited,
                "unsupported": res.unsupported})
    return recs


def finalize(recs: list[dict], art: dict) -> list[dict]:
    by_inc = defaultdict(list)
    for r in recs:
        by_inc[r["incident_id"]].append(r["pred_cause"])
    for r in recs:
        r["final_conf"] = apply_calibrator(art, [r["model_conf"], r["evidence_score"], r["citation_rate"]])
        r["abstain"] = bool(r["model_abstain"] or r["json_status"] == "failed" or r["final_conf"] < art["threshold"])
        r["agreement"] = Counter(by_inc[r["incident_id"]]).most_common(1)[0][1] / len(by_inc[r["incident_id"]])
    return recs


def _ci(metric, conf, y, seed):
    return bootstrap_ci(metric, conf, y, seed=seed)


def section(recs: list[dict], retrieval: dict, seed: int) -> dict:
    y = [int(r["correct"]) for r in recs]
    ids = [r["incident_id"] for r in recs]
    zeros = [0.0] * len(y)
    runs = sorted({r["run"] for r in recs})
    per_run = [float(np.mean([r["correct"] for r in recs if r["run"] == k])) for k in runs]
    wrong = [not r["correct"] for r in recs]
    ab = [r["abstain"] for r in recs]
    tp = sum(1 for a, w in zip(ab, wrong) if a and w)
    by_diff = {}
    for d in sorted({r["difficulty"] for r in recs}):
        sub = [r for r in recs if r["difficulty"] == d]
        by_diff[d] = {"n": len(sub), "accuracy": float(np.mean([r["correct"] for r in sub]))}
    status = Counter(r["json_status"] for r in recs)
    n = max(len(recs), 1)
    return {
        "n_incidents": len(set(ids)), "n_records": len(recs), "runs": len(runs),
        "accuracy": accuracy(zeros, y), "accuracy_ci": _ci(accuracy, zeros, y, seed),
        "accuracy_by_run": per_run, "accuracy_run_std": float(np.std(per_run)), "by_difficulty": by_diff,
        "fix_correctness": float(np.mean([r["cited_runbook"] == r["gold_runbook"] for r in recs])),
        "json_validity": {"raw": status["valid"] / n, "after_repair": (status["valid"] + status["repaired"]) / n},
        "abstention": {"rate": sum(ab) / n, "precision": tp / sum(ab) if sum(ab) else None,
                       "recall": tp / sum(wrong) if sum(wrong) else None},
        "citation_rate": float(np.mean([r["citation_rate"] for r in recs])),
        "unsupported_rate": float(np.mean([r["unsupported"] for r in recs])),
        "agreement": float(np.mean([r["agreement"] for r in recs])), "retrieval": retrieval,
        "calibration": {k: calibration_block([r[k] for r in recs], y, ids, seed) for k in ("model_conf", "final_conf")},
    }


def baselines(settings, llm, model, incidents, ids, dev_ids, runs, retriever_ranked, gold, seed) -> dict:
    meta = runbook_meta(settings.runbook_dir)
    docs = {p.stem: p.read_text(encoding="utf-8") for p in sorted(settings.runbook_dir.glob("*.md"))}
    bm_pred, bm_rank = {}, {}
    for iid in ids:
        ranked = bm25_rank(_query_for(settings, iid), docs)
        bm_rank[iid] = [d for d, _ in ranked]
        bm_pred[iid] = meta[ranked[0][0]]["cause"] or "unknown"
    maj = majority_class([incidents[i]["gold_cause"] for i in dev_ids])
    no_rag = []
    for run in range(runs):
        for iid in ids:
            r = run_agent(incident_id=iid, db_path=settings.logs_db, llm=llm, retriever=None, settings=settings,
                          seed=settings.seed + run, model=model, use_rag=False, use_tools=False)
            no_rag.append((r.answer.root_cause_id == incidents[iid]["gold_cause"], r.json_status))
    return {
        "majority_class": {"label": maj, "label_source": "dev split",
                           "accuracy": float(np.mean([incidents[i]["gold_cause"] == maj for i in ids]))},
        "bm25": {"accuracy": float(np.mean([bm_pred[i] == incidents[i]["gold_cause"] for i in ids])),
                 "retrieval": retrieval_metrics(bm_rank, gold)},
        "no_rag_llm": {"accuracy": float(np.mean([c for c, _ in no_rag])),
                       "json_valid_after_repair": float(np.mean([s != "failed" for _, s in no_rag]))},
        "dense_retrieval": retrieval_metrics(retriever_ranked, gold),
    }


def evaluate(settings: Settings, llm, retriever, *, runs: int = 3, split: str = "test", dev_ids=None,
             test_ids=None, model: str | None = None, date: str | None = None, command: str = "",
             noise_mode: str = "unknown") -> dict:
    model = model or settings.model
    incidents = {i["id"]: i for i in load_incidents(settings)}
    sp = load_split(settings)
    dev_ids = list(dev_ids or sp["dev"])
    test_ids = list(test_ids or sp["test"])
    dev = collect(settings, llm, retriever, dev_ids, runs, incidents, model)
    X = [[r[f] for f in FEATURES] for r in dev]
    art = fit_calibrator(X, [int(r["correct"]) for r in dev], [r["incident_id"] for r in dev], sp["test"])
    finalize(dev, art)
    report_ids = test_ids if split == "test" else dev_ids
    recs = finalize(collect(settings, llm, retriever, test_ids, runs, incidents, model), art) if split == "test" else dev
    ranked = {}
    for iid in report_ids:
        docs: list[str] = []
        for h in retriever.search(_query_for(settings, iid), 24):
            if h.chunk.doc_id not in docs:
                docs.append(h.chunk.doc_id)
        ranked[iid] = docs
    gold = {i: incidents[i]["gold_runbook"] for i in report_ids}
    retr = retrieval_metrics(ranked, gold)
    sections = {"dev": section(dev, retrieval_metrics({i: ranked.get(i, []) for i in dev_ids if i in ranked},
                                                       {i: incidents[i]["gold_runbook"] for i in dev_ids if i in ranked}),
                               settings.seed)}
    if split == "test":
        sections["test"] = section(recs, retr, settings.seed)
    else:
        sections["test"] = None
    manifest = {}
    mp = settings.generated_dir / "MANIFEST.json"
    if mp.exists():
        manifest = json.loads(mp.read_text(encoding="utf-8"))
    return {
        "meta": {"model": model, "embed_model": settings.embed_model, "seed": settings.seed, "runs": runs,
                 "date": date or _date.today().isoformat(), "reported_split": split,
                 "corpus_hash": corpus_hash(settings.runbook_dir), "dataset_hash": manifest.get("dataset_hash", ""),
                 "noise_mode": manifest.get("noise_mode", noise_mode), "command": command,
                 "split_sizes": {"dev": len(dev_ids), "test": len(test_ids)}},
        "calibrator": art, "dev": sections["dev"], "test": sections["test"],
        "baselines": baselines(settings, llm, model, incidents, report_ids, dev_ids, runs, ranked, gold, settings.seed),
        "predictions": {"dev": dev, "test": recs if split == "test" else None},
    }


def results_path(settings: Settings, model: str):
    return settings.results_dir / (model.replace(":", "_").replace("/", "_") + ".json")


def write_outputs(settings: Settings, results: dict) -> None:
    from .report import render_report

    settings.results_dir.mkdir(parents=True, exist_ok=True)
    path = results_path(settings, results["meta"]["model"])
    path.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    settings.calibrator_path.write_text(json.dumps(results["calibrator"], indent=2, sort_keys=True) + "\n",
                                        encoding="utf-8")
    settings.report_path.write_text(render_report([results]), encoding="utf-8")


def main(argv=None) -> int:
    from .ingest import build_index, build_logs_db
    from .llm import make_clients
    from .index import Retriever, load_index
    from .report import render_report

    ap = argparse.ArgumentParser(description="Run the evaluation and write eval/results and eval/REPORT.md")
    ap.add_argument("--split", choices=["dev", "test"], default="test")
    ap.add_argument("--model", default=None)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--replay-only", action="store_true", help="use cached responses only; no Ollama")
    ap.add_argument("--check", action="store_true", help="with --replay-only: fail if REPORT.md differs")
    args = ap.parse_args(argv)
    settings = load_settings()
    model = args.model or settings.model
    llm, embedder = make_clients(settings, replay_only=args.replay_only)
    build_logs_db(settings)
    build_index(settings, embedder)
    chunks, vectors, _ = load_index(settings.index_dir, settings.embed_model, corpus_hash(settings.runbook_dir))
    retriever = Retriever(chunks, vectors, embedder)
    command = f"python -m rca.eval --split {args.split} --model {model} --runs {args.runs}"
    results = evaluate(settings, llm, retriever, runs=args.runs, split=args.split, model=model, command=command,
                       date=None)
    if args.check:
        committed = json.loads(results_path(settings, model).read_text(encoding="utf-8"))
        results["meta"]["date"] = committed["meta"]["date"]
        same = render_report([results]) == settings.report_path.read_text(encoding="utf-8")
        print("REPORT.md matches the cache replay" if same else "REPORT.md differs from the cache replay")
        return 0 if same else 1
    write_outputs(settings, results)
    print(f"wrote {results_path(settings, model)} and {settings.report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
