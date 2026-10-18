.PHONY: install test lint format typecheck check

install:
	pip install -e ".[dev]"

test:
	python -m pytest -q

lint:
	ruff check .

format:
	ruff format . && ruff check --fix .

typecheck:
	mypy specpilot

check: lint typecheck test

.PHONY: browsers

browsers:
	playwright install chromium

.PHONY: serve web-install web-build web-dev

serve:
	specpilot serve

web-install:
	cd web && npm ci

web-build:
	cd web && npm run build

web-dev:
	cd web && npm run dev
