"""Offline guarantees: socket guard, markers, live-skip, session fixtures and a sanity summary."""
import os
import socket
from dataclasses import replace
from pathlib import Path

import pytest

from rca.config import load_settings

REPO = Path(__file__).resolve().parents[1]
LOCAL = {None, "", "localhost", "127.0.0.1", "::1"}
OLLAMA_PORT = 11434


class SocketBlockedError(RuntimeError):
    pass


def _blocked(host, port):
    return host not in LOCAL or port == OLLAMA_PORT


def pytest_collection_modifyitems(config, items):
    live_ok = os.environ.get("RCA_LIVE") == "1"
    for item in items:
        if not any(item.get_closest_marker(m) for m in ("live", "replay")):
            item.add_marker(pytest.mark.unit)
        if item.get_closest_marker("live") and not live_ok:
            item.add_marker(pytest.mark.skip(reason="live test: set RCA_LIVE=1 and run Ollama"))


@pytest.fixture(autouse=True)
def socket_guard(request, monkeypatch):
    if request.node.get_closest_marker("live"):
        return
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex
    real_gai = socket.getaddrinfo

    def guard(addr):
        if isinstance(addr, tuple) and _blocked(addr[0], addr[1] if len(addr) > 1 else 0):
            raise SocketBlockedError(f"network access blocked in offline test: {addr!r}")

    def connect(self, addr):
        guard(addr)
        return real_connect(self, addr)

    def connect_ex(self, addr):
        guard(addr)
        return real_connect_ex(self, addr)

    def gai(host, *a, **k):
        if host not in LOCAL:
            raise SocketBlockedError(f"DNS lookup blocked in offline test: {host!r}")
        return real_gai(host, *a, **k)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", gai)


@pytest.fixture(scope="session")
def repo_settings():
    return load_settings(root=REPO)


@pytest.fixture(scope="session")
def env(tmp_path_factory, repo_settings):
    """Dataset, log DB and index built into a temp dir with fake embeddings."""
    from rca.index import Retriever, corpus_hash, load_index
    from rca.ingest import build_index, build_logs_db
    from rca.testing import FakeEmbedder

    s = replace(repo_settings, work_dir=tmp_path_factory.mktemp("work"))
    emb = FakeEmbedder()
    build_logs_db(s)
    build_index(s, emb)
    chunks, vecs, _ = load_index(s.index_dir, s.embed_model, corpus_hash(s.runbook_dir))
    return s, Retriever(chunks, vecs, emb), emb


def pytest_collection_finish(session):
    session.config._rca_total = len(session.items)


def pytest_terminal_summary(terminalreporter):
    total = getattr(terminalreporter.config, "_rca_total", "?")
    terminalreporter.write_line(f"[rca] collected tests: {total}")
    reasons = {}
    for rep in terminalreporter.stats.get("skipped", []):
        if "live" in " ".join(getattr(rep, "keywords", {}) or []):
            reasons[str(rep.longrepr[-1])] = reasons.get(str(rep.longrepr[-1]), 0) + 1
    for reason, n in reasons.items():
        terminalreporter.write_line(f"[rca] live tests skipped ({n}): {reason}")
