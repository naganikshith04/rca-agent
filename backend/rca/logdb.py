"""Log store and the safe query_logs tool (read-only, parameterised, capped)."""
from __future__ import annotations

import re
import sqlite3
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_ROWS = 50
MAX_CHARS = 300
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z?$")


class Level(str, Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"
    FATAL = "FATAL"


class QueryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service: str | None = Field(default=None, max_length=64, description="exact service name")
    level: Level | None = Field(default=None, description="log level")
    time_range: list[str] | None = Field(
        default=None, min_length=2, max_length=2,
        description="[start, end] as UTC ISO timestamps like 2025-03-14T10:00:00Z")
    pattern: str | None = Field(default=None, max_length=200, description="literal substring to match")
    limit: int = Field(default=20, ge=1, description="max rows (hard cap 50)")

    @field_validator("time_range")
    @classmethod
    def _check_range(cls, v):
        if v is not None and not all(_TS_RE.match(x) for x in v):
            raise ValueError("time_range items must look like 2025-03-14T10:00:00Z")
        return v

    @field_validator("limit")
    @classmethod
    def _cap(cls, v):
        return min(v, MAX_ROWS)


SCHEMA = (
    "CREATE TABLE logs (id INTEGER PRIMARY KEY, incident_id TEXT NOT NULL, ts TEXT NOT NULL, "
    "service TEXT NOT NULL, level TEXT NOT NULL, message TEXT NOT NULL, line_no INTEGER NOT NULL);"
    "CREATE INDEX ix_logs_inc ON logs (incident_id, line_no);"
)


def build_log_db(path: Path, incidents: dict[str, list[dict]]) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    db = sqlite3.connect(str(path))
    try:
        db.executescript(SCHEMA)
        n = 0
        for inc_id in sorted(incidents):
            for line_no, r in enumerate(incidents[inc_id], start=1):
                db.execute("INSERT INTO logs (incident_id, ts, service, level, message, line_no) VALUES (?,?,?,?,?,?)",
                           (inc_id, r["ts"], r["service"], r["level"], r["message"], line_no))
                n += 1
        db.commit()
        return n
    finally:
        db.close()


def open_ro(path: Path) -> sqlite3.Connection:
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _row(r) -> dict:
    return {"row_id": r[0], "line_no": r[1], "ts": r[2], "service": r[3], "level": r[4], "message": r[5][:MAX_CHARS]}


def query_logs(conn: sqlite3.Connection, incident_id: str, args: QueryArgs) -> list[dict]:
    sql = "SELECT id, line_no, ts, service, level, message FROM logs WHERE incident_id = ?"
    params: list = [incident_id]
    if args.service:
        sql += " AND service = ?"
        params.append(args.service)
    if args.level:
        sql += " AND level = ?"
        params.append(args.level.value)
    if args.time_range:
        sql += " AND ts >= ? AND ts <= ?"
        params += list(args.time_range)
    if args.pattern:
        sql += " AND message LIKE ? ESCAPE '\\'"
        params.append("%" + escape_like(args.pattern) + "%")
    sql += " ORDER BY line_no ASC LIMIT ?"
    params.append(min(args.limit, MAX_ROWS))
    return [_row(r) for r in conn.execute(sql, params).fetchall()]


def digest_rows(conn: sqlite3.Connection, incident_id: str, n: int = 8) -> list[dict]:
    """Distinct warning/error/fatal lines, most severe first, used for retrieval and the prompt."""
    cur = conn.execute(
        "SELECT id, line_no, ts, service, level, message FROM logs WHERE incident_id = ? "
        "AND level IN ('FATAL','ERROR','WARN') "
        "ORDER BY CASE level WHEN 'FATAL' THEN 0 WHEN 'ERROR' THEN 1 ELSE 2 END, line_no LIMIT 300",
        (incident_id,))
    seen, out = set(), []
    for r in cur.fetchall():
        key = r[5][:50]
        if key in seen:
            continue
        seen.add(key)
        out.append(_row(r))
        if len(out) >= n:
            break
    return sorted(out, key=lambda d: d["line_no"])


def service_summary(conn: sqlite3.Connection, incident_id: str) -> list[dict]:
    cur = conn.execute(
        "SELECT service, COUNT(*), SUM(CASE WHEN level IN ('ERROR','FATAL') THEN 1 ELSE 0 END) FROM logs "
        "WHERE incident_id = ? GROUP BY service ORDER BY 3 DESC, service ASC", (incident_id,))
    return [{"service": s, "total": t, "errors": int(e or 0)} for s, t, e in cur.fetchall()]


def tool_schema() -> dict:
    return {"type": "function", "function": {
        "name": "query_logs",
        "description": "Search this incident's log lines. Returns at most 50 rows in line order with row ids.",
        "parameters": QueryArgs.model_json_schema(),
    }}
