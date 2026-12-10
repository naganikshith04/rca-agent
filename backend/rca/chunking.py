"""Split Markdown into chunks by heading (code fences respected, empty sections dropped)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    source: str
    title: str
    heading: str
    start: int
    end: int
    text: str


def chunk_markdown(text: str, doc_id: str, source: str = "") -> list[Chunk]:
    marks: list[tuple[int, int, str, int]] = []  # (start, level, heading text, end of heading line)
    pos, in_fence = 0, False
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
        elif not in_fence:
            m = HEADING_RE.match(line.rstrip("\r\n"))
            if m:
                marks.append((pos, len(m.group(1)), m.group(2), pos + len(line)))
        pos += len(line)
    bounds = [(0, 0, "", 0)] if not marks or marks[0][0] > 0 else []
    bounds += marks
    chunks: list[Chunk] = []
    stack: list[tuple[int, str]] = []
    title = next((h for _, lvl, h, _ in marks if lvl == 1), doc_id)
    for i, (start, level, head, head_end) in enumerate(bounds):
        end = bounds[i + 1][0] if i + 1 < len(bounds) else len(text)
        if level:
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, head))
        body = text[head_end:end]
        if not body.strip():
            continue
        raw = text[start:end]
        stripped = raw.rstrip()
        chunks.append(Chunk(
            chunk_id=f"{doc_id}#{len(chunks)}", doc_id=doc_id, source=source, title=title,
            heading=" > ".join(h for _, h in stack), start=start, end=start + len(stripped), text=stripped,
        ))
    return chunks


def chunk_runbooks(runbook_dir: Path) -> list[Chunk]:
    out: list[Chunk] = []
    for path in sorted(Path(runbook_dir).glob("*.md")):
        out += chunk_markdown(path.read_text(encoding="utf-8"), path.stem, f"runbooks/{path.name}")
    return out
