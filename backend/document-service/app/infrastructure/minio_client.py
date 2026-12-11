from io import BytesIO
from minio import Minio

from app.core.config import get_settings

_minio_client: Minio | None = None


def get_minio_client() -> Minio:
    global _minio_client
    if _minio_client is None:
        settings = get_settings()
        _minio_client = Minio(
            endpoint=settings.minio_endpoint,
            access_key=settings.minio_root_user,
            secret_key=settings.minio_root_password,
            secure=settings.minio_secure,
        )
    return _minio_client


def ensure_bucket_exists() -> None:
    settings = get_settings()
    client = get_minio_client()
    if not client.bucket_exists(settings.minio_bucket):
        client.make_bucket(settings.minio_bucket)


def upload_bytes(object_key: str, data: bytes, content_type: str) -> None:
    settings = get_settings()
    ensure_bucket_exists()
    client = get_minio_client()
    client.put_object(
        bucket_name=settings.minio_bucket,
        object_name=object_key,
        data=BytesIO(data),
        length=len(data),
        content_type=content_type or "application/octet-stream",
    )


def download_bytes(bucket: str, object_key: str) -> bytes:
    client = get_minio_client()
    response = client.get_object(bucket, object_key)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def delete_object(bucket: str, object_key: str) -> None:
    client = get_minio_client()
    if client.bucket_exists(bucket):
        client.remove_object(bucket, object_key)
