import io
import os
import re
from typing import Optional
from pydantic import BaseModel, Field
from pypdf import PdfReader

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB limit
MAX_EXTRACTED_CHARS = 15000             # Safe context window ceiling for LLM ingestion
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}


class IngestionResult(BaseModel):
    filename: str = Field(..., description="Original uploaded file name")
    file_type: str = Field(..., description="Normalized file extension ('pdf' or 'txt')")
    page_count: int = Field(default=1, description="Number of pages processed")
    char_count: int = Field(..., description="Character count of extracted text")
    truncated: bool = Field(default=False, description="True if text was capped at MAX_EXTRACTED_CHARS")
    extracted_text: str = Field(..., description="Cleaned, structured text extracted from the document")


class DocumentIngestionError( ValueError ):
    """Raised when an uploaded file violates scope boundaries or cannot be parsed."""
    pass


class DocumentIngestionService:
    """
    Ingests unstructured text files (PDF, TXT) and extracts clean textual context
    for the Scholar.AI dual-model curriculum generation pipeline.
    Enforces Proposal Page 8 Scope Boundaries:
    - Accepts: .pdf, .txt, .md
    - Rejects: Multimedia (audio/video), binary files, or empty/un-extractable physical scans.
    """

    @classmethod
    def extract_from_bytes(cls, filename: str, file_bytes: bytes) -> IngestionResult:
        if not filename:
            raise DocumentIngestionError("Uploaded file is missing a filename.")

        ext = os.path.splitext(filename)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise DocumentIngestionError(
                f"Unsupported file format '{ext}'. Scholar.AI Data Ingestion only accepts "
                f"unstructured text files ({', '.join(sorted(ALLOWED_EXTENSIONS))}). "
                f"Raw multimedia or binary files are out of scope."
            )

        if len(file_bytes) == 0:
            raise DocumentIngestionError("Uploaded file is empty (0 bytes).")

        if len(file_bytes) > MAX_FILE_SIZE_BYTES:
            raise DocumentIngestionError(
                f"File exceeds maximum allowed size of {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB."
            )

        if ext == ".pdf":
            raw_text, page_count = cls._extract_pdf(file_bytes)
            file_type = "pdf"
        else:
            raw_text = cls._extract_txt(file_bytes)
            page_count = 1
            file_type = "txt"

        cleaned_text = cls._normalize_whitespace(raw_text)
        if len(cleaned_text) < 10:
            raise DocumentIngestionError(
                "No readable text could be extracted from the file. Note: Physical textbook scans "
                "without embedded text layers (OCR) are outside of standard text extraction scope."
            )

        truncated = False
        if len(cleaned_text) > MAX_EXTRACTED_CHARS:
            cleaned_text = cleaned_text[:MAX_EXTRACTED_CHARS] + "\n...[Truncated to fit context window]..."
            truncated = True

        return IngestionResult(
            filename=filename,
            file_type=file_type,
            page_count=page_count,
            char_count=len(cleaned_text),
            truncated=truncated,
            extracted_text=cleaned_text
        )

    @staticmethod
    def _extract_pdf(file_bytes: bytes) -> tuple[str, int]:
        try:
            reader = PdfReader(io.BytesIO(file_bytes))
            page_count = len(reader.pages)
            if page_count == 0:
                raise DocumentIngestionError("PDF file contains 0 pages.")

            pages_text = []
            for idx, page in enumerate(reader.pages, start=1):
                page_txt = page.extract_text() or ""
                if page_txt.strip():
                    pages_text.append(f"--- [Page {idx}] ---\n{page_txt.strip()}")

            return "\n\n".join(pages_text), page_count
        except DocumentIngestionError:
            raise
        except Exception as e:
            raise DocumentIngestionError(f"Failed to parse PDF document: {str(e)}")

    @staticmethod
    def _extract_txt(file_bytes: bytes) -> str:
        try:
            return file_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return file_bytes.decode("latin-1", errors="ignore")

    @staticmethod
    def _normalize_whitespace(text: str) -> str:
        # Collapse 3+ consecutive newlines into 2 newlines and strip trailing spaces
        text = re.sub(r"\r\n", "\n", text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()
