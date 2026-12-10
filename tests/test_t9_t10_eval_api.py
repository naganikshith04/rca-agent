import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from rca.api import create_app
from rca.baselines import bm25_rank, majority_class, retrieval_metrics
from rca.calibration import ece
from rca.data.load import load_split
from rca.eval import evaluate, write_outputs
from rca.llm import CachedLLM
from rca.report import NO_RESULTS, START, END, load_results, render_report, render_summary_table, update_readme
from rca.testing import DownLLM, EchoLLM

DATE = "2026-01-01"


def _eval(env, llm, split="test"):
    s, retriever, _ = env
    sp = load_split(s)
    return evaluate(s, llm, retriever, runs=2, split=split, dev_ids=sp["dev"][:5], test_ids=sp["test"][:4],
                    date=DATE, command="test")


# ---- T9
def test_baseline_functions_on_toy_data():
    docs = {"a": "disk full space device", "b": "dns lookup resolver", "c": "memory heap oom"}
    assert bm25_rank("no space left on device disk", docs)[0][0] == "a"
    assert bm25_rank("resolver lookup failed", docs)[0][0] == "b"
    assert majority_class(["x", "y", "x"]) == "x"
    m = retrieval_metrics({"i1": ["z", "a"], "i2": ["b"], "i3": ["q"]}, {"i1": "a", "i2": "b", "i3": None})
    assert m == {"n": 2, "recall@1": 0.5, "recall@3": 1.0, "recall@5": 1.0, "mrr": 0.75}


def test_eval_metric_schema(env):
    res = _eval(env, EchoLLM("disk_full"))
    assert set(res) == {"meta", "calibrator", "dev", "test", "baselines", "predictions"}
    t = res["test"]
    for key in ("accuracy", "accuracy_ci", "by_difficulty", "fix_correctness", "json_validity", "abstention",
                "citation_rate", "agreement", "retrieval", "calibration", "accuracy_run_std"):
        assert key in t
    assert {"model_conf", "final_conf"} == set(t["calibration"])
    assert 0 <= t["accuracy"] <= 1 and t["n_records"] == 8 and t["runs"] == 2
    assert {"majority_class", "bm25", "no_rag_llm", "dense_retrieval"} == set(res["baselines"])
    assert res["meta"]["split_sizes"] == {"dev": 5, "test": 4}
    assert set(res["calibrator"]["fit_incident_ids"]).isdisjoint(load_split(env[0])["test"])
    recs = res["predictions"]["test"]
    assert t["calibration"]["model_conf"]["ece"] == pytest.approx(
        ece([r["model_conf"] for r in recs], [int(r["correct"]) for r in recs]))


def test_replay_reproduces_identical_metrics(env, tmp_path):
    first = _eval(env, CachedLLM(EchoLLM(), tmp_path / "c.sqlite"))
    second = _eval(env, CachedLLM(None, tmp_path / "c.sqlite", replay_only=True))
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_report_fails_without_results_and_is_reproducible(env, tmp_path):
    with pytest.raises(FileNotFoundError):
        load_results(tmp_path)
    res = _eval(env, EchoLLM())
    text = render_report([res])
    assert text == render_report([json.loads(json.dumps(res))])
    assert "held out" in text and "in-sample" in text and "Baselines" in text
    s = replace(env[0], work_dir=tmp_path)
    write_outputs(s, res)
    assert s.report_path.read_text() == text
    assert json.loads(s.calibrator_path.read_text())["kind"] in ("platt", "binned")


def test_readme_table_markers(tmp_path):
    p = tmp_path / "README.md"
    p.write_text(f"x\n{START}\nold\n{END}\ny\n")
    assert NO_RESULTS in update_readme(p, None)


# ---- T10
@pytest.fixture()
def client(env, tmp_path):
    s, _, emb = env
    app = create_app(replace(s, work_dir=s.work_dir), llm=EchoLLM("disk_full"), embedder=emb)
    return TestClient(app)


def test_analyze_happy_path_has_verified_flags(client):
    r = client.post("/analyze", json={"incident_id": "inc01"})
    assert r.status_code == 200
    body = r.json()
    assert body["root_cause_id"] == "disk_full" and body["json_status"] == "valid"
    assert body["evidence"] and all(isinstance(e["verified"], bool) for e in body["evidence"])
    assert {"model_conf", "evidence_score", "citation_rate", "final_conf"} <= set(body["signals"])
    assert any(t["type"] == "tool_call" for t in body["trace"])
    assert body["label"] in ("resolved", "unresolved") and "abstain" in body


def test_analyze_pasted_logs(client):
    logs = "2025-01-01 ERROR api: write failed: No space left on device\nINFO api: ok"
    r = client.post("/analyze", json={"logs": logs})
    assert r.status_code == 200 and r.json()["incident_id"] == "pasted"


def test_analyze_validation_errors(client):
    assert client.post("/analyze", json={"incident_id": "nope99"}).status_code == 404
    assert client.post("/analyze", json={"logs": "x" * 200_001}).status_code == 413
    assert client.post("/analyze", json={}).status_code == 422
    assert client.post("/analyze", json={"incident_id": "a;b"}).status_code == 422
    assert client.post("/analyze", json={"incident_id": "inc01", "logs": "x"}).status_code == 422


def test_ollama_down_is_503(env):
    s, _, emb = env
    r = TestClient(create_app(s, llm=DownLLM(), embedder=emb)).post("/analyze", json={"incident_id": "inc01"})
    assert r.status_code == 503 and r.json()["code"] == "ollama_unavailable"


def test_cors_only_for_localhost_3000(client):
    ok = client.get("/health", headers={"Origin": "http://localhost:3000"})
    bad = client.get("/health", headers={"Origin": "http://evil.example"})
    assert ok.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-origin" not in bad.headers


def test_incidents_and_health(client):
    inc = client.get("/incidents").json()
    assert len(inc) == 30 and {"id", "difficulty", "split"} == set(inc[0])
    h = client.get("/health").json()
    assert h["ollama"]["reachable"] is True and h["index"]["ready"] is True


def test_calibration_reads_results(env, tmp_path):
    s, _, emb = env
    s2 = replace(s, work_dir=tmp_path)
    assert TestClient(create_app(s2, llm=EchoLLM(), embedder=emb)).get("/calibration").status_code == 404
    write_outputs(s2, _eval(env, EchoLLM()))
    body = TestClient(create_app(s2, llm=EchoLLM(), embedder=emb)).get("/calibration").json()
    assert body["split"] == "test" and len(body["series"]["model_conf"]["bins"]) == 5
    assert {"ece", "ece_ci", "brier", "points"} <= set(body["series"]["final_conf"])
