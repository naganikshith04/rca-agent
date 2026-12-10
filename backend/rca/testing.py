"""Deterministic fakes used by the offline test-suite (no network, no Ollama)."""
from __future__ import annotations

import re
import zlib

import numpy as np

from .models import Answer, Evidence


class FakeEmbedder:
    """Hashed bag-of-words embeddings: deterministic and good enough for ranking tests."""

    def __init__(self, dim: int = 64):
        self.dim = dim

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            for tok in re.findall(r"[a-z0-9]+", t.lower()):
                out[i, zlib.crc32(tok.encode()) % self.dim] += 1.0
        return out


def tool_call(**args) -> dict:
    return {"content": "", "tool_calls": [{"name": "query_logs", "arguments": args}]}


class ScriptedLLM:
    """Returns scripted responses in order. Items may be str, dict or callable(kwargs)."""

    def __init__(self, script):
        self.script = list(script)
        self.calls: list[dict] = []

    def chat(self, **kw) -> dict:
        self.calls.append(kw)
        if not self.script:
            raise AssertionError("ScriptedLLM ran out of scripted responses")
        item = self.script.pop(0)
        if callable(item):
            item = item(kw)
        if isinstance(item, str):
            return {"content": item, "tool_calls": []}
        return {"content": item.get("content", ""), "tool_calls": item.get("tool_calls", [])}

    def health(self) -> dict:
        return {"reachable": True, "models": ["scripted"]}


_CHUNK_RE = re.compile(r"<<<DATA kind=runbook chunk=(\S+) score=[-\d.]+>>>\n(.*?)\n<<<END DATA>>>", re.S)
_ROW_RE = re.compile(r"\[row_id=(\d+) line=\d+ ts=\S+ service=\S+ level=\S+\] (.+)")


class EchoLLM:
    """Queries ERROR logs once, then answers with a fixed cause citing the first chunk and row it saw."""

    def __init__(self, cause: str = "disk_full", conf: float = 0.9):
        self.cause, self.conf = cause, conf
        self.calls: list[dict] = []

    def chat(self, *, model="", messages=(), tools=None, format=None, seed=0, temperature=0.0) -> dict:
        self.calls.append({"tools": tools, "format": format})
        text = "\n".join(m.get("content", "") for m in messages)
        if format:
            evidence = []
            chunk = _CHUNK_RE.search(text)
            if chunk:
                evidence.append(Evidence(kind="runbook", ref=chunk.group(1), quote=chunk.group(2).splitlines()[0]))
            row = _ROW_RE.search(text)
            if row:
                evidence.append(Evidence(kind="log", ref=row.group(1), quote=row.group(2).strip()))
            ans = Answer(root_cause_id=self.cause, explanation="Echo explanation.", fix="Echo fix.",
                         model_conf=self.conf, evidence=evidence)
            return {"content": ans.model_dump_json(), "tool_calls": []}
        if tools and not any(m.get("role") == "tool" for m in messages):
            return tool_call(level="ERROR", limit=10)
        return {"content": "", "tool_calls": []}

    def health(self) -> dict:
        return {"reachable": True, "models": ["echo"]}


class DownLLM:
    """Simulates Ollama being unreachable."""

    def chat(self, **kw):
        from .llm import LLMUnavailable

        raise LLMUnavailable("Ollama is not reachable (simulated)")

    def health(self) -> dict:
        return {"reachable": False, "models": [], "error": "simulated"}
