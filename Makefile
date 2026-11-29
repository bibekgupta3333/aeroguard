PY := .venv/bin/python

.PHONY: install data lint format test check

install:            ## create venv + dev deps + prettier
	python3 -m venv .venv && $(PY) -m pip install -q -r requirements-dev.txt && npm install --silent

data:               ## download + process datasets
	scripts/download_data.sh && $(PY) -I scripts/prepare_data.py

lint:               ## ruff + black --check + prettier --check
	$(PY) -m ruff check . && $(PY) -m black --check . && npx prettier --check .

format:             ## auto-fix: ruff --fix, black, prettier --write
	$(PY) -m ruff check --fix . && $(PY) -m black . && npx prettier --write .

test:
	$(PY) -m pytest -q

check: lint test    ## everything CI runs (minus the PR-body gate)
