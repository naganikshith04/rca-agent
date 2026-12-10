PY ?= python
MODEL ?= qwen2.5:7b

.PHONY: setup check test ingest eval replay report dev api web fetch-noise data

setup:
	$(PY) -m pip install -r requirements.txt
	$(PY) -m pip install --no-deps -e .
	$(PY) -m rca.data.build
	cd web && npm install

check:
	$(PY) scripts/check_env.py

data:
	$(PY) -m rca.data.build

fetch-noise:
	$(PY) scripts/fetch_loghub.py

ingest:
	$(PY) -m rca.ingest

test:
	$(PY) -m pytest

eval:
	$(PY) -m rca.eval --split test --model $(MODEL) --runs 3
	$(PY) -m rca.report --readme

replay:
	$(PY) -m rca.eval --replay-only --split test --model $(MODEL) --runs 3

report:
	$(PY) -m rca.report

api:
	$(PY) -m rca.api

web:
	cd web && npm run dev

dev:
	$(PY) -m rca.api & cd web && npm run dev
