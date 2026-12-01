import os
from typing import Optional
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, status
from app.services.ingestion import DocumentIngestionService, DocumentIngestionError, IngestionResult
from app.services.pipeline import CourseGenerationPipeline
from app.schemas.curriculum import GenerationRequest, GenerationResult

router = APIRouter(prefix="/api/ingest", tags=["Data Ingestion (PDF / TXT)"])
pipeline = CourseGenerationPipeline()


@router.post("/extract", response_model=IngestionResult)
async def extract_document_text(
    file: UploadFile = File(..., description="Unstructured text file (.pdf or .txt) to extract")
):
    """
    Extracts and normalizes text from an uploaded PDF or TXT document without running AI generation.
    """
    try:
        file_bytes = await file.read()
        result = DocumentIngestionService.extract_from_bytes(
            filename=file.filename or "uploaded_file.txt",
            file_bytes=file_bytes
        )
        return result
    except DocumentIngestionError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.post("/generate", response_model=GenerationResult)
async def ingest_and_generate_curriculum(
    file: UploadFile = File(..., description="Unstructured syllabus or lecture note file (.pdf or .txt)"),
    topic: Optional[str] = Form(None, description="Optional explicit topic title (auto-inferred from filename if omitted)"),
    target_complexity: str = Form("Intermediate", description="'Foundational', 'Intermediate', or 'Advanced'"),
    additional_notes: Optional[str] = Form(None, description="Optional educator instructions or constraints"),
    provider: Optional[str] = Form(None, description="Optional explicit AI provider ('gemini', 'groq', 'openrouter')"),
    model: Optional[str] = Form(None, description="Optional explicit model ID override")
):
    """
    End-to-end File Ingestion + Dual-Model Curriculum Generation Pipeline:
    1. Extracts text from uploaded PDF/TXT file.
    2. Queries Perplexity API / ACM-IEEE CS2023 for live citations & domain context.
    3. Synthesizes 4-tier module via strict JSON Schema enforcement.
    4. Verifies pedagogical consistency via PedagogicalValidator & self-correction loop.
    """
    try:
        file_bytes = await file.read()
        ingestion_res = DocumentIngestionService.extract_from_bytes(
            filename=file.filename or "uploaded_syllabus.txt",
            file_bytes=file_bytes
        )
    except DocumentIngestionError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

    # Derive topic from filename if not explicitly provided
    resolved_topic = topic.strip() if (topic and topic.strip()) else os.path.splitext(ingestion_res.filename)[0].replace("_", " ").replace("-", " ").title()

    gen_request = GenerationRequest(
        topic=resolved_topic,
        target_complexity=target_complexity,
        additional_notes=additional_notes,
        uploaded_text=ingestion_res.extracted_text,
        provider=provider if (provider and provider.strip()) else None,
        model=model if (model and model.strip()) else None
    )

    result = await pipeline.execute(gen_request)
    if not result.success and not result.module:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "message": "Curriculum generation from uploaded document failed",
                "errors": result.validation_messages
            }
        )
    return result
