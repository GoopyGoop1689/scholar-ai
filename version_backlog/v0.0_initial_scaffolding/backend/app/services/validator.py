import logging
from typing import Tuple, List
from app.schemas.curriculum import CourseModuleSchema

logger = logging.getLogger(__name__)

class PedagogicalValidator:
    """
    Validates structural compliance and pedagogical scaffolding consistency:
    Verifies that the Practical project does not introduce complex concepts untaught in Theory.
    """

    @classmethod
    def validate_module(cls, module: CourseModuleSchema) -> Tuple[bool, List[str]]:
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
            # Check if any theory concept contains or is contained in this prerequisite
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

        # 4. Practical Implementation Steps
        if not practical.steps or len(practical.steps) < 1:
            errors.append("Practical application must contain at least one concrete implementation step.")

        # 5. Problem-Solving Scenario
        problem = module.problem_solving_scenario
        if not problem.unguided_challenge or len(problem.unguided_challenge.strip()) < 20:
            errors.append("Problem-solving scenario challenge must be an unguided, critical-thinking prompt.")

        # 6. Mini-Assessment Validation (Exactly 3 to 5 questions with answers)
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
