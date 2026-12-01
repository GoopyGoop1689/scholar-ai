import asyncio
from fastapi.testclient import TestClient
from app.main import app
from app.core.database import init_db
from app.schemas.curriculum import GenerationRequest
from app.services.pipeline import CourseGenerationPipeline

def run_database_persistence_test():
    print("=" * 70)
    print("      SCHOLAR.AI: DATABASE PERSISTENCE & CRUD VERIFICATION")
    print("=" * 70)

    # 1. Initialize database and seed user
    print("\n[1] Initializing SQLite database schema and seed educator user...")
    init_db()
    client = TestClient(app)

    # Health check
    res = client.get("/health")
    assert res.status_code == 200, f"Health check failed: {res.text}"
    print("    [PASS] Database & FastAPI health check online.")

    # 2. Generate a module using the pipeline
    print("\n[2] Generating 4-Tier Module for 'Autonomous Drone Path Planning'...")
    pipeline = CourseGenerationPipeline()
    req = GenerationRequest(
        topic="Autonomous Drone Path Planning using A* and Dijkstra Algorithms",
        target_complexity="Intermediate"
    )
    gen_result = asyncio.run(pipeline.execute(req))
    assert gen_result.success, "Generation pipeline failed"
    module = gen_result.module
    print(f"    Generated Module: '{module.module_title}' with {len(module.citations)} citations.")

    # 3. Persist Course to Database via API
    print("\n[3] Testing POST /api/courses/ (Persisting Course & Module)...")
    course_payload = {
        "course_title": "Autonomous Drone Engineering Workshop",
        "target_complexity": "Intermediate",
        "user_id": 1,
        "modules": [module.model_dump()]
    }
    create_res = client.post("/api/courses/", json=course_payload)
    assert create_res.status_code == 201, f"Failed to create course: {create_res.text}"
    course_data = create_res.json()
    course_id = course_data["course_id"]
    module_id = course_data["modules"][0]["module_id"]
    print(f"    [PASS] Course created with ID: {course_id}, Module ID: {module_id}")
    print(f"    Initial sequence_order: {course_data['modules'][0]['sequence_order']}")

    # 4. Search & List Courses (< 1.0s target)
    print("\n[4] Testing GET /api/courses/ with search query...")
    search_res = client.get("/api/courses/?search=Drone")
    assert search_res.status_code == 200
    results = search_res.json()
    assert len(results) >= 1
    print(f"    [PASS] Search returned {len(results)} course(s). First match: '{results[0]['course_title']}'")

    # 5. Publish to Community Library
    print("\n[5] Testing PUT /api/courses/{id}/publish (Community Library Toggle)...")
    pub_res = client.put(f"/api/courses/{course_id}/publish")
    assert pub_res.status_code == 200
    assert pub_res.json()["is_published"] is True
    print("    [PASS] Course successfully published to shared Community Library.")

    # Verify Community Library filter
    lib_res = client.get("/api/courses/?published_only=true")
    assert lib_res.status_code == 200
    lib_courses = lib_res.json()
    assert any(c["course_id"] == course_id for c in lib_courses)
    print(f"    [PASS] Community Library query verified. Total published courses: {len(lib_courses)}")

    # 6. Test Module Reordering (Drag-and-Drop Positional Indexing)
    print("\n[6] Testing PUT /api/courses/{id}/reorder (Positional Sequence Ordering)...")
    reorder_payload = {
        "reorder_list": [
            {"module_id": module_id, "new_sequence_order": 5}
        ]
    }
    reorder_res = client.put(f"/api/courses/{course_id}/reorder", json=reorder_payload)
    assert reorder_res.status_code == 200
    # Fetch course detail to verify sequence_order updated
    detail_res = client.get(f"/api/courses/{course_id}")
    assert detail_res.status_code == 200
    updated_seq = detail_res.json()["modules"][0]["sequence_order"]
    assert updated_seq == 5, f"Expected sequence 5, got {updated_seq}"
    print(f"    [PASS] Module sequence_order successfully updated to {updated_seq} for drag-and-drop.")

    # 7. Test Manual Educator Override (Score 4.50 requirement)
    print("\n[7] Testing PUT /api/courses/{id}/modules/{module_id} (Manual Override)...")
    override_payload = {
        "module_title": "Autonomous Drone Path Planning (Educator Custom Revision)",
        "problem_solving_scenario": {
            "scenario_title": "Field Challenge: Wind Shear Obstacle Avoidance",
            "background_context": "High-altitude wind shears force drone sensor recalibration during trajectory execution.",
            "unguided_challenge": "Design a dynamic weight adjustment algorithm for the A* heuristic under unpredictable drift.",
            "hints": ["Incorporate Euclidean drift vectors into the cost function."],
            "evaluation_criteria": ["Trajectory avoids obstacles without depleting battery reserves."]
        }
    }
    override_res = client.put(f"/api/courses/{course_id}/modules/{module_id}", json=override_payload)
    assert override_res.status_code == 200, f"Override failed: {override_res.text}"
    override_data = override_res.json()
    assert override_data["module_title"] == override_payload["module_title"]
    assert override_data["problem_solving_scenario"]["scenario_title"] == "Field Challenge: Wind Shear Obstacle Avoidance"
    print(f"    [PASS] Manual educator override saved and verified: '{override_data['module_title']}'")

    print("\n" + "=" * 70)
    print("      ALL DATABASE PERSISTENCE & CRUD CHECKS PASSED (100%)")
    print("=" * 70)

if __name__ == "__main__":
    run_database_persistence_test()
