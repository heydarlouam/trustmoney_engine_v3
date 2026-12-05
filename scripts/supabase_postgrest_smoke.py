from __future__ import annotations

import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def main() -> int:
    base_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not base_url or not service_role_key:
        print("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY GitHub secret.", file=sys.stderr)
        return 2

    # The private schema must remain outside the PostgREST exposed-schema allowlist.
    private_schema_request = Request(
        f"{base_url}/rest/v1/",
        headers={
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Accept": "application/openapi+json",
            "Accept-Profile": "private",
        },
        method="GET",
    )
    try:
        with urlopen(private_schema_request, timeout=20) as response:
            if response.status == 200:
                print("The private schema is exposed through the Supabase Data API.", file=sys.stderr)
                return 1
            print(f"Unexpected private-schema probe status: {response.status}.", file=sys.stderr)
            return 1
    except HTTPError as exc:
        try:
            error = json.loads(exc.read())
        except (UnicodeDecodeError, json.JSONDecodeError):
            error = {}
        if exc.code != 406 or not isinstance(error, dict) or error.get("code") != "PGRST106":
            print(f"Private-schema exposure probe returned unexpected HTTP {exc.code}.", file=sys.stderr)
            return 1
    except (TimeoutError, URLError) as exc:
        print(f"Private-schema exposure probe failed: {type(exc).__name__}.", file=sys.stderr)
        return 1

    print("PASS: private schema is not exposed through the Supabase Data API.")

    # A fixed UUID reserved for this smoke check; the RPC must not create an account.
    payload = json.dumps({"p_user_id": "00000000-0000-4000-8000-000000000000"}).encode()
    request = Request(
        f"{base_url}/rest/v1/rpc/engine_bootstrap_account_v1",
        data=payload,
        headers={
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=20) as response:
            status = response.status
            body = response.read()
    except HTTPError as exc:
        # Never print response bodies: PostgREST errors can contain sensitive details.
        print(f"PostgREST returned HTTP {exc.code} for engine_bootstrap_account_v1.", file=sys.stderr)
        return 1
    except (TimeoutError, URLError) as exc:
        print(f"PostgREST request failed: {type(exc).__name__}.", file=sys.stderr)
        return 1

    if status != 200:
        print(f"Unexpected HTTP status: {status}.", file=sys.stderr)
        return 1

    try:
        result = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        print("PostgREST returned a non-JSON response.", file=sys.stderr)
        return 1

    if not isinstance(result, dict):
        print("Bootstrap RPC returned an unexpected JSON shape.", file=sys.stderr)
        return 1

    print("PASS: authenticated PostgREST HTTP request reached engine_bootstrap_account_v1.")
    print(f"HTTP status: {status}; JSON object keys: {', '.join(sorted(result.keys())) or '(none)'}")
    print("No account, order, or financial event was created by this smoke test.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
