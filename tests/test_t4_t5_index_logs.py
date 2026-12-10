import sqlite3

import numpy as np
import pytest
from pydantic import ValidationError

from rca.chunking import chunk_markdown
from rca.index import ManifestMismatch, NumpyIndex, Retriever, corpus_hash, load_index, make_index, save_index
from rca.llm import CacheMiss, CachedEmbedder
from rca.logdb import MAX_CHARS, MAX_ROWS, QueryArgs, build_log_db, open_ro, query_logs, tool_schema
from rca.testing import FakeEmbedder

MD = """intro text

# Title
Cause: x

## Parent

### Child
child body with `# not a heading`

```
# inside fence
```

## Empty

## Last
last body
"""


def test_chunker_nested_empty_and_fences():
    chunks = chunk_markdown(MD, "doc", "runbooks/doc.md")
    heads = [c.heading for c in chunks]
    assert heads[0] == ""  # preamble
    assert "Title" in heads and "Title > Parent > Child" in heads and "Title > Last" in heads
    assert "Title > Parent" not in heads and "Title > Empty" not in heads  # empty sections dropped
    child = next(c for c in chunks if c.heading.endswith("Child"))
    assert "# inside fence" in child.text
    for c in chunks:
        assert MD[c.start:c.end] == c.text
    assert [c.chunk_id for c in chunks] == [f"doc#{i}" for i in range(len(chunks))]


def test_index_order_range_and_backend_agreement():
    rng = np.random.default_rng(0)
    vecs = rng.normal(size=(40, 16)).astype(np.float32)
    q = rng.normal(size=16).astype(np.float32)
    np_idx = NumpyIndex(16)
    np_idx.add(vecs)
    res = np_idx.search(q, 5)
    scores = [s for _, s in res]
    assert scores == sorted(scores, reverse=True)
    assert all(-1 <= s <= 1 for s in scores)
    pytest.importorskip("faiss")
    fx = make_index(16, "faiss")
    fx.add(vecs)
    assert [i for i, _ in fx.search(q, 5)] == [i for i, _ in res]


def test_retriever_with_fake_embeddings(env):
    s, retriever, _ = env
    hits = retriever.search("No space left on device write failed volume", 3)
    assert len(hits) == 3 and all(-1 <= h.score <= 1 for h in hits)
    assert hits[0].chunk.chunk_id and hits[0].chunk.source.startswith("runbooks/")


def test_manifest_mismatch_errors(tmp_path):
    chunks = chunk_markdown("# T\nbody\n", "d")
    save_index(tmp_path, chunks, FakeEmbedder().embed(["a"]), "model-a", "hash1")
    with pytest.raises(ManifestMismatch, match="embedding model"):
        load_index(tmp_path, "model-b", "hash1")
    with pytest.raises(ManifestMismatch, match="Runbooks changed"):
        load_index(tmp_path, "model-a", "other")
    with pytest.raises(ManifestMismatch, match="No index"):
        load_index(tmp_path / "none", "model-a", "hash1")
    load_index(tmp_path, "model-a", "hash1")


def test_changed_model_forces_rebuild(env):
    from dataclasses import replace
    from rca.ingest import build_index

    s, _, emb = env
    assert build_index(s, emb)["status"] == "reused"
    assert build_index(replace(s, embed_model="other-embed"), emb)["status"] == "rebuilt"
    build_index(s, emb)  # restore for later tests


def test_embedding_cache_replay(tmp_path):
    path = tmp_path / "emb.sqlite"
    first = CachedEmbedder(FakeEmbedder(), "m", path).embed(["alpha beta", "gamma"])
    replay = CachedEmbedder(None, "m", path, replay_only=True)
    assert np.array_equal(replay.embed(["alpha beta", "gamma"]), first)
    with pytest.raises(CacheMiss):
        replay.embed(["never seen"])


# ---- T5
@pytest.fixture()
def db(tmp_path):
    rows = [{"ts": f"2025-03-14T10:{i // 60:02d}:{i % 60:02d}Z", "service": "api" if i % 2 else "db",
             "level": "ERROR" if i % 3 == 0 else "INFO", "message": f"line {i} " + "x" * 400} for i in range(120)]
    rows.append({"ts": "2025-03-14T11:00:00Z", "service": "api", "level": "WARN", "message": "100% done_ok"})
    rows.append({"ts": "2025-03-14T11:00:01Z", "service": "api", "level": "WARN", "message": "plain text"})
    path = tmp_path / "l.db"
    build_log_db(path, {"inc": rows, "other": [rows[0]]})
    conn = open_ro(path)
    yield conn
    conn.close()


def test_caps_and_order(db):
    rows = query_logs(db, "inc", QueryArgs(limit=10**9))
    assert len(rows) == MAX_ROWS
    assert [r["line_no"] for r in rows] == sorted(r["line_no"] for r in rows)
    assert all(len(r["message"]) <= MAX_CHARS for r in rows)
    assert {"row_id", "line_no"} <= set(rows[0])


def test_filters_and_incident_isolation(db):
    rows = query_logs(db, "inc", QueryArgs(service="db", level="ERROR", limit=50))
    assert rows and all(r["service"] == "db" and r["level"] == "ERROR" for r in rows)
    assert len(query_logs(db, "other", QueryArgs(limit=50))) == 1
    rng = query_logs(db, "inc", QueryArgs(time_range=["2025-03-14T11:00:00Z", "2025-03-14T11:00:01Z"]))
    assert len(rng) == 2


@pytest.mark.parametrize("pattern", ["'; DROP TABLE logs;--", "x' OR '1'='1", "%", "_", "\\"])
def test_injection_strings_are_data(db, pattern):
    rows = query_logs(db, "inc", QueryArgs(pattern=pattern, limit=50))
    if pattern == "%":
        assert [r["message"] for r in rows] == ["100% done_ok"]
    elif pattern == "_":
        assert [r["message"] for r in rows] == ["100% done_ok"]
    else:
        assert rows == []
    assert db.execute("SELECT COUNT(*) FROM logs").fetchone()[0] == 123  # 122 "inc" rows + 1 "other" row


def test_connection_is_read_only(db):
    with pytest.raises(sqlite3.OperationalError):
        db.execute("DELETE FROM logs")
    with pytest.raises(sqlite3.OperationalError):
        db.execute("DROP TABLE logs")


def test_invalid_args_fail_validation():
    with pytest.raises(ValidationError):
        QueryArgs(level="TRACE")
    with pytest.raises(ValidationError):
        QueryArgs(limit=0)
    with pytest.raises(ValidationError):
        QueryArgs(time_range=["yesterday", "today"])
    with pytest.raises(ValidationError):
        QueryArgs(unexpected=1)


def test_tool_schema_exposed():
    t = tool_schema()
    assert t["function"]["name"] == "query_logs"
    assert "pattern" in t["function"]["parameters"]["properties"]
