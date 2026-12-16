"""Environment check: Python version, vector backend, Ollama and pinned models."""
from __future__ import annotations

import json
import sys
import urllib.request
from urllib.parse import urlparse

from .config import Settings, load_settings


def vector_backend() -> str:
    try:
        import faiss  # noqa: F401

        return "faiss"
    except Exception:
        return "numpy"


def _models_present(names: list[str], tag: str) -> bool:
    return any(n == tag or n == tag + ":latest" for n in names)


def check_env(host: str | None = None, timeout: float = 2.0, settings: Settings | None = None) -> dict:
    s = settings or load_settings()
    host = (host or s.ollama_host).rstrip("/")
    wanted = {"generation": s.model, "generation_optional": s.model_large, "embedding": s.embed_model}
    result: dict = {
        "python": {"version": ".".join(map(str, sys.version_info[:3])), "ok": sys.version_info >= (3, 11)},
        "vector_backend": vector_backend(),
        "ollama": {"host": host, "reachable": False, "error": None, "models": []},
        "models": {role: {"tag": tag, "present": False} for role, tag in wanted.items()},
    }
    try:
        if urlparse(host).scheme not in ("http", "https"):
            raise ValueError("OLLAMA_HOST must be an http(s) URL")
        with urllib.request.urlopen(host + "/api/tags", timeout=timeout) as resp:  # noqa: S310 (scheme checked)
            payload = json.loads(resp.read(2_000_000).decode("utf-8", errors="replace"))
        names = [m.get("name") or m.get("model") or "" for m in payload.get("models", [])]
        result["ollama"].update(reachable=True, models=names)
        for role, tag in wanted.items():
            result["models"][role]["present"] = _models_present(names, tag)
    except Exception as exc:  # unreachable, blocked, malformed: report, never crash
        result["ollama"]["error"] = f"{type(exc).__name__}: {exc}"
    return result


def format_report(r: dict) -> str:
    lines = [
        f"python        : {r['python']['version']} ({'ok' if r['python']['ok'] else 'needs >= 3.11'})",
        f"vector backend: {r['vector_backend']}",
        f"ollama        : {r['ollama']['host']} -> "
        + ("reachable" if r["ollama"]["reachable"] else f"unreachable ({r['ollama']['error']})"),
    ]
    for role, m in r["models"].items():
        lines.append(f"model {role:<20}: {m['tag']} ({'present' if m['present'] else 'missing'})")
    return "\n".join(lines)
