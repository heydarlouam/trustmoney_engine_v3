from decimal import Decimal

from trustmoney_engine.integrations.supabase import _json_dumps, _json_loads


def test_supabase_rpc_json_serialization_preserves_decimal_numeric_tokens() -> None:
    payload = {
        "p_sync_payload": {
            "account_snapshot": {
                "balance": Decimal("-10.00000000"),
                "equity": Decimal("-10.00000000"),
                "margin_level": None,
            }
        }
    }

    assert _json_dumps(payload) == (
        '{"p_sync_payload":{"account_snapshot":{"balance":-10.00000000,'
        '"equity":-10.00000000,"margin_level":null}}}'
    )


def test_supabase_rpc_json_response_preserves_decimal_numeric_values() -> None:
    decoded = _json_loads(b'{"balance":123456789.12345678,"version":2}')
    assert decoded["balance"] == Decimal("123456789.12345678")
    assert isinstance(decoded["balance"], Decimal)
    assert decoded["version"] == 2
