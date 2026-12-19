from __future__ import annotations

from pathlib import Path

import pytest

from app.pipeline.extraction import extract_pages

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class UnavailableOcrEngine:
    def is_available(self) -> bool:
        return False

    def recognize(self, image_bytes: bytes) -> str:
        raise AssertionError("OCR engine should not be called when unavailable")


class AvailableOcrEngine:
    def is_available(self) -> bool:
        return True

    def recognize(self, image_bytes: bytes) -> str:
        return "text from fake tesseract"


async def test_missing_tesseract_records_ocr_unavailable_page_error() -> None:
    result = await extract_pages(
        (FIXTURES / "image-only.pdf").read_bytes(),
        ocr_min_text_chars=50,
        ocr_engine=UnavailableOcrEngine(),
    )

    assert result.pages == []
    assert result.pages_total == 1
    assert result.page_errors == [
        {
            "page": 1,
            "code": "ocr_unavailable",
            "message": "OCR is required for this page, but Tesseract is not available.",
        }
    ]


async def test_tesseract_availability_detection_returns_false_when_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.pipeline import extraction

    def missing() -> object:
        raise RuntimeError("tesseract not found")

    monkeypatch.setattr(extraction.pytesseract, "get_tesseract_version", missing)

    result = await extract_pages(
        (FIXTURES / "image-only.pdf").read_bytes(),
        ocr_min_text_chars=50,
    )

    assert result.pages == []
    assert [error["code"] for error in result.page_errors] == ["ocr_unavailable"]


async def test_ocr_available_page_succeeds() -> None:
    result = await extract_pages(
        (FIXTURES / "image-only.pdf").read_bytes(),
        ocr_min_text_chars=50,
        ocr_engine=AvailableOcrEngine(),
    )

    assert [page.extraction_method for page in result.pages] == ["ocr"]
    assert result.page_errors == []
