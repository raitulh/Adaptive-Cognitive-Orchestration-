from __future__ import annotations

import re
from typing import Any

_SENSITIVE_KEY_PARTS = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "token",
    "authorization",
    "credential",
    "private_key",
    "cookie",
)

_TOKEN_PATTERNS = (
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", re.IGNORECASE),
    re.compile(r"\baco_live_[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
)


def redact_string(text: str) -> str:
    masked = text
    for pattern in _TOKEN_PATTERNS:
        masked = pattern.sub(lambda m: f"{m.group(1) if m.groups() else ''}[REDACTED]", masked)
    return masked


def redact_secrets(value: Any, *, _depth: int = 0) -> Any:
    if _depth > 16:
        return "[TRUNCATED]"
    if isinstance(value, str):
        return redact_string(value)
    if isinstance(value, dict):
        cleaned: dict[Any, Any] = {}
        for k, v in value.items():
            key_str = str(k).lower()
            if any(part in key_str for part in _SENSITIVE_KEY_PARTS):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_secrets(v, _depth=_depth + 1)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [redact_secrets(item, _depth=_depth + 1) for item in value]
    return value
