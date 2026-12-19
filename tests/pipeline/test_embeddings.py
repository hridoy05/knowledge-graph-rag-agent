from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest

from app.models import EMBEDDING_DIMENSION
from app.pipeline.embeddings import OpenAIEmbeddingClient
from app.pipeline.types import PipelineError


class StubEmbeddingsAPI:
    def __init__(self, handler: Callable[[list[str]], list[list[float]]]) -> None:
        self.handler = handler
        self.calls: list[dict[str, Any]] = []

    async def create(self, *, model: str, input: list[str]) -> Any:
        self.calls.append({"model": model, "input": list(input)})
        vectors = self.handler(list(input))
        return SimpleNamespace(
            data=[
                SimpleNamespace(index=index, embedding=vector)
                for index, vector in enumerate(vectors)
            ]
        )


class StubClient:
    def __init__(self, handler: Callable[[list[str]], list[list[float]]]) -> None:
        self.embeddings = StubEmbeddingsAPI(handler)


def vector(seed: float = 0.1) -> list[float]:
    return [seed] * EMBEDDING_DIMENSION


def make_client(
    handler: Callable[[list[str]], list[list[float]]],
    *,
    batch_size: int = 2,
    max_retries: int = 2,
    api_key: str | None = "test-key",
    sleeps: list[float] | None = None,
) -> tuple[OpenAIEmbeddingClient, StubClient]:
    stub = StubClient(handler)

    async def fake_sleep(delay: float) -> None:
        if sleeps is not None:
            sleeps.append(delay)

    client = OpenAIEmbeddingClient(
        api_key=api_key,
        model="test-embed",
        batch_size=batch_size,
        max_retries=max_retries,
        client=stub,
        sleep_fn=fake_sleep,
    )
    return client, stub


async def test_embeddings_batch_requests_and_preserve_order() -> None:
    def handler(items: list[str]) -> list[list[float]]:
        return [vector(float(item.split("-")[1])) for item in items]

    client, stub = make_client(handler, batch_size=2)

    embeddings = await client.embed(["text-1", "text-2", "text-3"])

    assert [item["input"] for item in stub.embeddings.calls] == [
        ["text-1", "text-2"],
        ["text-3"],
    ]
    assert [item["model"] for item in stub.embeddings.calls] == [
        "test-embed",
        "test-embed",
    ]
    assert [embedding[0] for embedding in embeddings] == [1.0, 2.0, 3.0]


async def test_embeddings_retry_transient_failure_then_succeed() -> None:
    attempts = 0

    def handler(items: list[str]) -> list[list[float]]:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise RuntimeError("temporary provider error")
        return [vector() for _ in items]

    sleeps: list[float] = []
    client, stub = make_client(handler, max_retries=2, sleeps=sleeps)

    embeddings = await client.embed(["hello"])

    assert len(embeddings) == 1
    assert len(embeddings[0]) == EMBEDDING_DIMENSION
    assert len(stub.embeddings.calls) == 3
    assert sleeps == [0.5, 1.0]


async def test_embeddings_permanent_failure_raises_provider_error() -> None:
    def handler(items: list[str]) -> list[list[float]]:
        raise RuntimeError("provider unavailable")

    sleeps: list[float] = []
    client, stub = make_client(handler, max_retries=2, sleeps=sleeps)

    with pytest.raises(PipelineError) as excinfo:
        await client.embed(["hello"])

    assert excinfo.value.code == "embedding_provider_error"
    assert "provider" in excinfo.value.message.lower()
    assert len(stub.embeddings.calls) == 3
    assert sleeps == [0.5, 1.0]


async def test_embeddings_missing_key_is_reported_before_provider_call() -> None:
    def handler(items: list[str]) -> list[list[float]]:
        raise AssertionError("should not be called")

    client, stub = make_client(handler, api_key=None)

    with pytest.raises(PipelineError) as excinfo:
        await client.embed(["hello"])

    assert excinfo.value.code == "embedding_not_configured"
    assert "OPENAI_API_KEY" in excinfo.value.message
    assert stub.embeddings.calls == []


async def test_embeddings_wrong_dimension_raises_dimension_mismatch() -> None:
    def handler(items: list[str]) -> list[list[float]]:
        return [[0.1, 0.2, 0.3] for _ in items]

    client, stub = make_client(handler)

    with pytest.raises(PipelineError) as excinfo:
        await client.embed(["hello"])

    assert excinfo.value.code == "embedding_dimension_mismatch"
    assert "expected" in excinfo.value.message
    assert len(stub.embeddings.calls) == 1


async def test_embeddings_empty_input_returns_empty_without_client() -> None:
    client, stub = make_client(lambda items: [], api_key=None)

    assert await client.embed([]) == []
    assert stub.embeddings.calls == []
