<!-- SPDX-License-Identifier: Apache-2.0 -->

# Local stack validation — November 29, 2026

Validated on Apple Silicon (arm64), 18 GiB system memory, Docker 29.8.1,
Ollama 0.40.13, and the repository's locked Python/frontend/MCP dependencies.
Host Ollama used a 16K context, cloud inference disabled, `qwen3.5:2b`,
`nomic-embed-text:latest`, and explicit local embedding-similarity ranking.

## Results

| Gate | Observed result |
| --- | --- |
| Full backend + developer suite | **3752 passed, 1 skipped**, 9 warnings; 164.54s. Only live Databricks skipped. Live local MySQL and vendored Kumo SDK tests ran. |
| MCP suite | **96 passed**; includes env-only connection readiness and internal/public OAuth origins. |
| Python lint/format | Ruff passed. |
| Frontend | Production build, ESLint, Prettier passed. ESLint has one existing navigation warning in `common/UserMenu.tsx`. |
| OpenAPI | Regeneration completed; no tracked spec changes. |
| Migrations | Alembic upgrade and schema drift check passed in the isolated test database; both application migration jobs exited 0. |
| Images | Existing backend, frontend, and MCP Dockerfiles built on arm64. Frontend pnpm now matches package.json and installs without Corepack's failing fetch path. |
| Runtime | Full-container Compose topology healthy; API and ingestion have no published host ports. Optional host-web topology also passed runtime checks. |
| Ingestion/compilation | Four MySQL tables, 13 columns, 17 initial embedding rows ingested; four tables compiled successfully in 44.1s. |
| MCP | Public OAuth registration, signed consent, PKCE exchange, nine read-only tools, and authenticated readiness passed. Validation access token revoked. |
| Known answer | Correct join and completed-status filter returned **75.00 USD**. SQL was independently reexecuted with the reader account. |
| Unsupported answer | Advertising-spend question returned no SQL/rows and an explicit inability to answer. |
| Fresh MySQL volume | Official-image initialization completed; correct revenue and denied reader UPDATE verified. Disposable resources removed. |

## Receipts and reproduction

- [Model capabilities](ollama-models.json): real structured outputs, tool calling,
  finite 768-dimensional embeddings, local ranking.
- [Runtime boundaries](local-runtime.json): MySQL result/write denial, gateway
  authentication, browser-correct OAuth metadata, MCP rejects anonymous calls.
- [Authenticated MCP question](local-mcp-query.json): tool list, readiness, SQL,
  rows, answer, unsupported question, and token revocation. Contains only synthetic data.
- [Independent SQL and vector readback](sql-readback.json).
- [Fresh MySQL installation](mysql-fresh-install.json).
- [Operations and reproducible commands](../local-ollama.md).

The full test suite ran against a separate `auto_ontology_test` database with
the repository's deterministic Pagila/Chinook fixtures and `--extra kumo`.
Application data and volumes were preserved. The first suite run caught missing
SPDX headers; these were fixed before the final passing run. Live setup also
caught the fixed vector width, MySQL bootstrap grant narrowing, and MCP's
environment-source readiness omission; each was corrected and revalidated.

Registry/proxy failures required build retries and standard build proxy arguments
specific to this machine; no private proxy configuration was committed.

## Limits

This is a local integration smoke test, not an accuracy benchmark or business
certification. The revenue question supplies the intended measure and filter.
The 2B model repeatedly searched for unsupported ad spend before exhausting its
tool budget and refusing; this is safe in this fixture but inefficient.
Cosine ranking is not cross-encoder reranking; the fixture compiled no bridge
tables, while the local ranking primitive was checked independently. Readiness
checks configuration/catalog state; the actual question and SQL replay prove
source connectivity. Broader model evaluation, production operations, SSO,
Vault, and optional hosted predictions were not validated.

No pull request was opened and no remote CI run was reported for branch pushes.
