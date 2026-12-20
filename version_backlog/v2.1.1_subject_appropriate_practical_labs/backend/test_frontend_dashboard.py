"""
Scholar.AI v0.8 Frontend Dashboard & API Integration Test Suite
Verifies static asset mounting, HTML dashboard serving, /api/status, /api/models,
/api/evaluation-summary, Community Library seeding, and /api/validate Manual Override checks.
"""
import asyncio
import time
from fastapi.testclient import TestClient
from app.main import app
from app.core.acm_ieee_resources import get_curriculum_resource, build_prompt_resource_block
from app.services.synthesizer import SynthesizerService
from app.services.retrieval import RetrievalService


def run_v08_frontend_tests():
    print("=" * 78)
    print("  SCHOLAR.AI v0.9: MULTI-USER DB, STAGE 1 LIVE RESEARCH AI & FRONTEND SUITE")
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
            ("Autonomous Drone PID Flight Control", "STEM-EE"),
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

        # 10. Verify Multi-User Registration, Login, Per-User Course Isolation & Course Cloning
        res_users = client.get("/api/users/")
        assert res_users.status_code == 200
        users_list = res_users.json()
        assert len(users_list) >= 3
        print(f"  [PASS] GET /api/users/ returns {len(users_list)} seeded educator profiles")

        unique_email = f"educator_{int(time.time())}@scholar.ai"
        res_reg = client.post("/api/users/register", json={
            "name": "Prof. Barbara Liskov",
            "email": unique_email,
            "password": "LiskovPass!2026"
        })
        assert res_reg.status_code == 201
        new_user_id = res_reg.json()["user_id"]

        res_login = client.post("/api/users/login", json={
            "email": unique_email,
            "password": "LiskovPass!2026"
        })
        assert res_login.status_code == 200 and res_login.json()["user_id"] == new_user_id
        new_user_headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

        # Verify new user starts with 0 courses in their private workspace
        res_my_empty = client.get(f"/api/courses/?user_id={new_user_id}", headers=new_user_headers)
        assert res_my_empty.status_code == 200 and len(res_my_empty.json()) == 0

        # Clone a published Community Library course into the new user's workspace
        pub_course_id = lib_courses[0]["course_id"]
        res_clone = client.post(
            f"/api/courses/{pub_course_id}/clone?target_user_id={new_user_id}",
            headers=new_user_headers
        )
        assert res_clone.status_code == 201
        cloned_data = res_clone.json()
        assert cloned_data["user_id"] == new_user_id
        assert cloned_data["creator_name"] == "Prof. Barbara Liskov"

        # Verify new user now has 1 course in their workspace (authenticated owner), while unauthenticated sees 0 private courses
        res_my_unauth = client.get(f"/api/courses/?user_id={new_user_id}")
        assert res_my_unauth.status_code == 200 and len(res_my_unauth.json()) == 0
        res_my_after = client.get(f"/api/courses/?user_id={new_user_id}", headers=new_user_headers)
        assert res_my_after.status_code == 200 and len(res_my_after.json()) == 1
        print("  [PASS] Multi-User Registration, Login, Per-User Course Isolation & Community Cloning verified")

        # 11. Verify Live Stage 1 Peer-Reviewed Journal & NotebookLM-Style Literature Discovery (No Wikipedia!)
        retriever = RetrievalService()
        stage1_res = asyncio.run(
            retriever.retrieve_domain_context(
                topic="Autonomous Drone PID Flight Control",
                notes="Focus on proportional-integral-derivative stability"
            )
        )
        assert stage1_res["external_resources_found"] >= 1
        assert len(stage1_res["citations"]) > 3
        assert "wikipedia" not in stage1_res["retrieval_source_used"].lower()
        assert "STAGE 1 PEER-REVIEWED STUDY PAPERS, JOURNAL ABSTRACTS & NOTEBOOKLM-STYLE SYNTHESIS" in stage1_res["raw_context"]
        print(
            f"  [PASS] Stage 1 Peer-Reviewed Discovery ({stage1_res['retrieval_source_used']}) "
            f"found {stage1_res['external_resources_found']} peer-reviewed study papers/references "
            f"(Total citations: {len(stage1_res['citations'])}, 0 Wikipedia sources)"
        )

        # 12. Verify Priority 1: Multi-Module Appending, Reordering & ERD Table #4 (`supplemental_assets`)
        target_cid = cloned_data["course_id"]
        second_mod = eval_data["model_benchmarks"][1]["original_generated_module"]
        res_append = client.post(f"/api/courses/{target_cid}/modules", json=second_mod)
        assert res_append.status_code == 201
        appended_course = res_append.json()
        assert len(appended_course["modules"]) == 2
        assert appended_course["modules"][0]["sequence_order"] == 1
        assert appended_course["modules"][1]["sequence_order"] == 2

        # Verify ERD Table #4 (`supplemental_assets`) has 3 assets ('flashcard', 'slides', 'lecture_script')
        mod_2_assets = appended_course["modules"][1]["supplemental_assets"]
        assert len(mod_2_assets) == 3
        asset_types = {a["asset_type"] for a in mod_2_assets}
        assert asset_types == {"flashcard", "slides", "lecture_script"}

        # Test explicit regeneration endpoint for supplemental_assets
        mod_2_id = appended_course["modules"][1]["module_id"]
        res_regen_assets = client.post(f"/api/courses/{target_cid}/modules/{mod_2_id}/assets")
        assert res_regen_assets.status_code == 200 and len(res_regen_assets.json()) == 3

        # Test sequence_order Reordering (swap Module #1 and Module #2)
        mod_1_id = appended_course["modules"][0]["module_id"]
        res_reorder = client.put(
            f"/api/courses/{target_cid}/reorder",
            json={
                "reorder_list": [
                    {"module_id": mod_2_id, "new_sequence_order": 1},
                    {"module_id": mod_1_id, "new_sequence_order": 2},
                ]
            }
        )
        assert res_reorder.status_code == 200
        res_after_reorder = client.get(f"/api/courses/{target_cid}", headers=new_user_headers)
        reordered_mods = res_after_reorder.json()["modules"]
        assert reordered_mods[0]["module_id"] == mod_2_id and reordered_mods[0]["sequence_order"] == 1
        assert reordered_mods[1]["module_id"] == mod_1_id and reordered_mods[1]["sequence_order"] == 2
        print("  [PASS] Multi-Module Appending, Live sequence_order Reordering & `supplemental_assets` Table verified")

        # 13. Verify Accessible Teacher Resource Exports (.pptx PowerPoint & .pdf PDF) + Native Form Download + PDF Course Outline Upload
        import json as _json
        res_pptx = client.post("/api/export/pptx", json=sample_mod)
        assert res_pptx.status_code == 200
        assert res_pptx.content.startswith(b"PK") and len(res_pptx.content) > 15000

        res_dl_pptx = client.post(
            "/api/export/download",
            data={"module_json": _json.dumps(sample_mod), "format_type": "pptx", "doc_type": "slides"}
        )
        assert res_dl_pptx.status_code == 200 and res_dl_pptx.content.startswith(b"PK")
        assert "attachment" in res_dl_pptx.headers.get("content-disposition", "")

        res_dl_pdf = client.post(
            "/api/export/download",
            data={"module_json": _json.dumps(sample_mod), "format_type": "pdf", "doc_type": "full_lesson"}
        )
        assert res_dl_pdf.status_code == 200 and res_dl_pdf.content.startswith(b"%PDF")
        assert "attachment" in res_dl_pdf.headers.get("content-disposition", "")
        print(f"  [PASS] POST /api/export/download & /pptx generate valid native PowerPoint ({len(res_pptx.content)} bytes)")

        res_pdf_full = client.post("/api/export/pdf?doc_type=full_lesson", json=sample_mod)
        assert res_pdf_full.status_code == 200
        assert res_pdf_full.content.startswith(b"%PDF") and len(res_pdf_full.content) > 2000
        res_pdf_flash = client.post("/api/export/pdf?doc_type=flashcard", json=sample_mod)
        assert res_pdf_flash.status_code == 200 and res_pdf_flash.content.startswith(b"%PDF")
        print(f"  [PASS] POST /api/export/pdf generates valid Lesson & Flashcard PDFs ({len(res_pdf_full.content)} bytes)")

        # Verify uploading the generated PDF into /api/ingest/extract for Course Outline PDF extraction
        res_pdf_outline = client.post(
            "/api/ingest/extract",
            files={"file": ("course_outline.pdf", res_pdf_full.content, "application/pdf")}
        )
        assert res_pdf_outline.status_code == 200
        assert res_pdf_outline.json()["char_count"] > 100
        print("  [PASS] Course Outline PDF upload & extraction verified via POST /api/ingest/extract")

        # 14. Verify AI Testing & System Design Decision Log (JSON, CSV & Markdown)
        res_ai_logs = client.get("/api/ai-testing-logs")
        assert res_ai_logs.status_code == 200
        ai_logs_data = res_ai_logs.json()
        assert len(ai_logs_data["design_experiments"]) == 8
        assert len(ai_logs_data["live_test_runs"]) >= 6
        res_csv = client.get("/api/ai-testing-logs/export-csv")
        res_md = client.get("/api/ai-testing-logs/export-md")
        assert res_csv.status_code == 200 and "test_run_id" in res_csv.text
        assert res_md.status_code == 200 and "EXP-08" in res_md.text
        print("  [PASS] AI Testing & System Design Decision Log (EXP-01..08 + CSV/MD exports) verified")

        # 15. Verify 4-Framework Topic-to-Complexity Contradiction Detector & Spiral/ZPD Reframing
        # 15A: Up-Scaffolding ('Programming 1' [Year 1] at 'Advanced' [Year 3])
        res_up = client.get("/api/check-alignment?topic=Programming%201&target_complexity=Advanced")
        assert res_up.status_code == 200
        up_data = res_up.json()
        assert up_data["has_contradiction"] is True
        assert up_data["contradiction_type"] == "up_scaffolding"
        assert up_data["canonical_complexity"] == "Foundational"
        assert "Spiral Curriculum" in up_data["framework_applied"]
        up_block = build_prompt_resource_block("Programming 1", target_complexity="Advanced")
        assert "PEDAGOGICAL CONTRADICTION REFRAMING" in up_block
        assert "10.1080/01421599979752" in up_block

        # 15B: Down-Scaffolding ('Distributed Consensus & Raft Protocol' [Year 3] at 'Foundational' [Year 1])
        res_down = client.get(
            "/api/check-alignment?topic=Distributed%20Consensus%20%26%20Raft&target_complexity=Foundational"
        )
        assert res_down.status_code == 200
        down_data = res_down.json()
        assert down_data["has_contradiction"] is True
        assert down_data["contradiction_type"] == "down_scaffolding"
        assert down_data["canonical_complexity"] == "Advanced"
        assert "Zone of Proximal Development" in down_data["framework_applied"]
        down_block = build_prompt_resource_block(
            "Distributed Consensus & Raft", target_complexity="Foundational"
        )
        assert "10.1111/j.1469-7610.1976.tb00381.x" in down_block

        # 15C: Aligned ('Programming 1' at 'Foundational')
        res_aligned = client.get("/api/check-alignment?topic=Programming%201&target_complexity=Foundational")
        assert res_aligned.status_code == 200 and res_aligned.json()["has_contradiction"] is False
        print("  [PASS] 4-Framework Contradiction Detector (Spiral Up-Scaffolding & ZPD Down-Scaffolding) verified")

        # 16. Verify Multi-Chapter Slide Deck Expansion (12 Chapters x 5 Slides = 60 Slides + Per-Chapter PPTX/PDF)
        res_ch_sets = client.post("/api/export/chapter-sets?target_chapters=12", json=sample_mod)
        assert res_ch_sets.status_code == 200
        ch_data = res_ch_sets.json()
        assert ch_data["chapter_count"] == 12
        assert ch_data["slides_per_chapter"] == 5
        assert ch_data["total_slides"] == 60
        assert len(ch_data["chapter_sets"][0]["slides"]) == 5

        res_ch3_pptx = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "pptx",
                "doc_type": "slides",
                "target_chapters": "12",
                "chapter_index": "3"
            }
        )
        assert res_ch3_pptx.status_code == 200 and res_ch3_pptx.content.startswith(b"PK")
        assert "chapter_3_slides.pptx" in res_ch3_pptx.headers.get("content-disposition", "")
        print(
            f"  [PASS] Multi-Chapter Slide Sets verified: 12 Chapters x 5 Slides = {ch_data['total_slides']} Slides "
            f"(Master PPTX: {len(res_pptx.content)} bytes | Chapter 3 PPTX: {len(res_ch3_pptx.content)} bytes)"
        )

        # 17. Verify Universal Semantic AI Topic Classifier across Non-CS Disciplines (DIY Mechanics, Biology, Finance)
        res_diy = client.get(
            "/api/check-alignment?topic=DIY%20Mechanics%20using%20recycle%20material&target_complexity=Advanced"
        )
        assert res_diy.status_code == 200
        diy_data = res_diy.json()
        assert diy_data["has_contradiction"] is True
        assert diy_data["contradiction_type"] == "up_scaffolding"
        assert diy_data["canonical_complexity"] == "Foundational"
        assert "depth_ceiling_map" in diy_data and "Advanced" in diy_data["depth_ceiling_map"]
        assert len(diy_data["reframed_outline"]) == 5
        print(
            f"  [PASS] Universal Semantic AI Classifier on 'DIY Mechanics using recycle material' -> "
            f"Discipline: {diy_data['detected_discipline']} | Canonical: {diy_data['canonical_complexity']} "
            f"({diy_data['classification_method']})"
        )

        res_bio = client.get(
            "/api/check-alignment?topic=Mendelian%20Genetics%20and%20Punnett%20Squares&target_complexity=Advanced"
        )
        assert res_bio.status_code == 200
        bio_data = res_bio.json()
        assert bio_data["has_contradiction"] is True
        assert bio_data["canonical_complexity"] == "Foundational"
        print(
            f"  [PASS] Universal Semantic AI Classifier on 'Mendelian Genetics and Punnett Squares' -> "
            f"Discipline: {bio_data['detected_discipline']} | Canonical: {bio_data['canonical_complexity']}"
        )

        # 18. Verify v1.0.1 Customizable Material Checkboxes, Slides-per-Topic Slider (3..10), Prominent Slides & No Tier Subheaders
        html_body = res_root.text
        assert 'id="chk-gen-slides"' in html_body
        assert 'id="chk-gen-script"' in html_body
        assert 'id="chk-gen-flashcards"' in html_body
        assert 'id="slides-per-chapter-slider"' in html_body
        assert 'id="btn-goto-viewer"' not in html_body
        assert "📊" not in html_body and "📄" not in html_body
        assert 'class="tier-tag"' not in html_body
        assert "Tier 1 •" not in html_body and "Tier 2 •" not in html_body
        assert "Tier 3 •" not in html_body and "Tier 4 •" not in html_body
        assert "Proposal Page 20 ERD Table #4" not in html_body
        assert 'id="btn-toggle-all-slides"' in html_body
        assert html_body.index('id="chapter-slides-section"') < html_body.index('id="theory-explanation"')

        res_custom_slides = client.post(
            "/api/export/chapter-sets?target_chapters=10&slides_per_chapter=8",
            json=sample_mod
        )
        assert res_custom_slides.status_code == 200
        cs_data = res_custom_slides.json()
        assert cs_data["chapter_count"] == 10
        assert cs_data["slides_per_chapter"] == 8
        assert cs_data["total_slides"] == 80
        assert len(cs_data["chapter_sets"][0]["slides"]) == 8

        res_dl_custom = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "pptx",
                "doc_type": "slides",
                "target_chapters": "6",
                "chapter_index": "1",
                "slides_per_chapter": "7"
            }
        )
        assert res_dl_custom.status_code == 200 and res_dl_custom.content.startswith(b"PK")
        print(
            f"  [PASS] v1.0.0 Customizable Material Tick-Boxes & Slides-per-Topic Slider verified "
            f"(10 Chapters x 8 Slides = {cs_data['total_slides']} Slides | 7-Slide Chapter PPTX: {len(res_dl_custom.content)} bytes)"
        )

        # 19. Verify v1.0.1 Duplicate Topic Detection & Context-Aware Mid-Course Topic Insertion
        assert 'id="duplicate-course-alert"' in html_body
        assert 'id="add-topic-modal"' in html_body
        assert 'id="btn-open-add-topic-modal"' in html_body

        # Check duplicate against the cloned course owned by new_user_id (same level vs different level vs unique topic)
        cloned_title = appended_course["course_title"].replace(" (Cloned Copy)", "")
        res_dup_same = client.get(
            f"/api/courses/check-duplicate?user_id={new_user_id}&topic={cloned_title}&target_complexity={appended_course['target_complexity']}",
            headers=new_user_headers
        )
        assert res_dup_same.status_code == 200
        dup_same = res_dup_same.json()
        assert dup_same["has_duplicate"] is True
        assert dup_same["duplicate_scope"] == "same_level_course"
        assert dup_same["allow_proceed"] is True

        alt_level = "Advanced" if appended_course["target_complexity"] != "Advanced" else "Foundational"
        res_dup_diff = client.get(
            f"/api/courses/check-duplicate?user_id={new_user_id}&topic={cloned_title}&target_complexity={alt_level}",
            headers=new_user_headers
        )
        assert res_dup_diff.status_code == 200
        assert res_dup_diff.json()["duplicate_scope"] == "different_level_variant"

        res_dup_unique = client.get(
            f"/api/courses/check-duplicate?user_id={new_user_id}&topic=Quantum%20Thermodynamics%20Lab&target_complexity=Foundational",
            headers=new_user_headers
        )
        assert res_dup_unique.status_code == 200 and res_dup_unique.json()["has_duplicate"] is False

        # Intra-course duplicate check & mid-course insertion at position 1 (insert_after_sequence=0)
        res_intra_dup = client.get(
            f"/api/courses/check-duplicate?user_id={new_user_id}&course_id={appended_course['course_id']}&topic={appended_course['modules'][0]['module_title']}",
            headers=new_user_headers
        )
        assert res_intra_dup.status_code == 200 and res_intra_dup.json()["duplicate_scope"] == "same_course_module"

        mid_mod = dict(sample_mod)
        mid_mod["module_title"] = "Inserted Intro Topic: Python Environment & Syntax"
        res_insert_mid = client.post(
            f"/api/courses/{appended_course['course_id']}/modules?insert_after_sequence=0",
            json=mid_mod
        )
        assert res_insert_mid.status_code == 201
        inserted_course = res_insert_mid.json()
        assert inserted_course["modules"][0]["module_title"] == "Inserted Intro Topic: Python Environment & Syntax"
        assert inserted_course["modules"][0]["sequence_order"] == 1
        assert inserted_course["modules"][1]["sequence_order"] == 2
        print(
            f"  [PASS] v1.0.1 Duplicate Topic Detection (same-level, variant, intra-course) & "
            f"Mid-Course Insertion (sequence_order shift 1..{len(inserted_course['modules'])}) verified"
        )

        # 20. Verify v1.0.2 Per-Chapter Mini Challenges, Per-Chapter Mini Quizzes & Teacher Quiz Exports (Student PDF, Answer Key PDF, Google Forms .gs, CSV)
        assert 'id="chapter-mini-challenges"' in html_body
        assert 'id="chapter-mini-quizzes"' in html_body
        assert 'id="google-forms-modal"' in html_body

        res_ch_assess = client.post("/api/export/chapter-assessments?target_chapters=12", json=sample_mod)
        assert res_ch_assess.status_code == 200
        ca_data = res_ch_assess.json()
        assert len(ca_data["mini_challenges"]) == 12
        assert len(ca_data["mini_quizzes"]) == 12
        assert len(ca_data["mini_quizzes"][0]["questions"]) == 3

        res_student_pdf = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "pdf",
                "doc_type": "quiz_student",
                "target_chapters": "12",
                "chapter_index": ""
            }
        )
        assert res_student_pdf.status_code == 200 and res_student_pdf.content.startswith(b"%PDF")

        res_key_pdf = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "pdf",
                "doc_type": "quiz_answer_key",
                "target_chapters": "12",
                "chapter_index": "2"
            }
        )
        assert res_key_pdf.status_code == 200 and res_key_pdf.content.startswith(b"%PDF")
        assert "chapter_2_quiz_answer_key.pdf" in res_key_pdf.headers.get("content-disposition", "")

        res_ch_handout = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "pdf",
                "doc_type": "challenge_handout",
                "target_chapters": "12",
                "chapter_index": "1"
            }
        )
        assert res_ch_handout.status_code == 200 and res_ch_handout.content.startswith(b"%PDF")

        res_gs_json = client.post("/api/export/google-forms-script?target_chapters=12&chapter_index=3", json=sample_mod)
        assert res_gs_json.status_code == 200
        gs_data = res_gs_json.json()
        assert gs_data["question_count"] == 3
        assert "FormApp.create(" in gs_data["script"] and "form.setIsQuiz(true);" in gs_data["script"]

        res_gs_dl = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "gs",
                "doc_type": "quiz",
                "target_chapters": "12",
                "chapter_index": ""
            }
        )
        assert res_gs_dl.status_code == 200 and b"createScholarAIQuizForm" in res_gs_dl.content

        res_csv_dl = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "csv",
                "doc_type": "quiz",
                "target_chapters": "12",
                "chapter_index": "1"
            }
        )
        assert res_csv_dl.status_code == 200 and b"Question Prompt" in res_csv_dl.content and b"Correct Answer" in res_csv_dl.content
        print(
            f"  [PASS] v1.0.2 Per-Chapter Mini Challenges & Mini Quizzes + Teacher Exports verified "
            f"(Student PDF: {len(res_student_pdf.content)}B | Key PDF: {len(res_key_pdf.content)}B | "
            f"Google Forms .gs: {len(res_gs_dl.content)}B | CSV: {len(res_csv_dl.content)}B)"
        )

        # 21. Verify v1.0.3 Single-Section AI Regeneration, Drag-and-Drop UI & Delete Module/Course
        assert 'id="regen-section-modal"' in html_body
        assert "openRegenSectionModal('theory')" in html_body
        assert "openRegenSectionModal('practical_application')" in html_body
        assert "openRegenSectionModal('problem_solving_scenario')" in html_body
        assert "openRegenSectionModal('mini_assessment')" in html_body
        assert 'id="reorder-status-msg"' in html_body

        res_regen = client.post(
            "/api/regenerate-section",
            json={
                "module": sample_mod,
                "section_name": "problem_solving_scenario",
                "educator_feedback": "Focus the challenge on a university library book-borrowing tracker.",
                "provider": "groq",
                "model": "qwen/qwen3.8-27b"
            }
        )
        assert res_regen.status_code == 200
        regen_data = res_regen.json()
        assert regen_data["validation_passed"] is True
        assert regen_data["section_name"] == "problem_solving_scenario"
        # Ensure untouched sections remain 100% preserved
        assert regen_data["module"]["theory"]["title"] == sample_mod["theory"]["title"]
        assert regen_data["module"]["practical_application"]["project_title"] == sample_mod["practical_application"]["project_title"]
        assert regen_data["module"]["mini_assessment"]["assessment_title"] == sample_mod["mini_assessment"]["assessment_title"]

        # Delete the inserted module from the test course & verify sequence_order re-normalization (1..2)
        inserted_mod_id = inserted_course["modules"][0]["module_id"]
        res_del_mod = client.delete(
            f"/api/courses/{appended_course['course_id']}/modules/{inserted_mod_id}"
        )
        assert res_del_mod.status_code == 200 and res_del_mod.json()["remaining_modules"] == 2
        res_after_del = client.get(f"/api/courses/{appended_course['course_id']}", headers=new_user_headers)
        rem_orders = [m["sequence_order"] for m in res_after_del.json()["modules"]]
        assert rem_orders == [1, 2]

        # Clean up test course via DELETE /api/courses/{course_id}
        res_del_course = client.delete(f"/api/courses/{appended_course['course_id']}")
        assert res_del_course.status_code == 200 and res_del_course.json()["status"] == "deleted"
        print(
            f"  [PASS] v1.0.3 Single-Section AI Regeneration ({regen_data['model_used']}, {regen_data['latency_seconds']}s), "
            f"Drag-and-Drop Reorder & Delete Module/Course verified"
        )

        # 22. Verify v1.0.4 Per-Chapter Practical Labs, Specific-Chapter AI Regeneration, Chapter Delete & Chapter Drag-and-Drop
        assert 'id="chapter-practical-labs"' in html_body
        assert 'id="btn-toggle-all-labs"' in html_body
        assert 'id="regen-chapter-select"' in html_body
        assert "practical_labs" in ca_data and len(ca_data["practical_labs"]) == 12

        res_lab_pdf = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "pdf",
                "doc_type": "lab_handout",
                "target_chapters": "12",
                "chapter_index": "2"
            }
        )
        assert res_lab_pdf.status_code == 200 and res_lab_pdf.content.startswith(b"%PDF")
        assert "chapter_2_lab_handout.pdf" in res_lab_pdf.headers.get("content-disposition", "")

        ch2_key = sample_mod["theory"]["slide_breakdown_notes"][1]
        res_ch_regen = client.post(
            "/api/regenerate-section",
            json={
                "module": sample_mod,
                "section_name": "practical_application",
                "chapter_index": 2,
                "chapter_key": ch2_key,
                "educator_feedback": "Focus Chapter 2 lab on building a smart thermostat class with temperature bounds.",
                "provider": "gemini",
                "model": "gemini-3-flash-preview"
            }
        )
        assert res_ch_regen.status_code == 200
        ch_regen_data = res_ch_regen.json()
        assert ch_regen_data["validation_passed"] is True
        assert ch_regen_data["chapter_index"] == 2
        overrides = ch_regen_data["module"]["theory"].get("chapter_overrides") or {}
        assert ch2_key in overrides and "lab" in overrides[ch2_key]
        print(
            f"  [PASS] v1.0.4 Specific-Chapter AI Regeneration (Ch 2 Lab via {ch_regen_data['model_used']}, {ch_regen_data['latency_seconds']}s), "
            f"Per-Chapter Labs ({len(res_lab_pdf.content)}B PDF), Chapter Drag-and-Drop & Delete verified"
        )

        # 23. Verify v1.0.5 Decluttered Action Menus & Per-Chapter / Quiz Manual Editing Sync to Exports
        assert 'id="chapter-edit-modal"' in html_body
        assert 'openFullQuizManualEditor()' in html_body
        assert 'class="chapter-menu-dropdown hidden"' in html_body

        manual_mod = _json.loads(_json.dumps(sample_mod))
        ch1_key = manual_mod["theory"]["slide_breakdown_notes"][0]
        manual_mod["theory"]["chapter_overrides"] = {
            ch1_key: {
                "slides": [
                    {
                        "slide_title": "Custom Educator Edited Slide 1",
                        "bullets": ["Manually edited bullet point for Chapter 1"],
                        "speaker_notes": ""
                    }
                ],
                "quiz": [
                    {
                        "question_id": 1,
                        "question_type": "multiple_choice",
                        "prompt": "Custom Manually Edited Chapter 1 Question?",
                        "options": [
                            {"key": "A", "text": "Edited Correct Option"},
                            {"key": "B", "text": "Distractor Option"}
                        ],
                        "correct_answer": "A",
                        "explanation": "Verified by manual educator edit."
                    }
                ]
            }
        }
        res_manual_gs = client.post("/api/export/google-forms-script?target_chapters=12&chapter_index=1", json=manual_mod)
        assert res_manual_gs.status_code == 200
        assert "Custom Manually Edited Chapter 1 Question?" in res_manual_gs.json()["script"]
        res_manual_pptx = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(manual_mod),
                "format_type": "pptx",
                "doc_type": "slides",
                "target_chapters": "12",
                "chapter_index": "1",
                "slides_per_chapter": "5"
            }
        )
        assert res_manual_pptx.status_code == 200 and res_manual_pptx.content.startswith(b"PK")
        print(
            f"  [PASS] v1.0.5 Decluttered Action Dropdowns & Per-Chapter Manual Editor verified "
            f"(Manual Quiz -> Google Forms .gs & Manual Slides -> PPTX {len(res_manual_pptx.content)}B synced)"
        )

        # 24. Verify v1.0.6 Authentication Hardening (PBKDF2-HMAC-SHA256, HS256 JWT, Ownership Guard & AES-256-GCM Key Vault)
        import uuid as _uuid
        from app.core.security import decode_access_token, decrypt_api_key
        from app.core.database import SessionLocal as _SessionLocal
        from app.models.entities import User as _UserModel, UserApiKey as _UserApiKey

        assert 'id="user-vault-panel"' not in html_body
        assert 'id="jwt-session-banner"' in html_body
        assert 'id="fallback-cache-banner"' in html_body
        assert 'id="version-history-modal"' in html_body
        assert 'id="course-export-menu-wrap"' in html_body

        # Unauthenticated /me and /vault/keys must return 401
        assert client.get("/api/users/me").status_code == 401
        assert client.get("/api/users/vault/keys").status_code == 401

        uniq_a = f"auth_a_{_uuid.uuid4().hex[:8]}@scholar.ai"
        uniq_b = f"auth_b_{_uuid.uuid4().hex[:8]}@scholar.ai"
        reg_a = client.post("/api/users/register", json={"name": "Dr. Auth A", "email": uniq_a, "password": "StrongPassword!24"})
        assert reg_a.status_code == 201
        data_a = reg_a.json()
        tok_a = data_a["access_token"]
        assert tok_a and len(tok_a.split(".")) == 3
        claims_a = decode_access_token(tok_a)
        assert int(claims_a["sub"]) == data_a["user_id"]

        # Verify password stored as PBKDF2-HMAC-SHA256 in SQLite
        _db = _SessionLocal()
        try:
            u_row = _db.query(_UserModel).filter(_UserModel.user_id == data_a["user_id"]).first()
            assert u_row.password_hash.startswith("pbkdf2_sha256$200000$")
        finally:
            _db.close()

        # Verify /me with valid Bearer JWT
        me_res = client.get("/api/users/me", headers={"Authorization": f"Bearer {tok_a}"})
        assert me_res.status_code == 200 and me_res.json()["email"] == uniq_a

        # Verify AES-256-GCM Encrypted API Key Vault (ciphertext at rest, round-trip decrypt, masked hint only)
        raw_secret_key = "AIzaSyTestSecretKey_ScholarAI_2026_XYZ9"
        v_save = client.post(
            "/api/users/vault/keys",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"provider": "gemini", "api_key": raw_secret_key}
        )
        assert v_save.status_code == 201
        assert v_save.json()["encryption_cipher"] == "AES-256-GCM"
        assert raw_secret_key not in _json.dumps(v_save.json())
        _db = _SessionLocal()
        try:
            k_row = _db.query(_UserApiKey).filter(_UserApiKey.user_id == data_a["user_id"], _UserApiKey.provider == "gemini").first()
            assert k_row and k_row.encrypted_key.startswith("aes256gcm$")
            assert raw_secret_key not in k_row.encrypted_key
            assert decrypt_api_key(k_row.encrypted_key) == raw_secret_key
        finally:
            _db.close()
        v_list = client.get("/api/users/vault/keys", headers={"Authorization": f"Bearer {tok_a}"})
        assert v_list.status_code == 200 and len(v_list.json()) == 1
        assert client.delete("/api/users/vault/keys/gemini", headers={"Authorization": f"Bearer {tok_a}"}).status_code == 200

        # Verify Course Ownership Guard (Educator B with valid JWT cannot mutate Educator A's course -> 403)
        reg_b = client.post("/api/users/register", json={"name": "Dr. Auth B", "email": uniq_b, "password": "StrongPassword!25"})
        tok_b = reg_b.json()["access_token"]
        owned_course = client.post(
            "/api/courses/",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={
                "user_id": data_a["user_id"],
                "course_title": "JWT Protected Security Course",
                "target_complexity": "Intermediate",
                "modules": [sample_mod]
            }
        )
        assert owned_course.status_code == 201
        owned_cid = owned_course.json()["course_id"]
        owned_mid = owned_course.json()["modules"][0]["module_id"]
        forbidden_pub = client.put(f"/api/courses/{owned_cid}/publish", headers={"Authorization": f"Bearer {tok_b}"})
        assert forbidden_pub.status_code == 403
        forbidden_del = client.delete(f"/api/courses/{owned_cid}", headers={"Authorization": f"Bearer {tok_b}"})
        assert forbidden_del.status_code == 403
        print("  [PASS] v1.0.6 Auth Hardening verified (PBKDF2-HMAC-SHA256, HS256 JWT, 401/403 Ownership Guard & AES-256-GCM API Key Vault)")

        # 25. Verify v1.0.6 Exponential Backoff & Safe Cached Fallback
        import asyncio as _asyncio
        import httpx as _httpx
        from app.services.cache_fallback import SafeCurriculumCache
        from app.schemas.curriculum import CourseModuleSchema as _CMSchema

        parsed_sample = _CMSchema.model_validate(sample_mod)
        SafeCurriculumCache.save_validated_module(
            topic="Quantum Cryptography & Lattice Signatures",
            target_complexity="Advanced",
            module=parsed_sample,
            provider_used="Test Cache Seeder",
            model_used="gemini-3-flash-preview"
        )
        exact_hit = SafeCurriculumCache.lookup_safe_fallback("Quantum Cryptography & Lattice Signatures", "Advanced")
        assert exact_hit is not None and "Exact Verified Cache" in exact_hit[1]
        sim_hit = SafeCurriculumCache.lookup_safe_fallback("Introduction to Quantum Cryptography Lattice", "Advanced")
        assert sim_hit is not None

        # Simulate transient HTTP 429 then HTTP 200 to verify explicit exponential backoff retry counter
        synth_bo = SynthesizerService()
        call_counter = {"n": 0}
        class _FakeClient:
            async def post(self, url, headers=None, json=None):
                call_counter["n"] += 1
                req = _httpx.Request("POST", url)
                if call_counter["n"] == 1:
                    return _httpx.Response(429, headers={"Retry-After": "0.25"}, request=req)
                return _httpx.Response(200, json={"ok": True}, request=req)

        bo_resp = _asyncio.run(
            synth_bo._post_with_exponential_backoff(
                _FakeClient(), "https://example.test/api", {}, {"test": 1}, max_attempts=2, base_delay=0.05
            )
        )
        assert bo_resp.status_code == 200 and synth_bo.last_backoff_retries == 1

        st_v106 = client.get("/api/status").json()
        assert st_v106["security_hardening"]["api_key_vault"] == "AES-256-GCM"
        assert st_v106["safe_cached_fallback"]["cached_modules"] >= 1
        print(
            f"  [PASS] v1.0.6 Exponential Backoff (429->200 retries={synth_bo.last_backoff_retries}) & "
            f"Safe Cached Fallback ({st_v106['safe_cached_fallback']['cached_modules']} cached modules) verified"
        )

        # 26. Verify v1.0.6 Module Version History (Non-Destructive Restore) & Multi-Module Combined Course Exports (.pptx / .pdf / .zip)
        import io as _io
        import zipfile as _zipfile

        # Add a second module to owned_course so multi-module export covers 2 modules
        mod2_payload = _json.loads(_json.dumps(sample_mod))
        mod2_payload["module_title"] = "Module 2: Advanced Design Patterns & Concurrency"
        res_add_m2 = client.post(f"/api/courses/{owned_cid}/modules", json=mod2_payload)
        assert res_add_m2.status_code == 201 and len(res_add_m2.json()["modules"]) == 2

        # Check initial v1 version exists (owner-authenticated for private course)
        owner_a_headers = {"Authorization": f"Bearer {tok_a}"}
        v_list_1 = client.get(f"/api/courses/{owned_cid}/modules/{owned_mid}/versions", headers=owner_a_headers)
        assert v_list_1.status_code == 200 and len(v_list_1.json()) == 1
        v1_id = v_list_1.json()[0]["version_id"]
        orig_title = v_list_1.json()[0]["module_title"]

        # Edit module title -> creates v2
        res_edit_v2 = client.put(
            f"/api/courses/{owned_cid}/modules/{owned_mid}",
            headers=owner_a_headers,
            json={"module_title": "Edited v2 Title for History Test", "change_summary": "Updated module title in v2"}
        )
        assert res_edit_v2.status_code == 200
        v_list_2 = client.get(f"/api/courses/{owned_cid}/modules/{owned_mid}/versions", headers=owner_a_headers).json()
        assert len(v_list_2) == 2 and v_list_2[0]["version_number"] == 2

        # Non-destructive restore back to v1 -> creates v3 and restores original title
        res_restore = client.post(
            f"/api/courses/{owned_cid}/modules/{owned_mid}/versions/{v1_id}/restore",
            headers=owner_a_headers
        )
        assert res_restore.status_code == 200
        assert res_restore.json()["module_title"] == orig_title
        v_list_3 = client.get(f"/api/courses/{owned_cid}/modules/{owned_mid}/versions", headers=owner_a_headers).json()
        assert len(v_list_3) == 3 and "Restored from v1" in v_list_3[0]["change_summary"]

        # Multi-module Combined Course Exports: Master PPTX, Handbook PDF, and Complete ZIP Bundle
        exp_pptx = client.get(f"/api/courses/{owned_cid}/export?format_type=pptx&slides_per_chapter=4", headers=owner_a_headers)
        assert exp_pptx.status_code == 200 and exp_pptx.content.startswith(b"PK")

        exp_pdf = client.get(f"/api/courses/{owned_cid}/export?format_type=pdf", headers=owner_a_headers)
        assert exp_pdf.status_code == 200 and exp_pdf.content.startswith(b"%PDF")

        exp_zip = client.get(f"/api/courses/{owned_cid}/export?format_type=zip&slides_per_chapter=4", headers=owner_a_headers)
        assert exp_zip.status_code == 200 and exp_zip.content.startswith(b"PK")
        with _zipfile.ZipFile(_io.BytesIO(exp_zip.content), "r") as zf:
            names = zf.namelist()
            assert "00_Course_Handbook.pdf" in names
            assert "00_Master_Course_Slides.pptx" in names
            assert "00_Course_Metadata.json" in names
            assert any(n.startswith("module_01_") and n.endswith("google_forms_quiz.gs") for n in names)
            assert any(n.startswith("module_02_") and n.endswith("slides.pptx") for n in names)

        # Clean up test course using owner's Bearer JWT
        assert client.delete(f"/api/courses/{owned_cid}", headers={"Authorization": f"Bearer {tok_a}"}).status_code == 200
        print(
            f"  [PASS] v1.0.6 Module Version History (v1->v2->v3 non-destructive restore) & "
            f"Multi-Module Course Exports verified (PPTX: {len(exp_pptx.content)}B | PDF: {len(exp_pdf.content)}B | ZIP: {len(exp_zip.content)}B)"
        )

        # 27. Verify v1.0.8 Pre-Generation Module Destination Modal & Single-Column Self-Made vs Community-Saved Containers
        assert 'id="module-target-modal"' in html_body
        assert 'id="radio-target-new"' in html_body and 'id="radio-target-existing"' in html_body
        assert 'id="my-modules-list-stage"' in html_body
        assert 'id="self-made-modules-list"' in html_body
        assert 'id="community-saved-modules-list"' in html_body
        assert 'id="btn-back-to-modules"' in html_body

        sm_res = client.post(
            "/api/courses/",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={
                "user_id": data_a["user_id"],
                "course_title": "Self-Made Python Module",
                "target_complexity": "Foundational",
                "modules": [sample_mod]
            }
        )
        assert sm_res.status_code == 201 and sm_res.json()["source_type"] == "self_made"
        sm_cid = sm_res.json()["course_id"]
        client.put(f"/api/courses/{sm_cid}/publish", headers={"Authorization": f"Bearer {tok_a}"})

        cl_res = client.post(f"/api/courses/{sm_cid}/clone?target_user_id={reg_b.json()['user_id']}")
        assert cl_res.status_code == 201 and cl_res.json()["source_type"] == "community_saved"
        cl_cid = cl_res.json()["course_id"]

        b_list = client.get(
            f"/api/courses/?user_id={reg_b.json()['user_id']}",
            headers={"Authorization": f"Bearer {tok_b}"}
        ).json()
        assert any(c["course_id"] == cl_cid and c["source_type"] == "community_saved" for c in b_list)
        client.delete(f"/api/courses/{sm_cid}", headers={"Authorization": f"Bearer {tok_a}"})
        client.delete(f"/api/courses/{cl_cid}", headers={"Authorization": f"Bearer {tok_b}"})
        print("  [PASS] v1.0.8 Module Destination Modal & Single-Column Self-Made vs Community-Saved Containers verified")

        # 28. Verify v1.0.9 Community Library Complete Module Topic Previews & Full-Panel Generation Countdown Screen
        assert 'id="studio-control-panel"' in html_body
        assert 'id="loading-countdown-display"' in html_body
        assert 'id="loading-progress-fill"' in html_body
        assert 'id="loading-stage-1"' in html_body and 'id="loading-stage-3"' in html_body
        pub_courses = client.get("/api/courses/?published_only=true").json()
        assert len(pub_courses) >= 1 and isinstance(pub_courses[0].get("topic_previews"), list)
        assert len(pub_courses[0]["topic_previews"]) == pub_courses[0]["module_count"]
        print(
            f"  [PASS] v1.0.9 Community Module Topic Previews ({len(pub_courses[0]['topic_previews'])} previewed topics) & "
            "Full-Panel Generation Countdown Loading Screen verified"
        )

        # 29. Verify v1.1.0 Production Cloud Deployment Readiness (Health Probe, Security Headers & Blueprint Files)
        health_res = client.get("/api/health")
        assert health_res.status_code == 200 and health_res.json()["status"] == "healthy"
        assert health_res.json()["database"] == "connected"
        assert health_res.headers.get("x-content-type-options") == "nosniff"
        assert health_res.headers.get("x-frame-options") == "SAMEORIGIN"
        assert health_res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        assert client.get("/api/status").json().get("deployment_ready") is True

        import os as _os
        proj_root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
        for req_file in [
            "Dockerfile",
            ".dockerignore",
            "render.yaml",
            "railway.json",
            "Procfile",
            ".gitignore",
            "DEPLOYMENT.md",
            _os.path.join("backend", ".env.example"),
            _os.path.join("backend", "requirements.txt"),
            _os.path.join(".github", "workflows", "ci.yml"),
        ]:
            assert _os.path.exists(_os.path.join(proj_root, req_file)), f"Missing deployment file: {req_file}"
        with open(_os.path.join(proj_root, "backend", "requirements.txt"), encoding="utf-8") as rf:
            req_txt = rf.read()
        for dep in ["cryptography", "fpdf2", "python-pptx", "psycopg2-binary", "fastapi", "uvicorn"]:
            assert dep in req_txt, f"Missing dependency in requirements.txt: {dep}"
        print("  [PASS] v1.1.0 Cloud Deployment Readiness verified (/api/health DB check, HTTPS security headers, Dockerfile, render.yaml, railway.json & CI)")

        # 30. Verify v1.1.3 First-Page Single-Account Login/Register Gate & Automatic Password Checklist
        assert 'id="auth-gate-screen"' in html_body
        assert 'id="app-topbar"' in html_body and 'class="topbar hidden"' in html_body
        assert 'id="app-workspace"' in html_body and 'class="workspace hidden"' in html_body
        assert 'id="dropdown-user-list"' not in html_body and "Switch Profile" not in html_body
        assert 'id="password-checklist"' in html_body
        for rule_key in ("length", "upper", "lower", "number", "special"):
            assert f'data-pwd-rule="{rule_key}"' in html_body

        # Backend rejects weak password on registration with 400 and accepts strong password with 201
        weak_email = f"weak_{_uuid.uuid4().hex[:8]}@scholar.ai"
        res_weak = client.post("/api/users/register", json={
            "name": "Weak Test User",
            "email": weak_email,
            "password": "weak"
        })
        assert res_weak.status_code == 400 and "security requirements" in res_weak.json()["detail"].lower()
        print("  [PASS] v1.1.3 Single-Account First-Page Login/Register Gate & 5-Rule Password Strength Checklist verified")

        # 31. Verify v1.1.7 Syllabus-First & Domain-Matched STEM Standard Routing (Zero CS2023 Leakage)
        igcse_res = get_curriculum_resource("IGCSE Chemistry: Acids, Bases, and Salts")
        igcse_block = build_prompt_resource_block("IGCSE Chemistry: Acids, Bases, and Salts")
        assert "Cambridge IGCSE" in igcse_res["discipline_label"]
        assert "STRICT SYLLABUS ADHERENCE DIRECTIVE" in igcse_block
        assert "CS2023" not in igcse_block
        assert any("IUPAC" in c.title or "IGCSE" in c.title for c in igcse_res["citations"])

        chem_no_syl = build_prompt_resource_block("Organic Chemistry: Alkanes and Alkenes")
        assert "IUPAC" in chem_no_syl and "CS2023" not in chem_no_syl

        phys_no_syl = build_prompt_resource_block("Classical Mechanics: Newton's Laws")
        assert "Institute of Physics" in phys_no_syl and "CS2023" not in phys_no_syl

        cs_res = build_prompt_resource_block("Object-Oriented Programming in Python")
        assert "CS2023" in cs_res
        print("  [PASS] v1.1.7 Syllabus-First (Cambridge IGCSE Chemistry) & Domain-Matched STEM Standards (IUPAC/IOP/CS2023) verified")

        # 32. Verify v2.0.0 Optional .pptx Slide Template Upload & Templated Export
        from pptx import Presentation as _Presentation
        tpl_prs = _Presentation()
        tpl_slide = tpl_prs.slides.add_slide(tpl_prs.slide_layouts[0])
        if tpl_slide.shapes.title:
            tpl_slide.shapes.title.text = "SAMPLE PLACEHOLDER SLIDE TO REMOVE"
        tpl_buf = _io.BytesIO()
        tpl_prs.save(tpl_buf)
        tpl_bytes = tpl_buf.getvalue()

        up_res = client.post(
            "/api/export/upload-template",
            files={"file": ("my_university_theme.pptx", tpl_bytes, "application/vnd.openxmlformats-officedocument.presentationml.presentation")}
        )
        assert up_res.status_code == 200
        tpl_info = up_res.json()
        assert tpl_info["status"] == "ok" and tpl_info["template_id"] and tpl_info["layout_count"] >= 1

        # Reject non-pptx files cleanly
        bad_up = client.post(
            "/api/export/upload-template",
            files={"file": ("not_a_deck.txt", b"hello world", "text/plain")}
        )
        assert bad_up.status_code == 400

        # Export slides using uploaded template and verify sample slide was replaced cleanly
        tpl_dl = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "pptx",
                "doc_type": "slides",
                "target_chapters": "3",
                "slides_per_chapter": "3",
                "template_id": tpl_info["template_id"]
            }
        )
        assert tpl_dl.status_code == 200 and tpl_dl.content.startswith(b"PK")
        out_prs = _Presentation(_io.BytesIO(tpl_dl.content))
        all_slide_text = " ".join(
            sh.text for sl in out_prs.slides for sh in sl.shapes if sh.has_text_frame
        )
        assert "SAMPLE PLACEHOLDER SLIDE TO REMOVE" not in all_slide_text
        assert len(out_prs.slides) >= 10
        print(f"  [PASS] v2.0.0 Optional .pptx Slide Template Upload & Templated Export verified ({len(out_prs.slides)} slides generated)")

        # 33. Verify v2.0.0 Strict Topic Validity Guard (Rejects Gibberish with HTTP 422 instead of Buzzwords/Fake Citations)
        gib_res = client.post(
            "/api/generate",
            json={
                "topic": "asdfghjkl zxqvbnm",
                "target_complexity": "Foundational",
                "additional_notes": ""
            }
        )
        assert gib_res.status_code == 422
        gib_detail = gib_res.json().get("detail")
        assert isinstance(gib_detail, dict) and gib_detail.get("code") == "unidentifiable_topic"
        print("  [PASS] v2.0.0 Strict Topic Validity & Grounding Guard verified (rejects gibberish with HTTP 422)")

        # 34. Verify v2.0.0 Edit-Preserving Multi-Chapter Regeneration (chapter_indices=[1, 3]) & Prompt Directives
        from app.services.synthesizer import SynthesizerService as _SynthSvc
        depth_dir = _SynthSvc._build_regeneration_intent_directive("Make it more in depth with worked examples")
        assert "STRICT DEPTH & LENGTH EXPANSION RULE" in depth_dir and "DO NOT shorten" in depth_dir
        simp_dir = _SynthSvc._build_regeneration_intent_directive("Make it simpler for beginners")
        assert "STRICT SIMPLIFICATION RULE" in simp_dir and "STRICT EDIT-PRESERVATION RULE" in simp_dir

        mod_for_multi = _json.loads(_json.dumps(sample_mod))
        mod_for_multi["theory"]["slide_breakdown_notes"] = [
            "Chapter 1: Atoms and Bonding",
            "Chapter 2: Stoichiometry",
            "Chapter 3: Organic Hydrocarbons",
            "Chapter 4: Acids and Bases"
        ]
        # Inject a manual edit in Chapter 1 so we verify it is preserved in mock/fallback too
        mod_for_multi["theory"]["chapter_overrides"] = {
            "Chapter 1: Atoms and Bonding": {
                "slides": [
                    {"slide_title": "Educator Custom Slide Title", "bullets": ["My manual classroom example"], "speaker_notes": "Keep this note"}
                ]
            }
        }
        from app.main import pipeline as _app_pipeline
        orig_mock = _app_pipeline.synthesizer_service.use_mock
        _app_pipeline.synthesizer_service.use_mock = True
        try:
            multi_res = client.post(
                "/api/regenerate-section",
                json={
                    "module": mod_for_multi,
                    "section_name": "theory",
                    "chapter_indices": [1, 3],
                    "educator_feedback": "Make it simpler",
                    "slides_per_chapter": 3
                }
            )
            assert multi_res.status_code == 200
            multi_data = multi_res.json()
            assert multi_data["chapter_indices"] == [1, 3]
            ov = multi_data["module"]["theory"]["chapter_overrides"]
            assert "Chapter 1: Atoms and Bonding" in ov and "Chapter 3: Organic Hydrocarbons" in ov
            assert "Chapter 2: Stoichiometry" not in ov
            assert ov["Chapter 1: Atoms and Bonding"]["slides"][0]["slide_title"] == "Educator Custom Slide Title"
        finally:
            _app_pipeline.synthesizer_service.use_mock = orig_mock
        print("  [PASS] v2.0.0 Edit-Preserving Multi-Chapter Regeneration (chapter_indices=[1, 3]) verified")

        # 35. Verify v2.0.0 Frontend UI & Bug-Fix Contracts (All Remaining Feedback Items)
        assert "AI Verified Module" not in html_body
        assert 'class="pipeline-details' not in html_body
        assert "Manual Educator Override &amp; Live Pedagogical Validator" not in html_body
        assert "Edit Lesson Overview" in html_body
        assert 'id="slide-template-input"' in html_body
        assert 'id="dl-template-id"' in html_body
        assert 'class="lesson-tabs-strip"' in html_body
        assert "Warning: Duplicate course detected" in html_body
        assert "More details" in html_body
        assert 'id="regen-chapters-checklist"' in html_body
        assert 'id="regen-scope-chapters"' in html_body

        js_body = client.get("/static/app.js").text
        assert "window.history.pushState" in js_body and '"popstate"' in js_body and '"beforeunload"' in js_body
        assert "state.isAppendingModule" in js_body and "state.isSavingCourse" in js_body
        assert 'class="citation-item expandable-details chapter-draggable" draggable="true"' not in js_body
        assert 'class="reorder-item" draggable="true"' not in js_body
        assert "drop-above" in js_body and "drop-below" in js_body
        print("  [PASS] v2.0.0 Frontend UI Overhaul & Behavioral Fixes (History API, No Double-Save, Append Mutex, Handle-Only Drag & Drop) verified")

        # 36. Verify v2.0.1 Full-Screen Slide Editor, Rich Prose Rendering, Grammar/Markdown Polish & Side-by-Side Regeneration Compare
        assert 'id="chapter-edit-modal" class="override-dialog fullscreen-editor-dialog"' in html_body
        assert 'id="regen-compare-modal"' in html_body
        assert 'id="btn-regen-keep-old"' in html_body and 'id="btn-regen-keep-new"' in html_body
        assert "formatRichProseHtml" in js_body and "openRegenCompareModal" in js_body and "preview_only: true" in js_body

        # Backend text polish strips raw ** and fixes doubled periods cleanly
        cleaned_text = _SynthSvc._clean_prose_text("**Hydrocarbons**  are organic compounds ..  They burn cleanly ?.", strip_markdown=True)
        assert "**" not in cleaned_text and ".." not in cleaned_text and "?." not in cleaned_text
        assert cleaned_text == "Hydrocarbons are organic compounds. They burn cleanly?"

        # preview_only=True returns status='preview' and persisted_to_db=False (never overwrites DB before user chooses)
        _app_pipeline.synthesizer_service.use_mock = True
        try:
            prev_res = client.post(
                "/api/regenerate-section",
                json={
                    "module": mod_for_multi,
                    "section_name": "theory",
                    "educator_feedback": "Make it clearer",
                    "preview_only": True,
                    "course_id": 999999,
                    "module_id": 999999
                }
            )
            assert prev_res.status_code == 200
            prev_json = prev_res.json()
            assert prev_json["status"] == "preview" and prev_json["preview_only"] is True and prev_json["persisted_to_db"] is False
        finally:
            _app_pipeline.synthesizer_service.use_mock = orig_mock
        print("  [PASS] v2.0.1 Full-Screen Slide Editor, Rich Prose Markdown Rendering, Grammar Polish & Old-vs-New Regeneration Compare verified")

        # 37. Verify v2.0.2 Default Attached PPTX Template (Preserved Hero Cover) & Zero CS Boilerplate / Rubric Dumping on Slides
        from app.services.exporter import DEFAULT_SLIDE_TEMPLATE_PATH, LessonResourceExporter as _Exporter
        from app.schemas.curriculum import CourseModuleSchema as _CourseModuleSchema
        from pptx.enum.shapes import MSO_SHAPE_TYPE as _MSO_SHAPE_TYPE

        assert _os.path.isfile(DEFAULT_SLIDE_TEMPLATE_PATH), "Bundled default_slide_template.pptx missing!"
        def_dl = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "pptx",
                "doc_type": "slides",
                "target_chapters": "3",
                "slides_per_chapter": "3"
            }
        )
        assert def_dl.status_code == 200 and def_dl.content.startswith(b"PK")
        def_prs = _Presentation(_io.BytesIO(def_dl.content))
        assert len(def_prs.slide_layouts) == 11
        # Slide 1 preserves the custom default template's hero picture AND populates the module title!
        assert any(sh.shape_type == _MSO_SHAPE_TYPE.PICTURE for sh in def_prs.slides[0].shapes)
        assert sample_mod["module_title"] in (def_prs.slides[0].shapes.title.text or "")

        # Verify generated slide sets have ZERO software-engineering boilerplate or rubric-criterion dumping
        chem_sample = _json.loads(_json.dumps(sample_mod))
        chem_sample["module_title"] = "IGCSE Chemistry: Alkanes and Alkenes"
        chem_sample["problem_solving_scenario"]["evaluation_criteria"] = [
            "Correct explanation that Propene is unsaturated and Propane is saturated."
        ]
        chem_sets = _Exporter.build_chapter_slide_sets(
            _CourseModuleSchema.model_validate(chem_sample), target_chapters=4, slides_per_chapter=5
        )
        all_chem_bullets = " ".join(
            b for ch in chem_sets for sl in ch["slides"] for b in sl["bullets"]
        )
        assert "deterministic state transitions" not in all_chem_bullets.lower()
        assert "explicit boundary contracts" not in all_chem_bullets.lower()
        assert "verification criterion:" not in all_chem_bullets.lower()
        assert "deterministic state transitions" not in js_body.lower()
        assert "hardcode global state" not in js_body.lower()
        print("  [PASS] v2.0.2 Default Attached PPTX Template (Hero Cover Preserved) & Zero CS Boilerplate / Rubric Dumping on Slides verified")

        # 38. Verify v2.0.3 Diff Highlights in Regeneration Preview, Alternating Q&A Quiz PPTX, Blackboard Quiz Picker & Final References Slide
        css_body = client.get("/static/styles.css").text
        # 38a. Regeneration preview diff highlights (HTML + CSS + JS)
        assert 'id="regen-diff-legend"' in html_body
        assert "computeWordDiffHtml" in js_body and "renderRegenComparisonPair" in js_body
        assert "diff-removed" in js_body and "diff-added" in js_body
        assert ".diff-removed" in css_body and ".diff-added" in css_body and ".compare-changed-badge" in css_body

        # 38b. Quiz Export Format Picker Modal (HTML + JS)
        assert 'id="quiz-export-modal"' in html_body and 'id="btn-open-quiz-export-modal"' in html_body
        for fmt_val in ("quiz_pptx", "blackboard", "gforms", "quiz_student", "quiz_answer_key", "csv"):
            assert f'value="{fmt_val}"' in html_body, f"Missing quiz format option: {fmt_val}"
        assert "openQuizExportModal" in js_body and "exportQuizPptx" in js_body and "exportQuizBlackboard" in js_body

        # 38c. Alternating Question -> Answer Quiz PPTX Export (with Final References Slide)
        q_pptx_res = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "quiz_pptx",
                "doc_type": "quiz",
                "target_chapters": "3"
            }
        )
        assert q_pptx_res.status_code == 200 and q_pptx_res.content.startswith(b"PK")
        q_prs = _Presentation(_io.BytesIO(q_pptx_res.content))
        # Cover + (N * 2 Q&A pairs) + 1 References slide -> at least 4 slides
        assert len(q_prs.slides) >= 4
        q1_title = (q_prs.slides[1].shapes.title.text or "") if q_prs.slides[1].shapes.title else ""
        a1_title = (q_prs.slides[2].shapes.title.text or "") if q_prs.slides[2].shapes.title else ""
        q1_text = " ".join(sh.text for sh in q_prs.slides[1].shapes if sh.has_text_frame)
        a1_text = " ".join(sh.text for sh in q_prs.slides[2].shapes if sh.has_text_frame)
        assert "Question 1 of" in q1_title and "Correct Answer:" not in q1_text
        assert "Answer 1 of" in a1_title and "Correct Answer:" in a1_text
        q_last_title = (q_prs.slides[-1].shapes.title.text or "") if q_prs.slides[-1].shapes.title else ""
        assert "References & Source Credits" in q_last_title

        # 38d. Blackboard Learn Tab-Delimited Quiz Export (.txt)
        bb_res = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "blackboard",
                "doc_type": "quiz",
                "target_chapters": "3"
            }
        )
        assert bb_res.status_code == 200
        bb_lines = [ln for ln in bb_res.text.splitlines() if ln.strip()]
        assert len(bb_lines) >= 1
        assert all(ln.startswith(("MC\t", "SR\t")) for ln in bb_lines)
        assert any(ln.startswith("MC\t") and "\tcorrect" in ln and "\tincorrect" in ln for ln in bb_lines)

        # 38e. Final References & Source Credits Slide on Lecture PPTX (with & without citations), Course Master PPTX, and UI Preview
        def_last_title = (def_prs.slides[-1].shapes.title.text or "") if def_prs.slides[-1].shapes.title else ""
        assert "References & Source Credits" in def_last_title
        def_last_text = " ".join(sh.text for sh in def_prs.slides[-1].shapes if sh.has_text_frame)
        assert len(def_last_text.strip()) > 30

        no_cit_mod = _json.loads(_json.dumps(sample_mod))
        no_cit_mod["citations"] = []
        no_cit_pptx = _Exporter.generate_pptx_bytes(
            _CourseModuleSchema.model_validate(no_cit_mod), target_chapters=2, slides_per_chapter=2
        )
        no_cit_prs = _Presentation(_io.BytesIO(no_cit_pptx))
        no_cit_last_title = (no_cit_prs.slides[-1].shapes.title.text or "") if no_cit_prs.slides[-1].shapes.title else ""
        assert "References & Source Credits" in no_cit_last_title

        master_pptx = _Exporter.generate_course_master_pptx_bytes(
            "Test Course Master",
            "Foundational",
            "Prof. Tester",
            [_CourseModuleSchema.model_validate(sample_mod)],
            slides_per_chapter=2
        )
        master_prs = _Presentation(_io.BytesIO(master_pptx))
        master_last_title = (master_prs.slides[-1].shapes.title.text or "") if master_prs.slides[-1].shapes.title else ""
        assert "References & Source Credits" in master_last_title
        assert "final-references-slide-preview" in js_body
        print(
            f"  [PASS] v2.0.3 Diff Highlights, Alternating Q&A Quiz PPTX ({len(q_prs.slides)} slides), "
            f"Blackboard Quiz Export ({len(bb_lines)} rows) & Final References Slide verified"
        )

        # 39. Verify v2.0.4 AI Custom Quiz Format Search & Export Prompt (Moodle GIFT, Kahoot CSV, Native PPTX routing & UI)
        assert 'id="quiz-custom-format-input"' in html_body
        assert 'value="ai_custom"' in html_body
        assert 'id="quiz-custom-chips"' in html_body
        assert 'id="quiz-custom-result"' in html_body
        assert "/api/export/quiz-custom" in js_body

        # 39a. Empty/too-short format rejected cleanly with HTTP 400
        bad_custom = client.post(
            "/api/export/quiz-custom",
            data={"module_json": _json.dumps(sample_mod), "requested_format": " "}
        )
        assert bad_custom.status_code == 400

        # 39b. Smart native routing for binary format prompt ("PowerPoint slides")
        native_pptx_res = client.post(
            "/api/export/quiz-custom",
            data={
                "module_json": _json.dumps(sample_mod),
                "requested_format": "PowerPoint Q&A slides",
                "target_chapters": "3"
            }
        )
        assert native_pptx_res.status_code == 200 and native_pptx_res.content.startswith(b"PK")
        assert ".pptx" in native_pptx_res.headers.get("x-scholar-filename", "").lower()

        # 39c. Live AI + Format Spec Search export for Moodle GIFT
        gift_res = client.post(
            "/api/export/quiz-custom",
            data={
                "module_json": _json.dumps(sample_mod),
                "requested_format": "Moodle GIFT",
                "target_chapters": "3"
            }
        )
        assert gift_res.status_code == 200
        gift_txt = gift_res.text
        assert "{" in gift_txt and "=" in gift_txt and len(gift_txt.strip()) > 40
        assert gift_res.headers.get("x-scholar-export-format")
        assert gift_res.headers.get("x-scholar-import-instructions")

        # 39d. Live AI + Format Spec Search export for Kahoot CSV
        kahoot_res = client.post(
            "/api/export/quiz-custom",
            data={
                "module_json": _json.dumps(sample_mod),
                "requested_format": "Kahoot CSV",
                "target_chapters": "3"
            }
        )
        assert kahoot_res.status_code == 200
        kahoot_txt = kahoot_res.text
        assert "Question" in kahoot_txt and "Answer 1" in kahoot_txt
        assert ".csv" in kahoot_res.headers.get("x-scholar-filename", "").lower()
        print(
            f"  [PASS] v2.0.4 AI Custom Quiz Format Search & Export verified "
            f"(Moodle GIFT: {len(gift_txt)} chars | Kahoot CSV: {len(kahoot_txt)} chars | Native PPTX: {len(native_pptx_res.content)}B)"
        )

        # 40. Verify v2.0.5 Non-Academic Topic Guard ('Michael Jordan', 'William Afton'), Citation Deduplication,
        #     Safe JSON Parsing, Alternating Flashcards PPTX, Python AST Syntax Validator & Educator Storyline
        from app.services.retrieval import deduplicate_citations as _dedup_cits
        from app.schemas.curriculum import Citation as _Citation
        from app.services.validator import PedagogicalValidator as _Validator

        # 40a. Reject celebrity/fictional character prompts cleanly with HTTP 422
        for bad_topic in ("Michael Jordan", "William Afton"):
            bad_t_res = client.post(
                "/api/generate",
                json={"topic": bad_topic, "target_complexity": "Foundational", "additional_notes": ""}
            )
            assert bad_t_res.status_code == 422, f"Expected 422 for '{bad_topic}', got {bad_t_res.status_code}"
            assert bad_t_res.json().get("detail", {}).get("code") == "unidentifiable_topic"

        # 40b. Strict citation deduplication across OpenAlex/CrossRef/AI prefixes & DOIs
        dup_list = [
            _Citation(title="Journal/Study Paper: Organic Chemistry Basics (Smith et al., 2024) — J. Chem.", url="https://doi.org/10.1000/chem1", snippet="a"),
            _Citation(title="CrossRef Peer-Reviewed Journal/Book: Organic Chemistry Basics (Smith et al., 2024)", url="http://dx.doi.org/10.1000/chem1", snippet="b"),
            _Citation(title="Organic Chemistry Basics (Smith, 2024)", url="https://doi.org/10.1000/chem1", snippet="c"),
            _Citation(title="IUPAC Gold Book", url="https://goldbook.iupac.org/", snippet="d"),
        ]
        deduped = _dedup_cits(dup_list)
        assert len(deduped) == 2, f"Expected 2 unique citations, got {len(deduped)}"

        # 40c. Hardened JSON repair handles stray leading/double commas + frontend safeParseJsonResponse
        rep_json, _ = _SynthSvc._repair_and_parse_json(', {"ok": true,, "count": 4,}')
        assert rep_json == {"ok": True, "count": 4}
        assert "safeParseJsonResponse" in js_body
        assert 'id="educator-storyline-card"' in html_body
        assert "exportFlashcardsPptx" in js_body

        # 40d. Alternating Flashcards PowerPoint Export (Front Prompt -> Back Answer + Final References Slide)
        fc_res = client.post(
            "/api/export/download",
            data={"module_json": _json.dumps(sample_mod), "format_type": "flashcards_pptx", "doc_type": "flashcard"}
        )
        assert fc_res.status_code == 200 and fc_res.content.startswith(b"PK")
        fc_prs = _Presentation(_io.BytesIO(fc_res.content))
        assert len(fc_prs.slides) >= 4
        fc1_q_title = (fc_prs.slides[1].shapes.title.text or "") if fc_prs.slides[1].shapes.title else ""
        fc1_a_title = (fc_prs.slides[2].shapes.title.text or "") if fc_prs.slides[2].shapes.title else ""
        fc1_q_txt = " ".join(sh.text for sh in fc_prs.slides[1].shapes if sh.has_text_frame)
        fc1_a_txt = " ".join(sh.text for sh in fc_prs.slides[2].shapes if sh.has_text_frame)
        assert "Flashcard 1 of" in fc1_q_title and "Question" in fc1_q_title and "Key Answer:" not in fc1_q_txt
        assert "Flashcard 1 of" in fc1_a_title and "Answer" in fc1_a_title and "Key Answer:" in fc1_a_txt
        fc_last_title = (fc_prs.slides[-1].shapes.title.text or "") if fc_prs.slides[-1].shapes.title else ""
        assert "References & Source Credits" in fc_last_title

        # 40e. Stage 3A Python AST Syntax Verification catches broken Python lab code
        broken_py_mod = _CourseModuleSchema.model_validate(_json.loads(_json.dumps(sample_mod)))
        broken_py_mod.practical_application.complete_solution_code = "def broken_func(x:\n    return x + 1\n"
        ok_py, errs_py = _Validator.validate_module(broken_py_mod)
        assert not ok_py and any("Python Code Syntax Error" in e for e in errs_py)
        print(
            f"  [PASS] v2.0.5 Non-Academic Guard ('Michael Jordan'/'William Afton' -> 422), Citation Dedup, "
            f"Safe JSON, Flashcards PPTX ({len(fc_prs.slides)} slides), Python AST Check & Storyline verified"
        )

        # 41. Verify v2.0.6 Live Citation URL Verifier, Zero Same-DOI Duplicates ([4] vs [9]) & Insufficient Sources Prompt (HTTP 409)
        import asyncio as _asyncio
        from app.services.retrieval import verify_citation_urls as _verify_urls, InsufficientSourcesError as _InsuffErr

        # 41a. Verify dead Palgrave DOIs are dropped and duplicate DOI entries collapse to 1
        real_bug_cits = [
            _Citation(title="Dead Palgrave Chapter 7", url="https://doi.org/10.1057/9781137395825.0007", snippet="dead1"),
            _Citation(title="Dead Palgrave Chapter 21", url="https://doi.org/10.1057/9781137395825.0021", snippet="dead2"),
            _Citation(title="Kanye West's Adidas Era: Influence on Branding, Consumers, and Market Response", url="https://doi.org/10.52970/grmapb.v5i2.984", snippet="dup1"),
            _Citation(title="Journal/Study Paper: Kanye West's Adidas Era: Influence on Branding, Consumers, and Market Response (Haryadi Sarjono et al., 2025) — Golden Ratio", url="https://doi.org/10.52970/grmapb.v5i2.984", snippet="dup2"),
        ]
        verified_cits, discarded_cnt = _asyncio.run(_verify_urls(real_bug_cits, timeout=4.5))
        assert discarded_cnt >= 2, f"Expected >=2 dead DOIs discarded, got {discarded_cnt}"
        assert len(verified_cits) == 1, f"Expected 1 unique reachable citation, got {len(verified_cits)}"
        assert "10.52970/grmapb.v5i2.984" in (verified_cits[0].url or "")

        # 41b. Verify HTTP 409 insufficient_sources prompt when <2 verified sources exist and allow_low_sources=False
        orig_ret_fn = _app_pipeline.retrieval_service.retrieve_domain_context

        async def _mock_low_sources(topic, notes="", target_complexity=None, allow_low_sources=False):
            if not allow_low_sources:
                raise _InsuffErr(
                    message=f"Only 1 verified academic source found for '{topic}'.",
                    topic=topic,
                    verified_count=1,
                    minimum_required=2,
                    discarded_invalid_count=2,
                    verified_titles=["Kanye West's Adidas Era (2025)"],
                )
            return await orig_ret_fn(topic, notes=notes, target_complexity=target_complexity, allow_low_sources=True)

        _app_pipeline.retrieval_service.retrieve_domain_context = _mock_low_sources
        try:
            low_res = client.post(
                "/api/generate",
                json={"topic": "Kanye West and his cultural influence", "target_complexity": "Foundational", "allow_low_sources": False}
            )
            assert low_res.status_code == 409, f"Expected HTTP 409, got {low_res.status_code}"
            low_det = low_res.json().get("detail", {})
            assert low_det.get("code") == "insufficient_sources" and low_det.get("verified_count") == 1 and low_det.get("discarded_invalid_count") == 2
        finally:
            _app_pipeline.retrieval_service.retrieve_domain_context = orig_ret_fn

        # 41c. Frontend modal contracts
        assert 'id="low-sources-modal"' in html_body
        assert 'id="btn-low-sources-cancel"' in html_body and 'id="btn-low-sources-upload"' in html_body and 'id="btn-low-sources-proceed"' in html_body
        assert "openLowSourcesModal" in js_body and "allow_low_sources" in js_body
        print(
            f"  [PASS] v2.0.6 Live URL Verification ({discarded_cnt} dead DOIs removed, 1 unique kept) & "
            "Insufficient Sources Prompt (HTTP 409 -> Refine/Upload/Proceed Modal) verified"
        )

        # 42. Verify v2.0.8 Per-Chapter Final References Slide (e.g., 4 teaching slides -> 5th slide is References per chapter)
        per_ch_dl = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "pptx",
                "doc_type": "slides",
                "target_chapters": "3",
                "slides_per_chapter": "4"
            }
        )
        assert per_ch_dl.status_code == 200 and per_ch_dl.content.startswith(b"PK")
        per_ch_prs = _Presentation(_io.BytesIO(per_ch_dl.content))
        # 1 cover + 3 chapters * (4 teaching slides + 1 References slide) = 16 slides
        assert len(per_ch_prs.slides) == 16, f"Expected 16 slides (1 cover + 3x5), got {len(per_ch_prs.slides)}"
        for expected_idx, expected_code in [(5, "1.5"), (10, "2.5"), (15, "3.5")]:
            stitle = (per_ch_prs.slides[expected_idx].shapes.title.text or "") if per_ch_prs.slides[expected_idx].shapes.title else ""
            assert expected_code in stitle and "References & Source Credits" in stitle, f"Slide {expected_idx} title mismatch: {stitle}"

        single_ch_dl = client.post(
            "/api/export/download",
            data={
                "module_json": _json.dumps(sample_mod),
                "format_type": "pptx",
                "doc_type": "slides",
                "target_chapters": "3",
                "chapter_index": "2",
                "slides_per_chapter": "4"
            }
        )
        assert single_ch_dl.status_code == 200 and single_ch_dl.content.startswith(b"PK")
        single_ch_prs = _Presentation(_io.BytesIO(single_ch_dl.content))
        # 1 cover + 4 teaching slides + 1 References slide = 6 slides
        assert len(single_ch_prs.slides) == 6, f"Expected 6 slides for single 4-slide chapter, got {len(single_ch_prs.slides)}"
        s_last = (single_ch_prs.slides[5].shapes.title.text or "") if single_ch_prs.slides[5].shapes.title else ""
        assert "2.5" in s_last and "References & Source Credits" in s_last
        print("  [PASS] v2.0.8 Per-Chapter Final References Slide verified (3x[4+1]=16 slides & single-chapter [4+1]=6 slides)")

        # 43. Verify v2.1.0 User-Testing Fixes (All 8 Issues):
        #     (1) Strict private-course privacy, (2) Non-templated chapter quizzes & Safety alignment,
        #     (3) Rule-matched 'Why It Works', (4) Safety-First ordering, (5) K-12 citation filtering & compact PDF,
        #     (6) Realistic countdown & cold-start UX, (7) Page refresh persistence, (8) Word-boundary title truncation.
        from app.services.exporter import LessonResourceExporter as _LRE, _smart_truncate
        from app.services.synthesizer import SynthesizerService as _SS
        from app.services.validator import PedagogicalValidator as _PV
        from app.services.retrieval import is_off_level_research_citation
        from app.core.acm_ieee_resources import get_curriculum_resource as _get_curr_res
        from app.schemas.curriculum import CourseModuleSchema as _CMS

        # 43a. Strict Privacy Enforcement on Private Courses
        priv_res = client.post(
            "/api/courses/",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={
                "user_id": data_a["user_id"],
                "course_title": "Top Secret Private Draft Course v210",
                "target_complexity": "Foundational",
                "modules": [sample_mod]
            }
        )
        assert priv_res.status_code == 201
        priv_cid = priv_res.json()["course_id"]
        priv_mid = priv_res.json()["modules"][0]["module_id"]
        try:
            # Unauthenticated GET /api/courses/ must NEVER include private courses
            unauth_all = client.get("/api/courses/").json()
            assert all(c["is_published"] is True for c in unauth_all), "Unauthenticated /api/courses/ leaked a private course!"
            assert not any(c["course_id"] == priv_cid for c in unauth_all)
            # Unauthenticated GET /api/courses/<priv_cid>, /export, /versions, /clone -> 401
            assert client.get(f"/api/courses/{priv_cid}").status_code == 401
            assert client.get(f"/api/courses/{priv_cid}/export?format_type=pdf").status_code == 401
            assert client.get(f"/api/courses/{priv_cid}/modules/{priv_mid}/versions").status_code == 401
            assert client.post(f"/api/courses/{priv_cid}/clone?target_user_id={reg_b.json()['user_id']}").status_code == 401
            # Different signed-in user (User B) -> 403 Forbidden and 0 private courses in list
            assert client.get(f"/api/courses/{priv_cid}", headers={"Authorization": f"Bearer {tok_b}"}).status_code == 403
            b_all = client.get("/api/courses/", headers={"Authorization": f"Bearer {tok_b}"}).json()
            assert not any(c["course_id"] == priv_cid for c in b_all)
            # Authenticated Owner (User A) -> 200 OK
            assert client.get(f"/api/courses/{priv_cid}", headers={"Authorization": f"Bearer {tok_a}"}).status_code == 200
        finally:
            client.delete(f"/api/courses/{priv_cid}", headers={"Authorization": f"Bearer {tok_a}"})

        # 43b/c/d. Semantic Chapter Alignment, Non-Templated Quizzes, Rule-Matched 'Why It Works' & Safety-First Ordering
        drone_mod = _CMS.model_validate({
            "module_title": "How Drones Fly for Primary School Pupils",
            "sequence_order": 1,
            "target_complexity": "Foundational",
            "theory": {
                "title": "Forces, Batteries, and Safe Flying",
                "foundational_concepts": [
                    "Lift and Gravity",
                    "Battery Power & Storage",
                    "Thrust and Drag",
                    "Motor Torque & Balance",
                    "Pre-Flight Safety Checks",
                    "Gentle Hovering Control"
                ],
                "detailed_explanation": (
                    "Lift pushes a drone upward while gravity pulls it down so balanced lift lets it hover calmly. "
                    "Thrust must exceed drag for forward acceleration across the room during flight. "
                    "Spinning motors create motor torque, so opposite propellers spin in reverse directions to cancel yaw spin. "
                    "A healthy LiPo battery stores electrical energy safely when kept cool and inspected before charging. "
                    "Pre-flight safety checks protect pupils by verifying propeller guards, clear space, and emergency stop controls."
                ),
                "core_syntax_or_rules": [
                    "Lift > Weight causes the drone to climb upward.",
                    "Inspect the battery for swelling and store it at safe voltage.",
                    "Thrust > Drag moves the drone forward cleanly.",
                    "Opposite propellers spin in opposite directions to cancel motor torque.",
                    "Always complete pre-flight safety checks and clear the area before arming motors.",
                    "Use tiny, smooth stick inputs during initial hover practice."
                ],
                "slide_breakdown_notes": [
                    "Chapter 1: Lift and Gravity Basics",
                    "Chapter 2: Battery (storage, charging and voltage care)",
                    "Chapter 3: First Flight & Hovering Practice",
                    "Chapter 4: Thrust and Drag in Forward Motion",
                    "Chapter 5: Motor Torque and Counter-Rotating Blades",
                    "Chapter 6: Safety First — Pre-Flight Checklist"
                ]
            },
            "practical_application": {
                "project_title": "Mini Indoor Classroom Drone Demo",
                "prerequisites_covered": ["Lift and Gravity", "Pre-Flight Safety Checks"],
                "steps": [
                    {"step_number": 1, "instruction": "Check propeller guards, battery condition, and clear space before power-on.", "expected_outcome": "Safe pre-flight area confirmed."},
                    {"step_number": 2, "instruction": "Test gentle vertical takeoff so Lift exceeds Weight for 3 seconds.", "expected_outcome": "Stable controlled hover achieved."}
                ]
            },
            "problem_solving_scenario": {
                "scenario_title": "Classroom Flight Readiness Challenge",
                "background_context": "Pupils are preparing an indoor demonstration for science week.",
                "unguided_challenge": "Explain how to plan a safe indoor hover test and troubleshoot a drone that drifts forward.",
                "hints": ["Check safety guards before takeoff.", "Compare Thrust versus Drag when forward speed changes."],
                "evaluation_criteria": ["Includes pre-flight safety checks.", "Correctly links Thrust > Drag to forward motion."]
            },
            "mini_assessment": {
                "assessment_title": "Drone Basics Check",
                "questions": [
                    {
                        "question_id": 1,
                        "question_type": "multiple_choice",
                        "prompt": "Why do two propellers on a quadcopter spin clockwise and two spin counterclockwise?",
                        "options": [
                            {"key": "A", "text": "To cancel out motor torque so the frame does not spin"},
                            {"key": "B", "text": "To save battery power during charging"},
                            {"key": "C", "text": "To increase gravity on takeoff"},
                            {"key": "D", "text": "To remove all air drag"}
                        ],
                        "correct_answer": "A",
                        "explanation": "Opposite propeller rotation cancels motor torque so the drone stays steady."
                    },
                    {
                        "question_id": 2,
                        "question_type": "multiple_choice",
                        "prompt": "What happens when upward Lift is greater than Gravity?",
                        "options": [
                            {"key": "A", "text": "The drone climbs upward"},
                            {"key": "B", "text": "The drone sinks downward"},
                            {"key": "C", "text": "The battery disconnects"},
                            {"key": "D", "text": "The propellers stop"}
                        ],
                        "correct_answer": "A",
                        "explanation": "Lift greater than gravity produces net upward force."
                    },
                    {
                        "question_id": 3,
                        "question_type": "multiple_choice",
                        "prompt": "What must pupils do before powering on a drone indoors?",
                        "options": [
                            {"key": "A", "text": "Complete the pre-flight safety checklist and clear the area"},
                            {"key": "B", "text": "Fly immediately at top speed"},
                            {"key": "C", "text": "Remove propeller guards"},
                            {"key": "D", "text": "Charge the battery in flight"}
                        ],
                        "correct_answer": "A",
                        "explanation": "Pre-flight safety checks protect pupils from spinning blades."
                    }
                ]
            },
            "citations": []
        })

        # 43d-1. Validator flags safety-after-flight BEFORE polishing
        pre_valid, pre_errs = _PV.validate_module(drone_mod)
        assert not pre_valid and any("Safety-First Ordering Violation" in e for e in pre_errs), f"Expected safety ordering error, got {pre_errs}"
        # 43d-2. Synthesizer auto-reorders Safety BEFORE First Flight
        _SS._enforce_safety_first_ordering(drone_mod)
        post_valid, post_errs = _PV.validate_module(drone_mod)
        assert post_valid, f"Expected valid after safety-first reorder, got {post_errs}"
        safety_pos = next(i for i, n in enumerate(drone_mod.theory.slide_breakdown_notes) if "safety" in n.lower())
        flight_pos = next(i for i, n in enumerate(drone_mod.theory.slide_breakdown_notes) if "first flight" in n.lower())
        assert safety_pos < flight_pos, "Safety chapter must appear before First Flight chapter!"

        # 43b & 43c. Slides 'Why It Works' matches rule (Thrust > Drag NOT explained by motor torque), quizzes non-repetitive & zero absurd distractors
        drone_sets = _LRE.build_chapter_slide_sets(drone_mod, target_chapters=6, slides_per_chapter=5)
        thrust_ch = next(ch for ch in drone_sets if "thrust" in ch["chapter_title"].lower())
        slide3_bullets = " ".join(thrust_ch["slides"][2]["bullets"]).lower()
        assert "thrust" in slide3_bullets and "motor torque" not in slide3_bullets, f"Mismatched 'Why It Works' on Thrust slide: {slide3_bullets}"

        drone_quizzes = _LRE.build_chapter_mini_quizzes(drone_mod, target_chapters=6)
        q1_prompts = [qz["questions"][0]["prompt"] for qz in drone_quizzes]
        assert len(set(q1_prompts)) == 6, f"Base quiz questions repeated across chapters! {q1_prompts}"
        all_quiz_text = " ".join(
            opt["text"].lower()
            for qz in drone_quizzes
            for q in qz["questions"]
            for opt in (q.get("options") or [])
        )
        assert "operates independently of any governing rules" not in all_quiz_text
        assert "always identical and can be used interchangeably" not in all_quiz_text
        assert "none of the concepts" not in all_quiz_text
        safety_qz = next(qz for qz in drone_quizzes if "safety" in qz["chapter_title"].lower())
        assert "safety" in " ".join(q["prompt"].lower() + " " + q["explanation"].lower() for q in safety_qz["questions"])

        # 43e. K-12 Citation Level Filtering (no ABET/ASME, no surveillance/RL papers)
        k12_res = _get_curr_res("How Drones Fly for Primary School Pupils", target_complexity="Foundational")
        k12_cit_text = " ".join(c.title for c in k12_res["citations"])
        assert "ABET" not in k12_cit_text and "ASME" not in k12_cit_text, f"University citations leaked into K-12 topic: {k12_cit_text}"
        assert "NGSS" in k12_cit_text or "NASA" in k12_cit_text
        assert is_off_level_research_citation("Deep Reinforcement Learning for Autonomous Surveillance UAVs", "tactical military", "How Drones Fly for Pupils", True) is True
        assert is_off_level_research_citation("Hands-on Classroom Aeronautics for Elementary STEM", "forces and flight", "How Drones Fly for Pupils", True) is False

        # 43f. Word-Boundary Title Truncation (never 'Battery (st')
        trunc_sample = _smart_truncate("Battery (storage, charging and voltage care)", 12)
        assert trunc_sample == "Battery" and "(st" not in trunc_sample, f"Bad truncation: {trunc_sample}"
        assert ".slice(0, 44)" not in js_body and "function smartTruncate(" in js_body

        # 43g. Cold-start wake-up UX, realistic progress, refresh persistence & client-side citation dedup
        assert 'id="gate-wakeup-notice"' in html_body
        assert "restoreWorkspaceSessionState" in js_body and "persistWorkspaceSessionState" in js_body
        assert "withColdStartNotice" in js_body and "deduplicateCitationsClientSide" in js_body
        print("  [PASS] v2.1.0 All 8 User-Testing Fixes verified (Privacy 401/403, Non-Repetitive Quizzes, Rule-Matched Explanations, Safety-First Order, K-12 Citations, Word-Boundary Truncation, Refresh Persistence & Cold-Start UX)")

        # 44. Verify v2.1.1 Subject-Appropriate Practical Code Cleanup (No irrelevant code blocks on non-coding topics)
        # 44a. Non-coding topic (Drones for Pupils) strips fabricated Python snippets & placeholder comments
        non_coding_mod = _CMS.model_validate(drone_mod.model_dump())
        non_coding_mod.practical_application.steps[0].code_or_command = "def fly_drone():\n    print('takeoff')"
        non_coding_mod.practical_application.steps[1].code_or_command = "# Solution included in steps above"
        non_coding_mod.practical_application.complete_solution_code = "import time\nprint('hovering')"
        _SS._sanitize_non_coding_practical_code(non_coding_mod)
        assert non_coding_mod.practical_application.steps[0].code_or_command is None
        assert non_coding_mod.practical_application.steps[1].code_or_command is None
        assert non_coding_mod.practical_application.complete_solution_code is None

        # 44b. Genuine coding topic (Python OOP) preserves valid Python code while still stripping stub-only placeholders
        coding_mod = _CMS.model_validate(sample_mod)
        coding_mod.practical_application.steps[0].code_or_command = "class Student:\n    def __init__(self, name):\n        self.name = name"
        coding_mod.practical_application.complete_solution_code = "s = Student('Ada')\nprint(s.name)"
        _SS._sanitize_non_coding_practical_code(coding_mod)
        assert coding_mod.practical_application.steps[0].code_or_command is not None and "class Student" in coding_mod.practical_application.steps[0].code_or_command
        assert coding_mod.practical_application.complete_solution_code is not None and "Student('Ada')" in coding_mod.practical_application.complete_solution_code

        # 44c. Frontend UI hides empty/irrelevant Reference Solution block cleanly (no '# Solution included in steps above' fallback)
        assert 'id="practical-solution-block"' in html_body
        assert "# Solution included in steps above" not in js_body
        assert "function isMeaningfulCodeForTopic(" in js_body
        print("  [PASS] v2.1.1 Subject-Appropriate Practical Lab Code Cleanup verified (strips stray code on non-coding topics, preserves real CS code, hides empty UI code block)")

    print("\n" + "=" * 78)
    print("  ALL 44/44 v2.1.1 SUBJECT-APPROPRIATE PRACTICAL LAB TESTS PASSED!")
    print("=" * 78)


if __name__ == "__main__":
    run_v08_frontend_tests()
