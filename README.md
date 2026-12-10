# rca-agent

An agent that reads incident logs and runbooks, then returns a root cause, a fix and a confidence you can check. It runs entirely on your machine with Ollama, SQLite, FAISS and FastAPI, and has a Next.js page that shows the evidence trail next to a reliability diagram.

Built with AI assistance.

> Screenshots are not committed yet: they have to be taken from a running UI (`make dev`), and this repository was assembled without being able to run it. The first thing to add after your first real run is a screenshot of the verdict card and the reliability diagram.

## What it does

1. **Retrieves** runbook chunks (split by Markdown heading) with `nomic-embed-text` embeddings and a FAISS inner-product index (numpy cosine fallback).
2. **Investigates** with a safe `query_logs` tool (read-only SQLite, parameterised SQL, 50-row cap) for at most 5 steps. If the model emits no valid tool call, a fixed plan queries error-level logs per service.
3. **Answers** as validated JSON (`Answer`: cause from a fixed taxonomy, explanation, fix, stated confidence, cited evidence). Invalid JSON gets one repair retry and is counted.
4. **Verifies** every cited quote verbatim against its runbook chunk or log row. No LLM judge.
5. **Decomposes confidence** into stated `model_conf`, retrieval `evidence_score`, verified `citation_rate` and (in eval) seed `agreement`. A numpy-only logistic calibrator fitted on the dev split turns these into `final_conf`. Below the abstain threshold the answer is returned as `unresolved`.
6. **Measures itself**: ECE, Brier score, reliability tables and bootstrap CIs, with baselines.

## Quickstart

Requires Python 3.10+ (3.12 recommended), Node 20+ and [Ollama](https://ollama.com).

```bash
ollama pull qwen2.5:7b          # generation (qwen2.5:14b is optional)
ollama pull nomic-embed-text    # embeddings
make setup                      # pip install, build the dataset, npm install
make check                      # prints vector backend (faiss or numpy), Ollama status and model tags
make ingest                     # builds the runbook index and the log database
make api                        # FastAPI on 127.0.0.1:8000
make web                        # Next.js on http://localhost:3000 (second terminal)
make test                       # offline test suite, no Ollama needed
make eval                       # real evaluation, writes eval/results and eval/REPORT.md
```

Without `make`: run the same commands with `python -m rca.data.build`, `python -m rca.ingest`, `python -m rca.api`, `python -m rca.eval --split test --model qwen2.5:7b --runs 3` and `python -m pytest`.

Configuration is through environment variables listed in `.env.example` (`OLLAMA_HOST`, `RCA_MODEL`, `RCA_EMBED_MODEL`, ...). Defaults: seed 7, temperature 0, 5 agent steps, `top_k` 6.

Optional real log noise: `make fetch-noise` downloads the Loghub HDFS sample (see Licenses), then `make data` rebuilds the incidents.

## Architecture

```mermaid
flowchart LR
  UI[Next.js UI] -->|POST /analyze| API[FastAPI]
  API --> AG[Agent loop]
  AG -->|top-k chunks| RET[Retriever: FAISS or numpy]
  RET --> RB[(runbook chunks, SQLite)]
  AG -->|query_logs, read-only| LOGS[(log rows, SQLite)]
  AG -->|chat + JSON schema| LLM[Ollama, cached in SQLite]
  AG --> VER[Verbatim citation verifier]
  VER --> CAL[Platt calibrator + abstain threshold]
  CAL --> API
  EVAL[rca.eval] --> AG
  EVAL --> RES[eval/results + REPORT.md]
  RES -->|GET /calibration| UI
```

| path | role |
|---|---|
| `backend/rca/` | package: `agent`, `logdb`, `index`, `verify`, `calibration`, `pipeline`, `eval`, `report`, `api`, `data/` |
| `data/` | taxonomy, 16 runbooks, 30 incident specs, split (see `data/README.md`) |
| `web/` | Next.js UI (plain JSX, system fonts, no external requests) |
| `tests/` | pytest suite (offline) and the opt-in live smoke test |

## Confidence decomposition

The source article ([Building a Root Cause Analysis Agent with RAG](https://dev.to/technobonal/building-a-root-cause-analysis-agent-with-rag-and-the-first-thing-that-broke-2k2)) shows an LLM's stated confidence next to a retrieval score. This project goes further:

| signal | meaning |
|---|---|
| `model_conf` | probability the model states for its own answer |
| `evidence_score` | max cosine similarity of the cited (else retrieved) runbook chunks |
| `citation_rate` | share of cited quotes that appear verbatim in their source |
| `agreement` | share of 3 seeded runs giving the same cause (eval only; unavailable online) |
| `final_conf` | logistic calibrator over the first three, fitted on the 10 dev incidents only |

The calibrated number is then compared with measured accuracy on the held-out split (ECE, Brier, reliability bins with counts). Log-line relevance in the evidence rail is a severity weight (FATAL 0.95, ERROR 0.85, WARN 0.55, INFO 0.3), not a learned score.

## Beyond the original

**What the source does:** a RAG agent over incident logs and runbooks that returns a cause, fix and two side-by-side confidence numbers. It names the missing citation check as the thing that broke.

**What this adds:**

- Quotes are verified verbatim against the cited chunk or log row; unverified claims are flagged in the API and the UI, and an answer with zero verified citations is marked unsupported.
- Confidence is calibrated and then checked against held-out accuracy with ECE, Brier and bootstrap CIs, reported for stated and calibrated confidence side by side.
- Abstention is a measured behaviour: the threshold is fitted on dev data and reported with precision and recall.
- Deliberately hard scenarios: near-duplicate runbooks, a stale runbook, cascades where the loudest error is downstream, missing runbooks, noisy and truncated logs.
- A reproducible harness with baselines (no-RAG, BM25, majority), Recall@k and MRR, JSON validity before and after repair, and an LLM response cache for offline replay.
- A safe tool layer: read-only parameterised SQL, row and character caps, delimited untrusted data blocks.
- A UI where trust is the subject: evidence threads sag when support is weak, and a draggable confidence needle re-buckets the evaluated answers live.

## Evaluation

Method: 30 hand-authored incidents, split into 10 dev (prompt tuning, calibrator and threshold fit) and 20 test (reporting only). Each incident is run with 3 seeds. Reported: top-1 accuracy by exact cause id (`unknown` is correct for no-runbook incidents), fix correctness (cited runbook equals gold runbook), Recall@1/3/5 and MRR of the gold runbook, JSON validity before and after repair, abstention precision and recall, verified citation rate, ECE (5 equal-width bins), Brier score and reliability tables with bootstrap 95% CIs (1000 resamples, seed 7), and run-to-run variance. Baselines: no-RAG LLM, BM25 top-runbook cause (no LLM), majority class.

**No results have been produced yet.** They are added after the first real run; nothing below is hand-typed. To reproduce:

```bash
make eval
```

(`python -m rca.eval --split test --model qwen2.5:7b --runs 3`, then `python -m rca.report --readme` refreshes this table.) `python -m rca.eval --replay-only` rebuilds the report offline from the committed response cache; live Ollama runs happen locally because CI cannot run the model.

<!-- EVAL_TABLE_START -->
_No evaluation results have been produced yet. Run `make eval` with Ollama running._
<!-- EVAL_TABLE_END -->

Noise mode used by reported numbers: recorded in each report (`noise mode` line) and in `data/generated/MANIFEST.json`.

## Limitations

- The incidents are hand-authored synthetic scenarios and are easier than real production incidents.
- Only 30 incidents (20 for testing) means wide confidence intervals and a noisy ECE. A percentile bootstrap of ECE can sit away from the point estimate at this size.
- The calibrator is fitted on only 10 dev incidents (30 records over 3 seeds, which are not independent). With one class in the dev data it falls back to a binned mapping.
- Small local models are non-deterministic across hardware and sometimes wrong, even at temperature 0 with a fixed seed.
- Loghub provides only background noise, and only when the cache is present (the mode is recorded in every report); with the cache absent a seeded template generator is used.
- Results belong to the pinned model tags (`qwen2.5:7b`, optionally `qwen2.5:14b`, `nomic-embed-text`) and the pinned dependency versions.
- There is no live observability integration; logs are seeded or pasted.
- This is a decision aid, not an autonomous fixer: it never executes anything it proposes.
- The npm and PyPI versions are pinned as listed in the build plan; `npm view` was not run, and no `package-lock.json` is committed, so CI uses `npm install`.
- The replay cache and the evaluation results are not committed yet, because they require a real Ollama run.

## Security

- Retrieved chunks and log rows are wrapped in `<<<DATA ...>>>` blocks (delimiter-like text inside them is neutralised) and the system prompt says they are untrusted. Model output is parsed as JSON and never executed or placed in SQL.
- `query_logs` validates arguments with Pydantic, uses parameterised SQL, escapes LIKE wildcards, opens SQLite with `mode=ro`, and caps rows (50) and characters per line (300).
- The API binds to 127.0.0.1, allows CORS only from `http://localhost:3000`, caps pasted logs at 200 KB and the request at 60 s.
- Limits: prompt-injection mitigation is best-effort. A model can still be swayed by text in a log line; the verbatim citation check and the visible evidence trail exist so that a human can catch that.

## Licenses

Code: MIT (see `LICENSE`). Loghub (https://github.com/logpai/loghub) is used only as optional background noise; it has anomaly labels but no root-cause labels. Cite Zhu et al., ISSRE 2023, and check the Loghub repository for its current licence terms. The data is downloaded by you into git-ignored folders and is not redistributed here.

## Extending the data

See `data/README.md`: add a runbook, a taxonomy id, scenarios and a split entry, then run `make data` and `make ingest`.
