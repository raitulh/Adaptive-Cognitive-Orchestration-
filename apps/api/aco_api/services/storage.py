from __future__ import annotations

import asyncio
from pathlib import Path

from aco_api.config import get_settings


class ObjectStorageService:
    """S3-compatible object storage adapter with cached client and local filesystem fallback."""

    def __init__(self, local_root: str = ".aco_artifacts") -> None:
        self.settings = get_settings()
        self.local_root = Path(local_root)
        self._cached_client = None
        self._cached_key: tuple[str | None, str | None] | None = None
        self._verified_buckets: set[str] = set()

    def _s3_client(self):
        if not self.settings.s3_endpoint_url or not self.settings.s3_access_key:
            return None
        cache_key = (self.settings.s3_endpoint_url, self.settings.s3_access_key)
        if self._cached_client is not None and self._cached_key == cache_key:
            return self._cached_client
        import boto3
        from botocore.config import Config

        self._cached_client = boto3.client(
            "s3",
            endpoint_url=self.settings.s3_endpoint_url,
            aws_access_key_id=self.settings.s3_access_key,
            aws_secret_access_key=self.settings.s3_secret_key,
            config=Config(connect_timeout=5, read_timeout=15, retries={"max_attempts": 2}),
        )
        self._cached_key = cache_key
        return self._cached_client

    async def put_text(self, key: str, content: str) -> str:
        safe_key = key.lstrip("/").replace("..", "")
        client = self._s3_client()
        if client is not None:
            def _upload():
                bucket = self.settings.s3_bucket
                if bucket not in self._verified_buckets:
                    try:
                        client.head_bucket(Bucket=bucket)
                    except Exception:
                        client.create_bucket(Bucket=bucket)
                    self._verified_buckets.add(bucket)
                client.put_object(
                    Bucket=bucket,
                    Key=safe_key,
                    Body=content.encode("utf-8"),
                    ContentType="application/json",
                )
                return f"s3://{bucket}/{safe_key}"
            return await asyncio.to_thread(_upload)

        target = (self.local_root / safe_key).resolve()
        root = self.local_root.resolve()
        if root not in target.parents and target != root:
            raise ValueError("Invalid artifact key")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"file://{target}"

    async def get_text(self, key: str) -> str | None:
        safe_key = key.lstrip("/").replace("..", "")
        client = self._s3_client()
        if client is not None:
            def _download():
                obj = client.get_object(Bucket=self.settings.s3_bucket, Key=safe_key)
                return obj["Body"].read().decode("utf-8")
            try:
                return await asyncio.to_thread(_download)
            except Exception:
                return None

        target = (self.local_root / safe_key).resolve()
        if target.is_file():
            return target.read_text(encoding="utf-8")
        return None


object_storage = ObjectStorageService()
