"""LLM and embedding clients: Ollama, SQLite response cache, replay-only mode."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from .config import Settings


class LLMUnavailable(RuntimeError):
    """Ollama cannot be reached or the model is missing."""


class CacheMiss(RuntimeError):
    """Replay-only mode needed a response that is not in the cache."""


class LLMClient(Protocol):
    def chat(self, *, model: str, messages: list[dict], tools: list[dict] | None = None,
             format: dict | None = None, seed: int = 0, temperature: float = 0.0) -> dict: ...

    def health(self) -> dict: ...


def _g(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _connect(path: Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(str(path), timeout=30)


class OllamaLLM:
    def __init__(self, host: str):
        import ollama

        self._client = ollama.Client(host=host, timeout=120)

    def chat(self, *, model, messages, tools=None, format=None, seed=0, temperature=0.0) -> dict:
        try:
            resp = self._client.chat(
                model=model, messages=messages, tools=tools, format=format,
                options={"temperature": temperature, "seed": seed},
            )
        except Exception as exc:
            raise LLMUnavailable(f"Ollama chat failed: {type(exc).__name__}: {exc}") from exc
        msg = _g(resp, "message", {})
        calls = []
        for tc in _g(msg, "tool_calls", None) or []:
            fn = _g(tc, "function", {})
            calls.append({"name": _g(fn, "name"), "arguments": _g(fn, "arguments", {})})
        return {"content": _g(msg, "content", "") or "", "tool_calls": calls}

    def health(self) -> dict:
        try:
            listing = self._client.list()
            names = [_g(m, "model") or _g(m, "name") or "" for m in _g(listing, "models", [])]
            return {"reachable": True, "models": names}
        except Exception as exc:
            return {"reachable": False, "models": [], "error": f"{type(exc).__name__}: {exc}"}


class CachedLLM:
    """Caches every response in SQLite keyed by model, seed, messages (and tools/format)."""

    def __init__(self, base: LLMClient | None, path: Path, replay_only: bool = False):
        self.base, self.path, self.replay_only = base, Path(path), replay_only
        with _connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS responses (key TEXT PRIMARY KEY, body TEXT NOT NULL)")

    @staticmethod
    def key(model, messages, tools, format, seed, temperature) -> str:
        blob = json.dumps({"model": model, "seed": seed, "temperature": temperature, "messages": messages,
                           "tools": tools, "format": format}, sort_keys=True, default=str)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def chat(self, *, model, messages, tools=None, format=None, seed=0, temperature=0.0) -> dict:
        k = self.key(model, messages, tools, format, seed, temperature)
        db = _connect(self.path)
        try:
            row = db.execute("SELECT body FROM responses WHERE key = ?", (k,)).fetchone()
            if row:
                return json.loads(row[0])
            if self.replay_only or self.base is None:
                raise CacheMiss(f"no cached response for key {k[:12]} (replay-only mode)")
            resp = self.base.chat(model=model, messages=messages, tools=tools, format=format,
                                  seed=seed, temperature=temperature)
            db.execute("INSERT OR REPLACE INTO responses (key, body) VALUES (?, ?)", (k, json.dumps(resp)))
            db.commit()
            return resp
        finally:
            db.close()

    def health(self) -> dict:
        return self.base.health() if self.base else {"reachable": False, "models": []}


class OllamaEmbedder:
    def __init__(self, host: str, model: str):
        import ollama

        self.model = model
        self._client = ollama.Client(host=host, timeout=120)

    def embed(self, texts: list[str]) -> np.ndarray:
        out: list = []
        try:
            for i in range(0, len(texts), 32):
                resp = self._client.embed(model=self.model, input=texts[i:i + 32])
                out.extend(_g(resp, "embeddings"))
        except Exception as exc:
            raise LLMUnavailable(f"Ollama embed failed: {type(exc).__name__}: {exc}") from exc
        return np.asarray(out, dtype=np.float32)


class CachedEmbedder:
    """Embeddings cached on disk by hash of (model, text)."""

    def __init__(self, base, model: str, path: Path, replay_only: bool = False):
        self.base, self.model, self.path, self.replay_only = base, model, Path(path), replay_only
        with _connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS emb (key TEXT PRIMARY KEY, vec BLOB NOT NULL)")

    def _key(self, text: str) -> str:
        return hashlib.sha256((self.model + "\0" + text).encode("utf-8")).hexdigest()

    def embed(self, texts: list[str]) -> np.ndarray:
        db = _connect(self.path)
        try:
            found: dict[int, np.ndarray] = {}
            missing: list[int] = []
            for i, t in enumerate(texts):
                row = db.execute("SELECT vec FROM emb WHERE key = ?", (self._key(t),)).fetchone()
                if row:
                    found[i] = np.frombuffer(row[0], dtype=np.float32)
                else:
                    missing.append(i)
            if missing:
                if self.replay_only or self.base is None:
                    raise CacheMiss(f"{len(missing)} embedding(s) not cached (replay-only mode)")
                fresh = np.asarray(self.base.embed([texts[i] for i in missing]), dtype=np.float32)
                for i, vec in zip(missing, fresh):
                    found[i] = vec
                    db.execute("INSERT OR REPLACE INTO emb (key, vec) VALUES (?, ?)",
                               (self._key(texts[i]), vec.tobytes()))
                db.commit()
            return np.vstack([found[i] for i in range(len(texts))]) if texts else np.zeros((0, 1), np.float32)
        finally:
            db.close()


def make_clients(settings: Settings, replay_only: bool = False, cache: bool = True):
    """Return (llm, embedder) for the configured Ollama host."""
    llm: Any = None if replay_only else OllamaLLM(settings.ollama_host)
    emb: Any = None if replay_only else OllamaEmbedder(settings.ollama_host, settings.embed_model)
    if cache:
        llm = CachedLLM(llm, settings.cache_dir / "llm_cache.sqlite", replay_only)
        emb = CachedEmbedder(emb, settings.embed_model, settings.cache_dir / "embeddings.sqlite", replay_only)
    return llm, emb
