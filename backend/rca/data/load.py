"""Loaders for the committed data files (JSON content in .yaml files; JSON is valid YAML)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..config import Settings


def _json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_taxonomy(settings: Settings) -> list[str]:
    return [c["id"] for c in _json(settings.taxonomy_path)["causes"]]


def load_incidents(settings: Settings) -> list[dict]:
    return _json(settings.incidents_path)["incidents"]


def load_split(settings: Settings) -> dict[str, list[str]]:
    d = _json(settings.split_path)
    return {"dev": d["dev"], "test": d["test"]}


def runbook_meta(runbook_dir: Path) -> dict[str, dict]:
    meta = {}
    for p in sorted(Path(runbook_dir).glob("*.md")):
        text = p.read_text(encoding="utf-8")
        title = re.search(r"^#\s+(.+)$", text, re.M)
        cause = re.search(r"^Cause:\s*(\S+)", text, re.M)
        status = re.search(r"^Status:\s*(\S+)", text, re.M)
        c = cause.group(1) if cause else "none"
        meta[p.stem] = {"title": title.group(1).strip() if title else p.stem,
                        "cause": None if c == "none" else c,
                        "status": status.group(1) if status else "current"}
    return meta
