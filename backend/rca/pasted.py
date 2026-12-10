"""Parse pasted logs (JSON lines, Loghub-style or free text) into rows. Text only, never executed."""
from __future__ import annotations

import json
import re
from datetime import timedelta

from .data.build import BASE
from .data.loghub import HDFS_RE
from .logdb import Level

_LEVEL_RE = re.compile(r"\b(FATAL|CRITICAL|ERROR|ERR|WARNING|WARN|INFO|DEBUG)\b", re.I)
_MAP = {"CRITICAL": "FATAL", "ERR": "ERROR", "WARNING": "WARN"}
VALID = {lv.value for lv in Level}


def _level(raw: str) -> str:
    up = raw.upper()
    up = _MAP.get(up, up)
    return up if up in VALID else "INFO"


def parse_pasted_logs(text: str, max_lines: int = 2000) -> list[dict]:
    rows = []
    for i, line in enumerate(l for l in text.splitlines() if l.strip()):
        if i >= max_lines:
            break
        ts = (BASE + timedelta(seconds=2 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        service, level, message = "pasted", "INFO", line.strip()
        try:
            obj = json.loads(line)
            if isinstance(obj, dict) and "message" in obj:
                service = str(obj.get("service", "pasted"))
                level = _level(str(obj.get("level", "INFO")))
                message = str(obj["message"])
                ts = str(obj.get("ts", ts)) if re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", str(obj.get("ts", ""))) else ts
        except ValueError:
            m = HDFS_RE.match(line.strip())
            if m:
                service, level, message = m.group(5), m.group(4), m.group(6)
            else:
                lv = _LEVEL_RE.search(line)
                level = _level(lv.group(1)) if lv else "INFO"
        rows.append({"ts": ts, "service": service[:64] or "pasted", "level": level, "message": " ".join(message.split())[:2000]})
    return rows
