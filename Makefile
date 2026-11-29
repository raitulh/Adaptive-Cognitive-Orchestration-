.PHONY: install dev-api dev-web worker scheduler seed benchmark test lint typecheck migrate

install:
	python -m pip install -e packages/aco-core
	python -m pip install -r apps/api/requirements.txt

migrate:
	PYTHONPATH=apps/api:packages/aco-core/src alembic upgrade head

seed:
	PYTHONPATH=apps/api:packages/aco-core/src python scripts/seed.py

benchmark:
	PYTHONPATH=packages/aco-core/src python scripts/run_benchmarks.py

dev-api:
	PYTHONPATH=apps/api:packages/aco-core/src uvicorn aco_api.main:app --reload --host 0.0.0.0 --port 8000

worker:
	PYTHONPATH=apps/api:apps/worker:packages/aco-core/src python -m aco_worker.main

scheduler:
	PYTHONPATH=apps/api:apps/scheduler:packages/aco-core/src python -m aco_scheduler.main

dev-web:
	cd apps/web && npm run dev

test:
	pytest -v

lint:
	ruff check packages/aco-core/src apps/api apps/worker apps/scheduler tests

typecheck:
	mypy packages/aco-core/src
	cd apps/web && npm run typecheck
