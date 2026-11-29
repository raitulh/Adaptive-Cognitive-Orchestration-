FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY packages/aco-core /app/packages/aco-core
RUN pip install --no-cache-dir -e /app/packages/aco-core
COPY apps/api /app/apps/api
COPY apps/worker /app/apps/worker
COPY apps/scheduler /app/apps/scheduler
COPY database /app/database
COPY alembic.ini /app/alembic.ini
RUN pip install --no-cache-dir -r /app/apps/api/requirements.txt
ENV PYTHONPATH=/app/apps/api:/app/apps/worker:/app/apps/scheduler:/app/packages/aco-core/src
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn aco_api.main:app --host 0.0.0.0 --port 8000"]
