from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PageContent:
    page_number: int
    text: str
    extraction_method: str
    headings: list[str] = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return len(self.text)


@dataclass
class ExtractionResult:
    pages: list[PageContent]
    page_errors: list[dict[str, Any]]
    pages_total: int


@dataclass(frozen=True)
class ChunkDraft:
    text: str
    page_start: int
    page_end: int
    section_path: tuple[str, ...]

    @property
    def char_count(self) -> int:
        return len(self.text)


@dataclass(frozen=True)
class EmbeddedChunk:
    draft: ChunkDraft
    embedding: list[float]


class PipelineError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
