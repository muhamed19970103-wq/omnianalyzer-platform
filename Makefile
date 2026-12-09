.PHONY: install lint types test cov schemas verify clean

PY ?= python

install:
	$(PY) -m pip install -e ".[dev]"

lint:
	$(PY) -m ruff check src tests scripts
	$(PY) -m ruff format --check src tests scripts

types:
	$(PY) -m mypy

test:
	$(PY) -m pytest -q

cov:
	$(PY) -m pytest -q --cov=omni --cov-report=term-missing

schemas:
	$(PY) -m omni.schema_export

verify: lint types schemas test

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov dist build
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
