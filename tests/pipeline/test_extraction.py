from __future__ import annotations

from pathlib import Path

import pytest

from app.pipeline.extraction import extract_pages
from app.pipeline.types import PipelineError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class FakeOcrEngine:
    def __init__(self, *, available: bool = True, text: str = "OCR extracted text") -> None:
        self.available = available
        self.text = text
        self.images: list[bytes] = []

    def is_available(self) -> bool:
        return self.available

    def recognize(self, image_bytes: bytes) -> str:
        self.images.append(image_bytes)
        return self.text


async def test_digital_pdf_extracts_text_pages_and_records_method() -> None:
    result = await extract_pages(
        fixture_bytes("digital-text.pdf"),
        ocr_min_text_chars=50,
    )

    assert result.pages_total == 3
    assert result.page_errors == []
    assert [page.page_number for page in result.pages] == [1, 2, 3]
    assert [page.extraction_method for page in result.pages] == ["text", "text", "text"]
    assert "digital document" in result.pages[0].text
    assert "processing methods" in result.pages[1].text
    assert "reports results" in result.pages[2].text


async def test_image_only_pdf_uses_ocr_fallback() -> None:
    engine = FakeOcrEngine(text="Scanned page text from OCR")
    result = await extract_pages(
        fixture_bytes("image-only.pdf"),
        ocr_min_text_chars=50,
        ocr_engine=engine,
    )

    assert result.pages_total == 1
    assert result.page_errors == []
    assert len(result.pages) == 1
    page = result.pages[0]
    assert page.page_number == 1
    assert page.text == "Scanned page text from OCR"
    assert page.extraction_method == "ocr"
    assert page.headings == []
    assert len(engine.images) == 1
    assert engine.images[0].startswith(b"\x89PNG")


async def test_corrupt_pdf_raises_pdf_invalid() -> None:
    with pytest.raises(PipelineError) as excinfo:
        await extract_pages(fixture_bytes("corrupt.pdf"), ocr_min_text_chars=50)

    assert excinfo.value.code == "pdf_invalid"
    assert "could not be read" in excinfo.value.message.lower()


async def test_encrypted_pdf_raises_pdf_encrypted() -> None:
    with pytest.raises(PipelineError) as excinfo:
        await extract_pages(fixture_bytes("encrypted.pdf"), ocr_min_text_chars=50)

    assert excinfo.value.code == "pdf_encrypted"
    assert "password" in excinfo.value.message.lower()


async def test_extraction_reports_heartbeat_after_each_page() -> None:
    heartbeats: list[tuple[int, int]] = []

    async def heartbeat(processed: int, total: int) -> None:
        heartbeats.append((processed, total))

    await extract_pages(
        fixture_bytes("digital-text.pdf"),
        ocr_min_text_chars=50,
        heartbeat=heartbeat,
    )

    assert heartbeats == [(1, 3), (2, 3), (3, 3)]
