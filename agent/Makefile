.PHONY: install test lint format typecheck check

install:
	pip install -e ".[dev]"

test:
	python -m pytest -q

lint:
	ruff check . ../evals

format:
	ruff format . ../evals && ruff check --fix . ../evals

typecheck:
	mypy specpilot ../evals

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

.PHONY: setup audit docker-build docker-run

setup:
	./scripts/setup.sh

# make audit URL=https://your-demobank-url
audit:
	./scripts/run_demobank.sh $(URL)

docker-build:
	docker build -t specpilot .

docker-run:
	docker run --rm -p 8000:8000 --env-file .env -v specpilot-data:/data specpilot
