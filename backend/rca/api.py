"""FastAPI service. Sync endpoints run in the threadpool; binds to 127.0.0.1."""
from __future__ import annotations

import json
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator

from .agent import AgentTimeout
from .config import Settings, load_settings
from .data.load import load_incidents, load_split
from .index import ManifestMismatch, Retriever, corpus_hash, read_manifest
from .llm import LLMUnavailable
from .logdb import build_log_db
from .models import AnalysisResult
from .pasted import parse_pasted_logs
from .pipeline import analyze_incident, load_calibrator

ALLOWED_ORIGIN = "http://localhost:3000"


class AnalyzeRequest(BaseModel):
    incident_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_\-]{1,64}$")
    logs: str | None = None

    @model_validator(mode="after")
    def _one_of(self):
        if (self.incident_id is None) == (self.logs is None):
            raise ValueError("provide exactly one of incident_id or logs")
        return self


class Context:
    def __init__(self, settings: Settings, llm, embedder):
        self.settings, self._llm, self._embedder, self._retriever = settings, llm, embedder, None

    @property
    def llm(self):
        if self._llm is None:
            from .llm import OllamaLLM

            self._llm = OllamaLLM(self.settings.ollama_host)
        return self._llm

    def retriever(self) -> Retriever:
        if self._retriever is None:
            if self._embedder is None:
                from .llm import CachedEmbedder, OllamaEmbedder

                s = self.settings
                self._embedder = CachedEmbedder(OllamaEmbedder(s.ollama_host, s.embed_model), s.embed_model,
                                                s.cache_dir / "embeddings.sqlite")
            s = self.settings
            self._retriever = Retriever.from_dir(s.index_dir, self._embedder, s.embed_model,
                                                 corpus_hash(s.runbook_dir))
        return self._retriever


def pick_results(settings: Settings) -> dict | None:
    env = os.environ.get("RCA_RESULTS_FILE")
    if env and Path(env).exists():
        return json.loads(Path(env).read_text(encoding="utf-8"))
    files = sorted(settings.results_dir.glob("*.json"), key=lambda p: (p.stem != settings.model.replace(":", "_"),
                                                                       -p.stat().st_mtime))
    return json.loads(files[0].read_text(encoding="utf-8")) if files else None


def create_app(settings: Settings | None = None, llm=None, embedder=None) -> FastAPI:
    settings = settings or load_settings()
    ctx = Context(settings, llm, embedder)
    pool = ThreadPoolExecutor(max_workers=4)
    app = FastAPI(title="rca-agent", version="0.1.0")
    app.add_middleware(CORSMiddleware, allow_origins=[ALLOWED_ORIGIN], allow_methods=["GET", "POST"],
                       allow_headers=["Content-Type"])

    @app.exception_handler(LLMUnavailable)
    async def _down(_req, exc):
        return JSONResponse(status_code=503, content={"detail": str(exc), "code": "ollama_unavailable"})

    @app.exception_handler(ManifestMismatch)
    async def _index(_req, exc):
        return JSONResponse(status_code=503, content={"detail": str(exc), "code": "index_unavailable"})

    @app.exception_handler(AgentTimeout)
    async def _timeout(_req, exc):
        return JSONResponse(status_code=504, content={"detail": str(exc), "code": "timeout"})

    @app.get("/health")
    def health():
        h = ctx.llm.health()
        m = read_manifest(settings.index_dir)
        return {"status": "ok", "ollama": h,
                "index": {"ready": m is not None, "chunks": (m or {}).get("count", 0),
                          "embed_model": (m or {}).get("embed_model")}}

    @app.get("/incidents")
    def incidents():
        split = load_split(settings)
        where = {i: "dev" for i in split["dev"]} | {i: "test" for i in split["test"]}
        return [{"id": s["id"], "difficulty": s["difficulty"], "split": where.get(s["id"])}
                for s in load_incidents(settings)]

    @app.get("/calibration")
    def calibration():
        res = pick_results(settings)
        if res is None:
            raise HTTPException(404, "No evaluation results yet. Run `python -m rca.eval`.")
        name = "test" if res.get("test") else "dev"
        sec = res[name]
        return {"model": res["meta"]["model"], "split": name, "meta": res["meta"],
                "threshold": res["calibrator"]["threshold"], "n_incidents": sec["n_incidents"],
                "n_records": sec["n_records"], "series": sec["calibration"]}

    def _run(incident_id: str, db_path, deadline: float) -> AnalysisResult:
        return analyze_incident(incident_id=incident_id, db_path=db_path, llm=ctx.llm, retriever=ctx.retriever(),
                                settings=settings, calibrator=load_calibrator(settings), deadline=deadline)

    @app.post("/analyze", response_model=AnalysisResult)
    def analyze(req: AnalyzeRequest):
        deadline = time.monotonic() + settings.analyze_timeout
        tmp = None
        if req.logs is not None:
            if len(req.logs.encode("utf-8")) > settings.max_input_bytes:
                raise HTTPException(413, f"logs exceed {settings.max_input_bytes} bytes")
            rows = parse_pasted_logs(req.logs)
            if not rows:
                raise HTTPException(422, "no log lines found in input")
            tmp = tempfile.TemporaryDirectory()
            db_path = Path(tmp.name) / "pasted.db"
            build_log_db(db_path, {"pasted": rows})
            incident_id = "pasted"
        else:
            if req.incident_id not in {s["id"] for s in load_incidents(settings)}:
                raise HTTPException(404, f"unknown incident '{req.incident_id}'")
            incident_id, db_path = req.incident_id, settings.logs_db
            if not Path(db_path).exists():
                raise ManifestMismatch("Log database missing. Run `python -m rca.ingest` first.")
        try:
            fut = pool.submit(_run, incident_id, db_path, deadline)
            try:
                return fut.result(timeout=settings.analyze_timeout)
            except FutureTimeout:
                raise HTTPException(504, "analysis timed out") from None
        finally:
            if tmp is not None:
                tmp.cleanup()

    return app


app = create_app()


def main() -> None:
    import uvicorn

    uvicorn.run("rca.api:app", host="127.0.0.1", port=int(os.environ.get("RCA_API_PORT", "8000")))


if __name__ == "__main__":
    main()
