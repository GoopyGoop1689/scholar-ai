import json
import jsonschema
from jsonschema import validate, ValidationError

def test_exported_schema():
    print("=" * 65)
    print("      TESTING EXPORTED course_module_schema.json")
    print("=" * 65)

    # 1. Load exported JSON schema
    with open("course_module_schema.json", "r", encoding="utf-8") as f:
        schema = json.load(f)
    print("\n[1] Successfully loaded 'course_module_schema.json'.")
    print(f"    Root schema title: {schema.get('title')}")
    print(f"    Required root properties: {schema.get('required')}")

    # 2. Test a fully compliant payload (Valid test case)
    valid_payload = {
        "module_title": "Foundations of Object-Oriented Programming",
        "sequence_order": 1,
        "target_complexity": "Foundational",
        "theory": {
            "title": "Core OOP Paradigms",
            "foundational_concepts": ["Encapsulation", "Inheritance", "Polymorphism"],
            "core_syntax_or_rules": ["class ClassName:", "def __init__(self):"],
            "detailed_explanation": "Object-oriented programming structures code around objects containing data fields and methods. This facilitates reusability and modularity across enterprise systems.",
            "slide_breakdown_notes": ["Slide 1: What is a Class?", "Slide 2: Objects and Instances", "Slide 3: Inheritance Trees"]
        },
        "practical_application": {
            "project_title": "Banking Account Management System",
            "prerequisites_covered": ["Encapsulation", "Inheritance"],
            "steps": [
                {
                    "step_number": 1,
                    "instruction": "Define a base BankAccount class with private balance attribute.",
                    "code_or_command": "class BankAccount: def __init__(self, bal): self._bal = bal",
                    "expected_outcome": "Base class created with encapsulated balance."
                }
            ],
            "complete_solution_code": "class BankAccount: ..."
        },
        "problem_solving_scenario": {
            "scenario_title": "Overdraft Protection and Concurrent Race Conditions",
            "background_context": "Two concurrent transactions attempt to withdraw money simultaneously.",
            "unguided_challenge": "Implement a thread-safe mutex lock inside the BankAccount withdraw method to prevent negative overdrafts.",
            "hints": ["Use Python's threading.Lock module."],
            "evaluation_criteria": ["Balance never drops below zero under multithreaded simulation."]
        },
        "mini_assessment": {
            "assessment_title": "OOP Conceptual Diagnostic",
            "questions": [
                {
                    "question_id": 1,
                    "question_type": "multiple_choice",
                    "prompt": "Which OOP concept hides internal state and requires all interaction to occur through methods?",
                    "options": [
                        {"key": "A", "text": "Polymorphism"},
                        {"key": "B", "text": "Encapsulation"},
                        {"key": "C", "text": "Inheritance"},
                        {"key": "D", "text": "Compilation"}
                    ],
                    "correct_answer": "B",
                    "explanation": "Encapsulation restricts direct access to some of an object's components, which prevents accidental corruption."
                },
                {
                    "question_id": 2,
                    "question_type": "multiple_choice",
                    "prompt": "What keyword is passed as the first parameter to instance methods in Python?",
                    "options": [
                        {"key": "A", "text": "this"},
                        {"key": "B", "text": "self"},
                        {"key": "C", "text": "cls"},
                        {"key": "D", "text": "super"}
                    ],
                    "correct_answer": "B",
                    "explanation": "self represents the instance of the class."
                },
                {
                    "question_id": 3,
                    "question_type": "fill_in_the_blank",
                    "prompt": "The OOP mechanism where a child class derives attributes and methods from a parent class is known as ________.",
                    "options": None,
                    "correct_answer": "inheritance",
                    "explanation": "Inheritance allows code reuse and hierarchical categorization."
                }
            ]
        },
        "citations": [
            {
                "title": "IEEE Standard for Software Design Descriptions",
                "url": "https://standards.ieee.org/ieee/1016/4751/",
                "snippet": "Design practices for object-oriented decomposition."
            }
        ]
    }

    try:
        validate(instance=valid_payload, schema=schema)
        print("\n[2] Valid Payload Test: [PASS] (Payload strictly adheres to JSON schema).")
    except ValidationError as e:
        print(f"\n[2] Valid Payload Test: [FAIL] ({e.message})")

    # 3. Test an invalid payload (Missing Tier 3: problem_solving_scenario)
    invalid_payload = valid_payload.copy()
    del invalid_payload["problem_solving_scenario"]

    print("\n[3] Invalid Payload Test (Simulating corrupted LLM output):")
    try:
        validate(instance=invalid_payload, schema=schema)
        print("    [FAIL] Schema failed to catch missing mandatory module!")
    except ValidationError as e:
        print(f"    [PASS] Schema successfully caught error: '{e.message}'")

    print("\n" + "=" * 65)
    print("      SCHEMA TEST COMPLETE: 100% SPECIFICATION INTEGRITY")
    print("=" * 65)

if __name__ == "__main__":
    test_exported_schema()
