import json
import re
import socket
import sys
from pathlib import Path

import pytest

from rca.calibration import ece
from rca.llm import CacheMiss, CachedLLM
from rca.report import load_results, render_report

REPO = Path(__file__).resolve().parents[1]


# ---- T13
def test_socket_guard_blocks_non_live():
    from conftest import SocketBlockedError

    with pytest.raises(SocketBlockedError):
        socket.create_connection(("example.com", 80), timeout=1)
    s = socket.socket()
    try:
        with pytest.raises(SocketBlockedError):
            s.connect(("127.0.0.1", 11434))
    finally:
        s.close()


def test_live_tests_skipped_by_default(request):
    live = [i for i in request.session.items if i.get_closest_marker("live")]
    assert live, "at least one live test is expected"
    import os
    if os.environ.get("RCA_LIVE") != "1":
        assert all(i.get_closest_marker("skip") for i in live)


def test_replay_fails_on_miss_instead_of_calling_ollama(tmp_path):
    llm = CachedLLM(None, tmp_path / "x.sqlite", replay_only=True)
    with pytest.raises(CacheMiss):
        llm.chat(model="qwen2.5:7b", messages=[{"role": "user", "content": "hi"}])


def test_response_schema_golden(env):
    from fastapi.testclient import TestClient
    from rca.api import create_app
    from rca.testing import EchoLLM

    s, _, emb = env
    body = TestClient(create_app(s, llm=EchoLLM(), embedder=emb)).post("/analyze", json={"incident_id": "inc02"}).json()
    assert set(body) == {"incident_id", "root_cause_id", "explanation", "fix", "abstain", "label", "failure_reason",
                         "json_status", "evidence", "trace", "signals", "unsupported", "warning", "threshold",
                         "calibrated"}
    assert set(body["evidence"][0]) == {"kind", "ref", "quote", "verified", "reason", "source", "relevance",
                                        "source_text", "span"}
    assert set(body["signals"]) == {"model_conf", "evidence_score", "citation_rate", "agreement", "final_conf"}


# ---- T14
def test_workflow_has_required_jobs():
    text = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for needle in ("jobs:", "\n  python:", "\n  web:", "\n  replay-eval:", "python -m pytest", "npm run build",
                   "workflow_dispatch", "--replay-only --check"):
        assert needle in text, needle


def test_committed_report_matches_results():
    results_dir = REPO / "eval" / "results"
    if not list(results_dir.glob("*.json")):
        pytest.skip("no committed eval results yet (run `make eval` once Ollama is available)")
    assert render_report(load_results(results_dir)) == (REPO / "eval" / "REPORT.md").read_text(encoding="utf-8")


# ---- T15 (applies once real results are committed)
def test_committed_results_are_consistent():
    results_dir = REPO / "eval" / "results"
    if not list(results_dir.glob("*.json")):
        pytest.skip("no committed eval results yet")
    for res in load_results(results_dir):
        sp = res["meta"]["split_sizes"]
        assert sp == {"dev": 10, "test": 20}
        dev_ids = {r["incident_id"] for r in res["predictions"]["dev"]}
        test_ids = {r["incident_id"] for r in (res["predictions"]["test"] or [])}
        assert not dev_ids & test_ids
        assert set(res["calibrator"]["fit_incident_ids"]) <= dev_ids
        for name in ("dev", "test"):
            recs = res["predictions"][name]
            if not recs:
                continue
            for key in ("model_conf", "final_conf"):
                conf, y = [r[key] for r in recs], [int(r["correct"]) for r in recs]
                assert all(0 <= c <= 1 for c in conf)
                assert res[name]["calibration"][key]["ece"] == pytest.approx(ece(conf, y))


# ---- T16
def test_readme_sections_and_commands():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    for heading in ("## What it does", "## Quickstart", "## Architecture", "## Beyond the original",
                    "## Evaluation", "## Limitations", "## Security"):
        assert heading in text, heading
    assert "Built with AI assistance." in text
    targets = set(re.findall(r"^([a-z\-]+):", (REPO / "Makefile").read_text(), re.M))
    for t in re.findall(r"`make ([a-z\-]+)`", text):
        assert t in targets, t
    for mod in re.findall(r"python -m (rca[\w.]*)", text):
        assert (REPO / "backend" / Path(*mod.split("."))).with_suffix(".py").exists() or \
               (REPO / "backend" / Path(*mod.split(".")) / "__init__.py").exists(), mod


def test_readme_table_matches_results_or_placeholder():
    from rca.report import END, NO_RESULTS, START, render_summary_table

    text = (REPO / "README.md").read_text(encoding="utf-8")
    block = text.split(START)[1].split(END)[0].strip()
    results_dir = REPO / "eval" / "results"
    if list(results_dir.glob("*.json")):
        assert block == render_summary_table(load_results(results_dir))
    else:
        assert block == NO_RESULTS
