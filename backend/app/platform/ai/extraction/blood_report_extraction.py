"""
Blood Report Extraction Service.

Extracts blood report values from uploaded documents using PyMuPDF text
extraction for digital PDFs and OpenRouter vision for images / scanned PDFs.
No system Tesseract binary is required (Render free Python runtime).
"""
from __future__ import annotations

import base64
import io
import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import fitz  # PyMuPDF
from openai import OpenAI
from PIL import Image

from app.config import settings

# Keep payloads and RAM safe on Render's free tier.
_MAX_IMAGE_DIMENSION = 1600
_MAX_PDF_PAGES = 8
_PDF_RENDER_DPI = 150
_MIN_TEXT_CHARS = 10

_EXPECTED_FIELDS = [
    "report_date",
    "hb",
    "rbc",
    "wbc",
    "platelets",
    "fbs",
    "hba1c",
    "cholesterol",
    "triglycerides",
    "hdl",
    "ldl",
    "alt",
    "ast",
    "bilirubin",
    "albumin",
    "creatinine",
    "urea",
    "egfr",
    "vitamin_d",
    "vitamin_b12",
    "tsh",
    "ferritin",
]

_EXTRACTION_SCHEMA = """{
  "report_date": "YYYY-MM-DD or null",
  "hb": number or null,
  "rbc": number or null,
  "wbc": number or null,
  "platelets": number or null,
  "fbs": number or null,
  "hba1c": number or null,
  "cholesterol": number or null,
  "triglycerides": number or null,
  "hdl": number or null,
  "ldl": number or null,
  "alt": number or null,
  "ast": number or null,
  "bilirubin": number or null,
  "albumin": number or null,
  "creatinine": number or null,
  "urea": number or null,
  "egfr": number or null,
  "vitamin_d": number or null,
  "vitamin_b12": number or null,
  "tsh": number or null,
  "ferritin": number or null
}"""

_EXTRACTION_RULES = """Important:
- Extract numeric values only (no units in the number)
- Handle different unit formats (mg/dL, g/dL, etc.) but return just the number
- Look for common abbreviations and variations (e.g., HbA1c, HBA1C, Hb A1c)
- Report date should be in YYYY-MM-DD format
- Return null for missing values, not 0
- Return ONLY the JSON object, no other text"""


class BloodReportExtractor:
    """
    Extract blood report values from uploaded documents.

    Digital PDFs use PyMuPDF text extraction + LLM.
    Images and scanned/image-only PDFs use OpenRouter vision (no Tesseract).
    """

    def __init__(self):
        """Initialize the extractor with OpenRouter OpenAI-compatible client."""
        self.client = OpenAI(
            api_key=settings.OPENROUTER_API_KEY,
            base_url="https://openrouter.ai/api/v1",
        )
        self.model = settings.BLOOD_REPORT_MODEL

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def process_file(self, file_content: bytes, file_extension: str) -> Dict[str, Any]:
        """
        Process uploaded file and extract blood report values.

        Args:
            file_content: File content as bytes
            file_extension: File extension (e.g., '.pdf', '.png')

        Returns:
            Dictionary with extracted blood report values
        """
        extension = file_extension.lower()

        if extension == ".pdf":
            return self._process_pdf(file_content)
        if extension in {".png", ".jpg", ".jpeg", ".tiff", ".bmp"}:
            return self._process_image(file_content)
        raise ValueError(f"Unsupported file type: {extension}")

    def extract_text_from_pdf(self, file_content: bytes) -> str:
        """Extract text from a digital PDF via PyMuPDF."""
        try:
            pdf_document = fitz.open(stream=file_content, filetype="pdf")
            try:
                text_parts: List[str] = []
                page_count = min(len(pdf_document), _MAX_PDF_PAGES)
                for page_num in range(page_count):
                    text_parts.append(pdf_document[page_num].get_text())
                return "\n".join(text_parts)
            finally:
                pdf_document.close()
        except Exception as e:
            raise ValueError(f"Failed to extract text from PDF: {str(e)}") from e

    def extract_blood_report_values(self, extracted_text: str) -> Dict[str, Any]:
        """Extract structured blood report values from text via LLM."""
        prompt = (
            "Extract blood report values from the following text. "
            "Return ONLY a valid JSON object with the following structure. "
            "If a value is not found, use null.\n\n"
            f"Required JSON structure:\n{_EXTRACTION_SCHEMA}\n\n"
            f"{_EXTRACTION_RULES}\n\n"
            f"Text to extract from:\n{extracted_text}\n\n"
            "Return ONLY the JSON object, no other text:"
        )

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a medical data extraction assistant. "
                            "Extract blood report values and return ONLY valid JSON."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
                max_tokens=2000,
            )
            response_text = response.choices[0].message.content or ""
            extracted_data = self._parse_llm_json(response_text)
            return self._validate_and_clean_extracted_data(extracted_data)
        except json.JSONDecodeError as e:
            raise ValueError(f"Failed to parse LLM response as JSON: {str(e)}") from e
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"Failed to extract blood report values: {str(e)}") from e

    def extract_blood_report_values_from_images(
        self, images: List[Tuple[bytes, str]]
    ) -> Dict[str, Any]:
        """
        Extract structured blood report values from one or more images via vision.

        Args:
            images: List of (image_bytes, mime_type) tuples, already PNG/JPEG-safe.
        """
        if not images:
            raise ValueError("No images provided for vision extraction.")

        user_content: List[Dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    "Extract blood report values from the attached lab report image(s). "
                    "Return ONLY a valid JSON object with the following structure. "
                    "If a value is not found, use null.\n\n"
                    f"Required JSON structure:\n{_EXTRACTION_SCHEMA}\n\n"
                    f"{_EXTRACTION_RULES}"
                ),
            }
        ]

        for image_bytes, mime_type in images:
            b64 = base64.b64encode(image_bytes).decode("ascii")
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{b64}"},
                }
            )

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a medical data extraction assistant. "
                            "Read lab report images and return ONLY valid JSON."
                        ),
                    },
                    {"role": "user", "content": user_content},
                ],
                temperature=0.1,
                max_tokens=2000,
            )
            response_text = response.choices[0].message.content or ""
            extracted_data = self._parse_llm_json(response_text)
            return self._validate_and_clean_extracted_data(extracted_data)
        except json.JSONDecodeError as e:
            raise ValueError(f"Failed to parse LLM response as JSON: {str(e)}") from e
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(
                f"Failed to extract blood report values from images: {str(e)}"
            ) from e

    # ------------------------------------------------------------------
    # PDF / image pipelines
    # ------------------------------------------------------------------

    def _process_pdf(self, file_content: bytes) -> Dict[str, Any]:
        """Prefer digital text; fall back to vision for scanned/image-only PDFs."""
        extracted_text = self.extract_text_from_pdf(file_content)
        if self._has_usable_text(extracted_text):
            return self.extract_blood_report_values(extracted_text)

        page_images = self._render_pdf_pages_to_images(file_content)
        if not page_images:
            raise ValueError(
                "No text could be extracted from the PDF and no pages could be "
                "rendered for vision extraction. Please upload a clearer scan."
            )
        return self.extract_blood_report_values_from_images(page_images)

    def _process_image(self, file_content: bytes) -> Dict[str, Any]:
        """Convert image to PNG/JPEG and extract via OpenRouter vision."""
        image_bytes, mime_type = self._prepare_image_for_vision(file_content)
        return self.extract_blood_report_values_from_images([(image_bytes, mime_type)])

    def _render_pdf_pages_to_images(
        self, file_content: bytes
    ) -> List[Tuple[bytes, str]]:
        """Render PDF pages to PNG bytes for vision extraction."""
        try:
            pdf_document = fitz.open(stream=file_content, filetype="pdf")
            try:
                images: List[Tuple[bytes, str]] = []
                page_count = min(len(pdf_document), _MAX_PDF_PAGES)
                zoom = _PDF_RENDER_DPI / 72.0
                matrix = fitz.Matrix(zoom, zoom)

                for page_num in range(page_count):
                    page = pdf_document[page_num]
                    pixmap = page.get_pixmap(matrix=matrix, alpha=False)
                    png_bytes = pixmap.tobytes("png")
                    prepared, mime = self._prepare_image_for_vision(png_bytes)
                    images.append((prepared, mime))
                return images
            finally:
                pdf_document.close()
        except Exception as e:
            raise ValueError(f"Failed to render PDF pages for vision: {str(e)}") from e

    def _prepare_image_for_vision(self, file_content: bytes) -> Tuple[bytes, str]:
        """
        Normalize arbitrary image bytes to PNG or JPEG suitable for vision APIs.

        Converts TIFF/BMP/RGBA/etc., downsizes oversized images, and returns
        (encoded_bytes, mime_type).
        """
        try:
            with Image.open(io.BytesIO(file_content)) as image:
                image.load()

                # Flatten palette / RGBA / CMYK into RGB for JPEG, or keep alpha as PNG.
                has_alpha = (
                    image.mode in ("RGBA", "LA")
                    or (image.mode == "P" and "transparency" in image.info)
                )

                if image.mode == "P":
                    image = image.convert("RGBA" if has_alpha else "RGB")
                elif image.mode == "LA":
                    image = image.convert("RGBA")
                elif image.mode == "CMYK":
                    image = image.convert("RGB")
                elif image.mode not in ("RGB", "RGBA", "L"):
                    image = image.convert("RGB")

                image = self._resize_image_if_needed(image)

                output = io.BytesIO()
                if image.mode in ("RGBA", "LA") or (
                    image.mode == "P" and "transparency" in image.info
                ):
                    # Prefer PNG when alpha is present.
                    if image.mode != "RGBA":
                        image = image.convert("RGBA")
                    image.save(output, format="PNG", optimize=True)
                    return output.getvalue(), "image/png"

                if image.mode == "L":
                    image = image.convert("RGB")

                image.save(output, format="JPEG", quality=85, optimize=True)
                return output.getvalue(), "image/jpeg"
        except Exception as e:
            raise ValueError(f"Failed to prepare image for vision: {str(e)}") from e

    @staticmethod
    def _resize_image_if_needed(image: Image.Image) -> Image.Image:
        """Downscale images that exceed the max dimension while preserving aspect."""
        width, height = image.size
        longest = max(width, height)
        if longest <= _MAX_IMAGE_DIMENSION:
            return image
        scale = _MAX_IMAGE_DIMENSION / float(longest)
        new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
        return image.resize(new_size, Image.Resampling.LANCZOS)

    @staticmethod
    def _has_usable_text(text: Optional[str]) -> bool:
        """True when extracted PDF text looks like a digital (not scanned) report."""
        if not text:
            return False
        non_ws = re.sub(r"\s+", "", text)
        return len(non_ws) >= _MIN_TEXT_CHARS

    # ------------------------------------------------------------------
    # Response parsing / validation
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_llm_json(response_text: str) -> Dict[str, Any]:
        """Strip optional markdown fences and parse JSON."""
        cleaned = (response_text or "").strip()
        if cleaned.startswith("```json"):
            cleaned = cleaned[7:]
        elif cleaned.startswith("```"):
            cleaned = cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
        return json.loads(cleaned)

    def _validate_and_clean_extracted_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validate and clean extracted data.

        Preserves report_date as YYYY-MM-DD (or None). Numeric biomarker fields
        are coerced to float or None.
        """
        cleaned_data: Dict[str, Any] = {}

        for field in _EXPECTED_FIELDS:
            value = data.get(field)

            if field == "report_date":
                cleaned_data[field] = self._clean_report_date(value)
                continue

            if value is None or value == "":
                cleaned_data[field] = None
            elif isinstance(value, bool):
                cleaned_data[field] = None
            elif isinstance(value, (int, float)):
                cleaned_data[field] = float(value) if value != 0 else None
            elif isinstance(value, str):
                try:
                    num_value = float(value.strip().replace(",", ""))
                    cleaned_data[field] = num_value if num_value != 0 else None
                except ValueError:
                    cleaned_data[field] = None
            else:
                cleaned_data[field] = None

        return cleaned_data

    @staticmethod
    def _clean_report_date(value: Any) -> Optional[str]:
        """Return a validated YYYY-MM-DD string, or None."""
        if value is None or value == "":
            return None
        if isinstance(value, (int, float, bool)):
            return None
        if not isinstance(value, str):
            return None

        candidate = value.strip()
        # Accept already-normalized ISO dates.
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", candidate):
            try:
                datetime.strptime(candidate, "%Y-%m-%d")
                return candidate
            except ValueError:
                return None

        # Best-effort parse of common alternate formats.
        for fmt in ("%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y"):
            try:
                return datetime.strptime(candidate, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None
