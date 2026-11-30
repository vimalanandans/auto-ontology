# SPDX-License-Identifier: Apache-2.0
"""Exercise local model capabilities or runtime boundaries; emit a redacted receipt."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import time
from typing import Any, Callable
from urllib.parse import urlsplit

from dotenv import load_dotenv
import httpx


class Checks:
    """Record independent checks without leaking URLs, credentials, or exceptions."""

    def __init__(self) -> None:
        self.results: list[dict[str, Any]] = []

    def run(self, name: str, operation: Callable[[], Any]) -> None:
        started = time.monotonic()
        try:
            detail = operation()
            result = {"check": name, "status": "passed", "detail": detail}
        except Exception as exc:
            result = {
                "check": name,
                "status": "failed",
                "error_type": type(exc).__name__,
            }
        result["seconds"] = round(time.monotonic() - started, 2)
        self.results.append(result)
        print(json.dumps(result), flush=True)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def model_checks(checks: Checks, ollama_url: str) -> None:
    """Use application clients, not just direct HTTP health requests."""
    for role in ("REASONING", "NON_REASONING", "EMBED"):
        require(
            os.environ.get(
                f"{role}_PROVIDER", os.environ.get("DEFAULT_MODELS_PROVIDER")
            )
            == "ollama",
            "Select Ollama explicitly for all local model roles",
        )
        os.environ[f"{role}_ENDPOINT"] = ollama_url
    # Load model modules after configuration; they capture endpoints at import.
    from langchain_core.messages import HumanMessage
    from pydantic import BaseModel
    from auto_ontology.utils.embedding import embed_texts, get_embed_params
    from auto_ontology.utils.llm_invoke import (
        get_llm_client,
        get_non_reasoning_llm_client,
    )
    from auto_ontology.utils.rerank import rerank_hits
    from auto_ontology.utils.model_config import embedding_dimensions

    class Answer(BaseModel):
        value: int

    def local_weights() -> dict[str, Any]:
        origin = ollama_url.removesuffix("/").removesuffix("/v1")
        with httpx.Client(timeout=10, trust_env=False) as client:
            models = client.get(f"{origin}/api/tags")
            models.raise_for_status()
            installed = {row["name"]: row for row in models.json()["models"]}
            selected = [
                os.environ[name]
                for name in ("REASONING_MODEL", "NON_REASONING_MODEL", "EMBED_MODEL")
            ]
            for model in selected:
                row = installed.get(model) or installed.get(f"{model}:latest")
                require(
                    row is not None
                    and not row.get("remote_host")
                    and not row.get("remote_model"),
                    "Selected model must be installed local weights",
                )
        return {"models": sorted(set(selected))}

    def structured(non_reasoning: bool) -> dict[str, Any]:
        factory = get_non_reasoning_llm_client if non_reasoning else get_llm_client
        result = (
            factory(max_tokens=2048)
            .with_structured_output(Answer, method="json_schema")
            .invoke([HumanMessage(content="Return the integer 7 in the value field.")])
        )
        require(
            isinstance(result, Answer) and result.value == 7,
            "Structured response mismatch",
        )
        return {"value": result.value}

    def tools() -> dict[str, Any]:
        tool = {
            "type": "function",
            "function": {
                "name": "lookup_term",
                "description": "Look up a business term. Call this for revenue.",
                "parameters": {
                    "type": "object",
                    "properties": {"term": {"type": "string"}},
                    "required": ["term"],
                },
            },
        }
        result = (
            get_llm_client(max_tokens=2048)
            .bind_tools([tool])
            .invoke(
                [
                    HumanMessage(
                        content="Call lookup_term with term set to revenue. Do not answer in words."
                    )
                ]
            )
        )
        require(
            any(
                call["name"] == "lookup_term" and call["args"] == {"term": "revenue"}
                for call in result.tool_calls
            ),
            "Model did not make the required tool call",
        )
        return {"tool": "lookup_term", "arguments_valid": True}

    def embeddings() -> dict[str, Any]:
        vectors = embed_texts(
            ["customer revenue", "order quantity"], get_embed_params(), "passage"
        )
        require(len(vectors) == 2 and all(vectors), "Missing embeddings")
        require(len(vectors[0]) == len(vectors[1]), "Dimension mismatch")
        require(
            len(vectors[0]) == embedding_dimensions(),
            "EMBED_DIMENSIONS does not match model output",
        )
        require(
            all(math.isfinite(x) for v in vectors for x in v), "Nonfinite embeddings"
        )
        require(all(math.hypot(*v) > 0 for v in vectors), "Zero embeddings")
        return {"dimensions": len(vectors[0]), "vectors": len(vectors)}

    def ranking() -> dict[str, Any]:
        require(
            os.environ.get("RERANK_PROVIDER") == "embedding",
            "Local ranking must be explicit",
        )
        rows = rerank_hits(
            "customer revenue",
            [{"text": "customer revenue"}, {"text": "weather forecast"}],
            rerank_invoke_url="unused",
            model_name="unused",
        )
        require(
            len(rows) == 2 and rows[0]["text"] == "customer revenue", "Ranking mismatch"
        )
        return {"provider": "embedding", "top_match_correct": True}

    checks.run("installed_local_weights", local_weights)
    checks.run("reasoning_structured_output", lambda: structured(False))
    checks.run("non_reasoning_structured_output", lambda: structured(True))
    checks.run("reasoning_tool_call", tools)
    checks.run("embedding_vectors", embeddings)
    checks.run("local_cosine_ranking", ranking)


def runtime_checks(checks: Checks) -> None:
    """Check the known fixture and public auth surfaces without claiming readiness."""
    from decimal import Decimal
    import mysql.connector

    def mysql_source() -> dict[str, Any]:
        connection = mysql.connector.connect(
            host="127.0.0.1",
            port=int(os.environ.get("MYSQL_PORT", "3307")),
            user="ontology_reader",
            password=os.environ["ONTOLOGY_SOURCE_PASSWORD"],
            database="ontology_demo",
        )
        try:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT SUM(i.quantity * i.unit_price) FROM order_items i JOIN orders o USING(order_id) WHERE o.status = 'completed'"
            )
            revenue = cursor.fetchone()[0]
            require(revenue == Decimal("75.00"), "Fixture revenue mismatch")
            try:
                cursor.execute("UPDATE orders SET status=status WHERE 1=0")
            except mysql.connector.Error as exc:
                require(exc.errno == 1142, "Expected command denied")
            else:
                raise ValueError("Source account unexpectedly has write access")
            return {"completed_revenue_usd": str(revenue), "writes_denied": True}
        finally:
            connection.close()

    def get(path: str, port: int = 3000) -> httpx.Response:
        response = httpx.get(
            f"http://localhost:{port}{path}", timeout=15, trust_env=False
        )
        return response

    def oauth() -> dict[str, Any]:
        response = get("/.well-known/oauth-authorization-server")
        response.raise_for_status()
        data = response.json()
        for field in (
            "issuer",
            "authorization_endpoint",
            "token_endpoint",
            "registration_endpoint",
        ):
            require(
                urlsplit(data[field]).netloc == "localhost:3000",
                "Unreachable public OAuth origin",
            )
        return {"browser_origin_correct": True}

    def api_auth() -> dict[str, Any]:
        require(
            get("/api/terms").status_code == 401, "Anonymous API read was not refused"
        )
        return {"anonymous_access_denied": True}

    def mcp_auth() -> dict[str, Any]:
        response = httpx.post(
            "http://localhost:3003/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "local-check", "version": "1"},
                },
            },
            headers={"Accept": "application/json, text/event-stream"},
            timeout=15,
            trust_env=False,
        )
        require(response.status_code == 401, "MCP initialization did not require login")
        metadata = get("/.well-known/oauth-protected-resource/mcp", port=3003)
        metadata.raise_for_status()
        data = metadata.json()
        require(
            data["authorization_servers"] == ["http://localhost:3000/"],
            "Incorrect sign-in origin",
        )
        return {
            "anonymous_access_denied": True,
            "authorization_server": "http://localhost:3000/",
        }

    checks.run("mysql_fixture_and_readonly_account", mysql_source)
    checks.run("web_gateway_requires_login", api_auth)
    checks.run("oauth_discovery", oauth)
    checks.run("mcp_auth_and_discovery", mcp_auth)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["models", "runtime"])
    parser.add_argument("--env-file", type=Path, default=Path(".env.ollama.local"))
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434/v1")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.env_file.is_file():
        parser.error("Generate the local environment first")
    load_dotenv(args.env_file, override=True)
    checks = Checks()
    if args.stage == "models":
        model_checks(checks, args.ollama_url)
    else:
        runtime_checks(checks)
    receipt = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "stage": args.stage,
        "checks": checks.results,
        "end_to_end_query_verified": False,
    }
    if args.output:
        args.output.write_text(json.dumps(receipt, indent=2) + "\n")
    return int(any(row["status"] != "passed" for row in checks.results))


if __name__ == "__main__":
    raise SystemExit(main())
