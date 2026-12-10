"""Parse Loghub HDFS lines (treated strictly as text) into the project's JSON line schema."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import re

HDFS_RE = re.compile(r"^(\d{6}) (\d{6}) (\d+) (DEBUG|INFO|WARN|ERROR|FATAL) ([^\s:]+): (.*)$")


def parse_hdfs(lines) -> list[dict]:
    """Normal lines are parsed, indented lines continue the previous message, other lines are skipped."""
    out: list[dict] = []
    for raw in lines:
        line = raw.rstrip("\r\n")
        m = HDFS_RE.match(line)
        if m:
            d, t, _pid, level, comp, msg = m.groups()
            try:
                ts = datetime(2000 + int(d[:2]), int(d[2:4]), int(d[4:]), int(t[:2]), int(t[2:4]), int(t[4:]))
            except ValueError:
                continue
            out.append({"ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "service": comp, "level": level, "message": msg})
        elif out and line[:1] in (" ", "\t") and line.strip():
            out[-1]["message"] += "\n" + line.strip()
    return out


def convert_file(raw_path: Path, out_path: Path, max_lines: int = 5000) -> int:
    with open(raw_path, "r", encoding="utf-8", errors="replace") as fh:
        rows = parse_hdfs([next_line for _, next_line in zip(range(max_lines), fh)])
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as fh:
        for r in rows:
            fh.write((json.dumps(r, sort_keys=True) + "\n").encode("utf-8"))
    return len(rows)


def load_noise(path: Path) -> list[dict] | None:
    p = Path(path)
    if not p.exists():
        return None
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        r["message"] = " ".join(str(r["message"]).split())
        rows.append(r)
    return rows or None
