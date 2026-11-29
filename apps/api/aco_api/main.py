from __future__ import annotations

from aco.observability import configure_otel_exporter
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from aco_api.config import get_settings
from aco_api.middleware import security_and_rate_limit_middleware
from aco_api.routes import (
    agents,
    analytics,
    api_keys,
    auth,
    evaluations,
    executions,
    memory,
    models,
    operations,
    orchestrators,
    organizations,
    projects,
    sdk,
    tools,
    workflows,
)

settings = get_settings()
if settings.is_production and settings.secret_key == "dev-only-change-me-before-deploying-please":
    raise RuntimeError("SECRET_KEY must be replaced before production startup")
configure_otel_exporter(service_name="aco-api", otlp_endpoint=settings.otel_exporter_otlp_endpoint)

app = FastAPI(
    title="ACO Control Plane API",
    version="0.2.0",
    description="Production-oriented control-plane API for the independent Adaptive Cognitive Orchestration (ACO) runtime.",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key", "X-Organization-Id", "Authorization"],
)


@app.middleware("http")
async def _security_middleware(request, call_next):
    return await security_and_rate_limit_middleware(request, call_next)


for router_module in (
    operations,
    auth,
    organizations,
    projects,
    agents,
    orchestrators,
    workflows,
    executions,
    memory,
    tools,
    models,
    evaluations,
    analytics,
    api_keys,
    sdk,
):
    app.include_router(router_module.router)
