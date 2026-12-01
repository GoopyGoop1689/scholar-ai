"""
Scholar.AI v0.8 Frontend Dashboard & API Integration Test Suite
Verifies static asset mounting, HTML dashboard serving, /api/status, /api/models,
/api/evaluation-summary, Community Library seeding, and /api/validate Manual Override checks.
"""
from fastapi.testclient import TestClient
from app.main import app
from app.core.acm_ieee_resources import get_curriculum_resource
from app.services.synthesizer import SynthesizerService


def run_v08_frontend_tests():
    print("=" * 78)
    print("  SCHOLAR.AI v0.8.1: FRONTEND DASHBOARD, CUSTOM TOPICS & JSON REPAIR SUITE")
    print("=" * 78)

    with TestClient(app) as client:
        # 1. Verify HTML Dashboard at GET /
        res_root = client.get("/")
        assert res_root.status_code == 200, f"GET / failed: {res_root.status_code}"
        assert "Scholar.AI" in res_root.text and "Curriculum Studio" in res_root.text
        print("  [PASS] GET / serves frontend/index.html Educator Dashboard (200 OK)")

        # 2. Verify Static CSS & JS Assets
        res_css = client.get("/static/styles.css")
        res_js = client.get("/static/app.js")
        assert res_css.status_code == 200 and res_js.status_code == 200
        print("  [PASS] GET /static/styles.css and /static/app.js served (200 OK)")

        # 3. Verify /api/status
        res_status = client.get("/api/status")
        assert res_status.status_code == 200
        status_data = res_status.json()
        assert status_data["providers_configured"]["gemini"] is True
        assert status_data["providers_configured"]["groq"] is True
        assert status_data["providers_configured"]["openrouter"] is True
        print("  [PASS] GET /api/status reports Gemini, Groq, and OpenRouter active")

        # 4. Verify /api/models
        res_models = client.get("/api/models")
        assert res_models.status_code == 200
        models_data = res_models.json()
        assert len(models_data["models"]) == 6
        assert len(models_data["acm_presets"]) == 2
        print("  [PASS] GET /api/models returns 6 live AI models & 2 ACM/IEEE CS2023 presets")

        # 5. Verify /api/evaluation-summary
        res_eval = client.get("/api/evaluation-summary")
        assert res_eval.status_code == 200
        eval_data = res_eval.json()
        assert len(eval_data["prompt_evolution"]) == 3
        assert len(eval_data["model_benchmarks"]) == 6
        print("  [PASS] GET /api/evaluation-summary returns 3 prompt stages & 6 AI model benchmarks")

        # 6. Verify Community Library Seeding & Manual Override Validation
        res_lib = client.get("/api/courses/?published_only=true")
        assert res_lib.status_code == 200
        lib_courses = res_lib.json()
        assert len(lib_courses) >= 1
        print(f"  [PASS] GET /api/courses/?published_only=true returns {len(lib_courses)} published course(s)")

        sample_mod = eval_data["model_benchmarks"][0]["original_generated_module"]
        res_val_ok = client.post("/api/validate", json=sample_mod)
        assert res_val_ok.status_code == 200 and res_val_ok.json()["is_valid"] is True
        print("  [PASS] POST /api/validate verifies valid Educator Manual Override payload")

        # 8. Verify Dynamic Custom Topic ACM/IEEE CS2023 Mapping
        for custom_topic, expected_prefix in [
            ("Transformer Neural Networks & Deep Learning", "CS2023-AI"),
            ("SQL Relational Databases & B-Tree Indexing", "CS2023-DM"),
            ("Cybersecurity Zero-Trust Authentication & TLS", "CS2023-SEC"),
            ("Distributed Systems & Cloud Microservices", "CS2023-NC"),
            ("Autonomous Drone PID Flight Control", "CS2023-SPD"),
            ("React Frontend State Management", "CS2023-SDF"),
        ]:
            resource = get_curriculum_resource(custom_topic)
            assert resource["ku_code"].startswith(expected_prefix), (
                f"Expected {expected_prefix} for '{custom_topic}', got {resource['ku_code']}"
            )
            assert len(resource["course_outline_weeks"]) == 5
            assert custom_topic in resource["course_outline_weeks"][0]
        print("  [PASS] Dynamic Custom Topic Engine maps any topic to tailored 5-unit CS2023 outline")

        # 9. Verify OpenRouter 550B JSON Syntax Auto-Repair (_repair_and_parse_json)
        broken_550b_json = (
            "<think>Internal reasoning steps...</think>\n"
            "{\n"
            '  "module_title": "Mastering Autonomous Drone PID Control",\n'
            '  "sequence_order": 1\n'
            '  "target_complexity": "Intermediate",\n'
            '  "code_sample": "def compute_pid(err):\n    return Kp * err",\n'
            '  "tags": ["robotics", "pid",]\n'
            "}"
        )
        repaired_obj, had_fluff = SynthesizerService._repair_and_parse_json(broken_550b_json)
        assert repaired_obj["module_title"] == "Mastering Autonomous Drone PID Control"
        assert repaired_obj["target_complexity"] == "Intermediate"
        assert "return Kp * err" in repaired_obj["code_sample"]
        assert repaired_obj["tags"] == ["robotics", "pid"]
        print("  [PASS] _repair_and_parse_json auto-repairs missing commas, unescaped newlines & trailing commas")

    print("\n" + "=" * 78)
    print("  ALL 9/9 v0.8.1 FRONTEND, CUSTOM TOPIC & JSON AUTO-REPAIR TESTS PASSED!")
    print("=" * 78)


if __name__ == "__main__":
    run_v08_frontend_tests()
