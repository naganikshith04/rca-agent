"""Baselines: BM25 keyword retrieval (stdlib + math) and majority class."""
from __future__ import annotations

import math
import re
from collections import Counter


def tokenize(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", s.lower())


def bm25_rank(query: str, docs: dict[str, str], k1: float = 1.5, b: float = 0.75) -> list[tuple[str, float]]:
    toks = {d: tokenize(t) for d, t in docs.items()}
    avg = sum(len(t) for t in toks.values()) / max(len(toks), 1)
    df = Counter(w for t in toks.values() for w in set(t))
    n = len(docs)
    scores = {}
    for d, t in toks.items():
        tf = Counter(t)
        s = 0.0
        for w in set(tokenize(query)):
            if w in tf:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(t) / avg))
        scores[d] = s
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


def majority_class(labels: list[str]) -> str:
    return sorted(Counter(labels).items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def retrieval_metrics(ranked: dict[str, list[str]], gold: dict[str, str | None]) -> dict:
    """Recall@1/3/5 and MRR over incidents that have a gold runbook."""
    ids = [i for i, g in gold.items() if g]
    if not ids:
        return {"n": 0, "recall@1": None, "recall@3": None, "recall@5": None, "mrr": None}
    ranks = []
    for i in ids:
        r = ranked.get(i, [])
        ranks.append(r.index(gold[i]) + 1 if gold[i] in r else None)
    out = {"n": len(ids)}
    for k in (1, 3, 5):
        out[f"recall@{k}"] = sum(1 for r in ranks if r is not None and r <= k) / len(ids)
    out["mrr"] = sum(1 / r for r in ranks if r) / len(ids)
    return out
