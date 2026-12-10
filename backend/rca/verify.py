"""Verbatim citation verifier: exact substring match, no LLM judge."""
from __future__ import annotations

from dataclasses import dataclass

from .models import CheckedEvidence, Evidence


@dataclass(frozen=True)
class Source:
    kind: str
    ref: str
    text: str
    label: str = ""
    relevance: float = 0.0


def norm(s: str) -> str:
    return " ".join(s.split())


def verify_evidence(evidence: list[Evidence], sources: dict[tuple[str, str], Source]) -> list[CheckedEvidence]:
    out = []
    for ev in evidence:
        src = sources.get((ev.kind, ev.ref))
        quote = norm(ev.quote)
        if src is None:
            verified, reason = False, "ref_not_in_run"
        elif not quote:
            verified, reason = False, "empty_quote"
        elif quote in norm(src.text):
            verified, reason = True, "ok"
        else:
            verified, reason = False, "quote_not_in_source"
        span = None
        if src is not None and ev.quote and ev.quote in src.text:
            i = src.text.index(ev.quote)
            span = [i, i + len(ev.quote)]
        out.append(CheckedEvidence(
            kind=ev.kind, ref=ev.ref, quote=ev.quote, verified=verified, reason=reason,
            source=src.label if src else "", relevance=src.relevance if src else 0.0,
            source_text=src.text if src else "", span=span))
    return out


def citation_rate(checked: list[CheckedEvidence]) -> float:
    return sum(c.verified for c in checked) / len(checked) if checked else 0.0


def is_unsupported(checked: list[CheckedEvidence]) -> bool:
    return not any(c.verified for c in checked)
