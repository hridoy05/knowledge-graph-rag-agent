from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from app.pipeline.types import ChunkDraft, PageContent

_BOUNDARIES = ("\n\n", "\n", ". ", " ")


@dataclass
class _Section:
    path: tuple[str, ...]
    parts: list[str] = field(default_factory=list)
    spans: list[tuple[int, int, int]] = field(default_factory=list)
    length: int = 0

    def append(self, text: str, page_number: int) -> None:
        if not text:
            return
        if self.length > 0:
            start = self.length
            self.parts.append("\n")
            self.spans.append((start, start + 1, page_number))
            self.length += 1
        start = self.length
        self.parts.append(text)
        self.spans.append((start, start + len(text), page_number))
        self.length += len(text)

    @property
    def text(self) -> str:
        return "".join(self.parts)


def _matches_heading(line: str, heading: str) -> bool:
    return " ".join(line.split()) == " ".join(heading.split())


def _build_sections(pages: Sequence[PageContent]) -> list[_Section]:
    sections: list[_Section] = []
    active: _Section | None = None
    current_path: tuple[str, ...] = ()

    for page in pages:
        if not page.text:
            continue
        headings = [heading for heading in page.headings if heading.strip()]
        heading_index = 0
        for line in page.text.splitlines(keepends=True):
            stripped = line.strip()
            if (
                heading_index < len(headings)
                and stripped
                and _matches_heading(line, headings[heading_index])
            ):
                current_path = (headings[heading_index],)
                active = _Section(path=current_path)
                sections.append(active)
                heading_index += 1
            if active is None:
                active = _Section(path=current_path)
                sections.append(active)
            active.append(line, page.page_number)

    return [section for section in sections if section.text.strip()]


def _window_starts(
    text: str, max_chars: int, overlap_chars: int
) -> list[tuple[int, int]]:
    windows: list[tuple[int, int]] = []
    start = 0
    length = len(text)
    while start < length:
        remaining = length - start
        if remaining <= max_chars:
            windows.append((start, length))
            break
        limit = start + max_chars
        minimum = start + max((limit - start) // 2, overlap_chars + 1)
        end = limit
        if minimum < limit:
            for boundary in _BOUNDARIES:
                index = text.rfind(boundary, minimum, limit)
                if index != -1:
                    candidate = index + len(boundary)
                    if candidate > start + overlap_chars:
                        end = candidate
                        break
        windows.append((start, end))
        next_start = end - overlap_chars
        start = max(start + 1, next_start)
    return windows


def _page_range(
    spans: Sequence[tuple[int, int, int]], start: int, end: int
) -> tuple[int, int]:
    pages = [
        page_number
        for span_start, span_end, page_number in spans
        if span_start < end and span_end > start
    ]
    return min(pages), max(pages)


def chunk_pages(
    pages: Sequence[PageContent],
    *,
    max_chars: int,
    overlap_chars: int,
) -> list[ChunkDraft]:
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if overlap_chars < 0 or overlap_chars >= max_chars:
        raise ValueError("overlap_chars must be non-negative and less than max_chars")

    chunks: list[ChunkDraft] = []
    for section in _build_sections(pages):
        text = section.text
        if not text.strip():
            continue
        for start, end in _window_starts(text, max_chars, overlap_chars):
            chunk_text = text[start:end]
            if not chunk_text.strip():
                continue
            page_start, page_end = _page_range(section.spans, start, end)
            chunks.append(
                ChunkDraft(
                    text=chunk_text,
                    page_start=page_start,
                    page_end=page_end,
                    section_path=section.path,
                )
            )
    return chunks
