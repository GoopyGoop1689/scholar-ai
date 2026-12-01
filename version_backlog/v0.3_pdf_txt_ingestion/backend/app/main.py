from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from app.schemas.curriculum import GenerationRequest, GenerationResult, CourseModuleSchema
from app.services.pipeline import CourseGenerationPipeline
from app.services.validator import PedagogicalValidator
from app.core.config import settings
from app.core.database import init_db
from app.api.courses import router as courses_router
from app.api.ingestion import router as ingestion_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize relational database tables & default seed data
    init_db()
    yield

app = FastAPI(
    title="Scholar.AI Engine API",
    description="Deterministic STEM Curriculum Generation & Validation Pipeline",
    version="1.0.0",
    lifespan=lifespan
)

# CORS Middleware for web frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

pipeline = CourseGenerationPipeline()

# Mount API Routers
app.include_router(courses_router)
app.include_router(ingestion_router)

@app.get("/")
def read_root():
    return {
        "project": "Scholar.AI",
        "status": "online",
        "mock_mode": settings.USE_MOCK_AI,
        "environment": settings.ENVIRONMENT
    }

@app.get("/health")
def health_check():
    return {"status": "healthy"}

@app.post("/api/generate", response_model=GenerationResult)
async def generate_curriculum(request: GenerationRequest):
    """
    Executes the dual-model pipeline:
    Perplexity retrieval -> ChatGPT JSON synthesis -> Pedagogical validation -> Self-correction.
    """
    result = await pipeline.execute(request)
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

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.PORT, reload=True)
