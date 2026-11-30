<!-- SPDX-License-Identifier: Apache-2.0 -->

# Ollama local stack implementation specification

Status: implemented and locally validated. Branch: `ai-coding/ollama-local-mysql-mcp`.

## Goal and scope
Run Auto-Ontology locally with host Ollama, a MySQL demonstration source,
Postgres/pgvector application storage, and the existing OAuth-protected MCP server.
Keep the existing NVIDIA deployment behavior as the default. No replacement installer,
new MCP write tools, production database migrations, or cloud inference is required.

## Requirements and decisions
- R1: Explicit per-role chat provider selection (`auto`, `nvidia`, `openai`,
  `ollama`) preserves old model-name routing under `auto`. Ollama uses the
  existing OpenAI-compatible client, unchanged model tags, structured output,
  and tool calling; a local placeholder key is not a real credential.
- R2: Embedding providers explicitly select NVIDIA request extensions or standard
  OpenAI/Ollama requests. Ingest and search share the model and vector dimensions.
  `EMBED_DIMENSIONS` defaults to the original 2048; local Nomic explicitly uses
  768, checked against live output. Never resize populated collections implicitly.
- R3: Offer explicit embedding-similarity reranking for the local stack. This is
  cosine ranking, not a cross-encoder, and has different quality characteristics.
  Existing hosted endpoint reranking remains the default; never silently fall back.
- R4: Extend the existing Compose stack with an optional local overlay: MySQL 8.4
  sample sales data, a SELECT-only source account, persisted data, loopback host
  bindings, and an MCP image built from the existing package. Host Ollama keeps
  native GPU access on Apple Silicon. Internal API/ingestion ports stay private.
- R5: Generate ignored local credentials with restrictive file permissions; never
  overwrite existing configuration. Use one explicit Compose env file for both
  interpolation and service environments. Do not commit secrets or model weights.
- R6: Preflight checks must exercise real chat structured output, tool calls,
  embeddings, cosine ranking, MySQL reads and rejected writes, web authentication,
  OAuth discovery, and MCP discovery. A successful startup is not query readiness.
- R7: Document user sign-in, compile/readiness gates, a known SQL revenue result,
  backup/stop behavior, limitations, and reproducible validation receipts. A full
  answer claim requires SQL/row comparison and authenticated MCP verification.
- R8: Support a developer host-web overlay using the same configuration and
  gateway authentication, with backend exposure restricted to host loopback.
  This allows local development independent of container registry availability.

## Tasks and verification
- [x] Add explicit providers and request compatibility; run focused regression tests.
- [x] Add local ranking with validation of embedding shape, norms, and scores; test failures.
- [x] Add local Compose, read-only MySQL fixture, credential initialization and MCP image;
      validate resolved Compose configuration and sample SQL totals.
- [x] Add capability/runtime checks and local operations documentation; test check failures.
- [x] Run focused tests, lint, relevant existing suites, container builds, and local
      smoke checks; record exact results and any unmet acceptance criteria.
- [x] Commit and push the spec, implementation, and validation milestones separately.

## Acceptance and evidence
Final evidence is indexed in [docs/validation/README.md](docs/validation/README.md):
3752 backend/developer tests passed (one live Databricks skip), 96 MCP tests passed,
frontend build/lint/format passed, all three application images built, and the full
Compose stack is healthy. Real local OAuth/PKCE and MCP returned 75.00 USD with
correct SQL; the unsupported ad-spend question returned no computed result.
Fresh-volume MySQL initialization and reader write denial also passed.

Hosted defaults pass existing tests. Local capabilities produce valid structured
objects, real tool-call arguments, finite nonzero embeddings, and ranked candidates.
MySQL sample revenue for completed orders is 75.00; the source account cannot mutate
it. UI and OAuth discovery respond; MCP exposes its curated read-only tools and
requires login. Ingestion/compilation and an authenticated question are verified
separately from unauthenticated health. End-to-end execution remains unverified until
these checks actually pass. Models and hardware are recorded rather than assumed.

## Risks
Model quality/context limits, compilation concurrency, Docker memory/disk, model
download size, auth redirects, embedding model changes (require explicit re-embedding),
and cross-engine SQL differences. No destructive resets or volume deletion.

## Sources
`CLAUDE.md`, `docs/architecture.md`, `docs/mcp.md`, `docs/authentication.md`,
`skills/nvidia-ontology-{setup,management,query}/SKILL.md`, existing Compose and
model utilities. Ollama compatibility: https://docs.ollama.com/api/openai-compatibility
and https://docs.ollama.com/capabilities/structured-outputs .
