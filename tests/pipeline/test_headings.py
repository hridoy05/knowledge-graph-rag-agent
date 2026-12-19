from __future__ import annotations

from pathlib import Path

from app.pipeline.extraction import extract_pages, extract_text_layer
from app.pipeline.types import PageContent

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class FakeOcrEngine:
    def __init__(self, text: str) -> None:
        self.text = text

    def is_available(self) -> bool:
        return True

    def recognize(self, image_bytes: bytes) -> str:
        return self.text


async def test_text_layer_pages_detect_headings_from_font_metadata() -> None:
    result = await extract_pages(
        (FIXTURES / "digital-text.pdf").read_bytes(),
        ocr_min_text_chars=50,
    )

    assert [page.headings for page in result.pages] == [
        ["Introduction"],
        ["Methods"],
        ["Results"],
    ]


async def test_ocr_pages_have_no_fabricated_headings() -> None:
    result = await extract_pages(
        (FIXTURES / "image-only.pdf").read_bytes(),
        ocr_min_text_chars=50,
        ocr_engine=FakeOcrEngine("A Larger Looking OCR Title\nBody text from OCR"),
    )

    assert len(result.pages) == 1
    assert result.pages[0].extraction_method == "ocr"
    assert result.pages[0].headings == []


async def test_heading_ratio_rule_can_exclude_headings() -> None:
    result = await extract_pages(
        (FIXTURES / "digital-text.pdf").read_bytes(),
        ocr_min_text_chars=50,
        heading_ratio=3.0,
    )

    assert [page.headings for page in result.pages] == [[], [], []]


def test_extract_text_layer_ignores_uniform_font_size() -> None:
    class Char(dict):
        pass

    class FakePage:
        chars = [Char(text="a", size=12.0), Char(text="b", size=12.0)]

        def extract_text(self) -> str:
            return "Uniform text"

        def extract_text_lines(self, return_chars: bool = True) -> list[dict[str, object]]:
            return [{"text": "Uniform text", "chars": self.chars}]

    text, headings = extract_text_layer(FakePage())

    assert text == "Uniform text"
    assert headings == []


def test_page_content_char_count_uses_text_length() -> None:
    page = PageContent(
        page_number=1,
        text="hello",
        extraction_method="text",
        headings=["Heading"],
    )
    assert page.char_count == 5
