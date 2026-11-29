from pathlib import Path

import pytest
from aco.errors import SecurityError, ToolValidationError
from aco.security import EnvelopeCipher, redact_secrets, validate_outbound_url
from aco.tools import create_builtin_tools, restricted_file_reader


@pytest.mark.parametrize(
    "blocked_url",
    [
        "http://127.0.0.1:8000/admin",
        "http://localhost/health",
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://10.0.0.4/internal",
        "http://192.168.1.1/router",
        "http://[::1]:8080/",
        "file:///etc/passwd",
        "https://user:pass@example.com/",
    ],
)
def test_ssrf_blocks_private_metadata_and_unsafe_urls(blocked_url: str):
    with pytest.raises(SecurityError):
        validate_outbound_url(blocked_url)


def test_restricted_file_reader_blocks_path_traversal(tmp_path: Path):
    safe_dir = tmp_path / "sandbox"
    safe_dir.mkdir()
    (safe_dir / "allowed.txt").write_text("ok", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")

    reader = restricted_file_reader(safe_dir)
    import asyncio
    assert asyncio.run(reader.execute({"path": "allowed.txt"}, {"filesystem:read"})) == "ok"
    with pytest.raises(ToolValidationError):
        asyncio.run(reader.execute({"path": "../secret.txt"}, {"filesystem:read"}))


def test_envelope_encryption_and_secret_redaction():
    cipher = EnvelopeCipher("super-strong-master-secret-key-01")
    ciphertext = cipher.encrypt("sk-live-secret-credential-999")
    assert "sk-live-secret" not in ciphertext
    assert cipher.decrypt(ciphertext) == "sk-live-secret-credential-999"

    other_cipher = EnvelopeCipher("wrong-master-key")
    with pytest.raises(SecurityError):
        other_cipher.decrypt(ciphertext)

    redacted = redact_secrets({
        "Authorization": "Bearer aco_live_secret12345",
        "api_key": "sk-ant-abcdef1234567890",
        "note": "Token sk-1234567890abcdef leaked here",
    })
    assert redacted["Authorization"] == "[REDACTED]"
    assert redacted["api_key"] == "[REDACTED]"
    assert "[REDACTED]" in redacted["note"]


def test_calculator_blocks_code_execution():
    import asyncio
    tools = create_builtin_tools(enable_http=False)
    calc = tools.get("calculator")
    for bad in ("2 ** 50", "__import__('os').system('id')", "[x for x in range(10)]"):
        with pytest.raises(ToolValidationError):
            asyncio.run(calc.execute({"expression": bad}, {"tool:execute"}))
