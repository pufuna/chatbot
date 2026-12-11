PY ?= python3

.PHONY: setup test lint run-sim validate web

setup:
	$(PY) -m pip install -e ".[dev]"

test:
	$(PY) -m pytest -q

lint:
	ruff check app tests tools
	mypy app

validate:
	$(PY) -m tools.validate

run-sim:
	$(PY) -m app.sim.console --demo

web:
	$(PY) -m tools.build_web
