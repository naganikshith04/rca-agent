"""Live smoke against a real Ollama. Skipped unless RCA_LIVE=1 (then: pytest -m live)."""
from dataclasses import replace

import pytest

from rca.config import load_settings
from rca.index import Retriever, corpus_hash, load_index
from rca.ingest import build_index, build_logs_db
from rca.llm import OllamaEmbedder, OllamaLLM
from rca.pipeline import analyze_incident

pytestmark = pytest.mark.live


def test_three_incident_smoke(tmp_path):
    s = replace(load_settings(), work_dir=tmp_path)
    emb = OllamaEmbedder(s.ollama_host, s.embed_model)
    build_logs_db(s)
    build_index(s, emb)
    chunks, vecs, _ = load_index(s.index_dir, s.embed_model, corpus_hash(s.runbook_dir))
    retriever = Retriever(chunks, vecs, emb)
    llm = OllamaLLM(s.ollama_host)
    for iid in ("inc01", "inc04", "inc19"):
        res = analyze_incident(incident_id=iid, db_path=s.logs_db, llm=llm, retriever=retriever, settings=s)
        assert res.json_status in ("valid", "repaired", "failed")
        assert 0 <= res.signals.model_conf <= 1
        assert all(isinstance(e.verified, bool) for e in res.evidence)
