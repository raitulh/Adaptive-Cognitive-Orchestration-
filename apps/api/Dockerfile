FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

RUN groupadd -r aco && useradd -r -g aco -d /app -s /sbin/nologin aco

COPY packages/aco-core /app/packages/aco-core
COPY packages/aco-sdk /app/packages/aco-sdk
COPY packages/aco-cli /app/packages/aco-cli
COPY packages/aco-integrations /app/packages/aco-integrations
COPY packages/aco-types /app/packages/aco-types

RUN pip install --no-cache-dir -e /app/packages/aco-core \
    && pip install --no-cache-dir --no-deps -e /app/packages/aco-sdk -e /app/packages/aco-cli -e /app/packages/aco-integrations -e /app/packages/aco-types

COPY apps/api /app/apps/api
COPY apps/worker /app/apps/worker
COPY apps/scheduler /app/apps/scheduler
COPY database /app/database
COPY alembic.ini /app/alembic.ini

RUN pip install --no-cache-dir -r /app/apps/api/requirements.txt \
    && mkdir -p /app/.aco_artifacts \
    && chown -R aco:aco /app

ENV PYTHONPATH=/app/apps/api:/app/apps/worker:/app/apps/scheduler:/app/packages/aco-core/src:/app/packages/aco-sdk/src
USER aco
EXPOSE 8000
CMD ["uvicorn", "aco_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
