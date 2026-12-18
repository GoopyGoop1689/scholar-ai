import os
import json
import time
from typing import List, Literal, Optional
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from app.schemas.curriculum import GenerationRequest, GenerationResult, CourseModuleSchema
from app.services.pipeline import CourseGenerationPipeline
from app.services.retrieval import UnidentifiableTopicError, InsufficientSourcesError
from app.services.validator import PedagogicalValidator
from app.core.config import settings
from app.core.database import init_db, SessionLocal
from sqlalchemy import text
from app.models.entities import Course, CourseModule, User
from app.api.courses import (
    router as courses_router,
    _persist_supplemental_assets_for_db_module,
    record_module_version_snapshot,
)
from app.api.ingestion import router as ingestion_router
from app.api.users import router as users_router
from app.api.exports import router as exports_router
from app.services.ai_test_logger import AITestDecisionLogger
from app.services.cache_fallback import SafeCurriculumCache

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
FRONTEND_DIR = os.path.join(PROJECT_ROOT, "frontend")
EVAL_LOGS_DIR = os.path.join(BACKEND_DIR, "evaluation_logs")


def _seed_initial_community_course():
    """
    If the database has no courses yet and evaluation_logs has a verified v0.2 module,
    seeds one published ACM/IEEE CS2023 course so the Community Library is immediately populated.
    """
    db = SessionLocal()
    try:
        if db.query(Course).count() > 0:
            return
        user = db.query(User).first()
        if not user:
            return
        sample_log = os.path.join(EVAL_LOGS_DIR, "original_output_model_2_openai_gpt_oss_120b.json")
        if not os.path.exists(sample_log):
            sample_log = os.path.join(EVAL_LOGS_DIR, "prompt_v0.2_acm_ieee_resourced.json")
        if not os.path.exists(sample_log):
            return

        with open(sample_log, "r", encoding="utf-8") as f:
            data = json.load(f)
        mod_dict = data.get("original_generated_module")
        if not mod_dict:
            return

        mod = CourseModuleSchema.model_validate(mod_dict)
        course = Course(
            user_id=user.user_id,
            course_title="CS2023-SDF: Object-Oriented Programming in Python (ACM/IEEE Verified)",
            target_complexity=mod.target_complexity or "Foundational",
            is_published=1
        )
        db.add(course)
        db.flush()

        db_module = CourseModule(
            course_id=course.course_id,
            module_title=mod.module_title,
            sequence_order=1,
            theory_content=mod.theory.model_dump_json(),
            practical_project=mod.practical_application.model_dump_json(),
            problem_scenario=mod.problem_solving_scenario.model_dump_json(),
            quiz_type=mod.mini_assessment.questions[0].question_type if mod.mini_assessment.questions else "multiple_choice",
            questions_json=mod.mini_assessment.model_dump_json(),
            citations_json=json.dumps([c.model_dump() for c in mod.citations])
        )
        db.add(db_module)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize relational database tables, default seed data, and AI Testing & Design Decision Logs
    init_db()
    _seed_initial_community_course()
    AITestDecisionLogger.ensure_initialized()
    yield


app = FastAPI(
    title="Scholar.AI Engine API",
    description="Deterministic STEM Curriculum Generation & Cross-Company Multi-AI Validation Pipeline",
    version="1.1.0",
    lifespan=lifespan
)

# CORS Middleware for web frontend (configurable via CORS_ORIGINS in production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_json_exception_handler(request: Request, exc: Exception):
    """
    Guarantees every unexpected server error returns valid JSON instead of Starlette plain text
    so frontend clients never crash with 'Unexpected token ... is not valid JSON'.
    """
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected server error occurred while processing your request. Please try again shortly."}
    )


@app.middleware("http")
async def add_security_and_cache_headers(request: Request, call_next):
    response = await call_next(request)
    # Production HTTPS & Browser Security Headers (Proposal Page 17)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if (settings.ENVIRONMENT or "").lower() == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response

pipeline = CourseGenerationPipeline()

# Mount API Routers
app.include_router(users_router)
app.include_router(courses_router)
app.include_router(ingestion_router)
app.include_router(exports_router)

# Mount Static Frontend Assets if frontend directory exists
if os.path.isdir(FRONTEND_DIR):
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
def serve_frontend_or_root():
    index_path = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {
        "project": "Scholar.AI",
        "status": "online",
        "mock_mode": settings.USE_MOCK_AI,
        "environment": settings.ENVIRONMENT
    }


@app.get("/api/status")
def api_status():
    return {
        "project": "Scholar.AI",
        "version": "v1.1.0",
        "status": "online",
        "deployment_ready": True,
        "mock_mode": settings.USE_MOCK_AI,
        "environment": settings.ENVIRONMENT,
        "providers_configured": {
            "gemini": bool(settings.GEMINI_API_KEY),
            "groq": bool(settings.GROQ_API_KEY),
            "openrouter": bool(settings.OPENROUTER_API_KEY),
            "perplexity": bool(settings.PERPLEXITY_API_KEY),
            "openai": bool(settings.OPENAI_API_KEY),
            "stage1_live_research": True,
        },
        "security_hardening": {
            "jwt_auth": "HS256",
            "password_hashing": "PBKDF2-HMAC-SHA256 (200k)",
            "api_key_vault": "AES-256-GCM",
            "https_security_headers": True
        },
        "safe_cached_fallback": SafeCurriculumCache.get_stats()
    }


@app.get("/health")
@app.get("/api/health")
def health_check():
    """Cloud readiness & liveness probe verifying FastAPI and database connectivity."""
    db_status = "connected"
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        db_status = f"error: {exc}"
        return JSONResponse(
            status_code=503,
            content={"status": "unhealthy", "database": db_status}
        )
    finally:
        db.close()
    return {
        "status": "healthy",
        "database": db_status,
        "environment": settings.ENVIRONMENT,
        "version": "v1.1.0"
    }


@app.get("/api/models")
def list_available_models():
    """
    Returns the catalog of live AI models across Google, OpenAI, NVIDIA, and Alibaba Qwen,
    plus the ACM/IEEE CS2023 preset knowledge units for the Educator Studio UI.
    """
    return {
        "models": [
            {
                "id": "gemini-3-flash-preview",
                "provider": "gemini",
                "label": "Google Gemini 3 Flash (Default — Balanced Speed & Depth)",
                "creator": "Google",
                "peer_auditor": "openai/gpt-oss-120b (OpenAI via Groq)",
                "avg_latency": "~15–23s",
                "avg_words": "~914 words"
            },
            {
                "id": "openai/gpt-oss-120b",
                "provider": "groq",
                "label": "OpenAI GPT-OSS 120B (Groq LPU — Fast & High Depth)",
                "creator": "OpenAI",
                "peer_auditor": "gemini-3.1-flash-lite-preview (Google)",
                "avg_latency": "~15s",
                "avg_words": "~1,000 words"
            },
            {
                "id": "qwen/qwen3.8-27b",
                "provider": "groq",
                "label": "Alibaba Qwen 3.8 27B (Groq LPU — Ultra-Fast & Detailed)",
                "creator": "Alibaba Cloud",
                "peer_auditor": "gemini-3.1-flash-lite-preview (Google)",
                "avg_latency": "~12s",
                "avg_words": "~1,184 words"
            },
            {
                "id": "nvidia/nemotron-3-ultra-550b-a55b:free",
                "provider": "openrouter",
                "label": "NVIDIA Nemotron 3 Ultra 550B (OpenRouter — Maximum Depth)",
                "creator": "NVIDIA",
                "peer_auditor": "gemini-3.1-flash-lite-preview (Google)",
                "avg_latency": "~160s",
                "avg_words": "~2,338 words"
            },
            {
                "id": "gemini-3.1-flash-lite-preview",
                "provider": "gemini",
                "label": "Google Gemini 3.1 Flash-Lite (Fastest Interactive Preview)",
                "creator": "Google",
                "peer_auditor": "openai/gpt-oss-120b (OpenAI via Groq)",
                "avg_latency": "~9.5s",
                "avg_words": "~443 words"
            },
            {
                "id": "gemma-4-26b-a4b-it",
                "provider": "gemini",
                "label": "Google Gemma 4 26B-A4B IT (Open-Weight MoE)",
                "creator": "Google",
                "peer_auditor": "openai/gpt-oss-120b (OpenAI via Groq)",
                "avg_latency": "~58s",
                "avg_words": "~849 words"
            }
        ],
        "acm_presets": [
            {
                "ku_code": "CS2023-SDF-OOP",
                "title": "Object-Oriented Programming (OOP) in Python: Classes, Encapsulation, Inheritance, and Polymorphism",
                "complexity": "Foundational",
                "notes": "Cover all 5 units of the ACM/IEEE CS2023-SDF-OOP Course Outline explicitly: Classes, Objects, __init__, self, Attributes, Methods, Encapsulation, Inheritance, super(), and Polymorphism."
            },
            {
                "ku_code": "CS2023-SDF-DS",
                "title": "Algorithmic Data Structures in Python: Hash Tables, Binary Search Trees, Linked Lists, and Big-O Complexity",
                "complexity": "Intermediate",
                "notes": "Cover all 5 units of the ACM/IEEE CS2023-SDF-DS & AL-Foundations Course Outline: Asymptotic Big-O Analysis, Dynamic Arrays vs Linked Lists, Stacks/Queues, Hash Tables & Collision Resolution, and Binary Search Trees."
            }
        ]
    }


@app.get("/api/evaluation-summary")
def get_evaluation_summary():
    """
    Returns the logged Prompt Evolution records (v0.0, v0.1, v0.2) and the 6-AI Multi-Company
    Evaluation logs from backend/evaluation_logs/ for the live Benchmark & Prompt Evolution UI tab.
    """
    prompt_evolution = []
    for fname in [
        "prompt_v0.0_naive_unstructured.json",
        "prompt_v0.1_schema_only.json",
        "prompt_v0.2_acm_ieee_resourced.json"
    ]:
        fpath = os.path.join(EVAL_LOGS_DIR, fname)
        if os.path.exists(fpath):
            with open(fpath, "r", encoding="utf-8") as f:
                data = json.load(f)
                prompt_evolution.append({
                    "filename": fname,
                    "prototype_version": data.get("prototype_version"),
                    "json_schema_enforced": data.get("json_schema_enforced", True),
                    "latency_seconds": data.get("latency_seconds"),
                    "evaluation_metrics": data.get("evaluation_metrics"),
                    "limitations_observed": data.get("limitations_observed", []),
                    "raw_text_preview": (data.get("raw_unstructured_output") or "")[:400]
                })

    canonical_model_files = [
        "original_output_model_1_gemini_3_flash.json",
        "original_output_model_2_openai_gpt_oss_120b.json",
        "original_output_model_3_nvidia_nemotron_550b.json",
        "original_output_model_4_alibaba_qwen_3_8_27b.json",
        "original_output_model_5_gemini_3_1_flash_lite.json",
        "original_output_model_6_gemma_4_26b_moe.json"
    ]
    model_benchmarks = []
    for fname in canonical_model_files:
        fpath = os.path.join(EVAL_LOGS_DIR, fname)
        if os.path.exists(fpath):
            with open(fpath, "r", encoding="utf-8") as f:
                data = json.load(f)
                model_benchmarks.append({
                    "filename": fname,
                    "model_label": data.get("model_label"),
                    "model_id": data.get("model_id"),
                    "architecture_note": data.get("architecture_note"),
                    "provider_used": data.get("provider_used"),
                    "validator_model_used": data.get("validator_model_used"),
                    "peer_validation_report": data.get("peer_validation_report"),
                    "latency_seconds": data.get("latency_seconds"),
                    "evaluation_metrics": data.get("evaluation_metrics"),
                    "original_generated_module": data.get("original_generated_module")
                })

    return {
        "prompt_evolution": prompt_evolution,
        "model_benchmarks": model_benchmarks
    }


@app.post("/api/generate", response_model=GenerationResult)
async def generate_curriculum(request: GenerationRequest):
    """
    Executes the multi-AI pipeline:
    Topic & source grounding guard -> Schema-Enforced Synthesis ->
    Deterministic & Peer Validation -> Self-Correction.
    """
    try:
        result = await pipeline.execute(request)
    except UnidentifiableTopicError as topic_err:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "unidentifiable_topic",
                "message": str(topic_err)
            }
        )
    except InsufficientSourcesError as src_err:
        raise HTTPException(
            status_code=409,
            detail=src_err.payload
        )
    if not result.success and not result.module:
        raise HTTPException(
            status_code=500,
            detail={"message": "Curriculum generation failed", "errors": result.validation_messages}
        )
    return result


@app.post("/api/validate")
async def validate_manual_override(module: CourseModuleSchema):
    """
    Validates manual edits submitted by the educator before persisting to database.
    """
    is_valid, errors = PedagogicalValidator.validate_module(module)
    return {
        "is_valid": is_valid,
        "errors": errors,
        "message": "Pedagogical constraints verified" if is_valid else "Validation failed"
    }


class SectionRegenerateRequest(BaseModel):
    module: CourseModuleSchema
    section_name: Literal["theory", "practical_application", "problem_solving_scenario", "mini_assessment"]
    educator_feedback: Optional[str] = Field(default="")
    chapter_index: Optional[int] = Field(default=None, ge=1, le=16)
    chapter_indices: Optional[List[int]] = Field(default=None)
    chapter_key: Optional[str] = Field(default=None)
    slides_per_chapter: int = Field(default=5, ge=3, le=10)
    provider: Optional[str] = Field(default=None)
    model: Optional[str] = Field(default=None)
    course_id: Optional[int] = Field(default=None)
    module_id: Optional[int] = Field(default=None)
    preview_only: bool = Field(
        default=False,
        description="When True, returns the regenerated section for side-by-side educator review without overwriting the database yet."
    )


@app.post("/api/regenerate-section")
async def regenerate_single_module_section(payload: SectionRegenerateRequest):
    """
    Edit-preserving Section OR Multi-Chapter AI Regeneration:
    - When `chapter_indices` (e.g. [1, 3, 7]) or `chapter_index` is set: regenerates ONLY those selected chapters.
    - Otherwise: refines the entire selected section while preserving manual edits and chapter overrides.
    """
    t0 = time.time()
    selected_chapters: List[int] = []
    if payload.chapter_indices:
        selected_chapters = sorted({int(c) for c in payload.chapter_indices if 1 <= int(c) <= 16})
    elif payload.chapter_index is not None:
        selected_chapters = [int(payload.chapter_index)]

    if selected_chapters:
        working_module = payload.module
        for ch_num in selected_chapters:
            ch_key_arg = payload.chapter_key if len(selected_chapters) == 1 else None
            working_module = await pipeline.synthesizer_service.regenerate_specific_chapter(
                module=working_module,
                section_name=payload.section_name,
                chapter_index=ch_num,
                chapter_key=ch_key_arg,
                slides_per_chapter=payload.slides_per_chapter,
                educator_feedback=payload.educator_feedback or "",
                provider_override=payload.provider,
                model_override=payload.model
            )
        updated_module = working_module
    else:
        updated_module = await pipeline.synthesizer_service.regenerate_module_section(
            module=payload.module,
            section_name=payload.section_name,
            educator_feedback=payload.educator_feedback or "",
            provider_override=payload.provider,
            model_override=payload.model
        )
    is_valid, errors = PedagogicalValidator.validate_module(updated_module)
    if not is_valid:
        raise HTTPException(
            status_code=422,
            detail={"message": "Regenerated section failed validation", "errors": errors}
        )

    persisted = False
    if not payload.preview_only and payload.course_id and payload.module_id:
        db = SessionLocal()
        try:
            db_mod = db.query(CourseModule).filter(
                CourseModule.course_id == payload.course_id,
                CourseModule.module_id == payload.module_id
            ).first()
            if db_mod:
                if selected_chapters or payload.section_name == "theory":
                    db_mod.theory_content = updated_module.theory.model_dump_json()
                elif payload.section_name == "practical_application":
                    db_mod.practical_project = updated_module.practical_application.model_dump_json()
                elif payload.section_name == "problem_solving_scenario":
                    db_mod.problem_scenario = updated_module.problem_solving_scenario.model_dump_json()
                elif payload.section_name == "mini_assessment":
                    db_mod.questions_json = updated_module.mini_assessment.model_dump_json()
                _persist_supplemental_assets_for_db_module(db, db_mod, updated_module)
                if selected_chapters:
                    ch_list_str = ", ".join(str(c) for c in selected_chapters)
                    regen_summary = f"AI regeneration (Ch {ch_list_str} {payload.section_name})"
                else:
                    regen_summary = f"AI regeneration ({payload.section_name})"
                record_module_version_snapshot(db, db_mod, regen_summary, "Scholar.AI Regenerator")
                db.commit()
                persisted = True
        finally:
            db.close()

    elapsed = round(time.time() - t0, 2)
    return {
        "status": "preview" if payload.preview_only else "success",
        "preview_only": payload.preview_only,
        "section_name": payload.section_name,
        "chapter_index": selected_chapters[0] if len(selected_chapters) == 1 else payload.chapter_index,
        "chapter_indices": selected_chapters,
        "module": updated_module.model_dump(),
        "provider_used": pipeline.synthesizer_service.last_provider_used,
        "model_used": pipeline.synthesizer_service.last_model_used,
        "latency_seconds": elapsed,
        "validation_passed": True,
        "persisted_to_db": persisted
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.PORT, reload=True)
