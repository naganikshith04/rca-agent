"""Ingest: runbooks -> chunk store + vector index; generated logs -> SQLite log DB."""
from __future__ import annotations

import argparse
import json

import numpy as np

from .chunking import chunk_runbooks
from .config import Settings, load_settings
from .data.build import build_dataset
from .index import DOC_PREFIX, ManifestMismatch, corpus_hash, load_index, normalize, read_manifest, save_index
from .logdb import build_log_db


def build_logs_db(settings: Settings) -> int:
    gen = settings.generated_dir
    if not (gen / "MANIFEST.json").exists():
        build_dataset(settings)
    incidents = {}
    for p in sorted((gen / "logs").glob("*.jsonl")):
        incidents[p.stem] = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line]
    return build_log_db(settings.logs_db, incidents)


def build_index(settings: Settings, embedder, force: bool = False) -> dict:
    h = corpus_hash(settings.runbook_dir)
    if not force:
        try:
            load_index(settings.index_dir, settings.embed_model, h)
            return {**read_manifest(settings.index_dir), "status": "reused"}
        except ManifestMismatch:
            pass
    chunks = chunk_runbooks(settings.runbook_dir)
    texts = [f"{DOC_PREFIX}{c.title} | {c.heading}\n{c.text}" for c in chunks]
    vectors = normalize(np.asarray(embedder.embed(texts), dtype=np.float32))
    return {**save_index(settings.index_dir, chunks, vectors, settings.embed_model, h), "status": "rebuilt"}


def main() -> None:
    from .llm import make_clients

    ap = argparse.ArgumentParser(description="Build the runbook index and the log database.")
    ap.add_argument("--force", action="store_true", help="rebuild even if the manifest matches")
    ap.add_argument("--replay-only", action="store_true", help="embed from the cache only")
    args = ap.parse_args()
    settings = load_settings()
    _, embedder = make_clients(settings, replay_only=args.replay_only)
    rows = build_logs_db(settings)
    m = build_index(settings, embedder, force=args.force)
    print(f"log rows: {rows}; index {m['status']}: {m['count']} chunks, model {m['embed_model']}")


if __name__ == "__main__":
    main()
