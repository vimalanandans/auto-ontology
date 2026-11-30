# SPDX-License-Identifier: Apache-2.0
"""Provider contract tests exercising real client request serialization."""

import json

import httpx
import pytest
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from auto_ontology.utils import embedding, llm_invoke, rerank


def test_ollama_routes_unmodified_tags_and_serializes_tools(monkeypatch) -> None:
    monkeypatch.setenv("REASONING_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_REASONING_EFFORT", "none")
    monkeypatch.setattr(llm_invoke, "_API_KEY", "")
    monkeypatch.setattr(llm_invoke, "_MODEL_NAME", "qwen3.5:2b")
    monkeypatch.setattr(llm_invoke, "_BASE_URL", "http://ollama.test/v1")
    seen = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "chat-1",
                "object": "chat.completion",
                "created": 0,
                "model": "qwen3.5:2b",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {
                                        "name": "lookup",
                                        "arguments": '{"term":"revenue"}',
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
            },
        )

    client = llm_invoke.get_llm_client()
    assert isinstance(client, ChatOpenAI)
    from openai import OpenAI

    client.client = OpenAI(
        api_key="ollama",
        base_url="http://ollama.test/v1",
        http_client=httpx.Client(transport=httpx.MockTransport(respond)),
    ).chat.completions
    tool = {
        "type": "function",
        "function": {
            "name": "lookup",
            "parameters": {
                "type": "object",
                "properties": {"term": {"type": "string"}},
                "required": ["term"],
            },
        },
    }
    result = client.bind_tools([tool]).invoke([HumanMessage(content="Find revenue")])
    assert seen[0]["model"] == "qwen3.5:2b"
    assert seen[0]["reasoning_effort"] == "none"
    assert seen[0]["tools"][0]["function"]["name"] == "lookup"
    assert result.tool_calls[0]["args"] == {"term": "revenue"}


@pytest.mark.parametrize("provider", ["nvidia", "openai"])
def test_hosted_provider_still_requires_key(monkeypatch, provider) -> None:
    monkeypatch.setenv("REASONING_PROVIDER", provider)
    monkeypatch.setattr(llm_invoke, "_API_KEY", "")
    with pytest.raises(EnvironmentError, match="API_KEY"):
        llm_invoke.get_llm_client()


def test_local_ranking_uses_cosine_and_never_calls_remote_reranker(monkeypatch) -> None:
    monkeypatch.setenv("RERANK_PROVIDER", "embedding")
    monkeypatch.setattr(embedding, "get_embed_params", lambda: None)
    monkeypatch.setattr(
        embedding,
        "embed_texts",
        lambda texts, params, kind: (
            [[1.0, 0.0]] if kind == "query" else [[0.0, 4.0], [5.0, 0.0]]
        ),
    )
    monkeypatch.setattr(rerank, "_scores", lambda *a, **k: pytest.fail("remote call"))
    result = rerank.rerank_hits(
        "revenue",
        [{"text": "a"}, {"text": "b"}],
        rerank_invoke_url="unused",
        model_name="unused",
    )
    assert [hit["text"] for hit in result] == ["b", "a"]
    assert [hit["_rerank_score"] for hit in result] == [1.0, 0.0]


@pytest.mark.parametrize("vector", [None, [], [1.0], [0.0, 0.0], [float("nan"), 1.0]])
def test_local_ranking_rejects_invalid_vectors(monkeypatch, vector) -> None:
    monkeypatch.setattr(embedding, "get_embed_params", lambda: None)
    monkeypatch.setattr(
        embedding,
        "embed_texts",
        lambda texts, params, kind: [[1.0, 0.0]] if kind == "query" else [vector],
    )
    with pytest.raises(ValueError):
        rerank._embedding_scores("question", ["candidate"])
