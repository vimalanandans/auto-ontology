<!-- SPDX-License-Identifier: Apache-2.0 -->

# Review: local Ollama, MySQL, and MCP stack

Reviewed commits `ac06d8b3` through `2be254dc` against merge base `672513177d4b1f77e0ab6c8da2f2a34f6ff07835`, using `ollama-local-stack.md` as the spec and `CLAUDE.md` as the principal standards source. This is a static review; the reported tests and runtime receipts were inspected but not rerun.

## Standards

No actionable violation of the documented repository standards or compelling code-smell finding was identified.

## Spec

### [P2] Semantic embedding paths ignore the selected provider and load limits

R2 requires standard OpenAI/Ollama embedding requests. `auto_ontology/semantic/embed.py:118` and `auto_ontology/semantic/semantic_fk.py:448` construct `EmbedParams` directly without the provider or load settings. The new default in `auto_ontology/utils/embedding.py:100` is `nvidia`, so these paths send the NVIDIA-only `input_type`, `truncate`, and `modality` fields even when `EMBED_PROVIDER=ollama` or `openai`; they also use the defaults of 32 for batch size and concurrency instead of the configured local limits. An endpoint that rejects extra fields can fail semantic indexing or foreign-key retrieval, and local workloads can exceed their intended request limits. Resolve the shared embedding configuration in these paths and test the actual semantic callers with a strict compatible endpoint. The successful sample does not establish behavior for endpoints that reject extra fields.

### [P2] Host-web fallback depends on an undocumented RTK executable

R8 requires a developer host-web overlay. `dev_tools/local_web.py:34` and `:40` invoke `rtk` as a subprocess for migration and Next.js startup, but the setup guide lists Docker, uv, Ollama and pnpm without RTK as a prerequisite. On a machine without RTK, the documented launcher raises `FileNotFoundError` before starting the web app. The guide also prefixes its user commands with `rtk`. Invoke the underlying commands directly in application code and provide commands that work with the documented prerequisites.

## Evidence and limits

The validation index records 3,752 backend/developer tests, 96 MCP tests, image builds, fresh MySQL initialization, and an authenticated fixture query returning 75.00 USD. Those receipts demonstrate the tested local configuration, not compatibility with every OpenAI-compatible endpoint or every host environment. No tests or live services were executed during this review.

Summary: Standards: 0 findings. Spec: 2 findings, both P2.
