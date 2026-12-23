"""Unit tests for BloodReportExtractor (text + vision, no Tesseract)."""
from __future__ import annotations

import io
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import fitz
import pytest
from PIL import Image

from app.config import Settings
from app.platform.ai.extraction.blood_report_extraction import (
    BloodReportExtractor,
    _MAX_PDF_PAGES,
)


SAMPLE_EXTRACTED = {
    "report_date": "2024-03-15",
    "hb": 13.5,
    "rbc": 4.8,
    "wbc": 7.2,
    "platelets": 250,
    "fbs": 95,
    "hba1c": 5.4,
    "cholesterol": 180,
    "triglycerides": 120,
    "hdl": 55,
    "ldl": 100,
    "alt": 25,
    "ast": 22,
    "bilirubin": 0.8,
    "albumin": 4.2,
    "creatinine": 0.9,
    "urea": 28,
    "egfr": 95,
    "vitamin_d": 32,
    "vitamin_b12": 450,
    "tsh": 2.1,
    "ferritin": 80,
}


def _mock_completion(payload: dict) -> MagicMock:
    response = MagicMock()
    response.choices = [
        SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))
    ]
    return response


def _make_png_bytes(color=(255, 255, 255), size=(100, 80)) -> bytes:
    image = Image.new("RGB", size, color)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _make_jpeg_bytes(size=(120, 90)) -> bytes:
    image = Image.new("RGB", size, (200, 200, 200))
    buf = io.BytesIO()
    image.save(buf, format="JPEG")
    return buf.getvalue()


def _make_text_pdf(text: str = "Hb: 13.5 g/dL\nFBS: 95 mg/dL\nReport Date: 15/03/2024") -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _make_image_only_pdf() -> bytes:
    """PDF with an embedded image and no extractable text."""
    png = _make_png_bytes(size=(200, 150))
    doc = fitz.open()
    page = doc.new_page(width=200, height=150)
    page.insert_image(page.rect, stream=png)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture
def extractor() -> BloodReportExtractor:
    with patch(
        "app.platform.ai.extraction.blood_report_extraction.OpenAI"
    ) as mock_openai:
        mock_client = MagicMock()
        mock_openai.return_value = mock_client
        instance = BloodReportExtractor()
        instance.client = mock_client
        yield instance


class TestBloodReportModelConfig:
    def test_default_blood_report_model_is_gpt_4o_mini(self):
        settings = Settings(
            _env_file=None,
            OPENROUTER_API_KEY="test-key",
        )
        assert settings.BLOOD_REPORT_MODEL == "openai/gpt-4o-mini"

    def test_extractor_uses_settings_model(self, extractor):
        assert extractor.model == "openai/gpt-4o-mini"


class TestValidateAndClean:
    def test_preserves_report_date_yyyy_mm_dd(self, extractor):
        cleaned = extractor._validate_and_clean_extracted_data(
            {
                "report_date": "2024-03-15",
                "hb": "13.5",
                "rbc": 0,
                "wbc": "",
                "platelets": None,
                "fbs": "95",
            }
        )
        assert cleaned["report_date"] == "2024-03-15"
        assert cleaned["hb"] == 13.5
        assert cleaned["rbc"] is None
        assert cleaned["wbc"] is None
        assert cleaned["platelets"] is None
        assert cleaned["fbs"] == 95.0

    def test_report_date_unparseable_becomes_none(self, extractor):
        cleaned = extractor._validate_and_clean_extracted_data(
            {"report_date": "not-a-date", "hb": 12}
        )
        assert cleaned["report_date"] is None
        assert cleaned["hb"] == 12.0

    def test_report_date_alternate_format_normalized(self, extractor):
        cleaned = extractor._validate_and_clean_extracted_data(
            {"report_date": "15/03/2024", "hb": 12}
        )
        assert cleaned["report_date"] == "2024-03-15"


class TestDigitalPdfExtraction:
    def test_digital_pdf_uses_text_path(self, extractor):
        pdf_bytes = _make_text_pdf()
        extractor.client.chat.completions.create.return_value = _mock_completion(
            SAMPLE_EXTRACTED
        )

        result = extractor.process_file(pdf_bytes, ".pdf")

        assert result["report_date"] == "2024-03-15"
        assert result["hb"] == 13.5
        assert result["hba1c"] == 5.4

        call_kwargs = extractor.client.chat.completions.create.call_args.kwargs
        assert call_kwargs["model"] == extractor.model
        messages = call_kwargs["messages"]
        user_content = messages[1]["content"]
        assert isinstance(user_content, str)
        assert "Hb:" in user_content or "13.5" in user_content


class TestScannedPdfVisionFallback:
    def test_image_only_pdf_falls_back_to_vision(self, extractor):
        pdf_bytes = _make_image_only_pdf()
        extractor.client.chat.completions.create.return_value = _mock_completion(
            SAMPLE_EXTRACTED
        )

        result = extractor.process_file(pdf_bytes, ".pdf")

        assert result["report_date"] == "2024-03-15"
        assert result["hb"] == 13.5

        call_kwargs = extractor.client.chat.completions.create.call_args.kwargs
        assert call_kwargs["model"] == extractor.model
        user_content = call_kwargs["messages"][1]["content"]
        assert isinstance(user_content, list)
        assert user_content[0]["type"] == "text"
        image_parts = [p for p in user_content if p.get("type") == "image_url"]
        assert len(image_parts) >= 1
        assert image_parts[0]["image_url"]["url"].startswith("data:image/")

    def test_short_text_triggers_vision_fallback(self, extractor):
        # PDF with only whitespace / tiny text should be treated as scanned.
        pdf_bytes = _make_text_pdf("   \n  ")
        extractor.client.chat.completions.create.return_value = _mock_completion(
            SAMPLE_EXTRACTED
        )

        result = extractor.process_file(pdf_bytes, ".pdf")
        assert result["hb"] == 13.5

        user_content = extractor.client.chat.completions.create.call_args.kwargs[
            "messages"
        ][1]["content"]
        assert isinstance(user_content, list)

    def test_pdf_page_cap_respected(self, extractor):
        doc = fitz.open()
        for _ in range(_MAX_PDF_PAGES + 3):
            page = doc.new_page(width=100, height=100)
            page.insert_image(page.rect, stream=_make_png_bytes(size=(80, 60)))
        pdf_bytes = doc.tobytes()
        doc.close()

        images = extractor._render_pdf_pages_to_images(pdf_bytes)
        assert len(images) == _MAX_PDF_PAGES


class TestImageVisionExtraction:
    def test_png_upload_uses_vision_without_tesseract(self, extractor):
        png_bytes = _make_png_bytes()
        extractor.client.chat.completions.create.return_value = _mock_completion(
            SAMPLE_EXTRACTED
        )

        with patch.dict("sys.modules", {"pytesseract": None}):
            result = extractor.process_file(png_bytes, ".png")

        assert result["report_date"] == "2024-03-15"
        assert result["vitamin_d"] == 32.0

        user_content = extractor.client.chat.completions.create.call_args.kwargs[
            "messages"
        ][1]["content"]
        assert isinstance(user_content, list)
        assert any(p.get("type") == "image_url" for p in user_content)

    def test_jpg_upload_uses_vision(self, extractor):
        jpg_bytes = _make_jpeg_bytes()
        extractor.client.chat.completions.create.return_value = _mock_completion(
            SAMPLE_EXTRACTED
        )

        result = extractor.process_file(jpg_bytes, ".jpg")
        assert result["hb"] == 13.5

        user_content = extractor.client.chat.completions.create.call_args.kwargs[
            "messages"
        ][1]["content"]
        image_url = next(p for p in user_content if p.get("type") == "image_url")[
            "image_url"
        ]["url"]
        assert image_url.startswith("data:image/jpeg;base64,") or image_url.startswith(
            "data:image/png;base64,"
        )

    def test_tiff_converted_for_vision(self, extractor):
        image = Image.new("RGB", (60, 40), (180, 180, 180))
        buf = io.BytesIO()
        image.save(buf, format="TIFF")
        tiff_bytes = buf.getvalue()

        prepared, mime = extractor._prepare_image_for_vision(tiff_bytes)
        assert mime in {"image/png", "image/jpeg"}
        assert len(prepared) > 0
        # Round-trip load to confirm valid image bytes.
        with Image.open(io.BytesIO(prepared)) as reloaded:
            reloaded.load()
            assert max(reloaded.size) <= 1600

    def test_rgba_image_becomes_png(self, extractor):
        image = Image.new("RGBA", (50, 50), (10, 20, 30, 128))
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        prepared, mime = extractor._prepare_image_for_vision(buf.getvalue())
        assert mime == "image/png"
        with Image.open(io.BytesIO(prepared)) as reloaded:
            assert reloaded.mode in {"RGBA", "RGB", "P"}

    def test_oversized_image_is_resized(self, extractor):
        huge = Image.new("RGB", (4000, 3000), (100, 100, 100))
        buf = io.BytesIO()
        huge.save(buf, format="PNG")
        prepared, _mime = extractor._prepare_image_for_vision(buf.getvalue())
        with Image.open(io.BytesIO(prepared)) as reloaded:
            assert max(reloaded.size) <= 1600


class TestUnsupportedAndErrors:
    def test_unsupported_extension(self, extractor):
        with pytest.raises(ValueError, match="Unsupported file type"):
            extractor.process_file(b"data", ".docx")

    def test_markdown_fenced_json_parsed(self, extractor):
        fenced = "```json\n" + json.dumps(SAMPLE_EXTRACTED) + "\n```"
        response = MagicMock()
        response.choices = [
            SimpleNamespace(message=SimpleNamespace(content=fenced))
        ]
        extractor.client.chat.completions.create.return_value = response

        result = extractor.extract_blood_report_values("Hb 13.5 FBS 95 enough text here")
        assert result["report_date"] == "2024-03-15"
        assert result["hb"] == 13.5
