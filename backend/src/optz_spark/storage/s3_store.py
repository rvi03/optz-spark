"""S3-compatible object storage client using boto3 and s3fs."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import s3fs
from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from optz_spark.config import Settings, get_settings
from optz_spark.logging_utils import get_logger

logger = get_logger(__name__)


class StorageError(RuntimeError):
    """Raised when an S3 or SeaweedFS storage operation fails."""


class S3Store:
    """Thin wrapper over boto3 and s3fs for SeaweedFS and Amazon S3 parity."""

    def __init__(self, settings: Settings | None = None) -> None:
        """Initialize boto3 and s3fs clients from application settings.

        Args:
            settings: Optional Settings override; defaults to cached settings.
        """
        self._settings = settings or get_settings()
        self._client: BaseClient = boto3.client(
            "s3",
            endpoint_url=self._settings.s3_endpoint_url,
            region_name=self._settings.s3_region,
            aws_access_key_id=self._settings.s3_access_key_id,
            aws_secret_access_key=self._settings.s3_secret_access_key,
            config=Config(
                s3={"addressing_style": "path"},
                connect_timeout=5,
                read_timeout=30,
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )
        self._fs: s3fs.S3FileSystem = s3fs.S3FileSystem(
            key=self._settings.s3_access_key_id,
            secret=self._settings.s3_secret_access_key,
            client_kwargs={
                "endpoint_url": self._settings.s3_endpoint_url,
                "region_name": self._settings.s3_region,
            },
            config_kwargs={"s3": {"addressing_style": "path"}},
        )

    @property
    def client(self) -> BaseClient:
        """Return the underlying boto3 S3 client."""
        return self._client

    @property
    def fs(self) -> s3fs.S3FileSystem:
        """Return the underlying s3fs filesystem instance."""
        return self._fs

    def ensure_buckets(self, buckets: list[str] | None = None) -> list[str]:
        """Create required buckets if they do not already exist.

        Args:
            buckets: Optional list of bucket names. Defaults to configured
                logs, data, and parquet buckets.

        Returns:
            List of ensured bucket names.

        Raises:
            StorageError: If bucket verification or creation fails.
        """
        target_buckets = buckets or [
            self._settings.s3_logs_bucket,
            self._settings.s3_data_bucket,
            self._settings.s3_parquet_bucket,
        ]
        try:
            existing_resp: dict[str, Any] = self._client.list_buckets()
            existing = {
                str(b["Name"]) for b in existing_resp.get("Buckets", [])
            }
            for bucket in target_buckets:
                if bucket not in existing:
                    self._client.create_bucket(Bucket=bucket)
                    logger.info("s3_bucket_created", bucket=bucket)
            if self._settings.s3_logs_bucket in target_buckets:
                self._client.put_object(
                    Bucket=self._settings.s3_logs_bucket,
                    Key="event-logs/.keep",
                    Body=b"",
                )
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"Failed to ensure buckets: {exc}") from exc
        return target_buckets

    def put_bytes(self, bucket: str, key: str, data: bytes) -> str:
        """Upload raw bytes to an S3 object key.

        Args:
            bucket: Target S3 bucket name.
            key: Object key within the bucket.
            data: Raw byte payload.

        Returns:
            Full ``s3://<bucket>/<key>`` URI.

        Raises:
            StorageError: If upload fails.
        """
        try:
            self._client.put_object(Bucket=bucket, Key=key, Body=data)
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(
                f"Failed to write s3://{bucket}/{key}: {exc}"
            ) from exc
        return f"s3://{bucket}/{key}"

    def get_bytes(self, bucket: str, key: str) -> bytes:
        """Download raw bytes from an S3 object key.

        Args:
            bucket: Source S3 bucket name.
            key: Object key within the bucket.

        Returns:
            Object payload bytes.

        Raises:
            StorageError: If download fails.
        """
        try:
            response: dict[str, Any] = self._client.get_object(
                Bucket=bucket, Key=key
            )
            payload: bytes = response["Body"].read()
            return payload
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(
                f"Failed to read s3://{bucket}/{key}: {exc}"
            ) from exc

    def upload_file(self, local_path: Path, bucket: str, key: str) -> str:
        """Upload a local file to S3.

        Args:
            local_path: Local filesystem path to upload.
            bucket: Target S3 bucket.
            key: Target S3 key.

        Returns:
            Full ``s3://<bucket>/<key>`` URI.

        Raises:
            StorageError: If upload fails.
        """
        try:
            self._client.upload_file(str(local_path), bucket, key)
        except (BotoCoreError, ClientError, OSError) as exc:
            raise StorageError(
                f"Failed to upload {local_path} to s3://{bucket}/{key}: {exc}"
            ) from exc
        return f"s3://{bucket}/{key}"

    def upload_directory(
        self, local_dir: Path, bucket: str, prefix: str
    ) -> list[str]:
        """Recursively upload all files in a directory to an S3 prefix.

        Args:
            local_dir: Local directory containing files to upload.
            bucket: Target S3 bucket.
            prefix: Key prefix inside the bucket.

        Returns:
            List of uploaded ``s3://`` URIs.
        """
        clean_prefix = prefix.strip("/")
        uploaded: list[str] = []
        for file_path in sorted(local_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(local_dir).as_posix()
            key = f"{clean_prefix}/{rel}" if clean_prefix else rel
            uploaded.append(self.upload_file(file_path, bucket, key))
        return uploaded

    def list_keys(self, bucket: str, prefix: str = "") -> list[str]:
        """List all object keys under a bucket prefix.

        Args:
            bucket: Target S3 bucket.
            prefix: Optional key prefix filter.

        Returns:
            Sorted list of matching object keys.

        Raises:
            StorageError: If listing fails.
        """
        keys: list[str] = []
        try:
            paginator = self._client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
                for item in page.get("Contents", []):
                    keys.append(str(item["Key"]))
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(
                f"Failed to list s3://{bucket}/{prefix}: {exc}"
            ) from exc
        return sorted(keys)

    def iter_object_chunks(
        self, bucket: str, key: str, chunk_size: int = 1024 * 1024
    ) -> Iterator[bytes]:
        """Stream an S3 object in fixed-size byte chunks.

        Args:
            bucket: Source bucket name.
            key: Source object key.
            chunk_size: Chunk read size in bytes.

        Yields:
            Consecutive byte slices of the object body.

        Raises:
            StorageError: If streaming fails.
        """
        try:
            response: dict[str, Any] = self._client.get_object(
                Bucket=bucket, Key=key
            )
            body = response["Body"]
            while True:
                chunk: bytes = body.read(chunk_size)
                if not chunk:
                    break
                yield chunk
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(
                f"Failed to stream s3://{bucket}/{key}: {exc}"
            ) from exc

    def delete_object(self, bucket: str, key: str) -> None:
        """Delete a single object from S3.

        Args:
            bucket: Bucket name.
            key: Object key to remove.
        """
        try:
            self._client.delete_object(Bucket=bucket, Key=key)
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(
                f"Failed to delete s3://{bucket}/{key}: {exc}"
            ) from exc

    def verify_parity(self) -> bool:
        """Verify S3 read/write/delete parity against SeaweedFS or Amazon S3.

        Returns:
            True when write, read-back, and cleanup all match identically.
        """
        self.ensure_buckets()
        probe_key = "_healthcheck/parity_probe.txt"
        payload = b"optz-spark-s3-parity-ok"
        self.put_bytes(self._settings.s3_logs_bucket, probe_key, payload)
        fetched = self.get_bytes(self._settings.s3_logs_bucket, probe_key)
        self.delete_object(self._settings.s3_logs_bucket, probe_key)
        return fetched == payload
