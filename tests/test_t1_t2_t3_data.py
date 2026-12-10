import json
import sys
from dataclasses import replace
from pathlib import Path

from rca.config import load_settings
from rca.data.build import build_dataset, special_messages
from rca.data.load import load_incidents, load_split, load_taxonomy, runbook_meta
from rca.data.loghub import parse_hdfs
from rca.envcheck import check_env
from rca.models import CAUSE_IDS

REPO = Path(__file__).resolve().parents[1]
S = load_settings(root=REPO)


# ---- T1
def test_config_defaults():
    assert S.temperature == 0
    assert S.max_steps == 5
    assert S.seed == 7
    assert S.model == "qwen2.5:7b" and S.embed_model == "nomic-embed-text"
    assert S.ollama_host.startswith("http://127.0.0.1") or "OLLAMA_HOST" in __import__("os").environ


def test_check_env_unreachable_is_structured():
    r = check_env(host="http://127.0.0.1:9", timeout=0.2, settings=S)
    assert r["python"]["ok"] is True
    assert r["vector_backend"] in ("faiss", "numpy")
    assert r["ollama"]["reachable"] is False and r["ollama"]["error"]
    assert set(r["models"]) == {"generation", "generation_optional", "embedding"}
    assert all(m["present"] is False for m in r["models"].values())


def test_check_env_rejects_non_http_scheme():
    r = check_env(host="file:///etc/passwd", settings=S)
    assert r["ollama"]["reachable"] is False


# ---- T2
def _hashes(tmp_path, name, noise=None):
    out = tmp_path / name
    m = build_dataset(S, out_dir=out, noise_path=noise or (tmp_path / "missing.jsonl"))
    return m, out


def test_build_is_deterministic(tmp_path):
    m1, _ = _hashes(tmp_path, "a")
    m2, out2 = _hashes(tmp_path, "b")
    assert m1 == m2
    import hashlib
    for name, h in m2["files"].items():
        assert hashlib.sha256((out2 / name).read_bytes()).hexdigest() == h


def test_taxonomy_and_gold_ids():
    ids = load_taxonomy(S)
    assert tuple(ids) == CAUSE_IDS
    incidents = load_incidents(S)
    assert len(incidents) == 30
    meta = runbook_meta(S.runbook_dir)
    assert len(meta) == 16
    for inc in incidents:
        assert inc["gold_cause"] in ids
        assert inc["gold_runbook"] is None or inc["gold_runbook"] in meta
        if inc["gold_cause"] == "unknown":
            assert inc["gold_runbook"] is None


def test_split_disjoint_sizes_and_stratified():
    sp = load_split(S)
    assert len(sp["dev"]) == 10 and len(sp["test"]) == 20
    assert not set(sp["dev"]) & set(sp["test"])
    by_id = {i["id"]: i for i in load_incidents(S)}
    assert set(sp["dev"]) | set(sp["test"]) == set(by_id)
    for d in {i["difficulty"] for i in by_id.values()}:
        assert any(by_id[i]["difficulty"] == d for i in sp["dev"]), d
        assert any(by_id[i]["difficulty"] == d for i in sp["test"]), d


def test_mix_of_hard_and_no_runbook():
    inc = load_incidents(S)
    assert sum(1 for i in inc if i["gold_runbook"] is None) >= 5
    assert sum(1 for i in inc if i["difficulty"] != "easy") >= 10


def test_fault_lines_do_not_contain_runbook_title():
    meta = runbook_meta(S.runbook_dir)
    for inc in load_incidents(S):
        if not inc["gold_runbook"]:
            continue
        title = meta[inc["gold_runbook"]]["title"].lower()
        for msg in special_messages(inc):
            assert title not in msg.lower(), (inc["id"], msg)


def test_data_docs_state_synthetic():
    assert "hand-authored synthetic" in (REPO / "data" / "README.md").read_text(encoding="utf-8")
    assert "SYNTHETIC" in (REPO / "data" / "incidents.yaml").read_text(encoding="utf-8")


# ---- T3
HDFS_FIXTURE = [
    "081109 203615 148 INFO dfs.DataNode$PacketResponder: PacketResponder 1 for block blk_1 terminating\n",
    "this line is not in the HDFS format\n",
    "081109 203807 222 WARN dfs.FSNamesystem: BLOCK* NameSystem.addStoredBlock: failed\n",
    "    at org.example.Foo.bar(Foo.java:10)\n",
]


def test_parse_hdfs_normal_malformed_multiline():
    rows = parse_hdfs(HDFS_FIXTURE)
    assert len(rows) == 2
    assert rows[0] == {"ts": "2008-11-09T20:36:15Z", "service": "dfs.DataNode$PacketResponder",
                       "level": "INFO", "message": "PacketResponder 1 for block blk_1 terminating"}
    assert rows[1]["message"].endswith("failed\nat org.example.Foo.bar(Foo.java:10)")


def test_fallback_mode_and_loghub_mode_differ_only_in_noise(tmp_path):
    noise = tmp_path / "hdfs.jsonl"
    noise.write_text("\n".join(json.dumps(r) for r in parse_hdfs(HDFS_FIXTURE)) + "\n", encoding="utf-8")
    m_fb, out_fb = _hashes(tmp_path, "fb")
    m_lh, out_lh = _hashes(tmp_path, "lh", noise)
    assert m_fb["noise_mode"] == "template" and m_lh["noise_mode"] == "loghub"
    assert m_fb["dataset_hash"] != m_lh["dataset_hash"]
    differing = 0
    for spec in load_incidents(S):
        a = [json.loads(l) for l in (out_fb / "logs" / f"{spec['id']}.jsonl").read_text().splitlines()]
        b = [json.loads(l) for l in (out_lh / "logs" / f"{spec['id']}.jsonl").read_text().splitlines()]
        assert len(a) == len(b)
        special = special_messages(spec)
        for x, y in zip(a, b):
            assert x["ts"] == y["ts"]
            if x["message"] in special:
                assert x == y
            else:
                differing += x != y
    assert differing > 0
