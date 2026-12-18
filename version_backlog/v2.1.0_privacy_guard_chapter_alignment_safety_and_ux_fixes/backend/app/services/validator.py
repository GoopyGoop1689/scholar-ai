import ast
import json
import logging
import re
from typing import Tuple, List, Optional, Dict, Any
import httpx
from app.core.config import settings
from app.schemas.curriculum import CourseModuleSchema, PeerValidationReport

logger = logging.getLogger(__name__)


class PedagogicalValidator:
    """
    Hybrid Two-Stage Pedagogical & Structural Validation Engine:
      - Stage 3A (validate_module): Deterministic local parser verifying JSON schema constraints,
        structural completeness, and prerequisite keyword scaffolding (Faisal et al., 2026).
      - Stage 3B (cross_validate_with_peer_ai): Independent Secondary AI Auditor using a DIFFERENT
        AI model from the primary synthesizer to cross-check semantic prerequisite consistency,
        factual/quiz answer accuracy, and Bloom's Revised Taxonomy alignment (Olaniyan et al., 2025).
    """

    @classmethod
    def validate_module(cls, module: CourseModuleSchema) -> Tuple[bool, List[str]]:
        """
        Stage 3A: Fast deterministic structural & prerequisite parser (<0.01s, $0 cost).
        """
        errors: List[str] = []

        # 1. Structural Checks
        if not module.module_title or len(module.module_title.strip()) < 3:
            errors.append("Module title is missing or too brief.")

        if module.sequence_order < 1:
            errors.append("Sequence order must be a positive integer >= 1.")

        # 2. Theory Validation
        theory = module.theory
        if not theory.foundational_concepts or len(theory.foundational_concepts) == 0:
            errors.append("Theory section must define at least one foundational concept.")

        if not theory.detailed_explanation or len(theory.detailed_explanation.strip()) < 50:
            errors.append("Theory detailed explanation is too brief for an academic curriculum module.")

        # 3. Pedagogical Prerequisite Scaffolding Verification
        # Checks if Practical project prerequisites are grounded in Theory foundational concepts
        practical = module.practical_application
        theory_concepts_lower = [c.lower().strip() for c in theory.foundational_concepts]

        uncovered_concepts = []
        for prereq in practical.prerequisites_covered:
            prereq_lower = prereq.lower().strip()
            matched = any(
                prereq_lower in tc or tc in prereq_lower
                for tc in theory_concepts_lower
            )
            if not matched:
                uncovered_concepts.append(prereq)

        if uncovered_concepts:
            errors.append(
                f"Pedagogical Scaffolding Mismatch: Practical project introduces concepts "
                f"untaught in Theory: {uncovered_concepts}. Ensure all practical prerequisites "
                f"are explicitly introduced in the Theory foundational concepts."
            )

        # 4. Practical Implementation Steps & Python AST Code Syntax Check (v2.0.5)
        if not practical.steps or len(practical.steps) < 1:
            errors.append("Practical application must contain at least one concrete implementation step.")

        sol_code = (practical.complete_solution_code or "").strip()
        if sol_code and cls._looks_like_python_code(sol_code):
            py_err = cls._verify_python_ast_syntax(sol_code)
            if py_err:
                errors.append(
                    f"Python Code Syntax Error in practical_application.complete_solution_code: {py_err}. "
                    "Fix the syntax so the reference solution is 100% valid, runnable Python."
                )

        # 4b. Safety-First Pedagogical Sequencing Check (v2.1.0)
        # Ensures physical/hardware/lab modules never instruct flying/launching/operating BEFORE a Safety chapter
        safety_re = re.compile(
            r"\b(safety|safe|pre-?flight|preflight|hazard|hazards|checklist|ppe|protective|lab\s+rules|emergency)\b",
            flags=re.IGNORECASE
        )
        operation_re = re.compile(
            r"\b(fly|flying|flight|takeoff|take-off|launch|hover|hovering|pilot|piloting|"
            r"maneuver|manoeuvre|operate|operating|operation|power\s+on|solder|soldering)\b",
            flags=re.IGNORECASE
        )
        notes = list(theory.slide_breakdown_notes or [])
        safety_positions = [i for i, n in enumerate(notes) if safety_re.search(n or "")]
        op_positions = [
            i for i, n in enumerate(notes)
            if operation_re.search(n or "") and not safety_re.search(n or "")
        ]
        if safety_positions and op_positions and min(safety_positions) > min(op_positions):
            errors.append(
                f"Safety-First Ordering Violation: Chapter {min(op_positions) + 1} instructs hands-on flight/operation "
                f"before Safety Chapter {min(safety_positions) + 1}. Move safety rules and pre-operation checks "
                "before any chapter that operates or flies the equipment."
            )

        # 5. Problem-Solving Scenario
        problem = module.problem_solving_scenario
        if not problem.unguided_challenge or len(problem.unguided_challenge.strip()) < 20:
            errors.append("Problem-solving scenario challenge must be an unguided, critical-thinking prompt.")

        # 6. Mini-Assessment Validation (3 to 5 questions with answers)
        assessment = module.mini_assessment
        if not assessment.questions or len(assessment.questions) < 3:
            errors.append(f"Mini-assessment requires at least 3 questions, found {len(assessment.questions)}.")

        for q in assessment.questions:
            if not q.correct_answer:
                errors.append(f"Question {q.question_id} has no correct answer specified.")
            if not q.explanation or len(q.explanation.strip()) < 10:
                errors.append(f"Question {q.question_id} lacks pedagogical explanation/rationale.")

        is_valid = len(errors) == 0
        return is_valid, errors

    @staticmethod
    def _looks_like_python_code(code: str) -> bool:
        """
        Heuristically distinguishes genuine Python source code from C/C++/Java/JS/HTML/SQL/
        non-programming chemistry or physics lab procedures so ast.parse() only runs on Python.
        """
        c = (code or "").strip()
        if not c or len(c) < 15:
            return False
        if any(tok in c for tok in ("#include", "public class ", "function ", "const ", "let ", "SELECT ", "<html", "};", "int main(")):
            return False
        return bool(
            re.search(r"(?m)^\s*(?:def\s+\w+\s*\(|class\s+\w+\s*[\(:]|import\s+\w+|from\s+\w+\s+import\s+)", c)
        )

    @staticmethod
    def _verify_python_ast_syntax(code: str) -> Optional[str]:
        """Runs Python's standard ast.parse() to verify generated Python lab code compiles cleanly."""
        try:
            ast.parse(code)
            return None
        except SyntaxError as exc:
            return f"{exc.msg} (line {exc.lineno})"

    @classmethod
    def _select_peer_auditor_candidates(cls, synthesizer_model: str) -> List[Tuple[str, str, str]]:
        """
        Returns an ordered list of (provider_type, auditor_model, provider_label) that prioritize
        a DIFFERENT AI company/architecture from the primary synthesizer:
          - If Google (Gemini/Gemma) generated the module -> OpenAI gpt-oss-120b (via Groq) audits first.
          - If OpenAI / Alibaba / NVIDIA generated the module -> Google Gemini audits first.
        """
        synth_clean = (synthesizer_model or "").strip().lower()
        is_google_synth = "gemini" in synth_clean or "gemma" in synth_clean

        groq_candidates: List[Tuple[str, str, str]] = []
        if settings.GROQ_API_KEY:
            groq_candidates = [
                ("groq", "openai/gpt-oss-120b", "Groq Cloud Free Tier — OpenAI GPT-OSS 120B (Peer Auditor)"),
                ("groq", "qwen/qwen3.8-27b", "Groq Cloud Free Tier — Alibaba Qwen 3.8 27B (Peer Auditor)"),
            ]

        gemini_candidates: List[Tuple[str, str, str]] = []
        if settings.GEMINI_API_KEY:
            gemini_candidates = [
                ("gemini", "gemini-3.1-flash-lite-preview", "Google Gemini Free Tier (Peer Auditor)"),
                ("gemini", "gemini-3-flash-preview", "Google Gemini Free Tier (Peer Auditor)"),
                ("gemini", "gemini-flash-latest", "Google Gemini Evergreen Alias (Peer Auditor)"),
                ("gemini", "gemma-4-26b-a4b-it", "Google Gemma 4 Open-Weight MoE (Peer Auditor)"),
            ]

        if is_google_synth:
            pool = groq_candidates + gemini_candidates
        else:
            pool = gemini_candidates + groq_candidates

        distinct = [item for item in pool if item[1].lower() != synth_clean]
        same = [item for item in pool if item[1].lower() == synth_clean]
        return distinct + same

    @classmethod
    async def cross_validate_with_peer_ai(
        cls,
        module: CourseModuleSchema,
        synthesizer_model: str = "gemini-3-flash-preview"
    ) -> Tuple[bool, List[str], PeerValidationReport]:
        """
        Stage 3B: Cross-Model AI Pedagogical Auditor.
        Uses a secondary AI model (distinct from synthesizer_model) to independently audit:
          1. Semantic Prerequisite Consistency (Practical only uses concepts taught in Theory)
          2. Factual & Assessment Accuracy (Code snippets and Mini-Assessment answer keys are accurate)
          3. Bloom's Revised Taxonomy Progression (Understand -> Apply -> Analyze/Evaluate)
        """
        # First run Stage 3A deterministic checks
        det_valid, det_errors = cls.validate_module(module)

        # If mock mode or no API key, return deterministic report
        if settings.USE_MOCK_AI or not settings.GEMINI_API_KEY:
            report = PeerValidationReport(
                auditor_provider="Local Deterministic Validator (Offline Fallback)",
                auditor_model="deterministic-rule-engine",
                prerequisite_consistency_passed=det_valid,
                factual_and_quiz_accuracy_passed=det_valid,
                blooms_taxonomy_alignment_passed=det_valid,
                confidence_score=5.0 if det_valid else 2.0,
                critique_notes=det_errors if det_errors else [
                    "Verified offline via Stage 3A deterministic schema and prerequisite parser."
                ]
            )
            return det_valid, det_errors, report

        # Prepare compact module digest for fast, low-token peer AI verification
        quiz_summary = [
            {
                "question_id": q.question_id,
                "prompt": q.prompt,
                "options": [{"key": o.key, "text": o.text} for o in (q.options or [])],
                "correct_answer": q.correct_answer,
                "explanation": q.explanation
            }
            for q in module.mini_assessment.questions
        ]
        audit_input = {
            "module_title": module.module_title,
            "target_complexity": module.target_complexity,
            "theory_foundational_concepts": module.theory.foundational_concepts,
            "theory_detailed_explanation": module.theory.detailed_explanation,
            "practical_project_title": module.practical_application.project_title,
            "practical_prerequisites_covered": module.practical_application.prerequisites_covered,
            "practical_steps_summary": [s.instruction for s in module.practical_application.steps],
            "problem_solving_challenge": module.problem_solving_scenario.unguided_challenge,
            "mini_assessment_questions": quiz_summary
        }

        auditor_system_prompt = (
            "You are an independent AI Pedagogical & Technical Auditor for Scholar.AI, "
            "evaluating Computer Science curricula against ACM/IEEE CS2023 and Bloom's Revised Taxonomy.\n"
            "Your role is to cross-validate a curriculum module generated by another AI model.\n"
            "Evaluate the module strictly across these 3 criteria:\n"
            "1. prerequisite_consistency_passed (boolean): Does the Practical Application only rely on "
            "concepts that were properly introduced in the Theory section?\n"
            "2. factual_and_quiz_accuracy_passed (boolean): Are the technical explanations and every "
            "Mini-Assessment question's `correct_answer` key factually accurate?\n"
            "3. blooms_taxonomy_alignment_passed (boolean): Does the module progress logically from "
            "Understand (Theory) -> Apply (Practical Application) -> Analyze/Evaluate (Problem-Solving Scenario)?\n\n"
            "Return ONLY a valid JSON object matching this exact structure:\n"
            "{\n"
            '  "prerequisite_consistency_passed": true,\n'
            '  "factual_and_quiz_accuracy_passed": true,\n'
            '  "blooms_taxonomy_alignment_passed": true,\n'
            '  "confidence_score": 5.0,\n'
            '  "critique_notes": ["Concise verification note or specific error to fix"]\n'
            "}"
        )

        candidates = cls._select_peer_auditor_candidates(synthesizer_model)

        for provider_type, auditor_model, auditor_label in candidates:
            try:
                async with httpx.AsyncClient(timeout=35.0) as client:
                    if provider_type == "groq":
                        resp = await client.post(
                            "https://api.groq.com/openai/v1/chat/completions",
                            headers={
                                "Authorization": f"Bearer {settings.GROQ_API_KEY}",
                                "Content-Type": "application/json"
                            },
                            json={
                                "model": auditor_model,
                                "messages": [
                                    {"role": "system", "content": auditor_system_prompt},
                                    {"role": "user", "content": f"Audit this generated curriculum module JSON:\n{json.dumps(audit_input)}"}
                                ],
                                "temperature": 0.1,
                                "max_tokens": 1024,
                                "response_format": {"type": "json_object"}
                            }
                        )
                        resp.raise_for_status()
                        raw_text = resp.json()["choices"][0]["message"]["content"].strip()
                    else:
                        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{auditor_model}:generateContent"
                        gen_config: Dict[str, Any] = {
                            "responseMimeType": "application/json",
                            "temperature": 0.1
                        }
                        if "gemma-4" in auditor_model:
                            gen_config["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}

                        payload = {
                            "system_instruction": {"parts": [{"text": auditor_system_prompt}]},
                            "contents": [
                                {
                                    "role": "user",
                                    "parts": [{"text": f"Audit this generated curriculum module JSON:\n{json.dumps(audit_input)}"}]
                                }
                            ],
                            "generationConfig": gen_config
                        }
                        resp = await client.post(
                            f"{endpoint}?key={settings.GEMINI_API_KEY}",
                            headers={"Content-Type": "application/json"},
                            json=payload
                        )
                        resp.raise_for_status()
                        data = resp.json()
                        parts = data["candidates"][0]["content"]["parts"]
                        non_thought = [p["text"] for p in parts if not p.get("thought") and "text" in p]
                        raw_text = (non_thought[-1] if non_thought else parts[-1]["text"]).strip()

                    if raw_text.startswith("```"):
                        raw_text = raw_text.strip("`").removeprefix("json").strip()
                    parsed = json.loads(raw_text)

                report = PeerValidationReport(
                    auditor_provider=auditor_label,
                    auditor_model=auditor_model,
                    prerequisite_consistency_passed=bool(parsed.get("prerequisite_consistency_passed", True)),
                    factual_and_quiz_accuracy_passed=bool(parsed.get("factual_and_quiz_accuracy_passed", True)),
                    blooms_taxonomy_alignment_passed=bool(parsed.get("blooms_taxonomy_alignment_passed", True)),
                    confidence_score=float(parsed.get("confidence_score", 5.0)),
                    critique_notes=list(parsed.get("critique_notes", []))
                )

                combined_errors = list(det_errors)
                if not report.prerequisite_consistency_passed:
                    combined_errors.append(
                        f"[Peer AI Auditor ({auditor_model}) Prerequisite Flag]: "
                        + "; ".join(report.critique_notes)
                    )
                if not report.factual_and_quiz_accuracy_passed:
                    combined_errors.append(
                        f"[Peer AI Auditor ({auditor_model}) Factual/Quiz Accuracy Flag]: "
                        + "; ".join(report.critique_notes)
                    )
                if not report.blooms_taxonomy_alignment_passed:
                    combined_errors.append(
                        f"[Peer AI Auditor ({auditor_model}) Bloom's Taxonomy Flag]: "
                        + "; ".join(report.critique_notes)
                    )

                overall_valid = len(combined_errors) == 0
                return overall_valid, combined_errors, report

            except Exception as e:
                logger.warning(f"Peer AI Auditor ({auditor_model}) failed ({e}), trying next auditor model...")
                continue

        # Graceful fallback to Stage 3A if all cloud auditor endpoints are unreachable
        fallback_report = PeerValidationReport(
            auditor_provider="Local Deterministic Validator (Cloud Quota Fallback)",
            auditor_model="deterministic-rule-engine",
            prerequisite_consistency_passed=det_valid,
            factual_and_quiz_accuracy_passed=det_valid,
            blooms_taxonomy_alignment_passed=det_valid,
            confidence_score=4.5 if det_valid else 2.0,
            critique_notes=det_errors if det_errors else [
                "Verified via Stage 3A deterministic schema and prerequisite parser."
            ]
        )
        return det_valid, det_errors, fallback_report
