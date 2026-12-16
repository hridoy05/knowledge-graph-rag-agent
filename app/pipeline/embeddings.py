from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from app.models import EMBEDDING_DIMENSION
from app.pipeline.types import PipelineError

SleepFn = Callable[[float], Awaitable[Any]]


class EmbeddingClient(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class OpenAIEmbeddingClient:
    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        batch_size: int,
        max_retries: int,
        client: Any | None = None,
        expected_dimension: int = EMBEDDING_DIMENSION,
        backoff_base_seconds: float = 0.5,
        sleep_fn: SleepFn = asyncio.sleep,
    ) -> None:
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        self.api_key = api_key
        self.model = model
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.expected_dimension = expected_dimension
        self.backoff_base_seconds = backoff_base_seconds
        self._sleep = sleep_fn
        self._client = client

    def _get_client(self) -> Any:
        if not self.api_key:
            raise PipelineError(
                "embedding_not_configured",
                "Embedding provider is not configured: set OPENAI_API_KEY.",
            )
        if self._client is None:
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(api_key=self.api_key)
        return self._client

    async def _create_embeddings(self, batch: list[str]) -> Any:
        client = self._get_client()
        attempts = self.max_retries + 1
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                return await client.embeddings.create(model=self.model, input=batch)
            except Exception as exc:
                last_error = exc
                if attempt + 1 >= attempts:
                    break
                delay = self.backoff_base_seconds * (2**attempt)
                await self._sleep(delay)
        raise PipelineError(
            "embedding_provider_error",
            f"Embedding provider failed after {attempts} attempts.",
        ) from last_error

    def _validate(self, response: Any, expected_count: int) -> list[list[float]]:
        data = list(getattr(response, "data", []))
        data.sort(key=lambda item: int(getattr(item, "index", 0)))
        if len(data) != expected_count:
            raise PipelineError(
                "embedding_provider_error",
                "Embedding provider returned an unexpected number of embeddings.",
            )
        embeddings: list[list[float]] = []
        for item in data:
            vector = [float(value) for value in getattr(item, "embedding", [])]
            if len(vector) != self.expected_dimension:
                raise PipelineError(
                    "embedding_dimension_mismatch",
                    (
                        f"Embedding provider returned dimension {len(vector)}; "
                        f"expected {self.expected_dimension}."
                    ),
                )
            embeddings.append(vector)
        return embeddings

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        self._get_client()
        all_embeddings: list[list[float]] = []
        for offset in range(0, len(texts), self.batch_size):
            batch = texts[offset : offset + self.batch_size]
            response = await self._create_embeddings(batch)
            all_embeddings.extend(self._validate(response, len(batch)))
        return all_embeddings


def build_embedding_client(
    *,
    api_key: str | None,
    model: str,
    batch_size: int,
    max_retries: int,
) -> OpenAIEmbeddingClient:
    return OpenAIEmbeddingClient(
        api_key=api_key,
        model=model,
        batch_size=batch_size,
        max_retries=max_retries,
    )
