# API overview

Base path: `/api/v1`. OpenAPI UI: `/api/docs`.

## Authentication

Browser endpoints use the `aco_session` HttpOnly cookie and double-submit CSRF token. Registration requires email verification by default. In development, the API response includes a one-time verification token; configure SMTP to deliver links in production.

## Main resources

- `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`
- `POST /auth/verify-email`, `POST /auth/forgot-password`, `POST /auth/reset-password`
- `GET/POST /projects`, `GET/PATCH/DELETE /projects/{id}`
- `GET/POST /projects/{project_id}/agents`, `PATCH/DELETE /agents/{id}`
- `GET/POST /projects/{project_id}/orchestrators`, `PATCH/DELETE /orchestrators/{id}`
- `GET/POST /projects/{project_id}/workflows`, `GET/PATCH/DELETE /workflows/{id}`, `POST /workflows/{id}/validate`
- `POST /executions`, `GET /executions?project_id=...`, `GET /executions/{id}`, `GET /executions/{id}/events`, `POST /executions/{id}/cancel`
- `GET/POST /api-keys?project_id=...`, `DELETE /api-keys/{id}`
- `GET /dashboard/overview`

## Project SDK endpoints

Use a project API key as `Authorization: Bearer aco_live_...`:

- `POST /sdk/executions` with `{ "orchestrator_id": "...", "input": "..." }` (scope `executions:write`)
- `GET /sdk/executions/{execution_id}` (scope `executions:read`)

The `ControlPlaneClient` in the Python package wraps these endpoints.
