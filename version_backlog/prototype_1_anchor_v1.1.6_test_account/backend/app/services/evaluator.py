"""
Scholar.AI — Multi-Criteria AI Output & Resource Evaluator (v0.5)
Grounded in Peer-Reviewed Evaluation Literature:
1. FLASK (Ye et al., 2024, ICLR 2024) — Fine-grained evaluation of Correctness, Readability/Description, and Completeness/Comprehensiveness (https://doi.org/10.48550/arXiv.2307.10928)
2. G-Eval (Liu et al., 2023, EMNLP 2023) — Rubric-based evaluation of Coherence, Consistency, Fluency, and Relevance (https://doi.org/10.18653/v1/2023.emnlp-main.153)
3. SoEval (Liu et al., 2024, IP&M) — Structured JSON output compliance and syntax verification (https://doi.org/10.1016/j.ipm.2024.103809)
4. ACM/IEEE-CS/AAAI CS2023 (Kumar et al., 2024) — Competency and curriculum resource alignment (https://doi.org/10.1145/3664191)
"""
from typing import Dict, Any, List
from pydantic import BaseModel, Field
from app.schemas.curriculum import CourseModuleSchema
from app.core.acm_ieee_resources import get_curriculum_resource
from app.services.validator import PedagogicalValidator


class EvaluationMetrics(BaseModel):
    model_label: str
    provider: str
    model_id: str
    latency_seconds: float

    # 5 Core Rubric Scores (1.0 to 5.0 scale per FLASK / G-Eval)
    correctness_score: float = Field(..., description="1-5 score for pedagogical & code correctness")
    description_score: float = Field(..., description="1-5 score for explanation depth & clarity")
    comprehensiveness_score: float = Field(..., description="1-5 score for syllabus & info coverage")
    resource_grounding_score: float = Field(..., description="1-5 score for authoritative ACM/IEEE citation quality")
    schema_compliance_score: float = Field(..., description="1-5 score for deterministic JSON schema adherence")
    overall_weighted_score: float = Field(..., description="Composite 1-5 score across all dimensions")

    # Granular Quantitative Evidence ("to see which one covers the most info")
    syllabus_keyword_coverage_pct: float = Field(..., description="% of ACM/IEEE course outline keywords covered")
    covered_keywords: List[str] = Field(default_factory=list)
    missing_keywords: List[str] = Field(default_factory=list)
    total_word_count: int = Field(..., description="Total words generated across all 4 tiers")
    theory_explanation_words: int = Field(..., description="Word count of Tier 1 Theory explanation")
    concepts_count: int = Field(..., description="Number of foundational concepts in Tier 1")
    syntax_rules_count: int = Field(..., description="Number of core syntax/rules in Tier 1")
    slides_count: int = Field(..., description="Number of slide breakdown notes in Tier 1")
    practical_steps_count: int = Field(..., description="Number of guided steps in Tier 2")
    quiz_questions_count: int = Field(..., description="Number of diagnostic questions in Tier 4")
    authoritative_citations_count: int = Field(..., description="Number of verified citations attached")
    strengths_summary: str = Field(..., description="Qualitative summary of what this AI model excels at")


class MultiCriteriaEvaluator:
    """
    Evaluates a generated 4-tier CourseModuleSchema across Correctness, Description,
    Comprehensiveness (Information Coverage), Resource Grounding, and Schema Integrity.
    """

    @classmethod
    def evaluate(
        cls,
        module: CourseModuleSchema,
        topic: str,
        model_label: str,
        provider: str,
        model_id: str,
        latency_seconds: float,
        had_markdown_fluff: bool = False,
        retry_count: int = 0
    ) -> EvaluationMetrics:
        acm_res = get_curriculum_resource(topic)
        expected_keywords: List[str] = acm_res["expected_syllabus_keywords"]

        # Serialize full module text for comprehensiveness & keyword coverage analysis
        full_text = " ".join([
            module.module_title,
            module.theory.title,
            " ".join(module.theory.foundational_concepts),
            " ".join(module.theory.core_syntax_or_rules),
            module.theory.detailed_explanation,
            " ".join(module.theory.slide_breakdown_notes),
            module.practical_application.project_title,
            " ".join(s.instruction + " " + (s.code_or_command or "") for s in module.practical_application.steps),
            module.practical_application.complete_solution_code or "",
            module.problem_solving_scenario.scenario_title,
            module.problem_solving_scenario.background_context,
            module.problem_solving_scenario.unguided_challenge,
            " ".join(module.problem_solving_scenario.hints),
            " ".join(module.problem_solving_scenario.evaluation_criteria),
            " ".join(q.prompt + " " + q.explanation for q in module.mini_assessment.questions)
        ])
        full_text_lower = full_text.lower()
        total_words = len(full_text.split())
        theory_words = len(module.theory.detailed_explanation.split())

        # 1. Correctness Score (1.0 - 5.0)
        is_valid, errors = PedagogicalValidator.validate_module(module)
        correctness = 5.0 if is_valid else max(1.0, 5.0 - len(errors) * 1.0)
        # Check code snippets in practical steps
        steps_with_code = sum(1 for s in module.practical_application.steps if s.code_or_command and len(s.code_or_command.strip()) > 5)
        if steps_with_code == 0:
            correctness = max(1.0, correctness - 0.8)
        if retry_count > 0:
            correctness = max(1.0, correctness - 0.3 * retry_count)

        # 2. Description Quality & Pedagogical Clarity Score (1.0 - 5.0)
        # Based on Theory explanation depth, slide granularity, step explanations, and assessment rationale length
        desc_points = 2.0
        if theory_words >= 80:
            desc_points += 1.0
        elif theory_words >= 45:
            desc_points += 0.6
        if len(module.theory.slide_breakdown_notes) >= 4:
            desc_points += 0.7
        elif len(module.theory.slide_breakdown_notes) >= 2:
            desc_points += 0.4
        avg_rationale_words = sum(len(q.explanation.split()) for q in module.mini_assessment.questions) / max(1, len(module.mini_assessment.questions))
        if avg_rationale_words >= 15:
            desc_points += 0.8
        elif avg_rationale_words >= 8:
            desc_points += 0.4
        if len(module.problem_solving_scenario.hints) >= 2 and len(module.problem_solving_scenario.evaluation_criteria) >= 2:
            desc_points += 0.5
        description_score = round(min(5.0, desc_points), 2)

        # 3. Comprehensiveness & Course Outline Coverage Score (1.0 - 5.0)
        covered_kw = [kw for kw in expected_keywords if kw.lower() in full_text_lower]
        missing_kw = [kw for kw in expected_keywords if kw.lower() not in full_text_lower]
        kw_coverage_pct = round((len(covered_kw) / max(1, len(expected_keywords))) * 100.0, 1)

        comp_points = (kw_coverage_pct / 100.0) * 3.0  # Up to 3.0 points from syllabus keyword coverage
        if total_words >= 450:
            comp_points += 1.0
        elif total_words >= 280:
            comp_points += 0.6
        else:
            comp_points += 0.3
        if len(module.practical_application.steps) >= 3 and len(module.theory.foundational_concepts) >= 3:
            comp_points += 1.0
        elif len(module.practical_application.steps) >= 2:
            comp_points += 0.6
        comprehensiveness_score = round(min(5.0, max(1.0, comp_points)), 2)

        # 4. Authoritative Resource & Citation Grounding Score (1.0 - 5.0)
        cit_count = len(module.citations)
        auth_domains = sum(
            1 for c in module.citations
            if c.url and any(d in c.url.lower() for d in ["doi.org", "acm.org", "ieee.org", "docs.python.org", "packt", "mitpress"])
        )
        res_points = min(2.5, cit_count * 0.6) + min(2.5, auth_domains * 0.8)
        resource_grounding_score = round(min(5.0, max(1.0, res_points)), 2)

        # 5. Schema Compliance Score (1.0 - 5.0)
        schema_score = 5.0
        if had_markdown_fluff:
            schema_score -= 0.5
        if retry_count > 0:
            schema_score -= 0.5 * retry_count
        schema_compliance_score = round(max(1.0, schema_score), 2)

        overall = round(
            (correctness * 0.25) +
            (description_score * 0.20) +
            (comprehensiveness_score * 0.25) +
            (resource_grounding_score * 0.15) +
            (schema_compliance_score * 0.15),
            2
        )

        # Determine model strength profile
        strengths = []
        if latency_seconds <= 10.0:
            strengths.append(f"Ultra-low latency ({latency_seconds}s) ideal for interactive real-time regeneration")
        if comprehensiveness_score >= 4.5 or total_words >= 450:
            strengths.append(f"High information density ({total_words} words, {kw_coverage_pct}% ACM/IEEE syllabus coverage)")
        if description_score >= 4.5:
            strengths.append("Rich theoretical explanations and detailed assessment rationales")
        if correctness == 5.0 and schema_compliance_score == 5.0:
            strengths.append("100% zero-shot JSON schema & prerequisite scaffolding compliance")
        if not strengths:
            strengths.append("Balanced general-purpose structured curriculum synthesis")

        return EvaluationMetrics(
            model_label=model_label,
            provider=provider,
            model_id=model_id,
            latency_seconds=latency_seconds,
            correctness_score=round(correctness, 2),
            description_score=description_score,
            comprehensiveness_score=comprehensiveness_score,
            resource_grounding_score=resource_grounding_score,
            schema_compliance_score=schema_compliance_score,
            overall_weighted_score=overall,
            syllabus_keyword_coverage_pct=kw_coverage_pct,
            covered_keywords=covered_kw,
            missing_keywords=missing_kw,
            total_word_count=total_words,
            theory_explanation_words=theory_words,
            concepts_count=len(module.theory.foundational_concepts),
            syntax_rules_count=len(module.theory.core_syntax_or_rules),
            slides_count=len(module.theory.slide_breakdown_notes),
            practical_steps_count=len(module.practical_application.steps),
            quiz_questions_count=len(module.mini_assessment.questions),
            authoritative_citations_count=cit_count,
            strengths_summary="; ".join(strengths)
        )
