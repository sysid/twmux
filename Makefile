.DEFAULT_GOAL := help
MAKEFLAGS += --no-print-directory

VERSION   = $(shell cat VERSION 2>/dev/null || echo "0.1.0")
pkg_src   = src/twmux
tests_src = tests

# Ordered deliberately: the gate runs BEFORE build, so a failure costs seconds.
.PHONY: all
all: clean lint ty test build  ## test and build (GitHub Actions publishes, see `release`)

################################################################################
# Development \
DEVELOPMENT:  ## ############################################################

.PHONY: install-dep
install-dep:  ## Install dependencies
	uv sync --group dev

################################################################################
# Testing \
TESTING:  ## ############################################################

.PHONY: test
test: test-unit  ## Run tests

.PHONY: test-unit
test-unit:  ## Run all tests (needs tmux)
	uv run pytest

################################################################################
# Code Quality \
QUALITY: ## ############################################################

.PHONY: lint
lint:  ## Check style with ruff
	uv run ruff check $(pkg_src) $(tests_src)
	uv run ruff format --check $(pkg_src) $(tests_src)

.PHONY: lint-fix
lint-fix:  ## Autofix linter findings
	uv run ruff check --fix $(pkg_src) $(tests_src)

.PHONY: format
format:  ## Format code with ruff
	uv run ruff format $(pkg_src) $(tests_src)

.PHONY: ty
ty:  ## Check type hints
	uv run ty check $(pkg_src)

.PHONY: static-analysis
static-analysis: lint-fix format ty  ## Run all static analysis

.PHONY: check
check: lint test  ## Run lint and test

################################################################################
# Building, Deploying \
BUILDING:  ## ############################################################

.PHONY: build
build: clean  ## Build package
	uv build

.PHONY: install
install: uninstall  ## Install via uv tool, pinned to uv.lock
	@# uv tool install ignores uv.lock; constrain it so the tool runs the versions tests ran against.
	@c=$$(mktemp) && uv export --frozen --no-hashes --no-dev --no-emit-project -q -o $$c \
		&& uv tool install -e . -c $$c; rc=$$?; rm -f $$c; exit $$rc
	twmux --install-completion bash

.PHONY: uninstall
uninstall:  ## Uninstall via uv tool
	-uv tool uninstall twmux

.PHONY: bump-major
bump-major:  ## open a release PR for the next major version
	@$(MAKE) release-pr PART=major

.PHONY: bump-minor
bump-minor:  ## open a release PR for the next minor version
	@$(MAKE) release-pr PART=minor

.PHONY: bump-patch
bump-patch:  ## open a release PR for the next patch version
	@$(MAKE) release-pr PART=patch

.PHONY: release-pr
# The PR description is the release notes GitHub would generate now, to show what is about to ship.
# --fill alone leaves it empty, because the bump commit has no body.
release-pr:
	@test -n "$(PART)" || { echo "use make bump-major, bump-minor or bump-patch"; exit 1; }
	@git diff --quiet HEAD || { echo "commit or stash your changes first"; exit 1; }
	git switch main && git pull --ff-only
	git switch -c "release/v$$(uv run bump-my-version show --increment $(PART) new_version)"
	uv run bump-my-version bump --commit --no-tag $(PART)
	git push -u origin HEAD
	notes="$$(gh api "repos/{owner}/{repo}/releases/generate-notes" \
		-f tag_name="v$$(cat VERSION)" -f target_commitish=main --jq .body)" && \
	gh pr create --base main --fill --body "$$notes"

.PHONY: release
# Tag the merge commit of the release PR, not HEAD: another PR may have been merged after the
# bump, and its changes belong in the next release.
# Tag only after a green build: the tag publishes, release.yml runs no tests, and PyPI does not
# accept the same file twice.
release:  ## after the merge: tag the release PR's merge commit, GH Actions publishes
	git switch main && git pull --ff-only
	@v="v$$(cat VERSION)"; \
	sha="$$(gh pr view "release/$$v" --json mergeCommit --jq '.mergeCommit.oid // empty')"; \
	test -n "$$sha" || { echo "release/$$v is not merged"; exit 1; }; \
	conclusion="$$(gh run list --workflow build.yml --commit "$$sha" --event push --limit 1 \
		--json conclusion --jq '.[].conclusion')"; \
	test "$$conclusion" = success || { \
		echo "build on $$sha is not green: $${conclusion:-pending}"; exit 1; }; \
	gh release create "$$v" --target "$$sha" --generate-notes

# Disabled: a manual upload skips the green build check in `make release`. Kept as a fallback in
# case Trusted Publishing is not available.
# .PHONY: publish
# publish:  ## (fallback) manual PyPI upload via twine
# 	uvx twine upload --verbose dist/*

.PHONY: pypi-version
pypi-version:  ## show the latest release on PyPI next to the local version
	@json="$$(curl -fsS --max-time 15 https://pypi.org/pypi/twmux/json)" && \
	printf '%s' "$$json" | jq -r '"PyPI:  \(.info.version)  (uploaded \(.urls[0].upload_time_iso_8601))"' && \
	echo "local: $(VERSION)"

################################################################################
# Daemon (twmux watch) \
DAEMON: ## ############################################################

# All watch-* targets work under both startup modes:
#   * launchd  — when ~/Library/LaunchAgents/$(WATCH_LABEL).plist exists AND
#                the service is currently registered. Native launchctl is used.
#   * fallback — plain `twmux watch …` commands, suitable for tmux `run-shell`
#                or ad-hoc foreground runs.
# Detection happens inside each recipe so a user can install/remove the plist
# without re-editing the Makefile.

WATCH_LABEL  := dev.sysid.twmux-watch
WATCH_DOMAIN := gui/$(shell id -u)
WATCH_PLIST  := $(HOME)/Library/LaunchAgents/$(WATCH_LABEL).plist
WATCH_LOG    := $(HOME)/.cache/twmux/watch.log
WATCH_PID    := $(HOME)/.cache/twmux/watch.pid

.PHONY: watch-start
watch-start:  ## Start watch daemon (launchd if plist installed, else foreground)
	@if [ -f $(WATCH_PLIST) ]; then \
	    echo ">> launchctl bootstrap $(WATCH_DOMAIN) $(WATCH_PLIST)"; \
	    launchctl bootstrap $(WATCH_DOMAIN) $(WATCH_PLIST) 2>&1 || \
	      echo "  (already loaded — use 'make watch-restart' to pick up changes)"; \
	  else \
	    echo ">> twmux watch daemon --ensure-running &"; \
	    twmux watch daemon --ensure-running >/dev/null 2>&1 & \
	  fi

.PHONY: watch-stop
watch-stop:  ## Stop watch daemon (launchctl bootout under launchd, else SIGTERM)
	@if [ -f $(WATCH_PLIST) ] && launchctl print $(WATCH_DOMAIN)/$(WATCH_LABEL) >/dev/null 2>&1; then \
	    echo ">> launchctl bootout $(WATCH_DOMAIN)/$(WATCH_LABEL)"; \
	    launchctl bootout $(WATCH_DOMAIN)/$(WATCH_LABEL); \
	  else \
	    echo ">> twmux watch stop"; \
	    twmux watch stop; \
	  fi

.PHONY: watch-restart
watch-restart:  ## Restart watch daemon (fast — picks up source edits)
	@if [ -f $(WATCH_PLIST) ] && launchctl print $(WATCH_DOMAIN)/$(WATCH_LABEL) >/dev/null 2>&1; then \
	    echo ">> launchctl kickstart -k $(WATCH_DOMAIN)/$(WATCH_LABEL)"; \
	    launchctl kickstart -k $(WATCH_DOMAIN)/$(WATCH_LABEL); \
	  else \
	    echo ">> twmux watch stop && twmux watch daemon --ensure-running &"; \
	    twmux watch stop >/dev/null 2>&1 || true; \
	    twmux watch daemon --ensure-running >/dev/null 2>&1 & \
	  fi

.PHONY: watch-status
watch-status:  ## Show whether the daemon is running (process, launchd, pid file)
	@echo "[process]"
	@pgrep -lf 'twmux watch daemon' | sed 's/^/  /' || echo "  no process"
	@echo "[launchd]"
	@launchctl list 2>/dev/null | grep $(WATCH_LABEL) | sed 's/^/  /' || echo "  not registered"
	@echo "[pid file]"
	@if [ -f $(WATCH_PID) ]; then echo "  $(WATCH_PID): $$(cat $(WATCH_PID))"; else echo "  none"; fi
	@echo "[tsv]"
	@if [ -f $(HOME)/.cache/twmux/agents.tsv ]; then \
	    echo "  rows: $$(wc -l < $(HOME)/.cache/twmux/agents.tsv | tr -d ' ')"; \
	  else echo "  none"; fi

.PHONY: watch-logs
watch-logs:  ## Tail the daemon log (Ctrl-C to exit)
	@tail -F $(WATCH_LOG)

################################################################################
# Clean \
CLEAN:  ## ############################################################

.PHONY: clean
clean: clean-build clean-pyc  ## Remove all build artifacts

.PHONY: clean-build
clean-build:  ## Remove build artifacts
	rm -rf build/ dist/ .eggs/
	find . \( -path ./env -o -path ./venv -o -path ./.env -o -path ./.venv \) -prune -o -name '*.egg-info' -exec rm -rf {} +

.PHONY: clean-pyc
clean-pyc:  ## Remove Python file artifacts
	rm -rf .pytest_cache .ruff_cache .coverage
	find . -name '*.pyc' -exec rm -f {} +
	find . -name '__pycache__' -exec rm -rf {} +

################################################################################
# Help \
HELP:  ## ############################################################

define PRINT_HELP_PYSCRIPT
import re, sys
for line in sys.stdin:
	match = re.match(r'^([a-zA-Z0-9_-]+):.*?## (.*)$$', line)
	if match:
		target, help = match.groups()
		print("\033[36m%-20s\033[0m %s" % (target, help))
endef
export PRINT_HELP_PYSCRIPT

.PHONY: help
help:
	@python -c "$$PRINT_HELP_PYSCRIPT" < $(MAKEFILE_LIST)
