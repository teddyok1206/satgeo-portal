SHELL := /bin/bash
PY_SOURCES := app scripts tests main.py
PREFIX = $(shell conda info --base)/envs/PORTAL
RUFF = "$(PREFIX)/bin/ruff"

.PHONY: check format lint typecheck schemas test build audit

check: build lint typecheck schemas test audit
	./doctor.sh

format:
	$(RUFF) check --fix $(PY_SOURCES)
	$(RUFF) format $(PY_SOURCES)
	cd web && npm run format

lint:
	$(RUFF) check $(PY_SOURCES)
	$(RUFF) format --check $(PY_SOURCES)
	cd web && npm run lint

typecheck:
	$(RUFF) check --select ANN001,ANN201 app main.py
	cd web && npm run typecheck

schemas:
	./portal validate templates/minimal
	./portal validate templates/full
	./portal validate-view views/default.yaml
	./portal validate-publications demo/projects/demo
	./portal validate-services templates/registry

test:
	./portal test
	cd web && npm test

build:
	cd web && npm run build

audit:
	./portal audit --tracked
