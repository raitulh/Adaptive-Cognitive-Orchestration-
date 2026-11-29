from __future__ import annotations

import base64
import hashlib
import json
import os
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from aco.errors import SecurityError


@dataclass(frozen=True)
class EncryptedEnvelope:
    key_id: str
    wrapped_dek: str
    nonce: str
    ciphertext: str

    def to_json(self) -> str:
        return json.dumps({
            "v": 1,
            "alg": "AES-256-GCM-ENVELOPE",
            "key_id": self.key_id,
            "wrapped_dek": self.wrapped_dek,
            "nonce": self.nonce,
            "ciphertext": self.ciphertext,
        })

    @classmethod
    def from_json(cls, raw: str) -> "EncryptedEnvelope":
        try:
            data = json.loads(raw)
            return cls(
                key_id=str(data["key_id"]),
                wrapped_dek=str(data["wrapped_dek"]),
                nonce=str(data["nonce"]),
                ciphertext=str(data["ciphertext"]),
            )
        except Exception as exc:
            raise SecurityError("Invalid encrypted credential envelope") from exc


class EnvelopeCipher:
    """Envelope encryption using per-secret DEK wrapped by a deployment KEK."""

    def __init__(self, master_secret: str, *, key_id: str = "local-kek-v1") -> None:
        if not master_secret:
            raise SecurityError("Master encryption secret must be configured")
        self.key_id = key_id
        self._kek = hashlib.sha256(master_secret.encode("utf-8")).digest()

    def encrypt(self, plaintext: str) -> str:
        dek = os.urandom(32)
        dek_nonce = os.urandom(12)
        kek_aes = AESGCM(self._kek)
        wrapped_dek = dek_nonce + kek_aes.encrypt(dek_nonce, dek, self.key_id.encode("utf-8"))

        data_nonce = os.urandom(12)
        data_aes = AESGCM(dek)
        ciphertext = data_aes.encrypt(data_nonce, plaintext.encode("utf-8"), self.key_id.encode("utf-8"))

        envelope = EncryptedEnvelope(
            key_id=self.key_id,
            wrapped_dek=base64.b64encode(wrapped_dek).decode("ascii"),
            nonce=base64.b64encode(data_nonce).decode("ascii"),
            ciphertext=base64.b64encode(ciphertext).decode("ascii"),
        )
        return envelope.to_json()

    def decrypt(self, envelope_json: str) -> str:
        envelope = EncryptedEnvelope.from_json(envelope_json)
        try:
            wrapped = base64.b64decode(envelope.wrapped_dek)
            dek_nonce, wrapped_ct = wrapped[:12], wrapped[12:]
            kek_aes = AESGCM(self._kek)
            dek = kek_aes.decrypt(dek_nonce, wrapped_ct, envelope.key_id.encode("utf-8"))

            data_nonce = base64.b64decode(envelope.nonce)
            ct = base64.b64decode(envelope.ciphertext)
            data_aes = AESGCM(dek)
            return data_aes.decrypt(data_nonce, ct, envelope.key_id.encode("utf-8")).decode("utf-8")
        except Exception as exc:
            raise SecurityError("Failed to decrypt credential envelope") from exc
