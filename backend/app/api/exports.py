import re
import json
from typing import Optional
from urllib.parse import quote as _url_quote
from fastapi import APIRouter, Query, Form, HTTPException, UploadFile, File
from fastapi.responses import Response, FileResponse
from app.schemas.curriculum import CourseModuleSchema
from app.services.exporter import LessonResourceExporter
from app.services.quiz_format_agent import QuizFormatExporterAgent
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


@router.post("/export/chapter-sets")
def get_expanded_chapter_slide_sets(
    module: CourseModuleSchema,
    target_chapters: int = Query(12, ge=1, le=16, description="Number of chapter slide sets to build"),
    slides_per_chapter: int = Query(5, ge=1, le=10, description="Number of slides per chapter set")
):
    """
    Expands a course module into N Chapter Slide Sets (each chapter set containing `slides_per_chapter` detailed slides).
    """
    sets = LessonResourceExporter.build_chapter_slide_sets(
        module, target_chapters=target_chapters, slides_per_chapter=slides_per_chapter
    )
    return {
        "module_title": module.module_title,
        "chapter_count": len(sets),
        "slides_per_chapter": slides_per_chapter,
        "total_slides": len(sets) * slides_per_chapter,
        "chapter_sets": sets
    }


@router.post("/export/upload-template")
async def upload_slide_template(file: UploadFile = File(...)):
    """
    Accepts an optional PowerPoint (.pptx) slide template from the educator so exported slide
    decks inherit their custom master theme, fonts, logo, and slide layouts.
    """
    filename = (file.filename or "").strip()
    if not filename.lower().endswith(".pptx"):
        raise HTTPException(
            status_code=400,
            detail="Please upload a valid PowerPoint (.pptx) slide template file."
        )
    content = await file.read()
    try:
        info = LessonResourceExporter.save_slide_template(filename, content)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    return {"status": "ok", **info}


@router.post("/export/download")
def download_module_resource_form(
    module_json: str = Form(..., description="Serialized CourseModuleSchema JSON"),
    format_type: str = Form("pdf", description="'pptx', 'pdf', 'md', or 'json'"),
    doc_type: str = Form("full_lesson", description="'full_lesson', 'flashcard', 'slides', or 'lecture_script'"),
    raw_text: str = Form("", description="Optional raw markdown text for direct .md download"),
    target_chapters: int = Form(12, description="Total number of chapter sets (e.g. 5, 8, 10, 12)"),
    chapter_index: str = Form("", description="Optional 1-based chapter index to export a single chapter set"),
    slides_per_chapter: int = Form(5, description="Slides per chapter (3 to 10)"),
    template_id: str = Form("", description="Optional uploaded .pptx template_id")
):
    """
    Browser-native HTTP form download endpoint (`Content-Disposition: attachment`).
    Supports exporting either the complete Multi-Chapter Master Deck or a specific Chapter Set (1..N).
    """
    try:
        parsed = json.loads(module_json)
        module = CourseModuleSchema.model_validate(parsed)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid module JSON for export: {e}")

    base_name = _safe_filename(module.module_title)
    fmt = format_type.lower().strip()
    ch_idx: Optional[int] = int(chapter_index) if (chapter_index and chapter_index.strip().isdigit()) else None
    ch_suffix = f"_chapter_{ch_idx}" if ch_idx else f"_{target_chapters}_chapters"

    if fmt == "flashcards_pptx" or (fmt == "pptx" and doc_type == "flashcard"):
        fc_pptx_bytes = LessonResourceExporter.generate_flashcards_pptx_bytes(
            module,
            template_id=(template_id or "").strip() or None
        )
        fname = f"{base_name}_flashcards_slides.pptx"
        return Response(
            content=fc_pptx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'}
        )

    if fmt == "quiz_pptx" or (fmt == "pptx" and doc_type == "quiz"):
        quiz_pptx_bytes = LessonResourceExporter.generate_quiz_pptx_bytes(
            module,
            target_chapters=target_chapters,
            chapter_index=ch_idx,
            template_id=(template_id or "").strip() or None
        )
        scope_sfx = f"_chapter_{ch_idx}" if ch_idx else "_full_quiz"
        fname = f"{base_name}{scope_sfx}_quiz_slides.pptx"
        return Response(
            content=quiz_pptx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'}
        )

    if fmt == "blackboard":
        bb_bytes = LessonResourceExporter.generate_blackboard_quiz_txt_bytes(
            module, target_chapters=target_chapters, chapter_index=ch_idx
        )
        scope_sfx = f"_chapter_{ch_idx}" if ch_idx else "_full_quiz"
        fname = f"{base_name}{scope_sfx}_blackboard_quiz.txt"
        return Response(
            content=bb_bytes,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'}
        )

    if fmt == "pptx":
        pptx_bytes = LessonResourceExporter.generate_pptx_bytes(
            module,
            target_chapters=target_chapters,
            chapter_index=ch_idx,
            slides_per_chapter=slides_per_chapter,
            template_id=(template_id or "").strip() or None
        )
        fname = f"{base_name}{ch_suffix}_slides.pptx"
        return Response(
            content=pptx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'}
        )

    if fmt == "pdf":
        pdf_bytes = LessonResourceExporter.generate_pdf_bytes(
            module,
            doc_type=doc_type,
            target_chapters=target_chapters,
            chapter_index=ch_idx,
            slides_per_chapter=slides_per_chapter
        )
        per_ch_types = {"slides", "quiz_student", "quiz_answer_key", "challenge_handout", "lab_handout"}
        use_suffix = ch_suffix if (doc_type in per_ch_types and (ch_idx or doc_type == "slides")) else ""
        fname = f"{base_name}{use_suffix}_{doc_type}.pdf"
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'}
        )

    if fmt == "gs":
        gs_text = LessonResourceExporter.generate_google_forms_script(
            module, target_chapters=target_chapters, chapter_index=ch_idx
        )
        scope_sfx = f"_chapter_{ch_idx}" if ch_idx else "_full_quiz"
        fname = f"{base_name}{scope_sfx}_google_forms.gs"
        return Response(
            content=gs_text.encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'}
        )

    if fmt == "csv":
        csv_bytes = LessonResourceExporter.generate_quiz_csv_bytes(
            module, target_chapters=target_chapters, chapter_index=ch_idx
        )
        scope_sfx = f"_chapter_{ch_idx}" if ch_idx else "_full_quiz"
        fname = f"{base_name}{scope_sfx}_quiz_import.csv"
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'}
        )

    if fmt == "md":
        md_bytes = (raw_text or f"# {module.module_title}\n\n{module.theory.detailed_explanation}").encode("utf-8")
        fname = f"{base_name}_{doc_type}.md"
        return Response(
            content=md_bytes,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'}
        )

    json_bytes = json.dumps(parsed, indent=2).encode("utf-8")
    fname = f"{base_name}.json"
    return Response(
        content=json_bytes,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'}
    )


@router.post("/export/quiz-custom")
async def export_quiz_custom_format_with_ai(
    module_json: str = Form(..., description="Serialized CourseModuleSchema JSON"),
    requested_format: str = Form(..., description="Free-text quiz export format requested by the educator"),
    target_chapters: int = Form(12, description="Total number of chapter sets"),
    chapter_index: str = Form("", description="Optional 1-based chapter index for chapter mini-quiz"),
    template_id: str = Form("", description="Optional uploaded .pptx template_id")
):
    """
    Universal AI Quiz Format Search & Export endpoint (v2.0.4).
    Accepts ANY target format typed by the educator (e.g., 'Moodle GIFT', 'Kahoot CSV',
    'Canvas QTI XML', 'Quizizz CSV', 'Blooket', 'Aiken', 'Anki', 'LaTeX exam', 'Blackboard', 'PowerPoint').
    Searches the official format specification online + verified LMS schemas, synthesizes
    the ready-to-import quiz file, and returns it as a downloadable attachment with import tips.
    """
    try:
        parsed = json.loads(module_json)
        module = CourseModuleSchema.model_validate(parsed)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid module JSON for quiz export: {e}")

    ch_idx: Optional[int] = int(chapter_index) if (chapter_index and chapter_index.strip().isdigit()) else None

    try:
        result = await QuizFormatExporterAgent.export_custom_format(
            module=module,
            requested_format=requested_format,
            target_chapters=target_chapters,
            chapter_index=ch_idx,
            template_id=(template_id or "").strip() or None
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to export custom quiz format: {exc}")

    return Response(
        content=result["file_bytes"],
        media_type=result["mime_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{result["filename"]}"',
            "X-Scholar-Filename": _url_quote(result["filename"]),
            "X-Scholar-Export-Format": _url_quote(result["format_name"]),
            "X-Scholar-Export-Engine": _url_quote(result["engine_used"]),
            "X-Scholar-Import-Instructions": _url_quote(result["import_instructions"]),
            "X-Scholar-Web-Lookup": "true" if result.get("web_lookup_used") else "false",
            "Access-Control-Expose-Headers": (
                "Content-Disposition, X-Scholar-Filename, X-Scholar-Export-Format, "
                "X-Scholar-Export-Engine, X-Scholar-Import-Instructions, X-Scholar-Web-Lookup"
            ),
        },
    )


@router.post("/export/google-forms-script")
def export_google_forms_script_json(
    module: CourseModuleSchema,
    target_chapters: int = Query(12, ge=1, le=16),
    chapter_index: Optional[int] = Query(None, ge=1, le=16)
):
    """
    Returns the ready-to-paste Google Apps Script (.gs) for creating a graded Google Form Quiz.
    """
    quiz_title, q_list = LessonResourceExporter._collect_quiz_questions(
        module, target_chapters=target_chapters, chapter_index=chapter_index
    )
    script = LessonResourceExporter.generate_google_forms_script(
        module, target_chapters=target_chapters, chapter_index=chapter_index
    )
    scope_sfx = f"_chapter_{chapter_index}" if chapter_index else "_full_quiz"
    return {
        "quiz_title": quiz_title,
        "question_count": len(q_list),
        "filename": f"{_safe_filename(module.module_title)}{scope_sfx}_google_forms.gs",
        "script": script
    }


@router.post("/export/chapter-assessments")
def get_chapter_mini_challenges_and_quizzes(
    module: CourseModuleSchema,
    target_chapters: int = Query(12, ge=1, le=16)
):
    """
    Returns per-chapter formative Practical Labs, Mini Problem-Solving Challenges, and Mini Quizzes.
    """
    return {
        "module_title": module.module_title,
        "chapter_count": target_chapters,
        "practical_labs": LessonResourceExporter.build_chapter_practical_labs(
            module, target_chapters=target_chapters
        ),
        "mini_challenges": LessonResourceExporter.build_chapter_mini_challenges(
            module, target_chapters=target_chapters
        ),
        "mini_quizzes": LessonResourceExporter.build_chapter_mini_quizzes(
            module, target_chapters=target_chapters
        )
    }


@router.post("/export/pptx")
def export_module_pptx(
    module: CourseModuleSchema,
    target_chapters: int = Query(12, ge=1, le=16),
    chapter_index: Optional[int] = Query(None, ge=1, le=16),
    slides_per_chapter: int = Query(5, ge=1, le=10),
    template_id: Optional[str] = Query(None)
):
    """
    Exports a generated 4-tier course module (all chapters or a specific chapter set) as a PowerPoint (.pptx) deck.
    """
    pptx_bytes = LessonResourceExporter.generate_pptx_bytes(
        module,
        target_chapters=target_chapters,
        chapter_index=chapter_index,
        slides_per_chapter=slides_per_chapter,
        template_id=template_id
    )
    ch_suffix = f"_chapter_{chapter_index}" if chapter_index else f"_{target_chapters}_chapters"
    fname = f"{_safe_filename(module.module_title)}{ch_suffix}_slides.pptx"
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
    ),
    target_chapters: int = Query(12, ge=1, le=16),
    chapter_index: Optional[int] = Query(None, ge=1, le=16),
    slides_per_chapter: int = Query(5, ge=1, le=10)
):
    """
    Exports a generated 4-tier course module or chapter slide set as an accessible PDF (.pdf) file.
    """
    pdf_bytes = LessonResourceExporter.generate_pdf_bytes(
        module,
        doc_type=doc_type,
        target_chapters=target_chapters,
        chapter_index=chapter_index,
        slides_per_chapter=slides_per_chapter
    )
    ch_suffix = f"_chapter_{chapter_index}" if (chapter_index and doc_type == "slides") else ""
    fname = f"{_safe_filename(module.module_title)}{ch_suffix}_{doc_type}.pdf"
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
