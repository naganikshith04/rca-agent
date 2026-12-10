"""Pydantic models shared by the agent, verifier, API and eval."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CAUSE_IDS = (
    "db_pool_exhausted",
    "disk_full",
    "inode_exhaustion",
    "bad_deploy_config",
    "dns_failure",
    "memory_leak_oom",
    "cert_expired",
    "upstream_timeout_cascade",
    "cache_stampede",
    "thread_deadlock",
    "queue_backlog",
    "unknown",
)
RootCause = Literal[CAUSE_IDS]  # type: ignore[valid-type]


class Evidence(BaseModel):
    kind: Literal["runbook", "log"]
    ref: str = Field(max_length=64, description="runbook chunk id, or log row_id")
    quote: str = Field(max_length=400, description="text copied verbatim from the cited source")


class Answer(BaseModel):
    root_cause_id: RootCause
    explanation: str = Field(max_length=1200)
    fix: str = Field(max_length=1200)
    model_conf: float = Field(ge=0.0, le=1.0)
    evidence: list[Evidence] = Field(default_factory=list, max_length=8)
    abstain: bool = False


class CheckedEvidence(Evidence):
    verified: bool
    reason: str
    source: str = ""
    relevance: float = 0.0
    source_text: str = ""
    span: list[int] | None = None


class Signals(BaseModel):
    model_conf: float
    evidence_score: float
    citation_rate: float
    agreement: float | None = None
    final_conf: float


class AnalysisResult(BaseModel):
    incident_id: str
    root_cause_id: str
    explanation: str
    fix: str
    abstain: bool
    label: Literal["resolved", "unresolved"]
    failure_reason: str | None = None
    json_status: Literal["valid", "repaired", "failed"]
    evidence: list[CheckedEvidence]
    trace: list[dict]
    signals: Signals
    unsupported: bool
    warning: str | None = None
    threshold: float | None = None
    calibrated: bool = False
