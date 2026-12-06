from __future__ import annotations

import base64
import json
import os
import hashlib
import hmac
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:3000"
JWT_SECRET = os.environ["PGRST_JWT_SECRET"].encode()
IDS = {
    "admin": "00000000-0000-4000-8000-000000000001",
    "deputy": "00000000-0000-4000-8000-000000000002",
    "user": "00000000-0000-4000-8000-000000000003",
}
TABLES = (
    "profiles", "trading_accounts", "orders", "balance_history",
    "financial_events", "order_events", "liquidation_events",
)
OWN_TABLES = ("profiles", "trading_accounts", "orders", "balance_history")
ROW_IDS = {
    "profiles": "00000000-0000-4000-8000-000000000003",
    "trading_accounts": "10000000-0000-4000-8000-000000000003",
    "orders": "20000000-0000-4000-8000-000000000003",
    "balance_history": "30000000-0000-4000-8000-000000000003",
    "financial_events": "40000000-0000-4000-8000-000000000003",
    "order_events": "50000000-0000-4000-8000-000000000003",
    "liquidation_events": "60000000-0000-4000-8000-000000000003",
}

def b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()

def token(user_id: str) -> str:
    now = int(time.time())
    header = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = b64(json.dumps({
        "aud": "authenticated", "role": "authenticated", "sub": user_id,
        "iat": now, "exp": now + 300,
    }, separators=(",", ":")).encode())
    signing = f"{header}.{payload}".encode()
    signature = b64(hmac.new(JWT_SECRET, signing, hashlib.sha256).digest())
    return f"{header}.{payload}.{signature}"

def request(method: str, table: str, jwt: str, payload=None):
    query = urllib.parse.urlencode({"select": "id"})
    url = f"{BASE}/{table}?{query}"
    headers = {"Authorization": f"Bearer {jwt}", "Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
        headers["Prefer"] = "return=representation"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else []
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")

def check(condition: bool, message: str):
    if not condition:
        raise AssertionError(message)

def main():
    for _ in range(30):
        try:
            request("GET", "profiles", token(IDS["user"]))
            break
        except (urllib.error.URLError, TimeoutError):
            time.sleep(1)

    jwt = {role: token(user_id) for role, user_id in IDS.items()}
    for role in ("admin", "deputy"):
        for table in TABLES:
            status, rows = request("GET", table, jwt[role])
            check(status == 200 and len(rows) == 3,
                  f"{role} SELECT {table}: expected 3 rows, got HTTP {status}, {rows}")
        print(f"PASS: {role} can SELECT all 3 fixture rows from all 7 management tables.")

    for table in OWN_TABLES:
        status, rows = request("GET", table, jwt["user"])
        check(status == 200 and len(rows) == 1 and rows[0]["id"] == ROW_IDS[table],
              f"user SELECT {table}: expected only own row, got HTTP {status}, {rows}")
    for table in set(TABLES) - set(OWN_TABLES):
        status, rows = request("GET", table, jwt["user"])
        check(status == 200 and rows == [],
              f"user SELECT {table}: expected no management event rows, got HTTP {status}, {rows}")
    print("PASS: User sees only own profile/account/orders/balance history and no management event rows.")

    deputy = jwt["deputy"]
    for table in TABLES:
        insert_payload = ({"id": "70000000-0000-4000-8000-000000000001",
                            "role": "user", "is_active": True}
                           if table == "profiles"
                           else {"id": "70000000-0000-4000-8000-000000000001",
                                 "user_id": IDS["deputy"]})
        status, _ = request("POST", table, deputy, insert_payload)
        check(status in (401, 403, 404), f"Deputy INSERT {table} unexpectedly returned HTTP {status}")
        status, _ = request("PATCH", table, deputy, {"id": ROW_IDS[table]})
        check(status in (401, 403, 404), f"Deputy UPDATE {table} unexpectedly returned HTTP {status}")
        status, _ = request("DELETE", table, deputy)
        check(status in (401, 403, 404), f"Deputy DELETE {table} unexpectedly returned HTTP {status}")
    print("PASS: Deputy INSERT/UPDATE/DELETE denied on all 7 management tables.")
    print("PASS: RLS behavior verified through signed JWTs over local PostgREST HTTP.")
    
if __name__ == "__main__":
    main()
