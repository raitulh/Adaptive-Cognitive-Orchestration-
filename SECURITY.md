# Security Policy

## Reporting a Vulnerability
Please report security issues privately by emailing security@aco-framework.example rather than opening a public GitHub issue.

## Security Guarantees & Controls
- Passwords hashed with Argon2id.
- Browser sessions use `HttpOnly`, `SameSite=Lax`, `Secure` (in production) cookies and CSRF validation.
- Model credentials use AES-256-GCM envelope encryption (`EnvelopeCipher`) and are never returned to clients.
- Outbound HTTP tools, MCP endpoints, A2A agents, and webhooks validate targets against SSRF private/loopback/metadata IP ranges.
- Tenant isolation is enforced by organization-scoped RBAC checks and PostgreSQL Row-Level Security.
