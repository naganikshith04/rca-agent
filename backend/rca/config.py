"""Central configuration: model tags, seed, limits and paths."""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

SEED = 7
DEFAULT_MODEL = "qwen2.5:7b"
LARGE_MODEL = "qwen2.5:14b"
EMBED_MODEL = "nomic-embed-text"
DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"
TEMPERATURE = 0.0
TOP_K = 6
MAX_STEPS = 5


def repo_root() -> Path:
    env = os.environ.get("RCA_ROOT")
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parents[2]


def normalize_host(host: str) -> str:
    host = host.strip()
    if "://" not in host:
        host = "http://" + host
    return host.rstrip("/")


@dataclass(frozen=True)
class Settings:
    root: Path
    ollama_host: str = DEFAULT_OLLAMA_HOST
    model: str = DEFAULT_MODEL
    model_large: str = LARGE_MODEL
    embed_model: str = EMBED_MODEL
    seed: int = SEED
    temperature: float = TEMPERATURE
    top_k: int = TOP_K
    max_steps: int = MAX_STEPS
    low_evidence: float = 0.5
    analyze_timeout: float = 60.0
    max_input_bytes: int = 200_000
    work_dir: Path | None = None  # redirects every generated artefact (used by tests)

    # inputs (always inside the repo)
    @property
    def data_dir(self) -> Path:
        return self.root / "data"

    @property
    def runbook_dir(self) -> Path:
        return self.data_dir / "runbooks"

    @property
    def taxonomy_path(self) -> Path:
        return self.data_dir / "taxonomy.yaml"

    @property
    def incidents_path(self) -> Path:
        return self.data_dir / "incidents.yaml"

    @property
    def split_path(self) -> Path:
        return self.data_dir / "split.json"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw" / "loghub"

    @property
    def noise_path(self) -> Path:
        return self.data_dir / "noise" / "hdfs.jsonl"

    # outputs
    def _out(self, *parts: str) -> Path:
        base = self.work_dir if self.work_dir is not None else self.root
        return base.joinpath(*parts)

    @property
    def generated_dir(self) -> Path:
        return self._out("data", "generated")

    @property
    def index_dir(self) -> Path:
        return self._out("data", "index")

    @property
    def logs_db(self) -> Path:
        return self._out("data", "index", "logs.db")

    @property
    def eval_dir(self) -> Path:
        return self._out("eval")

    @property
    def results_dir(self) -> Path:
        return self.eval_dir / "results"

    @property
    def cache_dir(self) -> Path:
        return self.eval_dir / "cache"

    @property
    def calibrator_path(self) -> Path:
        return self.eval_dir / "calibrator.json"

    @property
    def report_path(self) -> Path:
        return self.eval_dir / "REPORT.md"


def load_settings(root: Path | None = None, **overrides) -> Settings:
    s = Settings(
        root=Path(root).resolve() if root else repo_root(),
        ollama_host=normalize_host(os.environ.get("OLLAMA_HOST", DEFAULT_OLLAMA_HOST)),
        model=os.environ.get("RCA_MODEL", DEFAULT_MODEL),
        model_large=os.environ.get("RCA_MODEL_LARGE", LARGE_MODEL),
        embed_model=os.environ.get("RCA_EMBED_MODEL", EMBED_MODEL),
        low_evidence=float(os.environ.get("RCA_LOW_EVIDENCE", "0.5")),
    )
    return replace(s, **overrides) if overrides else s
