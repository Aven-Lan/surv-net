PY ?= .venv/bin/python
NODE ?= node

.PHONY: check check-all py-check js-check shell-check test test-fast smoke run

py-check:
	$(PY) -m py_compile app/*.py world/worldgen.py devices/bridge.py scripts/*.py

js-check:
	@for f in app/static/js/*.js; do $(NODE) --check "$$f"; done
	@echo "js syntax ok"

shell-check:
	bash -n web.sh world.sh scripts/*.sh
	@echo "shell syntax ok"

test-fast:
	$(PY) -m unittest tests.test_history_store tests.test_runtime_rules tests.test_runtime_safety tests.test_route_rules -v

test:
	$(PY) -m unittest discover -s tests -v

smoke:
	$(PY) scripts/smoke_test.py

check: py-check js-check shell-check test-fast

check-all: check test smoke

run:
	bash web.sh
