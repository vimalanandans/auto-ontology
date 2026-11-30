# SPDX-FileCopyrightText: Copyright (c) 2026, NVIDIA CORPORATION & AFFILIATES.
# All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Rerank candidate hits against a query with the configured ranking endpoint.

Mirrors :mod:`auto_ontology.utils.embedding`: the endpoint, model, and API key
are read from the environment here. Two request schemas are in use, picked by
the URL, and each built-in default uses a different one:

* ``…/rerank`` (inference-api, ``sk-`` keys) --
  ``{"query": str, "documents": [str], "top_n"}``, scored by
  ``results[].relevance_score``.
* ``…/reranking`` or ``…/ranking`` (NIM, ``nvapi-`` keys) --
  ``{"query": {"text"}, "passages": [{"text"}], "truncate"}``, scored by
  ``rankings[].logit``.

Any other URL is treated as a NIM base and gets ``/v1/ranking`` appended.
"""

from __future__ import annotations

import math
import os
from typing import Any

import httpx

from auto_ontology.utils.model_config import resolve

# Hosted NeMo reranking endpoint — no local GPU required. Override RERANK_ENDPOINT
# to point at a self-hosted vLLM/NIM ranking server. Each field falls back to
# DEFAULT_MODELS_<field> when unset.
_RERANK_ENDPOINT = resolve("RERANK", "ENDPOINT")
_RERANK_MODEL = resolve("RERANK", "MODEL")
_RERANK_API_KEY = resolve("RERANK", "API_KEY")

_TIMEOUT_S = 30.0


def get_rerank_kwargs() -> dict[str, str]:
    """Keyword args for :func:`rerank_hits` (remote NeMo reranking endpoint)."""
    return {
        "rerank_invoke_url": _RERANK_ENDPOINT,
        "model_name": _RERANK_MODEL,
        "api_key": _RERANK_API_KEY,
    }


def _ranking_url(endpoint: str) -> str:
    url = endpoint.rstrip("/")
    if url.endswith(("/reranking", "/ranking", "/rerank")):
        return url
    return f"{url}/v1/ranking"


def _scores(
    query: str, documents: list[str], *, url: str, model_name: str, api_key: str
) -> list[float]:
    """One score per document, higher is better; ``-inf`` for any not returned."""
    v1 = url.endswith("/rerank")
    if v1:
        payload: dict[str, Any] = {
            "model": model_name,
            "query": query,
            "documents": documents,
            "top_n": len(documents),
        }
    else:
        payload = {
            "model": model_name,
            "query": {"text": query},
            "passages": [{"text": d} for d in documents],
            "truncate": "END",
        }
    headers = {"accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    response = httpx.post(url, json=payload, headers=headers, timeout=_TIMEOUT_S)
    response.raise_for_status()
    data = response.json()

    items = (
        data.get("results" if v1 else "rankings") if isinstance(data, dict) else None
    )
    score_key = "relevance_score" if v1 else "logit"
    scores = [float("-inf")] * len(documents)
    for item in items if isinstance(items, list) else []:
        try:
            index, score = int(item["index"]), float(item[score_key])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= index < len(scores):
            scores[index] = score
    return scores


def rerank_hits(
    query: str,
    hits: list[dict[str, Any]],
    *,
    rerank_invoke_url: str,
    model_name: str,
    api_key: str = "",
    top_n: int | None = None,
    text_key: str = "text",
) -> list[dict[str, Any]]:
    """*hits* sorted by relevance to *query*, best first, each with ``_rerank_score``.

    A hit that already carries ``_rerank_score`` keeps it. Ties keep their
    input order. Raises on an endpoint error; the caller picks the fallback.
    """
    if not hits:
        return hits
    provider = (os.environ.get("RERANK_PROVIDER") or "endpoint").strip().lower()
    documents = [str(hit.get(text_key) or "") for hit in hits]
    if provider == "embedding":
        scores = _embedding_scores(query, documents)
    elif provider == "endpoint":
        scores = _scores(
            query,
            documents,
            url=_ranking_url(rerank_invoke_url),
            model_name=model_name,
            api_key=api_key,
        )
    else:
        raise ValueError("RERANK_PROVIDER must be endpoint or embedding")
    ranked = sorted(
        ({"_rerank_score": score, **hit} for hit, score in zip(hits, scores)),
        key=lambda hit: hit["_rerank_score"],
        reverse=True,
    )
    return ranked[:top_n] if top_n is not None else ranked


def _embedding_scores(query: str, documents: list[str]) -> list[float]:
    """Explicit local cosine ranking; not a cross-encoder or error fallback."""
    from auto_ontology.utils.embedding import embed_texts, get_embed_params

    params = get_embed_params()
    query_vectors = embed_texts([query], params, "query")
    vectors = embed_texts(documents, params, "passage")
    if len(query_vectors) != 1 or len(vectors) != len(documents):
        raise ValueError("Ranking requires one embedding per input")
    query_vector = query_vectors[0]
    if not query_vector:
        raise ValueError("Ranking query has no embedding")

    def norm(vector: list[float]) -> float:
        if not all(math.isfinite(value) for value in vector):
            raise ValueError("Ranking embeddings must be finite")
        length = math.hypot(*vector)
        if not math.isfinite(length) or length == 0:
            raise ValueError("Ranking embeddings must have finite nonzero norms")
        return length

    query_norm = norm(query_vector)
    scores = []
    for vector in vectors:
        if not vector or len(vector) != len(query_vector):
            raise ValueError("Ranking embeddings must have matching dimensions")
        vector_norm = norm(vector)
        score = sum(
            (a / query_norm) * (b / vector_norm) for a, b in zip(query_vector, vector)
        )
        scores.append(max(-1.0, min(1.0, score)))
    return scores
