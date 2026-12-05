from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import httpx


def _json_dumps(value: Any) -> str:
    """Encode Decimal values as exact JSON number tokens for PostgREST."""
    replacements: dict[str, str] = {}

    def normalize(item: Any) -> Any:
        if isinstance(item, Decimal):
            token = f"__trustmoney_decimal_{len(replacements)}__"
            replacements[token] = format(item, "f")
            return token
        if isinstance(item, dict):
            return {key: normalize(child) for key, child in item.items()}
        if isinstance(item, (list, tuple)):
            return [normalize(child) for child in item]
        return item

    encoded = json.dumps(normalize(value), separators=(",", ":"))
    for token, number in replacements.items():
        encoded = encoded.replace(json.dumps(token), number)
    return encoded


def _json_loads(value: bytes | str) -> Any:
    """Decode PostgREST numeric JSON values as Decimal, never binary float."""
    return json.loads(value, parse_float=Decimal)


def _require_object(value: Any, error_code: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError(error_code)
    return {key: item for key, item in value.items()}


def _require_object_list(value: Any, error_code: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ValueError(error_code)
    return [_require_object(item, error_code) for item in value]


class SupabaseEngineClient:
    """Server-side Supabase RPC adapter. Never import this in Flutter or Worker code."""

    def __init__(self, project_url: str, service_role_key: str, timeout_seconds: float = 10.0) -> None:
        if not project_url or not service_role_key:
            raise ValueError("Supabase server credentials are required")
        self.base_url = project_url.rstrip("/")
        self.key = service_role_key
        self.timeout = timeout_seconds

    async def rpc(self, function_name: str, payload: dict[str, Any]) -> Any:
        headers = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/rest/v1/rpc/{function_name}",
                headers=headers,
                content=_json_dumps(payload).encode("utf-8"),
            )
            response.raise_for_status()
            return _json_loads(response.content)

    async def bootstrap_account(self, user_id: str) -> dict[str, Any]:
        result = await self.rpc("engine_bootstrap_account_v1", {"p_user_id": user_id})
        return _require_object(result, "invalid_engine_bootstrap_response")

    async def sync_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = await self.rpc("sync_engine_order_result_v1", {"p_sync_payload": payload})
        return _require_object(result, "invalid_sync_order_response")

    async def sync_pending_fill(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = await self.rpc("sync_engine_pending_fill_v1", {"p_sync_payload": payload})
        return _require_object(result, "invalid_sync_pending_fill_response")

    async def sync_liquidation(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = await self.rpc("sync_engine_liquidation_result_v1", {"p_sync_payload": payload})
        return _require_object(result, "invalid_sync_liquidation_response")

    async def claim_financial_events(
        self, worker_id: str, batch_size: int = 10, lease_seconds: int = 60,
    ) -> list[dict[str, Any]]:
        result = await self.rpc("engine_claim_financial_events_v1", {
            "p_worker_id": worker_id,
            "p_batch_size": batch_size,
            "p_lease_seconds": lease_seconds,
        })
        return _require_object_list(result, "invalid_claim_financial_events_response")

    async def renew_financial_event(
        self, request_id: str, worker_id: str, lease_seconds: int = 60,
    ) -> dict[str, Any]:
        result = await self.rpc("engine_renew_financial_event_v1", {
            "p_request_id": request_id,
            "p_worker_id": worker_id,
            "p_lease_seconds": lease_seconds,
        })
        return _require_object(result, "invalid_renew_financial_event_response")

    async def fail_financial_event(
        self, request_id: str, worker_id: str, error: str, retry_delay_seconds: int = 5,
    ) -> dict[str, Any]:
        result = await self.rpc("engine_fail_financial_event_v1", {
            "p_request_id": request_id,
            "p_worker_id": worker_id,
            "p_error": error,
            "p_retry_delay_seconds": retry_delay_seconds,
        })
        return _require_object(result, "invalid_fail_financial_event_response")

    async def complete_financial_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = await self.rpc("engine_complete_financial_event_v1", payload)
        return _require_object(result, "invalid_complete_financial_event_response")
