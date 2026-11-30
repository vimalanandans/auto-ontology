<!-- SPDX-License-Identifier: Apache-2.0 -->

# Local Ollama, MySQL, and MCP

This optional setup extends `docker-compose.yml`; the default NVIDIA/Helm setup
is unchanged. Read the acceptance criteria in [the implementation spec](../ollama-local-stack.md).

## What runs where

| Process | Location | Purpose |
| --- | --- | --- |
| Ollama | Host, port 11434 | Local chat and embedding weights; native Apple GPU access |
| Postgres + pgvector | Container, host loopback 5434 | Required application/catalog/ontology store |
| MySQL 8.4 | Container, host loopback 3307 | Synthetic sales source, SELECT-only application account |
| Backend + ingestion | Private Compose network | Answering, ingestion, compilation |
| Next.js | Host loopback 3000 | UI, authentication, public API gateway |
| MCP | Host loopback 3003 | Existing OAuth-protected read-only tools |

MySQL does **not** replace the application's Postgres store. MCP is an interface
for agents, not a model provider. It invokes the same backend as the UI.

## Prerequisites and model selection

Install Docker with Compose >= 2.24.4 (`!override` support), uv, and Ollama.
Start Docker Desktop and Ollama. The default example uses `qwen3.5:2b` and
`nomic-embed-text:latest`; substitute installed local tags using the generator.
Chat models need tool calling and JSON-schema output. Small models can pass
capability checks and still make semantic/SQL mistakes. This example is a
development baseline, not a text-to-SQL quality benchmark.

The answering agent needs room for tool schemas and retrieved context. Start
Ollama with `OLLAMA_CONTEXT_LENGTH=16384 ollama serve` (or configure an equivalent
context on your selected model). A larger context uses more memory. The local
example explicitly sets `OLLAMA_REASONING_EFFORT=none` to avoid lengthy thinking
on small development tasks; remove it or select a supported effort to evaluate
thinking-enabled quality. This option is sent only to Ollama clients. Model
families differ in whether/how they honor thinking control.

```sh
rtk ollama list
# Only if the selected models are absent (downloads model weights):
rtk ollama pull qwen3.5:2b
rtk ollama pull nomic-embed-text:latest
rtk uv sync --frozen
rtk uv run python -m dev_tools.local_env
rtk uv run python -m dev_tools.local_check models
```

The generator creates `.env.ollama.local` with random passwords, mode 0600, and
refuses to replace an existing file. It does not modify `.env`. Open that file
locally for the bootstrap admin password (`admin@localhost.test`); never paste
it into chat or commit it. To choose other models at creation:

```sh
rtk uv run python -m dev_tools.local_env --chat-model YOUR_LOCAL_TAG --embed-model YOUR_EMBED_TAG --embed-dimensions YOUR_VECTOR_WIDTH
```

The capability check overrides container endpoint hostnames for its host-side
requests, rejects cloud-backed selected manifests, and checks structured outputs
for both chat roles, a real tool call, nonzero finite embeddings, and ranking.
It exits nonzero when a probe fails. `--output PATH` saves a redacted JSON receipt.
No probe downloads weights, enables compilation, or modifies source data.

## Start and verify

Always supply **both** the env file and the local overlay. The generated
`AUTO_ONTOLOGY_ENV_FILE` ensures the services load the same file Compose uses
for interpolation; otherwise a preexisting `.env` could silently configure them.

```sh
rtk docker compose --env-file .env.ollama.local -p auto-ontology-local -f docker-compose.yml -f docker-compose.local.yml config --quiet
rtk docker compose --env-file .env.ollama.local -p auto-ontology-local -f docker-compose.yml -f docker-compose.local.yml up -d --build --wait
rtk uv run python -m dev_tools.local_check runtime
```

On a network requiring a proxy, supply Docker's standard HTTP_PROXY/HTTPS_PROXY
build arguments using a host reachable from build containers. Host `localhost`
inside a build container refers to that container. Do not put private proxy
addresses or credentials in tracked configuration. DNS/registry failure is a
build failure, not an Ollama incompatibility.

Ollama must be reachable from Docker at `host.docker.internal:11434`. The overlay
adds Linux's host-gateway mapping. On native Linux, adjust Ollama's listener and
host firewall to allow the Docker bridge, without exposing it to other machines.
The model preflight runs on the host; successful host checks alone do not prove
container-to-Ollama connectivity.

The runtime check verifies MySQL's expected total and denied writes, anonymous
API rejection, OAuth discovery, and MCP authentication/discovery. It does not
claim compilation or an authenticated analytical question succeeded.

## Ingest, compile, and ask

For active development, or while a container build is blocked by registry access,
you can run the already-built Next.js application on the host. This optional
overlay exposes the backend **only on host loopback** and routes container MCP
through the host web gateway. It uses the same private credentials and volumes.
Do not run the container web service simultaneously on port 3000.

```sh
rtk pnpm --dir frontend install --frozen-lockfile
rtk pnpm --dir frontend build
rtk docker compose --env-file .env.ollama.local -p auto-ontology-local -f docker-compose.yml -f docker-compose.local.yml -f docker-compose.local-host.yml up -d --no-build auto-ontology mcp
rtk uv run python -m dev_tools.local_web --migrate
```

`--migrate` invokes the existing guarded Prisma schema sync before startup;
back up existing application data first. Subsequent host starts can omit it.
Run the same runtime and authenticated query checks regardless of web location.

1. Open http://localhost:3000 and sign in using the generated admin credentials.
2. Catalog ingestion runs on startup. Confirm `ontology_demo` has the four sample
   tables. Existing UI-managed connections take precedence over `CONNECTION_STRINGS`.
3. Enable **Settings → Semantic Compilation**. Wait for semantic readiness; a
   saved connection or a running container does not prove readiness.
4. Ask: **What is total revenue in USD for completed orders? Calculate it as
   quantity times unit_price, excluding cancelled orders.**
5. Inspect the SQL and rows. The fixture's correct total is **75.00 USD** from
   three completed order-item lines; the cancelled line would add 20.00.
6. Also test a negative question about advertising spend: the source contains
   no ad-spend data. An invented ROAS result is a failure.

Reference SQL (run using the source reader through an approved local client):

```sql
SELECT SUM(i.quantity * i.unit_price) AS revenue_usd
FROM order_items AS i
JOIN orders AS o ON o.order_id = i.order_id
WHERE o.status = 'completed';
```

## Connect MCP

Point your MCP client at `http://localhost:3003/mcp` and complete its browser
sign-in. Do not add a shared API token to the server.

For Codex CLI, register the HTTP server and sign in (commands verified against
the installed CLI help):

```sh
rtk codex mcp add auto-ontology-local --url http://localhost:3003/mcp
rtk codex mcp login auto-ontology-local --scopes openid,profile,email
```

For clients using JSON configuration:

```json
{"mcpServers":{"auto-ontology":{"url":"http://localhost:3003/mcp"}}}
```

Run `check_readiness`, `search_terms`, `check_answerable`, then `ask_question`.
Compare the returned SQL/rows against 75.00 USD. MCP keeps its curated read-only
surface; edits and imports use the authenticated web gateway.

Reproduce OAuth/PKCE registration, consent, MCP discovery, readiness, and the
known/unsupported fixture questions without storing tokens:

```sh
rtk uv sync --project mcp --frozen
rtk uv run --project mcp python -m dev_tools.local_mcp_check --ask --negative --output docs/validation/local-mcp-query.json
```

This local-only validator uses the generated bootstrap admin to register and
consent a validation client, and revokes its access token afterwards. The client
registration/consent record remains in the local database. It does not enable
compilation. Review the receipt's SQL and refusal prose as well as its numeric check.

In containers, `AUTO_ONTOLOGY_API_URL` uses the internal web hostname, while
`AUTO_ONTOLOGY_PUBLIC_URL` advertises `http://localhost:3000` for browser login.
`AUTO_ONTOLOGY_MCP_PUBLIC_URL` is `http://localhost:3003` on both web and MCP.
These origins must match the URLs the user/client actually opens.

## Provider configuration and quality limits

- `REASONING_PROVIDER` and `NON_REASONING_PROVIDER`, or shared
  `DEFAULT_MODELS_PROVIDER`: `auto`, `nvidia`, `openai`, or `ollama`.
  `auto` preserves historical model-name routing. Explicit `ollama` preserves
  tags verbatim and uses the existing OpenAI client with a placeholder key.
- `EMBED_PROVIDER`: `auto`/`nvidia` retain NVIDIA extensions; `openai`/`ollama`
  send standard embedding requests. Local `nomic-embed-text` adds its required
  query/document prefixes. Other embedding families may need their own instructions.
- `EMBED_BATCH_SIZE` and `EMBED_MAX_INFLIGHT` bound embedding load. The generated
  config also limits semantic/model concurrency for a single local GPU.
- `EMBED_DIMENSIONS` sets the width of **new** vector collections: the application
  default stays 2048; this Nomic example explicitly uses 768. The preflight checks
  actual model output against that setting. Existing collections are not resized.
- `RERANK_PROVIDER=embedding` explicitly uses cosine similarity with the configured
  embedder, avoiding a hosted reranker. It is **not cross-encoder reranking** and
  has different quality. Default `endpoint` keeps the original ranking API.
- Reranking is used in bridge-table compilation, not the answer loop.
- Keep ingest and query embedding models identical. Changing models or prefix
  behavior requires deliberate re-embedding; do not reuse incompatible vectors.
- Startup may need internet for container images/dependencies. Inference is local
  when local model manifests and endpoints are selected; cloud tags are rejected
  by the preflight, not globally prohibited by the application.
- Kumo predictions, SSO, Vault, and production deployment are outside this local
  baseline. No hosted prediction service is configured.

## Persistence and stopping

```sh
rtk docker compose --env-file .env.ollama.local -p auto-ontology-local -f docker-compose.yml -f docker-compose.local.yml down
```

This preserves named volumes and model weights. MySQL initializes credentials
and data only on the first start of a fresh volume. Editing generated passwords
later does not rotate database accounts. Back up Postgres, MySQL, and the private
env file before changes. Never delete volumes as routine troubleshooting.

Sources: [Ollama API compatibility](https://docs.ollama.com/api/openai-compatibility),
[structured outputs](https://docs.ollama.com/capabilities/structured-outputs),
[Nomic task prefixes](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5#usage).
