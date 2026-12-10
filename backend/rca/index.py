"""Vector index (FAISS or numpy), chunk store, manifest and retriever."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .chunking import Chunk

QUERY_PREFIX = "search_query: "
DOC_PREFIX = "search_document: "


class ManifestMismatch(RuntimeError):
    """The saved index does not match the configured embedding model or corpus."""


def normalize(m) -> np.ndarray:
    a = np.asarray(m, dtype=np.float32)
    if a.ndim == 1:
        a = a.reshape(1, -1)
    norms = np.linalg.norm(a, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return a / norms


def _clip(x: float) -> float:
    return float(max(-1.0, min(1.0, x)))


class NumpyIndex:
    backend = "numpy"

    def __init__(self, dim: int):
        self.dim = dim
        self.vectors = np.zeros((0, dim), dtype=np.float32)

    def add(self, vectors) -> None:
        self.vectors = np.vstack([self.vectors, normalize(vectors)])

    def search(self, query, k: int) -> list[tuple[int, float]]:
        if len(self.vectors) == 0 or k <= 0:
            return []
        scores = self.vectors @ normalize(query)[0]
        order = np.argsort(-scores, kind="stable")[:k]
        return [(int(i), _clip(scores[i])) for i in order]


class FaissIndex:
    backend = "faiss"

    def __init__(self, dim: int):
        import faiss

        self.dim = dim
        self._index = faiss.IndexFlatIP(dim)

    def add(self, vectors) -> None:
        self._index.add(np.ascontiguousarray(normalize(vectors)))

    def search(self, query, k: int) -> list[tuple[int, float]]:
        k = min(k, self._index.ntotal)
        if k <= 0:
            return []
        d, i = self._index.search(np.ascontiguousarray(normalize(query)), k)
        return [(int(j), _clip(float(s))) for s, j in zip(d[0], i[0]) if j >= 0]


def make_index(dim: int, backend: str | None = None):
    if backend == "numpy":
        return NumpyIndex(dim)
    if backend == "faiss":
        return FaissIndex(dim)
    try:
        return FaissIndex(dim)
    except Exception:
        return NumpyIndex(dim)


def corpus_hash(runbook_dir: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(Path(runbook_dir).glob("*.md")):
        h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def save_index(index_dir: Path, chunks: list[Chunk], vectors, embed_model: str, corp_hash: str) -> dict:
    index_dir = Path(index_dir)
    index_dir.mkdir(parents=True, exist_ok=True)
    vecs = normalize(vectors)
    np.save(index_dir / "vectors.npy", vecs)
    db_path = index_dir / "chunks.sqlite"
    if db_path.exists():
        db_path.unlink()
    with sqlite3.connect(str(db_path)) as db:
        db.execute("CREATE TABLE chunks (ord INTEGER, chunk_id TEXT PRIMARY KEY, doc_id TEXT, source TEXT, "
                   "title TEXT, heading TEXT, start INTEGER, end INTEGER, text TEXT)")
        db.executemany("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?)",
                       [(i, c.chunk_id, c.doc_id, c.source, c.title, c.heading, c.start, c.end, c.text)
                        for i, c in enumerate(chunks)])
    manifest = {"embed_model": embed_model, "corpus_hash": corp_hash, "dim": int(vecs.shape[1]), "count": len(chunks)}
    (index_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest


def read_manifest(index_dir: Path) -> dict | None:
    p = Path(index_dir) / "manifest.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def load_index(index_dir: Path, embed_model: str, corp_hash: str):
    m = read_manifest(index_dir)
    if m is None:
        raise ManifestMismatch(f"No index found in {index_dir}. Run `python -m rca.ingest` first.")
    if m["embed_model"] != embed_model:
        raise ManifestMismatch(f"Index was built with embedding model '{m['embed_model']}' but '{embed_model}' "
                               "is configured. Rebuild with `python -m rca.ingest`.")
    if m["corpus_hash"] != corp_hash:
        raise ManifestMismatch("Runbooks changed since the index was built. Rebuild with `python -m rca.ingest`.")
    with sqlite3.connect(str(Path(index_dir) / "chunks.sqlite")) as db:
        rows = db.execute("SELECT chunk_id, doc_id, source, title, heading, start, end, text "
                          "FROM chunks ORDER BY ord").fetchall()
    chunks = [Chunk(*r) for r in rows]
    return chunks, np.load(Path(index_dir) / "vectors.npy"), m


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


class Retriever:
    def __init__(self, chunks: list[Chunk], vectors, embedder, backend: str | None = None):
        self.chunks, self.embedder = chunks, embedder
        self.index = make_index(vectors.shape[1], backend)
        self.index.add(vectors)

    @property
    def backend(self) -> str:
        return self.index.backend

    def search(self, query: str, k: int) -> list[Hit]:
        q = normalize(self.embedder.embed([QUERY_PREFIX + query]))[0]
        return [Hit(self.chunks[i], s) for i, s in self.index.search(q, k)]

    @classmethod
    def from_dir(cls, index_dir: Path, embedder, embed_model: str, corp_hash: str, backend: str | None = None):
        chunks, vectors, _ = load_index(index_dir, embed_model, corp_hash)
        return cls(chunks, vectors, embedder, backend)
