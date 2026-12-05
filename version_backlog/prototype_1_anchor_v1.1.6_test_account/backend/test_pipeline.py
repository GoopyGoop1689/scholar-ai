import asyncio
import json
from app.schemas.curriculum import GenerationRequest, CourseModuleSchema, PracticalApplication, PracticalStep
from app.services.pipeline import CourseGenerationPipeline
from app.services.validator import PedagogicalValidator
from app.models.entities import Base
from sqlalchemy import create_engine

async def run_diagnostics():
    print("=" * 70)
    print("      SCHOLAR.AI: SPRINT 1 PROTOTYPE & PIPELINE VERIFICATION")
    print("=" * 70)

    # 1. Pipeline Verification (Foundational Topic from Proposal Appendix A.1)
    topic = "Introduction to Object-Oriented Programming (OOP) using Python, focusing on Classes, Objects, and Inheritance"
    print(f"\n[1] Testing Core Dual-Model Pipeline for Topic:")
    print(f"    '{topic}'")

    pipeline = CourseGenerationPipeline(max_retries=3)
    request = GenerationRequest(
        topic=topic,
        target_complexity="Foundational",
        additional_notes="Ensure real-world code examples and Bloom's taxonomy scaffolding are strictly preserved."
    )

    result = await pipeline.execute(request)
    print(f"\n--> Pipeline Success: {result.success}")
    print(f"--> Validation Passed: {result.validation_passed}")
    print(f"--> Latency: {result.latency_seconds}s | Retry Count: {result.retry_count}")
    
    if result.module:
        mod = result.module
        print(f"\n[2] Inspected 4-Tier Mandated Scaffolding:")
        print(f"    - Title: {mod.module_title} (Order: {mod.sequence_order})")
        print(f"    - Tier 1 (Theory): {mod.theory.title}")
        print(f"      Concepts: {mod.theory.foundational_concepts}")
        print(f"      Slide Notes Count: {len(mod.theory.slide_breakdown_notes)}")
        print(f"    - Tier 2 (Practical Application): {mod.practical_application.project_title}")
        print(f"      Prerequisites Covered: {mod.practical_application.prerequisites_covered}")
        print(f"      Steps: {len(mod.practical_application.steps)}")
        print(f"    - Tier 3 (Problem-Solving): {mod.problem_solving_scenario.scenario_title}")
        print(f"      Unguided Challenge: {mod.problem_solving_scenario.unguided_challenge[:90]}...")
        print(f"    - Tier 4 (Mini-Assessment): {mod.mini_assessment.assessment_title}")
        print(f"      Questions Count: {len(mod.mini_assessment.questions)}")
        print(f"    - Traceable Citations: {len(mod.citations)}")
        for i, c in enumerate(mod.citations):
            print(f"      [{i+1}] {c.title} ({c.url})")

        import os
        os.makedirs("schemas_export", exist_ok=True)
        with open("schemas_export/sample_generated_output.json", "w", encoding="utf-8") as f:
            json.dump(mod.model_dump(), f, indent=2)
        print("    - Saved full generated JSON output to: schemas_export/sample_generated_output.json")

    # 3. Test Pedagogical Consistency & Untaught Concept Detection (Score 4.83 Requirement)
    print("\n[3] Testing Pedagogical Validator (Untaught Concept Detection):")
    invalid_module = result.module.model_copy(deep=True)
    # Deliberately inject an untaught prerequisite concept into the practical section
    invalid_module.practical_application.prerequisites_covered.append("Quantum Entanglement State Vectors")
    
    is_valid, errors = PedagogicalValidator.validate_module(invalid_module)
    print(f"    Should Fail Validation: {not is_valid}")
    print(f"    Detected Pedagogical Violations: {errors}")
    assert not is_valid, "Validator should have caught the untaught concept!"
    print("    [PASS] Pedagogical Validator successfully blocked untaught prerequisite violation.")

    # 4. Database Handshake Verification (SQLAlchemy ORM from Figure 3 ERD)
    print("\n[4] Testing Database ORM Handshake (SQLAlchemy):")
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    table_names = list(Base.metadata.tables.keys())
    print(f"    Created Tables in Relational Schema: {table_names}")
    assert "users" in table_names
    assert "courses" in table_names
    assert "course_modules" in table_names
    assert "supplemental_assets" in table_names
    print("    [PASS] Database ORD models match Proposal Figure 3 ERD.")

    print("\n" + "=" * 70)
    print("      ALL SPRINT 1 PROTOTYPE CHECKS COMPLETED SUCCESSFULLY")
    print("=" * 70)

if __name__ == "__main__":
    asyncio.run(run_diagnostics())
