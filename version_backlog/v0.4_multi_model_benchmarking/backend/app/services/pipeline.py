import time
import logging
from typing import Optional
from app.schemas.curriculum import (
    GenerationRequest, GenerationResult, CourseModuleSchema
)
from app.services.retrieval import RetrievalService
from app.services.synthesizer import SynthesizerService
from app.services.validator import PedagogicalValidator

logger = logging.getLogger(__name__)

class CourseGenerationPipeline:
    """
    Orchestrates the Dual-Model Algorithmic Pipeline:
    Perplexity Retrieval -> OpenAI Structured Generation -> Pedagogical Validation -> Self-Correcting Retry Loop.
    """
    def __init__(self, max_retries: int = 3):
        self.retrieval_service = RetrievalService()
        self.synthesizer_service = SynthesizerService()
        self.validator = PedagogicalValidator()
        self.max_retries = max_retries

    async def execute(self, request: GenerationRequest) -> GenerationResult:
        start_time = time.time()
        
        # Stage 1: Ingestion & Retrieval
        combined_notes = request.additional_notes or ""
        if request.uploaded_text:
            combined_notes += f"\n[Uploaded Material Context]:\n{request.uploaded_text}"

        retrieval_res = await self.retrieval_service.retrieve_domain_context(
            topic=request.topic,
            notes=combined_notes
        )
        domain_context = retrieval_res["raw_context"]
        citations = retrieval_res["citations"]

        # Stage 2 & 3: Generation & Self-Correcting Loop
        retry_count = 0
        last_errors = []
        module: Optional[CourseModuleSchema] = None
        feedback_prompt: Optional[str] = None

        while retry_count < self.max_retries:
            try:
                module = await self.synthesizer_service.generate_course_module(
                    topic=request.topic,
                    target_complexity=request.target_complexity,
                    retrieved_context=domain_context,
                    citations=citations,
                    correction_feedback=feedback_prompt,
                    provider_override=request.provider,
                    model_override=request.model
                )
                
                # Pedagogical and Schema Verification
                is_valid, validation_errors = self.validator.validate_module(module)
                if is_valid:
                    elapsed = time.time() - start_time
                    return GenerationResult(
                        success=True,
                        module=module,
                        validation_passed=True,
                        validation_messages=["Module passed all pedagogical and schema constraints."],
                        retry_count=retry_count,
                        latency_seconds=round(elapsed, 2),
                        provider_used=self.synthesizer_service.last_provider_used,
                        model_used=self.synthesizer_service.last_model_used
                    )
                
                # Feedback to LLM for self-correction
                last_errors = validation_errors
                feedback_prompt = "\n".join(f"- {err}" for err in validation_errors)
                logger.warning(f"Generation attempt {retry_count + 1} failed validation: {last_errors}")
                retry_count += 1
                
            except Exception as e:
                logger.error(f"Pipeline error during generation step: {e}")
                last_errors.append(str(e))
                retry_count += 1

        elapsed = time.time() - start_time
        return GenerationResult(
            success=False,
            module=module,
            validation_passed=False,
            validation_messages=last_errors,
            retry_count=retry_count,
            latency_seconds=round(elapsed, 2),
            provider_used=self.synthesizer_service.last_provider_used,
            model_used=self.synthesizer_service.last_model_used
        )
