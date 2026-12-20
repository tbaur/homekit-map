# The tool needs nothing from PyPI: bin/homekit-map runs it from src/ with the
# standard library. .venv holds only the development tools, installed from
# requirements-dev.txt, which pins every package to one version with its
# hashes. .venv is gitignored. Run `make help` to list targets.

ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
# make splits paths at spaces. In a checkout whose path has a space, the
# targets would not match and `make clean` could delete the wrong folder.
ifneq ($(words $(MAKEFILE_LIST) $(ROOT)),2)
$(error The path to this checkout has a space in it, which make cannot handle. Move the checkout to a path without spaces)
endif
VENV := $(ROOT)/.venv
PYTHON := $(VENV)/bin/python
# Written once the pinned tools are installed, so a changed lock rebuilds .venv.
DEV_STAMP := $(VENV)/.dev-tools
# The Python that runs the tool and builds .venv: 3.11 or newer.
PYTHON3 ?= python3

.DEFAULT_GOAL := install

.PHONY: help install dev lock test lint typecheck audit check clean

help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-9s %s\n", $$1, $$2}'

install: ## Check that python3 can run the tool. Downloads nothing.
	@$(PYTHON3) -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "homekit-map needs Python 3.11 or newer; $(PYTHON3) is " + sys.version.split()[0])'
	@echo "Ready. Run bin/homekit-map."

dev: $(DEV_STAMP) ## Build .venv with the pinned development tools

# A fresh .venv each time, so a package dropped from the lock leaves too.
# --require-hashes refuses any file that does not match the lock, and any
# dependency the lock does not list. --only-binary refuses to build a package
# from source, which would fetch build tools that the lock does not pin.
$(DEV_STAMP): $(ROOT)/requirements-dev.txt
	rm -rf "$(VENV)"
	$(PYTHON3) -m venv "$(VENV)"
	"$(PYTHON)" -m pip install --quiet --disable-pip-version-check --require-hashes --only-binary=:all: \
		-r "$(ROOT)/requirements-dev.txt"
	@touch "$@"

# Each package moves to its newest release that is at least 3 days old, the
# same wait Dependabot uses, so a bad release has time to be pulled first.
lock: dev ## Re-pin requirements-dev.txt to the newest releases at least 3 days old
	cd "$(ROOT)" && "$(VENV)/bin/pip-compile" --quiet --upgrade --generate-hashes --allow-unsafe --strip-extras \
		--no-emit-index-url --pip-args '--uploaded-prior-to=P3D' \
		--output-file requirements-dev.txt requirements-dev.in
	@$(MAKE) --no-print-directory dev

test: dev ## pytest with the coverage gate in pyproject.toml
	cd "$(ROOT)" && "$(PYTHON)" -m pytest --cov --cov-report=term

lint: dev ## Ruff
	cd "$(ROOT)" && "$(VENV)/bin/ruff" check src tests

typecheck: dev ## mypy in strict mode
	cd "$(ROOT)" && "$(PYTHON)" -m mypy

audit: dev ## pip-audit the pinned development tools
	"$(VENV)/bin/pip-audit" --progress-spinner off --strict --require-hashes --disable-pip -r "$(ROOT)/requirements-dev.txt"

check: lint typecheck test ## Everything CI runs except the audit

clean: ## Remove .venv, build output, and caches
	rm -rf "$(VENV)" "$(ROOT)/build" "$(ROOT)/dist" "$(ROOT)"/src/*.egg-info "$(ROOT)"/*.egg-info
	rm -rf "$(ROOT)/.pytest_cache" "$(ROOT)/.ruff_cache" "$(ROOT)/.mypy_cache" "$(ROOT)/.coverage"
