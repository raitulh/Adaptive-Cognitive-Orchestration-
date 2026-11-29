# Production deployment checklist

## Before deploying

- Generate a unique, high-entropy `SECRET_KEY`.
- Set `APP_ENV=production` and `REQUIRE_EMAIL_VERIFICATION=true`.
- Configure SMTP and verify SPF/DKIM/DMARC for your sender domain.
- Set a strong PostgreSQL password; use managed PostgreSQL with TLS where available.
- Restrict `CORS_ORIGINS` to the actual frontend origin.
- Use a KMS or secret manager for application secrets. Per-project model credential vaulting is not implemented in v0.1; do not persist customer model secrets in unencrypted JSON config.
- Terminate TLS at a trusted ingress and set HSTS there.
- Restrict API, database, Redis, and worker administration network access.
- Configure Postgres backups and test restoration.
- Configure structured log collection, alerts, tracing, and retention.
- Run dependency, container, and application security scans.

## Worker semantics

Workers claim jobs using PostgreSQL row locks, set a two-minute lease, and renew it every 30 seconds. If a worker crashes, another worker can reclaim after lease expiry. The runtime currently uses bounded whole-execution retries. External tool side effects must be idempotent or guarded by provider-specific idempotency keys; a worker crash after a side effect but before commit can otherwise repeat the side effect.

## Not yet supported

The v0.1 Docker Compose deployment is a single-node reference stack. It is not a Kubernetes production chart. Multi-region failover, Postgres RLS policies, distributed request rate limiting, object storage, Redis event fan-out, KMS envelope encryption, automated backups, and penetration testing remain deployment requirements before handling sensitive production workloads.
