from __future__ import annotations

import io
import statistics
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

import pdfplumber
import pypdfium2 as pdfium
import pytesseract
from pdfminer.pdfdocument import PDFPasswordIncorrect
from PIL import Image

from app.pipeline.types import ExtractionResult, PageContent, PipelineError

HEADING_SIZE_RATIO = 1.2
OCR_RENDER_DPI = 216
DEFAULT_PDF_RENDER_SCALE = OCR_RENDER_DPI // 72

PageHeartbeat = Callable[[int, int], Awaitable[None]]


class OcrEngine(Protocol):
    def is_available(self) -> bool: ...

    def recognize(self, image_bytes: bytes) -> str: ...


class TesseractOcrEngine:
    def is_available(self) -> bool:
        try:
            pytesseract.get_tesseract_version()
        except Exception:
            return False
        return True

    def recognize(self, image_bytes: bytes) -> str:
        image = Image.open(io.BytesIO(image_bytes))
        try:
            return str(pytesseract.image_to_string(image))
        finally:
            image.close()


def _is_encrypted_error(exc: Exception) -> bool:
    if isinstance(exc, PDFPasswordIncorrect):
        return True
    for arg in exc.args:
        if isinstance(arg, PDFPasswordIncorrect):
            return True
    return "PDFPasswordIncorrect" in repr(exc)


def _classify_pdf_error(exc: Exception) -> PipelineError:
    if _is_encrypted_error(exc):
        return PipelineError(
            "pdf_encrypted",
            "The PDF is password-protected and cannot be processed.",
        )
    return PipelineError("pdf_invalid", "The PDF could not be read.")


def _norm(text: str) -> str:
    return " ".join(text.split())


def extract_text_layer(
    page: Any, *, heading_ratio: float = HEADING_SIZE_RATIO
) -> tuple[str, list[str]]:
    text = (page.extract_text() or "").strip()
    if not text or not page.chars:
        return text, []

    sizes = [
        float(char["size"])
        for char in page.chars
        if isinstance(char.get("size"), (int, float))
    ]
    if not sizes:
        return text, []
    body_size = statistics.median(sizes)

    headings: list[str] = []
    try:
        lines = page.extract_text_lines(return_chars=True)
    except Exception:
        lines = []
    for line in lines:
        line_text = str(line.get("text", "")).strip()
        if not line_text:
            continue
        line_sizes = [
            float(char["size"])
            for char in line.get("chars", [])
            if isinstance(char.get("size"), (int, float))
        ]
        if not line_sizes:
            continue
        line_size = statistics.median(line_sizes)
        if body_size > 0 and line_size > body_size * heading_ratio:
            if line_text not in headings:
                headings.append(line_text)
    return text, headings


def rasterize_page(pdf_bytes: bytes, page_index: int) -> bytes:
    document = pdfium.PdfDocument(pdf_bytes)
    try:
        page = document[page_index]
        try:
            bitmap = page.render(scale=DEFAULT_PDF_RENDER_SCALE)
            image = bitmap.to_pil()
            try:
                buffer = io.BytesIO()
                image.save(buffer, format="PNG")
                return buffer.getvalue()
            finally:
                image.close()
        finally:
            page.close()
    finally:
        document.close()


async def extract_pages(
    pdf_bytes: bytes,
    *,
    ocr_min_text_chars: int,
    heartbeat: PageHeartbeat | None = None,
    ocr_engine: OcrEngine | None = None,
    heading_ratio: float = HEADING_SIZE_RATIO,
) -> ExtractionResult:
    engine = ocr_engine or TesseractOcrEngine()
    try:
        pdf = pdfplumber.open(io.BytesIO(pdf_bytes))
    except Exception as exc:
        raise _classify_pdf_error(exc) from exc

    pages: list[PageContent] = []
    page_errors: list[dict[str, Any]] = []
    with pdf:
        try:
            total = len(pdf.pages)
        except Exception as exc:
            raise _classify_pdf_error(exc) from exc

        for page_number in range(1, total + 1):
            try:
                page = pdf.pages[page_number - 1]
                text, headings = extract_text_layer(page, heading_ratio=heading_ratio)
            except Exception as exc:
                raise _classify_pdf_error(exc) from exc

            method = "text"
            if len(text.strip()) < ocr_min_text_chars:
                if engine.is_available():
                    try:
                        image_bytes = rasterize_page(pdf_bytes, page_number - 1)
                        ocr_text = engine.recognize(image_bytes).strip()
                    except Exception:
                        page_errors.append(
                            {
                                "page": page_number,
                                "code": "ocr_failed",
                                "message": "OCR could not be completed for this page.",
                            }
                        )
                        ocr_text = ""
                    method = "ocr"
                    text = ocr_text
                    headings = []
                    if not text.strip():
                        page_errors.append(
                            {
                                "page": page_number,
                                "code": "no_text_extracted",
                                "message": "No text could be extracted from this page.",
                            }
                        )
                else:
                    page_errors.append(
                        {
                            "page": page_number,
                            "code": "ocr_unavailable",
                            "message": (
                                "OCR is required for this page, but Tesseract is not available."
                            ),
                        }
                    )
                    if heartbeat is not None:
                        await heartbeat(page_number, total)
                    continue

            if text.strip():
                pages.append(
                    PageContent(
                        page_number=page_number,
                        text=text,
                        extraction_method=method,
                        headings=headings,
                    )
                )
            if heartbeat is not None:
                await heartbeat(page_number, total)

    return ExtractionResult(
        pages=pages,
        page_errors=page_errors,
        pages_total=total,
    )


__all__ = [
    "OcrEngine",
    "TesseractOcrEngine",
    "extract_pages",
    "extract_text_layer",
    "rasterize_page",
]
