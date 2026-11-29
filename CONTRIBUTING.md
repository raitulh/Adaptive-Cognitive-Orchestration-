# Contributing to ACO

1. Fork the repository and create a branch from `main`.
2. Install core and API dependencies:
   ```bash
   python -m pip install -e packages/aco-core
   python -m pip install -r apps/api/requirements.txt pytest pytest-asyncio ruff mypy
   ```
3. Run code quality and test gates before opening a PR:
   ```bash
   ruff check packages/aco-core/src apps/api apps/worker apps/scheduler tests
   mypy packages/aco-core/src
   pytest -v
   cd apps/web && npm run typecheck && npm run lint && npm run build
   ```
4. Never commit real API credentials, `.env` files, or unverified benchmark claims.
