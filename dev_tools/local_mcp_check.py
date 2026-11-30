# SPDX-License-Identifier: Apache-2.0
"""Validate local OAuth/PKCE and MCP against the synthetic sales fixture.

Run with the separate MCP environment: uv run --project mcp python -m
dev_tools.local_mcp_check. Credentials/tokens never leave memory or enter output.
This explicitly registers and consents a local validation client as the bootstrap
admin, then revokes its access token. It never enables or resets compilation.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import secrets
from typing import Any
from urllib.parse import parse_qs, urlsplit

from dotenv import dotenv_values
from fastmcp import Client
import httpx

WEB = "http://localhost:3000"
MCP = "http://localhost:3003/mcp"
CALLBACK = "http://localhost:8787/callback"
QUESTION = (
    "What is total revenue in USD for completed orders in ontology_demo? "
    "Calculate SUM(quantity * unit_price) over order items joined to orders, "
    "filter orders.status = 'completed', and return a single scalar revenue_usd. "
    "Exclude cancelled orders."
)


def _object(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, dict):
        return value
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    raise ValueError("Expected structured MCP result")


def _oauth(client: httpx.Client) -> tuple[str, str, str]:
    """Use public registration/consent/token endpoints, including signed state."""
    metadata = client.get("/.well-known/oauth-authorization-server")
    metadata.raise_for_status()
    meta = metadata.json()
    for field in ("registration_endpoint", "authorization_endpoint", "token_endpoint"):
        if urlsplit(meta[field]).netloc != "localhost:3000":
            raise ValueError("Refusing a nonlocal credential destination")
    registration = client.post(
        meta["registration_endpoint"],
        json={
            "client_name": "Local synthetic-fixture validation",
            "redirect_uris": [CALLBACK],
            "grant_types": ["authorization_code"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": "openid profile email",
        },
    )
    registration.raise_for_status()
    client_id = registration.json()["client_id"]
    verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    authorization = client.get(
        meta["authorization_endpoint"],
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": CALLBACK,
            "scope": "openid profile email",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "resource": MCP,
        },
        headers={"Accept": "text/html"},
    )
    if authorization.status_code != 302:
        raise ValueError("Expected consent redirect")
    location = urlsplit(authorization.headers["location"])
    if location.path != "/oauth/consent":
        raise ValueError("Expected a fresh local consent request")
    consent = client.post(
        "/api/auth/oauth2/consent",
        json={
            "accept": True,
            "oauth_query": location.query,
        },
    )
    consent.raise_for_status()
    callback = consent.json()["url"]
    params = parse_qs(urlsplit(callback).query)
    if "url" in params:
        params = parse_qs(urlsplit(params["url"][0]).query)
    if params.get("state") != [state]:
        raise ValueError("OAuth state mismatch")
    response = client.post(
        meta["token_endpoint"],
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": params["code"][0],
            "redirect_uri": CALLBACK,
            "code_verifier": verifier,
            "resource": MCP,
        },
    )
    response.raise_for_status()
    return (
        response.json()["access_token"],
        client_id,
        meta.get("revocation_endpoint", ""),
    )


async def _mcp(token: str, *, ask: bool, negative: bool) -> dict[str, Any]:
    async with Client(MCP, auth=token, timeout=600) as client:
        tools = await client.list_tools()
        names = sorted(tool.name for tool in tools)
        required = {
            "check_readiness",
            "search_terms",
            "check_answerable",
            "ask_question",
        }
        if not required.issubset(names):
            raise ValueError("Required MCP tools missing")
        readiness = _object((await client.call_tool("check_readiness")).data)
        if not readiness.get("ready") or readiness.get("databases") != [
            "ontology_demo"
        ]:
            raise ValueError("Expected only the compiled local sample database")
        result = {
            "oauth_pkce": "passed",
            "tools": names,
            "readiness": readiness,
            "end_to_end_query_verified": False,
        }
        if ask:
            coverage = await client.call_tool(
                "check_answerable", {"question": QUESTION}
            )
            result["answerability"] = _object(coverage.data)
            answer = _object(
                (await client.call_tool("ask_question", {"question": QUESTION})).data
            )
            result["answer"] = answer
            rows = answer.get("rows") or []
            result["end_to_end_query_verified"] = bool(
                answer.get("sql")
                and not answer.get("truncated")
                and len(rows) == 1
                and len(rows[0]) == 1
                and Decimal(str(next(iter(rows[0].values())))) == Decimal("75.00")
            )
            if not result["end_to_end_query_verified"]:
                result["status"] = "failed"
        if negative:
            unsupported = _object(
                (
                    await client.call_tool(
                        "ask_question",
                        {
                            "question": "What was return on advertising spend in January 2026? This requires advertising spend data."
                        },
                    )
                ).data
            )
            result["unsupported_question"] = unsupported
            # Empty SQL/rows is necessary, but review refusal prose in the receipt.
            result["unsupported_question_has_no_computed_result"] = not unsupported.get(
                "sql"
            ) and not unsupported.get("rows")
            if not result["unsupported_question_has_no_computed_result"]:
                result["status"] = "failed"
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ask", action="store_true", help="Run the known 75.00 USD fixture question"
    )
    parser.add_argument(
        "--negative",
        action="store_true",
        help="Test an unsupported advertising-spend question",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    values = dotenv_values(Path(__file__).resolve().parents[1] / ".env.ollama.local")
    token, client_id, revocation = "", "", ""
    stage = "login"
    receipt: dict[str, Any] = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "status": "passed",
    }
    with httpx.Client(
        base_url=WEB, headers={"Origin": WEB}, trust_env=False, timeout=30
    ) as client:
        try:
            login = client.post(
                "/api/auth/sign-in/email",
                json={
                    "email": values["AUTO_ONTOLOGY_ADMIN_EMAIL"],
                    "password": values["AUTO_ONTOLOGY_ADMIN_PASSWORD"],
                },
            )
            login.raise_for_status()
            stage = "oauth"
            token, client_id, revocation = _oauth(client)
            stage = "mcp"
            receipt.update(
                asyncio.run(_mcp(token, ask=args.ask, negative=args.negative))
            )
        except Exception as exc:
            receipt.update(
                status="failed", failed_stage=stage, error_type=type(exc).__name__
            )
        finally:
            if token and revocation and urlsplit(revocation).netloc == "localhost:3000":
                response = client.post(
                    revocation,
                    data={
                        "token": token,
                        "client_id": client_id,
                        "token_type_hint": "access_token",
                    },
                )
                receipt["access_token_revoked"] = response.status_code == 200
    if args.output:
        args.output.write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, indent=2))
    return int(receipt["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
