import re
from fastapi import APIRouter, Query
from fastapi.responses import Response, FileResponse
from app.schemas.curriculum import CourseModuleSchema
from app.services.exporter import LessonResourceExporter
from app.services.ai_test_logger import AITestDecisionLogger, LIVE_CSV_PATH, DECISION_MD_PATH
from app.core.acm_ieee_resources import analyze_topic_complexity_alignment

router = APIRouter(prefix="/api", tags=["Exports & AI Testing Decision Logs"])


@router.get("/check-alignment")
def check_topic_complexity_alignment(
    topic: str = Query(..., description="Target course topic"),
    target_complexity: str = Query("Intermediate", description="'Foundational', 'Intermediate', or 'Advanced'")
):
    """
    Evaluates whether the topic's canonical ACM/IEEE CS2023 level contradicts the selected
    target_complexity, and returns the 4-Framework Spiral/ZPD Pedagogical Reframing report.
    """
    return analyze_topic_complexity_alignment(topic=topic, target_complexity=target_complexity)


def _safe_filename(title: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9]+", "_", (title or "scholar_ai_lesson").lower()).strip("_")
    return clean[:50] or "scholar_ai_lesson"


@router.post("/export/pptx")
def export_module_pptx(module: CourseModuleSchema):
    """
    Exports a generated 4-tier course module as a real Microsoft PowerPoint (.pptx) presentation deck.
    """
    pptx_bytes = LessonResourceExporter.generate_pptx_bytes(module)
    fname = f"{_safe_filename(module.module_title)}_slides.pptx"
    return Response(
        content=pptx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'}
    )


@router.post("/export/pdf")
def export_module_pdf(
    module: CourseModuleSchema,
    doc_type: str = Query(
        "full_lesson",
        description="PDF format type: 'full_lesson', 'flashcard', 'slides', or 'lecture_script'"
    )
):
    """
    Exports a generated 4-tier course module or supplemental study asset as an accessible PDF (.pdf) file.
    """
    pdf_bytes = LessonResourceExporter.generate_pdf_bytes(module, doc_type=doc_type)
    fname = f"{_safe_filename(module.module_title)}_{doc_type}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'}
    )


@router.get("/ai-testing-logs")
def get_ai_testing_and_design_logs():
    """
    Returns the structured AI Testing & System Design Decision Log (both controlled design
    experiments EXP-01..EXP-07 and continuous live AI test telemetry runs).
    """
    return AITestDecisionLogger.get_all_logs()


@router.get("/ai-testing-logs/export-csv")
def export_ai_testing_logs_csv():
    """
    Downloads the continuous AI testing telemetry log as a CSV spreadsheet for analysis.
    """
    AITestDecisionLogger.ensure_initialized()
    return FileResponse(
        LIVE_CSV_PATH,
        media_type="text/csv",
        filename="scholar_ai_testing_and_design_telemetry.csv"
    )


@router.get("/ai-testing-logs/export-md")
def export_ai_testing_logs_markdown():
    """
    Downloads the complete AI Testing & System Design Decision Report (.md).
    """
    AITestDecisionLogger.ensure_initialized()
    return FileResponse(
        DECISION_MD_PATH,
        media_type="text/markdown",
        filename="AI_TESTING_AND_DESIGN_DECISIONS.md"
    )
