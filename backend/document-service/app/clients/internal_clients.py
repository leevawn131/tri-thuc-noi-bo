from typing import Any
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


async def update_document_payload_in_qdrant(doc_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            f"{settings.retrieval_service_url.rstrip('/')}/internal/documents/{doc_id}/payload",
            headers={"X-Internal-Token": settings.internal_service_token},
            json={"payload": payload},
        )
        resp.raise_for_status()
        return resp.json()


async def get_document_points_count(doc_id: str) -> int:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"{settings.retrieval_service_url.rstrip('/')}/internal/documents/{doc_id}/points",
            headers={"X-Internal-Token": settings.internal_service_token},
            params={"with_vectors": "false"},
        )
        resp.raise_for_status()
        return len(resp.json().get("points") or [])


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


async def fetch_live_user(user_id: str) -> dict[str, Any] | None:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.get(
            f"{settings.identity_service_url.rstrip('/')}/internal/users/{user_id}",
            headers={"X-Internal-Token": settings.internal_service_token},
        )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()
