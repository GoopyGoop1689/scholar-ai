import time
import logging
from typing import Optional
from app.schemas.curriculum import (
    GenerationRequest, GenerationResult, CourseModuleSchema, PeerValidationReport
)
from app.services.retrieval import RetrievalService, UnidentifiableTopicError
from app.services.synthesizer import SynthesizerService
from app.services.validator import PedagogicalValidator
from app.services.ai_test_logger import AITestDecisionLogger
from app.services.cache_fallback import SafeCurriculumCache

logger = logging.getLogger(__name__)


class CourseGenerationPipeline:
    """
    Orchestrates the Multi-AI Algorithmic Pipeline:
      - Stage 1: ACM/IEEE CS2023 + Perplexity Domain Retrieval & Citation Grounding
      - Stage 2: Schema-Enforced 4-Tier Synthesis (with Automatic Free-Model Failover Chain)
      - Stage 3A: Deterministic Pydantic Schema & Prerequisite Parser (Faisal et al., 2026)
      - Stage 3B: Cross-Model AI Pedagogical Auditor (Olaniyan et al., 2025) using a DISTINCT
        AI model to cross-check semantic prerequisite consistency, factual/quiz accuracy, and
        Bloom's Revised Taxonomy progression -> Self-Correcting Retry Loop.
    """
    def __init__(self, max_retries: int = 3):
        self.retrieval_service = RetrievalService()
        self.synthesizer_service = SynthesizerService()
        self.validator = PedagogicalValidator()
        self.max_retries = max_retries

    async def execute(self, request: GenerationRequest) -> GenerationResult:
        start_time = time.time()

        # Stage 1: Ingestion & Retrieval (propagates UnidentifiableTopicError cleanly as HTTP 422)
        combined_notes = request.additional_notes or ""
        if request.uploaded_text:
            combined_notes += f"\n[Uploaded Material Context]:\n{request.uploaded_text}"

        retrieval_res = await self.retrieval_service.retrieve_domain_context(
            topic=request.topic,
            notes=combined_notes,
            target_complexity=request.target_complexity,
            allow_low_sources=bool(getattr(request, "allow_low_sources", False))
        )
        domain_context = retrieval_res["raw_context"]
        citations = retrieval_res["citations"]
        retrieval_source_used = retrieval_res.get("retrieval_source_used", "ACM/IEEE CS2023")
        external_resources_found = retrieval_res.get("external_resources_found", 0)
        alignment_report = retrieval_res.get("alignment_report")

        # Stage 2 & 3: Generation, Cross-Model Peer Validation & Self-Correcting Loop
        retry_count = 0
        last_errors = []
        module: Optional[CourseModuleSchema] = None
        peer_report: Optional[PeerValidationReport] = None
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

                # Stage 3A (Deterministic Parser) + Stage 3B (Cross-Model AI Peer Auditor)
                is_valid, validation_errors, peer_report = await self.validator.cross_validate_with_peer_ai(
                    module=module,
                    synthesizer_model=self.synthesizer_service.last_model_used
                )

                if is_valid:
                    elapsed = time.time() - start_time
                    val_msgs = [
                        f"Stage 1 (Resource Discovery): {retrieval_source_used} ({external_resources_found} new external references discovered).",
                        f"Stage 3A (Deterministic Parser): Passed 100% JSON schema & prerequisite rules.",
                        f"Stage 3B (Cross-Model Peer AI Auditor [{peer_report.auditor_model}]): "
                        f"Verified prerequisite consistency, factual/quiz accuracy, and Bloom's Taxonomy "
                        f"(Confidence: {peer_report.confidence_score}/5.0)."
                    ]
                    if peer_report.critique_notes:
                        val_msgs.extend(peer_report.critique_notes)

                    # Log empirical AI test run & design telemetry
                    try:
                        word_count = len(module.model_dump_json().split())
                        AITestDecisionLogger.log_live_pipeline_run(
                            topic=request.topic,
                            complexity=request.target_complexity,
                            stage1_sources=retrieval_source_used,
                            citations_count=len(module.citations),
                            stage2_provider=self.synthesizer_service.last_provider_used,
                            stage2_model=self.synthesizer_service.last_model_used,
                            json_repair_applied=self.synthesizer_service.last_had_markdown_fluff,
                            stage3a_passed=True,
                            stage3b_auditor_model=peer_report.auditor_model,
                            stage3b_confidence=peer_report.confidence_score,
                            retry_count=retry_count,
                            latency_sec=round(elapsed, 2),
                            word_count=word_count
                        )
                    except Exception as log_err:
                        logger.debug(f"AI test logger skipped: {log_err}")

                    # Persist validated live generation into Safe Cached Fallback store (Proposal Pages 9 & 22)
                    if not self.synthesizer_service.last_used_cached_fallback:
                        SafeCurriculumCache.save_validated_module(
                            topic=request.topic,
                            target_complexity=request.target_complexity,
                            module=module,
                            provider_used=self.synthesizer_service.last_provider_used,
                            model_used=self.synthesizer_service.last_model_used
                        )

                    return GenerationResult(
                        success=True,
                        module=module,
                        validation_passed=True,
                        validation_messages=val_msgs,
                        retry_count=retry_count,
                        latency_seconds=round(elapsed, 2),
                        provider_used=self.synthesizer_service.last_provider_used,
                        model_used=self.synthesizer_service.last_model_used,
                        validator_model_used=peer_report.auditor_model,
                        peer_validation_report=peer_report,
                        retrieval_source_used=retrieval_source_used,
                        external_resources_found=external_resources_found,
                        used_fallback_cache=self.synthesizer_service.last_used_cached_fallback,
                        fallback_reason=self.synthesizer_service.last_fallback_reason,
                        backoff_retries_performed=self.synthesizer_service.last_backoff_retries
                    )

                # Feedback to Primary Synthesizer AI for self-correction
                last_errors = validation_errors
                feedback_prompt = "\n".join(f"- {err}" for err in validation_errors)
                logger.warning(f"Generation attempt {retry_count + 1} failed validation: {last_errors}")
                retry_count += 1

            except Exception as e:
                logger.error(f"Pipeline error during generation step: {e}")
                last_errors.append(str(e))
                retry_count += 1

        # Emergency Safe Cached Fallback recovery after all max_retries are exhausted (Proposal Pages 9 & 22)
        elapsed = time.time() - start_time
        cached_recovery = SafeCurriculumCache.lookup_safe_fallback(request.topic, request.target_complexity)
        if cached_recovery:
            rec_mod, src_desc = cached_recovery
            reason = f"Pipeline exhausted {self.max_retries} retry attempts; recovered via Safe Cached Fallback ({src_desc})."
            return GenerationResult(
                success=True,
                module=rec_mod,
                validation_passed=True,
                validation_messages=[reason, *last_errors[:2]],
                retry_count=retry_count,
                latency_seconds=round(elapsed, 2),
                provider_used=f"Safe Cached Fallback ({src_desc})",
                model_used="safe-cached-fallback",
                validator_model_used="cached-verified",
                peer_validation_report=peer_report,
                retrieval_source_used=retrieval_source_used,
                external_resources_found=external_resources_found,
                used_fallback_cache=True,
                fallback_reason=reason,
                backoff_retries_performed=self.synthesizer_service.last_backoff_retries
            )

        return GenerationResult(
            success=False,
            module=module,
            validation_passed=False,
            validation_messages=last_errors,
            retry_count=retry_count,
            latency_seconds=round(elapsed, 2),
            provider_used=self.synthesizer_service.last_provider_used,
            model_used=self.synthesizer_service.last_model_used,
            validator_model_used=peer_report.auditor_model if peer_report else "none",
            peer_validation_report=peer_report,
            used_fallback_cache=self.synthesizer_service.last_used_cached_fallback,
            fallback_reason=self.synthesizer_service.last_fallback_reason,
            backoff_retries_performed=self.synthesizer_service.last_backoff_retries
        )
