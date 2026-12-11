import httpx

from app.core.config import get_settings


async def delete_document_vectors(doc_id: str) -> None:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.delete(
            f"{settings.retrieval_service_url.rstrip('/')}/internal/documents/{doc_id}",
            headers={"X-Internal-Token": settings.internal_service_token},
        )
        resp.raise_for_status()


async def fetch_upload_permission_setting() -> str:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                f"{settings.identity_service_url.rstrip('/')}/internal/settings",
                headers={"X-Internal-Token": settings.internal_service_token},
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("governance", {}).get("uploadPermission", "leaders")
    except Exception:
        return "leaders"
