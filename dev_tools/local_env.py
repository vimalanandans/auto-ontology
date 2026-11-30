# SPDX-License-Identifier: Apache-2.0
"""Generate private local-stack configuration without replacing existing files."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import secrets


def create_env(
    path: Path, *, chat_model: str, embed_model: str, embed_dimensions: int = 768
) -> None:
    """Create a new mode-0600 dotenv file with URL/SQL-safe random passwords."""
    if not 1 <= embed_dimensions <= 16000:
        raise ValueError("Embedding dimensions must be between 1 and 16000")
    for name in (chat_model, embed_model):
        if not name or any(char.isspace() or char in "'\"#$=" for char in name):
            raise ValueError("Model tags must be nonempty and contain no dotenv syntax")
        if "cloud" in name.lower():
            raise ValueError("Choose local model weights, not a cloud model tag")
    postgres, root, reader, admin, auth = (secrets.token_urlsafe(32) for _ in range(5))
    content = f"""# Generated locally; secrets: do not commit or share.
AUTO_ONTOLOGY_ENV_FILE={path.name}
APP_URL=http://localhost:3000
AUTH_SECRET={auth}
AUTO_ONTOLOGY_ADMIN_EMAIL=admin@localhost.test
AUTO_ONTOLOGY_ADMIN_PASSWORD={admin}
AUTO_ONTOLOGY_MCP_PUBLIC_URL=http://localhost:3003
POSTGRES_USER=postgres
POSTGRES_PASSWORD={postgres}
POSTGRES_DATABASE=auto_ontology
POSTGRES_HOST=localhost
POSTGRES_PORT=5434
PGADMIN_EMAIL=admin@localhost.test
PGADMIN_PASSWORD={secrets.token_urlsafe(32)}
MYSQL_ROOT_PASSWORD={root}
MYSQL_PORT=3307
ONTOLOGY_SOURCE_PASSWORD={reader}
CONNECTION_STRINGS=mysql://ontology_reader:{reader}@mysql:3306/ontology_demo
DEFAULT_MODELS_PROVIDER=ollama
DEFAULT_MODELS_ENDPOINT=http://host.docker.internal:11434/v1
DEFAULT_MODELS_API_KEY=ollama
OLLAMA_REASONING_EFFORT=none
REASONING_MODEL={chat_model}
NON_REASONING_MODEL={chat_model}
EMBED_PROVIDER=ollama
EMBED_ENDPOINT=http://host.docker.internal:11434/v1
EMBED_MODEL={embed_model}
EMBED_DIMENSIONS={embed_dimensions}
EMBED_API_KEY=
EMBED_BATCH_SIZE=4
EMBED_MAX_INFLIGHT=1
RERANK_PROVIDER=embedding
SEMANTIC_LLM_MAX_INFLIGHT=1
LLM_MAX_INFLIGHT=1
LLM_INVOKE_TIMEOUT_S=300
NO_PROXY=localhost,127.0.0.1,postgres,mysql,auto-ontology,ingestion-service,host.docker.internal
"""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        stream.write(content)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".env.ollama.local"))
    parser.add_argument("--chat-model", default="qwen3.5:2b")
    parser.add_argument("--embed-model", default="nomic-embed-text:latest")
    parser.add_argument("--embed-dimensions", type=int, default=768)
    args = parser.parse_args()
    if (
        args.output.name != ".env.ollama.local"
        or args.output.resolve().parent != Path(__file__).resolve().parents[1]
    ):
        parser.error("Use .env.ollama.local in the repository root (ignored by Git)")
    try:
        create_env(
            args.output,
            chat_model=args.chat_model,
            embed_model=args.embed_model,
            embed_dimensions=args.embed_dimensions,
        )
    except (ValueError, FileExistsError) as exc:
        parser.exit(1, f"Configuration not created: {exc}\n")
    print(f"Created {args.output} (0600). Open it locally for the admin password.")


if __name__ == "__main__":
    main()
