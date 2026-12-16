from __future__ import annotations

import pytest

from app.pipeline.chunking import chunk_pages
from app.pipeline.types import PageContent


def page(
    number: int,
    text: str,
    *,
    headings: list[str] | None = None,
    method: str = "text",
) -> PageContent:
    return PageContent(
        page_number=number,
        text=text,
        extraction_method=method,
        headings=headings or [],
    )


def test_chunks_respect_max_size_and_overlap() -> None:
    text = " ".join(f"word{i}" for i in range(80))
    pages = [page(1, text)]

    chunks = chunk_pages(pages, max_chars=80, overlap_chars=15)

    assert len(chunks) > 1
    assert all(len(chunk.text) <= 80 for chunk in chunks)
    for previous, following in zip(chunks, chunks[1:], strict=False):
        assert previous.text[-15:] == following.text[:15]
    assert chunks[0].text.startswith("word0")
    assert chunks[-1].text.endswith("word79")


def test_chunks_split_at_section_boundaries_first() -> None:
    pages = [
        page(
            1,
            "Introduction\n" + "alpha " * 30 + "\nMethods\n" + "beta " * 30,
            headings=["Introduction", "Methods"],
        )
    ]

    chunks = chunk_pages(pages, max_chars=90, overlap_chars=10)

    intro = [chunk for chunk in chunks if "alpha" in chunk.text]
    methods = [chunk for chunk in chunks if "beta" in chunk.text]
    assert intro
    assert methods
    assert all("beta" not in chunk.text for chunk in intro)
    assert all("alpha" not in chunk.text for chunk in methods)
    assert {chunk.section_path for chunk in intro} == {("Introduction",)}
    assert {chunk.section_path for chunk in methods} == {("Methods",)}


def test_chunk_spanning_pages_records_full_page_range_and_heading() -> None:
    pages = [
        page(1, "Introduction\nFirst page body text.\n", headings=["Introduction"]),
        page(2, "Second page continues the section.\n"),
    ]

    chunks = chunk_pages(pages, max_chars=500, overlap_chars=20)

    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.page_start == 1
    assert chunk.page_end == 2
    assert chunk.section_path == ("Introduction",)
    assert "First page" in chunk.text
    assert "Second page" in chunk.text


def test_chunker_is_deterministic_for_identical_input() -> None:
    pages = [
        page(1, "Heading\n" + "content " * 50, headings=["Heading"]),
        page(2, "more content " * 30),
    ]

    first = chunk_pages(pages, max_chars=120, overlap_chars=20)
    second = chunk_pages(pages, max_chars=120, overlap_chars=20)

    assert first == second


def test_chunker_rejects_invalid_settings() -> None:
    pages = [page(1, "text")]

    with pytest.raises(ValueError):
        chunk_pages(pages, max_chars=0, overlap_chars=0)
    with pytest.raises(ValueError):
        chunk_pages(pages, max_chars=10, overlap_chars=10)
    with pytest.raises(ValueError):
        chunk_pages(pages, max_chars=10, overlap_chars=-1)


def test_ocr_page_without_headings_keeps_empty_section_path() -> None:
    pages = [page(1, "scanned text " * 30, method="ocr")]

    chunks = chunk_pages(pages, max_chars=100, overlap_chars=10)

    assert chunks
    assert all(chunk.section_path == () for chunk in chunks)
    assert all(1 <= chunk.page_start <= chunk.page_end <= 1 for chunk in chunks)
