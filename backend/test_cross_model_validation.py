"""
Scholar.AI v0.6 Verification Suite:
Tests the Hybrid Two-Stage Validation Engine (Stage 3A Deterministic Parser + Stage 3B Cross-Model
AI Peer Auditor) and the Automatic Free-Model Failover Chain.
"""
import asyncio
from copy import deepcopy
from app.schemas.curriculum import GenerationRequest
from app.services.pipeline import CourseGenerationPipeline
from app.services.validator import PedagogicalValidator


async def run_v06_verification():
    print("=" * 80)
    print("  SCHOLAR.AI v0.6: CROSS-MODEL AI PEER VALIDATOR & AUTO-FAILOVER TEST SUITE")
    print("=" * 80)

    pipeline = CourseGenerationPipeline(max_retries=2)

    # 1. Test Live Multi-AI Generation + Cross-Model Peer Validation
    print("\n[Test 1/3] Executing Multi-AI Pipeline (Synthesizer AI -> Distinct Peer Auditor AI)...")
    req = GenerationRequest(
        topic="Object-Oriented Programming (OOP) in Python: Classes, Encapsulation, Inheritance, and Polymorphism",
        target_complexity="Foundational",
        provider="gemini",
        model="gemini-3-flash-preview"
    )
    res = await pipeline.execute(req)
    assert res.success, f"Expected pipeline success, got errors: {res.validation_messages}"
    assert res.peer_validation_report is not None, "Expected PeerValidationReport to be populated"
    assert res.model_used != res.validator_model_used, (
        f"Expected distinct models for Synthesizer ({res.model_used}) and Peer Auditor ({res.validator_model_used})"
    )
    print(f"  [PASS] Primary Synthesizer Model : {res.model_used} ({res.provider_used})")
    print(f"  [PASS] Secondary Peer Auditor AI : {res.validator_model_used} ({res.peer_validation_report.auditor_provider})")
    print(f"  [PASS] Peer Audit Confidence     : {res.peer_validation_report.confidence_score}/5.0")
    print(f"  [PASS] Peer Audit Notes          : {res.peer_validation_report.critique_notes}")

    # 2. Test Peer AI Auditor Catching Deliberate Factual & Prerequisite Errors
    print("\n[Test 2/3] Testing Peer AI Auditor on Deliberately Corrupted Quiz Answer & Untaught Concept...")
    corrupted_module = deepcopy(res.module)
    # Inject untaught advanced concept into Practical
    corrupted_module.practical_application.prerequisites_covered.append(
        "Asynchronous Metaclass Descriptor Bytecode Injection"
    )
    # Inject factually false quiz answer key into Question 1
    if corrupted_module.mini_assessment.questions:
        q1 = corrupted_module.mini_assessment.questions[0]
        q1.prompt = "What is the primary purpose of the __init__ method in a Python class?"
        if q1.options and len(q1.options) >= 2:
            q1.options[0].key = "A"
            q1.options[0].text = "It initializes a newly created object's instance attributes."
            q1.options[1].key = "B"
            q1.options[1].text = "It permanently deletes the class definition from the hard drive."
            q1.correct_answer = "B"
            q1.explanation = "Option B is correct because __init__ formats the hard drive."

    is_valid, errors, bad_report = await PedagogicalValidator.cross_validate_with_peer_ai(
        module=corrupted_module,
        synthesizer_model="gemini-3-flash-preview"
    )
    assert not is_valid, "Expected corrupted module to fail validation!"
    assert not bad_report.factual_and_quiz_accuracy_passed or not bad_report.prerequisite_consistency_passed, (
        "Expected Peer AI Auditor to flag factual/quiz accuracy or prerequisite mismatch!"
    )
    print(f"  [PASS] Corrupted Module Correctly Rejected (is_valid={is_valid})")
    print(f"  [PASS] Peer Auditor Flags: prerequisite_ok={bad_report.prerequisite_consistency_passed}, "
          f"factual_quiz_ok={bad_report.factual_and_quiz_accuracy_passed}")
    for err in errors:
        print(f"         -> {err}")

    # 3. Test Automatic Failover when a Model ID Expires / Deprecates
    print("\n[Test 3/3] Simulating Expired/Deprecated Primary Model ('gemini-1.5-flash-expired-legacy')...")
    expired_req = GenerationRequest(
        topic="Object-Oriented Programming (OOP) in Python: Classes, Encapsulation, Inheritance, and Polymorphism",
        target_complexity="Foundational",
        provider="gemini",
        model="gemini-1.5-flash-expired-legacy"
    )
    failover_res = await pipeline.execute(expired_req)
    assert failover_res.success, "Expected automatic failover to succeed!"
    assert "Auto-Failover" in failover_res.provider_used, (
        f"Expected Auto-Failover in provider_used, got: {failover_res.provider_used}"
    )
    print(f"  [PASS] Expired Model Automatically Failed Over To: {failover_res.model_used} ({failover_res.provider_used})")
    print(f"  [PASS] Cross-Validated By Peer Auditor          : {failover_res.validator_model_used}")

    print("\n" + "=" * 80)
    print("  ALL 3/3 v0.6 MULTI-AI VALIDATION & FAILOVER TESTS PASSED (100%)!")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(run_v06_verification())
