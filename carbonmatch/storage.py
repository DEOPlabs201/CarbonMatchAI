"""S3-compatible object storage helper for uploaded IFC files."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

from carbonmatch.config import cfg

logger = logging.getLogger(__name__)

_CLIENT_LOCK = threading.Lock()
_S3_CLIENT: Any | None = None
_S3_CLIENT_SIG: tuple[str, str, str, str] | None = None


def s3_enabled() -> bool:
    """Return True when all required S3 storage settings are configured."""
    return cfg.s3_enabled


def build_ifc_storage_key(workspace_id: str, ifc_hash: str, filename: str) -> str:
    """Build a deterministic object key for an uploaded workspace IFC file."""
    safe_name = filename.replace("\\", "/").split("/")[-1]
    return f"workspaces/{workspace_id}/{ifc_hash}/{safe_name}"


def _get_s3_client() -> Any:
    global _S3_CLIENT, _S3_CLIENT_SIG
    if not s3_enabled():
        raise RuntimeError("S3 storage is not fully configured.")
    sig = (
        cfg.s3_endpoint_url,
        cfg.s3_region,
        cfg.s3_access_key_id,
        cfg.s3_secret_access_key,
    )
    with _CLIENT_LOCK:
        if _S3_CLIENT is None or _S3_CLIENT_SIG != sig:
            import boto3
            from botocore.config import Config as BotoConfig

            _S3_CLIENT = boto3.client(
                "s3",
                endpoint_url=cfg.s3_endpoint_url,
                region_name=cfg.s3_region or "auto",
                aws_access_key_id=cfg.s3_access_key_id,
                aws_secret_access_key=cfg.s3_secret_access_key,
                config=BotoConfig(
                    signature_version="s3v4",
                    s3={"addressing_style": "virtual"},
                    retries={"max_attempts": 3, "mode": "standard"},
                ),
            )
            _S3_CLIENT_SIG = sig
        return _S3_CLIENT


def _local_path(key: str) -> Path:
    """Resolve a storage key inside the local uploads directory."""
    root = cfg.local_uploads_dir.resolve()
    target = (root / key.lstrip("/\\")).resolve()
    if root != target and root not in target.parents:
        raise ValueError(f"Invalid storage key path: {key}")
    return target


def upload_bytes(
    key: str,
    data: bytes,
    content_type: str = "application/octet-stream",
) -> None:
    """Upload raw bytes to local disk (dev) or the configured S3 bucket (prod)."""
    if cfg.is_dev:
        target = _local_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return
    client = _get_s3_client()
    client.put_object(
        Bucket=cfg.s3_bucket_name,
        Key=key,
        Body=data,
        ContentType=content_type,
    )


def delete_object(key: str) -> None:
    """Best-effort delete of an object from local disk (dev) or the configured S3 bucket (prod)."""
    if not key:
        return
    if cfg.is_dev:
        try:
            _local_path(key).unlink(missing_ok=True)
        except Exception as exc:
            logger.warning("Failed to delete local object %s: %s", key, exc)
        return
    if not s3_enabled():
        return
    try:
        client = _get_s3_client()
        client.delete_object(Bucket=cfg.s3_bucket_name, Key=key)
    except Exception as exc:
        logger.warning("Failed to delete S3 object %s: %s", key, exc)


def upload_ifc_bytes(key: str, data: bytes) -> None:
    """Upload raw IFC bytes to local disk (dev) or the configured S3 bucket (prod)."""
    upload_bytes(key, data, content_type="application/octet-stream")


def download_ifc_bytes(key: str) -> bytes:
    """Download raw IFC bytes from local disk (dev) or the configured S3 bucket (prod)."""
    if cfg.is_dev:
        return _local_path(key).read_bytes()
    client = _get_s3_client()
    response = client.get_object(Bucket=cfg.s3_bucket_name, Key=key)
    return response["Body"].read()


def delete_ifc_object(key: str) -> None:
    """Best-effort delete of an IFC object from the configured S3 bucket."""
    delete_object(key)
