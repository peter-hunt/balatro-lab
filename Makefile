# Common tasks. Uses the normal Python (no virtual environment).
PY ?= python3

.PHONY: install run sim start test lint typecheck validate check clean

# ARGS passes arguments to the balatro command, for example: make run ARGS="replay script.txt"
ARGS ?=

install:
	$(PY) -m pip install -e . pytest ruff mypy types-PyYAML

# Run the game (the REPL with no ARGS). Imports from src/, so it works without installing.
run:
	PYTHONPATH=src $(PY) -m balatro $(ARGS)

# Install, then run.
start: install
	$(PY) -m balatro $(ARGS)

test:
	$(PY) -m pytest

lint:
	$(PY) -m ruff check src tests

typecheck:
	$(PY) -m mypy

# The ML side: batch runs with simple policies, for example: make sim ARGS="--seeds 10"
sim:
	PYTHONPATH=src $(PY) -m balatro.rl sim $(ARGS)

validate:
	$(PY) -m balatro validate-content

check: lint typecheck test validate

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache .mypy_cache
