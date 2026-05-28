from typing import Any

import httpx

from app.config import settings

HEADERS = {
    "apikey": settings.supabase_service_role_key,
    "Authorization": f"Bearer {settings.supabase_service_role_key}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}


def _base() -> str:
    return f"{settings.supabase_url.rstrip('/')}/rest/v1"


def _rpc_base() -> str:
    return f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc"


async def db_get(path: str, params: dict[str, str] | None = None) -> list[dict[str, Any]]:
    async with httpx.AsyncClient() as client:
        r = await client.get(f"{_base()}/{path}", headers=HEADERS, params=params or {})
        r.raise_for_status()
        return r.json()


async def db_post(path: str, body: dict | list) -> list[dict[str, Any]]:
    async with httpx.AsyncClient() as client:
        r = await client.post(f"{_base()}/{path}", headers=HEADERS, json=body)
        r.raise_for_status()
        return r.json()


async def db_patch(path: str, body: dict, params: dict[str, str]) -> list[dict[str, Any]]:
    async with httpx.AsyncClient() as client:
        r = await client.patch(
            f"{_base()}/{path}", headers=HEADERS, json=body, params=params
        )
        r.raise_for_status()
        return r.json()


async def db_delete(path: str, params: dict[str, str]) -> None:
    async with httpx.AsyncClient() as client:
        r = await client.delete(f"{_base()}/{path}", headers=HEADERS, params=params)
        r.raise_for_status()


async def rpc_consume_credit(user_id: str) -> int | None:
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{_rpc_base()}/consume_credit",
            headers=HEADERS,
            json={"p_user_id": user_id},
        )
        if r.status_code == 200:
            data = r.json()
            return data if isinstance(data, int) else None
        return None


PROFILE_SELECT = (
    "id,email,plan,credits,stripe_customer_id,stripe_subscription_id,"
    "billing_interval,subscription_status,current_period_end,created_at"
)


async def get_profile(user_id: str) -> dict[str, Any] | None:
    rows = await db_get(
        "profiles",
        {"id": f"eq.{user_id}", "select": PROFILE_SELECT},
    )
    return rows[0] if rows else None


async def update_profile(user_id: str, fields: dict[str, Any]) -> list[dict[str, Any]]:
    return await db_patch("profiles", fields, {"id": f"eq.{user_id}"})


async def insert_payment(row: dict[str, Any]) -> tuple[list[dict[str, Any]] | None, bool]:
    """Insert payment row. Returns (rows, already_exists)."""
    async with httpx.AsyncClient() as client:
        r = await client.post(f"{_base()}/payments", headers=HEADERS, json=row)
        if r.status_code == 409:
            return None, True
        r.raise_for_status()
        return r.json(), False


async def rpc_restore_credit(user_id: str) -> int | None:
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{_rpc_base()}/restore_credit",
            headers=HEADERS,
            json={"p_user_id": user_id},
        )
        r.raise_for_status()
        return r.json()
