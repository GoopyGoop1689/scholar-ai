import json
import re
from typing import List, Optional, Set
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import (
    enforce_course_ownership,
    enforce_course_read_access,
    get_optional_current_user,
)
from app.models.entities import Course, CourseModule, ModuleVersion, User, SupplementalAsset
from app.schemas.database import (
    CourseCreateRequest, CourseSummaryResponse, CourseDetailResponse,
    CourseModuleResponse, ReorderModulesRequest, ModuleUpdateRequest,
    SupplementalAssetResponse, ModuleVersionSummary, TopicPreviewItem
)
from app.schemas.curriculum import (
    TheorySection, PracticalApplication, ProblemSolvingScenario, MiniAssessment, Citation,
    CourseModuleSchema, GenerationRequest
)
from app.services.exporter import LessonResourceExporter
from app.services.validator import PedagogicalValidator
from app.services.pipeline import CourseGenerationPipeline
from app.services.retrieval import UnidentifiableTopicError, InsufficientSourcesError

router = APIRouter(prefix="/api/courses", tags=["Courses & Modules"])

_DUPLICATE_STOPWORDS = {
    "a", "an", "and", "the", "of", "in", "to", "for", "with", "using", "on", "by",
    "intro", "introduction", "course", "module", "lesson", "unit", "fundamentals",
    "foundational", "intermediate", "advanced", "basics", "guide", "overview", "study"
}


def _tokenize_topic(text: str) -> Set[str]:
    clean = re.sub(r"[^a-z0-9\s]+", " ", (text or "").lower())
    tokens = {t for t in clean.split() if len(t) >= 2 and t not in _DUPLICATE_STOPWORDS}
    if not tokens:
        tokens = {t for t in clean.split() if len(t) >= 2}
    return tokens


def _compute_topic_similarity(topic_a: str, topic_b: str) -> float:
    norm_a = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]+", " ", (topic_a or "").lower())).strip()
    norm_b = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]+", " ", (topic_b or "").lower())).strip()
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0

    tok_a = _tokenize_topic(topic_a)
    tok_b = _tokenize_topic(topic_b)
    if not tok_a or not tok_b:
        return 0.0

    overlap = tok_a & tok_b
    if not overlap:
        return 0.0

    jaccard = len(overlap) / len(tok_a | tok_b)
    containment = len(overlap) / min(len(tok_a), len(tok_b))
    # Weighted blend catches both exact matches and expanded titles like "Python Programming" vs "Intro to Python Programming"
    return round(max(jaccard, 0.72 * containment if len(overlap) >= 2 or len(tok_a) == 1 else jaccard), 2)


class AddTopicToCourseRequest(BaseModel):
    topic: str = Field(..., min_length=3, description="New topic to generate and add to this course")
    additional_notes: Optional[str] = Field(default="", description="Optional subtopics or syllabus notes")
    insert_after_sequence: Optional[int] = Field(
        default=None,
        description="Optional 0-based position to insert after (None = append at end; 0 = insert as Module 1)"
    )
    provider: Optional[str] = Field(default=None)
    model: Optional[str] = Field(default=None)
    allow_low_sources: bool = Field(default=False)


def _build_supplemental_assets_payloads(mod: CourseModuleSchema) -> List[dict]:
    """
    Synthesizes the 3 Supplemental Study Assets (Proposal Page 20 ERD `supplemental_assets` table):
      1. asset_type = 'flashcard'      (Active-Recall Study Flashcards)
      2. asset_type = 'slides'         (Presentation Slide Deck Markdown)
      3. asset_type = 'lecture_script' (Instructor Lecture Script & Lab Facilitation Guide)
    """
    # 1. Active-Recall Study Flashcards
    flashcard_lines = [f"# Active-Recall Study Flashcards: {mod.module_title}\n"]
    for idx, concept in enumerate(mod.theory.foundational_concepts, start=1):
        rule_hint = (
            mod.theory.core_syntax_or_rules[idx - 1]
            if idx - 1 < len(mod.theory.core_syntax_or_rules)
            else mod.theory.core_syntax_or_rules[0]
        )
        flashcard_lines.append(
            f"### Flashcard #{idx}: {concept}\n"
            f"- **Front (Prompt)**: Define *{concept}* and state its core rule/invariant in `{mod.module_title}`.\n"
            f"- **Back (Answer)**: Governed by `{rule_hint}`. Applied directly in `{mod.practical_application.project_title}`.\n"
        )
    for q in mod.mini_assessment.questions:
        flashcard_lines.append(
            f"### Exam Prep Card (Q{q.question_id})\n"
            f"- **Front (Question)**: {q.prompt}\n"
            f"- **Back (Verified Answer — {q.correct_answer})**: {q.explanation}\n"
        )

    # 2. Markdown Presentation Slide Deck
    slide_lines = [f"# Presentation Slide Deck: {mod.module_title}\n"]
    for idx, note in enumerate(mod.theory.slide_breakdown_notes, start=1):
        slide_lines.append(
            f"---\n## Slide {idx}\n"
            f"- **Key Takeaway**: {note}\n"
            f"- **Core Concepts**: {', '.join(mod.theory.foundational_concepts[:3])}\n"
        )
    sol_snippet = (mod.practical_application.complete_solution_code or "").strip()
    sol_md = f"```\n{sol_snippet}\n```\n" if sol_snippet else ""
    slide_lines.append(
        f"---\n## Hands-On Practical Activity: {mod.practical_application.project_title}\n"
        f"- **Verified Prerequisites**: {', '.join(mod.practical_application.prerequisites_covered)}\n"
        f"{sol_md}"
    )

    # 3. Instructor Lecture Script & Lab Facilitation Guide
    script_lines = [
        f"# Instructor Lecture Script & Lab Facilitation Notes: {mod.module_title}\n",
        f"## Part 1: Theoretical Delivery ({mod.theory.title})\n",
        f"**Instructor Narrative**:\n{mod.theory.detailed_explanation}\n",
        "## Part 2: Guided Lab Checkpoints\n",
    ]
    for st in mod.practical_application.steps:
        script_lines.append(
            f"- **Step {st.step_number} ({st.instruction})**: Verify students achieve -> *{st.expected_outcome}*"
        )
    script_lines.append(
        f"\n## Part 3: Coaching the Unguided Challenge ({mod.problem_solving_scenario.scenario_title})\n"
        f"- **Scenario Prompt**: {mod.problem_solving_scenario.unguided_challenge}\n"
        f"- **Coaching Hints**: {'; '.join(mod.problem_solving_scenario.hints)}\n"
        f"- **Grading Rubric**: {'; '.join(mod.problem_solving_scenario.evaluation_criteria)}\n"
    )

    return [
        {"asset_type": "flashcard", "generated_text": "\n".join(flashcard_lines), "file_type": "markdown"},
        {"asset_type": "slides", "generated_text": "\n".join(slide_lines), "file_type": "markdown"},
        {"asset_type": "lecture_script", "generated_text": "\n".join(script_lines), "file_type": "markdown"},
    ]


def _persist_supplemental_assets_for_db_module(db: Session, db_mod: CourseModule, mod: CourseModuleSchema):
    """Creates or refreshes the 3 SupplementalAsset rows in SQLite for a CourseModule."""
    db.query(SupplementalAsset).filter(SupplementalAsset.module_id == db_mod.module_id).delete()
    for item in _build_supplemental_assets_payloads(mod):
        db.add(SupplementalAsset(
            module_id=db_mod.module_id,
            asset_type=item["asset_type"],
            generated_text=item["generated_text"],
            file_type=item["file_type"]
        ))


def record_module_version_snapshot(
    db: Session,
    db_mod: CourseModule,
    change_summary: str = "Module saved",
    author_name: str = "Educator"
) -> ModuleVersion:
    """Appends an immutable version snapshot to `module_versions` (Proposal Page 15)."""
    latest = db.query(ModuleVersion).filter(
        ModuleVersion.module_id == db_mod.module_id
    ).order_by(ModuleVersion.version_number.desc()).first()
    next_ver = (latest.version_number + 1) if latest else 1
    snap = ModuleVersion(
        module_id=db_mod.module_id,
        course_id=db_mod.course_id,
        version_number=next_ver,
        change_summary=(change_summary or "Module snapshot")[:250],
        author_name=(author_name or "Educator")[:115],
        module_title=db_mod.module_title,
        theory_content=db_mod.theory_content,
        practical_project=db_mod.practical_project,
        problem_scenario=db_mod.problem_scenario,
        questions_json=db_mod.questions_json,
        citations_json=db_mod.citations_json
    )
    db.add(snap)
    db.flush()
    return snap


def _serialize_module_response(db_mod: CourseModule) -> CourseModuleResponse:
    """Helper to deserialize database JSON columns and supplemental_assets into a 4-tier response."""
    theory = TheorySection.model_validate_json(db_mod.theory_content)
    practical = PracticalApplication.model_validate_json(db_mod.practical_project)
    scenario = ProblemSolvingScenario.model_validate_json(db_mod.problem_scenario)
    quiz = MiniAssessment.model_validate_json(db_mod.questions_json)
    cits = [Citation.model_validate(c) for c in json.loads(db_mod.citations_json or "[]")]

    if db_mod.supplemental_assets:
        assets_resp = [
            SupplementalAssetResponse(
                asset_id=a.asset_id,
                module_id=a.module_id,
                asset_type=a.asset_type,
                generated_text=a.generated_text,
                file_type=a.file_type
            )
            for a in db_mod.supplemental_assets
        ]
    else:
        # Synthesize default assets for legacy seeded modules if not yet stored
        mod_schema = CourseModuleSchema(
            module_title=db_mod.module_title,
            sequence_order=db_mod.sequence_order,
            theory=theory,
            practical_application=practical,
            problem_solving_scenario=scenario,
            mini_assessment=quiz,
            citations=cits
        )
        assets_resp = [
            SupplementalAssetResponse(
                asset_id=idx,
                module_id=db_mod.module_id,
                asset_type=item["asset_type"],
                generated_text=item["generated_text"],
                file_type=item["file_type"]
            )
            for idx, item in enumerate(_build_supplemental_assets_payloads(mod_schema), start=1)
        ]

    return CourseModuleResponse(
        module_id=db_mod.module_id,
        course_id=db_mod.course_id,
        module_title=db_mod.module_title,
        sequence_order=db_mod.sequence_order,
        theory=theory,
        practical_application=practical,
        problem_solving_scenario=scenario,
        mini_assessment=quiz,
        citations=cits,
        supplemental_assets=assets_resp
    )

def _resolve_source_type(course: Course) -> str:
    if getattr(course, "source_type", None):
        return course.source_type
    if "(Cloned Copy)" in (course.course_title or ""):
        return "community_saved"
    return "self_made"


@router.post("/", response_model=CourseDetailResponse, status_code=status.HTTP_201_CREATED)
def create_course(payload: CourseCreateRequest, db: Session = Depends(get_db)):
    """
    Creates a new course (module) and persists its generated 4-tier topics with sequence_order.
    """
    # Verify creator exists or default to first user
    user = db.query(User).filter(User.user_id == payload.user_id).first()
    if not user:
        user = db.query(User).first()
        if not user:
            raise HTTPException(status_code=400, detail="No educator user profile found in database.")

    course = Course(
        user_id=user.user_id,
        course_title=payload.course_title,
        target_complexity=payload.target_complexity,
        is_published=0,
        source_type="self_made"
    )
    db.add(course)
    db.flush() # Populate course_id

    # Persist modules with ordered sequence
    for idx, mod in enumerate(payload.modules, start=1):
        # Validate schema before persisting
        is_valid, errors = PedagogicalValidator.validate_module(mod)
        if not is_valid:
            db.rollback()
            raise HTTPException(
                status_code=422,
                detail=f"Module '{mod.module_title}' failed pedagogical validation: {errors}"
            )

        citations_data = [c.model_dump() for c in mod.citations]
        db_module = CourseModule(
            course_id=course.course_id,
            module_title=mod.module_title,
            sequence_order=idx,
            theory_content=mod.theory.model_dump_json(),
            practical_project=mod.practical_application.model_dump_json(),
            problem_scenario=mod.problem_solving_scenario.model_dump_json(),
            quiz_type=mod.mini_assessment.questions[0].question_type if mod.mini_assessment.questions else "multiple_choice",
            questions_json=mod.mini_assessment.model_dump_json(),
            citations_json=json.dumps(citations_data)
        )
        db.add(db_module)
        db.flush()
        _persist_supplemental_assets_for_db_module(db, db_module, mod)
        record_module_version_snapshot(db, db_module, "Initial module creation", user.name if user else "Educator")

    db.commit()
    db.refresh(course)
    
    return CourseDetailResponse(
        course_id=course.course_id,
        user_id=course.user_id,
        creator_name=user.name if user else "Educator",
        course_title=course.course_title,
        target_complexity=course.target_complexity,
        is_published=bool(course.is_published),
        source_type=_resolve_source_type(course),
        created_at=course.created_at,
        modules=[_serialize_module_response(m) for m in course.modules]
    )

@router.get("/", response_model=List[CourseSummaryResponse])
def list_courses(
    published_only: bool = Query(False, description="Filter for Community Library courses"),
    user_id: Optional[int] = Query(None, description="Filter courses belonging to a specific educator user_id"),
    search: Optional[str] = Query(None, description="Search course titles (< 1.0s target)"),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Lists courses with strict privacy enforcement (v2.1.0):
      - Unauthenticated callers ALWAYS receive ONLY published Community Library courses (is_published == 1).
      - Authenticated educators see published courses plus their OWN private drafts, never another educator's private drafts.
    """
    query = db.query(Course)

    if published_only:
        query = query.filter(Course.is_published == 1)
        if user_id is not None:
            query = query.filter(Course.user_id == user_id)
    elif current_user is None:
        # Strict privacy: unauthenticated callers can NEVER see private/unpublished courses
        query = query.filter(Course.is_published == 1)
        if user_id is not None:
            query = query.filter(Course.user_id == user_id)
    else:
        if user_id is not None:
            query = query.filter(Course.user_id == user_id)
            if user_id != current_user.user_id:
                query = query.filter(Course.is_published == 1)
        else:
            query = query.filter(
                or_(Course.is_published == 1, Course.user_id == current_user.user_id)
            )

    if search:
        query = query.filter(Course.course_title.ilike(f"%{search}%"))

    courses = query.order_by(Course.created_at.desc()).all()

    return [
        CourseSummaryResponse(
            course_id=c.course_id,
            user_id=c.user_id,
            creator_name=c.creator.name if c.creator else f"Educator #{c.user_id}",
            course_title=c.course_title,
            target_complexity=c.target_complexity,
            is_published=bool(c.is_published),
            source_type=_resolve_source_type(c),
            module_count=len(c.modules),
            topic_previews=[
                TopicPreviewItem(
                    module_id=m.module_id,
                    sequence_order=m.sequence_order,
                    module_title=m.module_title
                )
                for m in sorted(c.modules, key=lambda x: x.sequence_order)
            ],
            created_at=c.created_at
        )
        for c in courses
    ]


@router.get("/check-duplicate")
def check_duplicate_course_or_topic(
    user_id: int = Query(..., description="Active educator user_id"),
    topic: str = Query(..., description="Topic being entered by the educator"),
    target_complexity: str = Query("Foundational", description="Selected academic level"),
    course_id: Optional[int] = Query(None, description="Optional existing course_id if adding a new topic to a course"),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Detects whether the educator has already generated a course or module covering the same topic.
    Per Capstone Proposal Pages 15-16 (version-control, adjustable complexity) & Page 18 (educator final control),
    duplicates trigger a soft warning with quick actions (Open Existing / Add as Module / Create Separate Version)
    rather than a hard block.
    """
    clean_topic = (topic or "").strip()
    if len(clean_topic) < 3:
        return {
            "has_duplicate": False,
            "duplicate_scope": "none",
            "allow_proceed": True,
            "proposal_policy": "Proposal Pages 15-16 & 20: Multiple course versions/levels are allowed with soft duplicate warning.",
            "warning_message": "",
            "matches": []
        }

    # Case 1: Checking for overlapping module inside a specific existing course
    if course_id is not None:
        course = db.query(Course).filter(Course.course_id == course_id).first()
        if not course:
            raise HTTPException(status_code=404, detail=f"Course with ID {course_id} not found.")
        enforce_course_read_access(current_user, course.user_id, bool(course.is_published))
        mod_matches = []
        for m in sorted(course.modules, key=lambda x: x.sequence_order):
            sim = _compute_topic_similarity(clean_topic, m.module_title)
            if sim >= 0.55:
                mod_matches.append({
                    "course_id": course.course_id,
                    "course_title": course.course_title,
                    "module_id": m.module_id,
                    "module_title": m.module_title,
                    "sequence_order": m.sequence_order,
                    "target_complexity": course.target_complexity,
                    "similarity_score": sim,
                    "same_complexity": True
                })
        mod_matches.sort(key=lambda x: x["similarity_score"], reverse=True)
        has_dup = len(mod_matches) > 0
        top = mod_matches[0] if has_dup else None
        return {
            "has_duplicate": has_dup,
            "duplicate_scope": "same_course_module" if has_dup else "none",
            "allow_proceed": True,
            "proposal_policy": "Proposal Page 20: Courses contain sequential CourseModules; overlapping modules trigger a continuity warning.",
            "warning_message": (
                f"Module #{top['sequence_order']} ('{top['module_title']}') in this course already covers a very similar topic "
                f"({int(top['similarity_score'] * 100)}% match). You can open/edit that module or still add this as a distinct follow-up unit."
                if has_dup else ""
            ),
            "matches": mod_matches[:5]
        }

    # Case 2: Checking against courses owned by this educator (private courses only visible to authenticated owner)
    user_courses_q = db.query(Course).filter(Course.user_id == user_id)
    if current_user is None or current_user.user_id != user_id:
        user_courses_q = user_courses_q.filter(Course.is_published == 1)
    user_courses = user_courses_q.order_by(Course.created_at.desc()).all()
    matches = []
    for c in user_courses:
        title_sim = _compute_topic_similarity(clean_topic, c.course_title)
        best_mod_sim = 0.0
        best_mod_title = None
        best_mod_id = None
        for m in c.modules:
            msim = _compute_topic_similarity(clean_topic, m.module_title)
            if msim > best_mod_sim:
                best_mod_sim = msim
                best_mod_title = m.module_title
                best_mod_id = m.module_id
        best_sim = max(title_sim, best_mod_sim)
        if best_sim >= 0.55:
            same_level = (c.target_complexity or "").strip().lower() == (target_complexity or "").strip().lower()
            matches.append({
                "course_id": c.course_id,
                "course_title": c.course_title,
                "target_complexity": c.target_complexity,
                "module_count": len(c.modules),
                "first_module_id": c.modules[0].module_id if c.modules else None,
                "matching_module_id": best_mod_id,
                "matching_module_title": best_mod_title,
                "similarity_score": best_sim,
                "same_complexity": same_level
            })

    matches.sort(key=lambda x: (x["same_complexity"], x["similarity_score"]), reverse=True)
    if not matches:
        return {
            "has_duplicate": False,
            "duplicate_scope": "none",
            "allow_proceed": True,
            "proposal_policy": "Proposal Pages 15-16 & 20: Multiple course versions/levels are allowed with soft duplicate warning.",
            "warning_message": "",
            "matches": []
        }

    top = matches[0]
    if top["same_complexity"]:
        scope = "same_level_course"
        msg = (
            f"You already created a {top['target_complexity']} course on this topic: "
            f"'{top['course_title']}' ({int(top['similarity_score'] * 100)}% match, {top['module_count']} module(s)). "
            "To avoid accidental double generation, you can open that course, add this topic as a new module inside it, "
            "or continue creating a separate course version."
        )
    else:
        scope = "different_level_variant"
        msg = (
            f"You already have a {top['target_complexity']} course covering a related topic: '{top['course_title']}'. "
            f"Creating a {target_complexity} version is supported for multi-level curricula (Proposal Pages 15-16)."
        )

    return {
        "has_duplicate": True,
        "duplicate_scope": scope,
        "allow_proceed": True,
        "proposal_policy": "Proposal Pages 15-16 & 18: Soft warning prevents accidental double generation while preserving version-control & multi-level variants.",
        "warning_message": msg,
        "matches": matches[:5]
    }


@router.get("/{course_id}", response_model=CourseDetailResponse)
def get_course_detail(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Retrieves full course detail with all 4-tier modules in sequence_order.
    Private/unpublished courses require the authenticated owner's Bearer JWT token.
    """
    course = db.query(Course).filter(Course.course_id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail=f"Course with ID {course_id} not found.")
    enforce_course_read_access(current_user, course.user_id, bool(course.is_published))

    return CourseDetailResponse(
        course_id=course.course_id,
        user_id=course.user_id,
        creator_name=course.creator.name if course.creator else f"Educator #{course.user_id}",
        course_title=course.course_title,
        target_complexity=course.target_complexity,
        is_published=bool(course.is_published),
        source_type=_resolve_source_type(course),
        created_at=course.created_at,
        modules=[
            _serialize_module_response(m)
            for m in sorted(course.modules, key=lambda x: x.sequence_order)
        ]
    )

@router.post("/{course_id}/clone", response_model=CourseDetailResponse, status_code=status.HTTP_201_CREATED)
def clone_course_to_user(
    course_id: int,
    target_user_id: int = Query(..., description="User ID of the educator cloning the course"),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Clones a published Community Library course (and all of its 4-tier modules) into the target
    educator's private course repository so they can customize or reorder it independently.
    """
    source_course = db.query(Course).filter(Course.course_id == course_id).first()
    if not source_course:
        raise HTTPException(status_code=404, detail="Source course not found.")
    enforce_course_read_access(current_user, source_course.user_id, bool(source_course.is_published))

    target_user = db.query(User).filter(User.user_id == target_user_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail=f"Target educator user_id {target_user_id} not found.")

    cloned_course = Course(
        user_id=target_user.user_id,
        course_title=f"{source_course.course_title} (Cloned Copy)",
        target_complexity=source_course.target_complexity,
        is_published=0,
        source_type="community_saved"
    )
    db.add(cloned_course)
    db.flush()

    sorted_source_mods = sorted(source_course.modules, key=lambda x: x.sequence_order)
    for idx, m in enumerate(sorted_source_mods, start=1):
        new_mod = CourseModule(
            course_id=cloned_course.course_id,
            module_title=m.module_title,
            sequence_order=idx,
            theory_content=m.theory_content,
            practical_project=m.practical_project,
            problem_scenario=m.problem_scenario,
            quiz_type=m.quiz_type,
            questions_json=m.questions_json,
            citations_json=m.citations_json
        )
        db.add(new_mod)
        db.flush()
        for sa in m.supplemental_assets:
            db.add(SupplementalAsset(
                module_id=new_mod.module_id,
                asset_type=sa.asset_type,
                generated_text=sa.generated_text,
                file_type=sa.file_type
            ))
        record_module_version_snapshot(db, new_mod, "Cloned from Community Library", target_user.name)

    db.commit()
    db.refresh(cloned_course)

    return CourseDetailResponse(
        course_id=cloned_course.course_id,
        user_id=cloned_course.user_id,
        creator_name=target_user.name,
        course_title=cloned_course.course_title,
        target_complexity=cloned_course.target_complexity,
        is_published=bool(cloned_course.is_published),
        source_type=_resolve_source_type(cloned_course),
        created_at=cloned_course.created_at,
        modules=[
            _serialize_module_response(m)
            for m in sorted(cloned_course.modules, key=lambda x: x.sequence_order)
        ]
    )

@router.put("/{course_id}/publish")
def toggle_publish_status(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Publishes or unpublishes a course to the shared Community Library.
    """
    course = db.query(Course).filter(Course.course_id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found.")
    enforce_course_ownership(current_user, course.user_id)

    course.is_published = 0 if course.is_published == 1 else 1
    db.commit()
    db.refresh(course)
    return {
        "course_id": course.course_id,
        "is_published": bool(course.is_published),
        "message": "Course published to Community Library" if course.is_published else "Course changed to private draft"
    }

@router.put("/{course_id}/reorder")
def reorder_course_modules(
    course_id: int,
    payload: ReorderModulesRequest,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Updates the sequence_order attribute of modules to support dynamic drag-and-drop reorganization.
    """
    course = db.query(Course).filter(Course.course_id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found.")
    enforce_course_ownership(current_user, course.user_id)

    existing_modules = {m.module_id: m for m in course.modules}
    for item in payload.reorder_list:
        if item.module_id not in existing_modules:
            raise HTTPException(
                status_code=400,
                detail=f"Module ID {item.module_id} does not belong to course {course_id}."
            )
        existing_modules[item.module_id].sequence_order = item.new_sequence_order

    db.commit()
    return {"status": "success", "message": "Module sequence orders updated successfully."}

@router.put("/{course_id}/modules/{module_id}", response_model=CourseModuleResponse)
def update_module_override(
    course_id: int,
    module_id: int,
    payload: ModuleUpdateRequest,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Manual Educator Override: Allows the educator to edit or update specific segments
    of a generated module, verifying pedagogical consistency and recording a version snapshot before saving.
    """
    db_mod = db.query(CourseModule).filter(
        CourseModule.module_id == module_id,
        CourseModule.course_id == course_id
    ).first()
    if not db_mod:
        raise HTTPException(status_code=404, detail="Module not found in this course.")
    if db_mod.course:
        enforce_course_ownership(current_user, db_mod.course.user_id)

    # Ensure pre-edit v1 baseline exists if module predates version history
    if not db.query(ModuleVersion).filter(ModuleVersion.module_id == db_mod.module_id).first():
        baseline_author = db_mod.course.creator.name if (db_mod.course and db_mod.course.creator) else "Educator"
        record_module_version_snapshot(db, db_mod, "Initial baseline snapshot", baseline_author)

    # Reconstruct module schema to validate changes
    current_module = CourseModuleSchema(
        module_title=payload.module_title or db_mod.module_title,
        sequence_order=db_mod.sequence_order,
        theory=payload.theory or TheorySection.model_validate_json(db_mod.theory_content),
        practical_application=payload.practical_application or PracticalApplication.model_validate_json(db_mod.practical_project),
        problem_solving_scenario=payload.problem_solving_scenario or ProblemSolvingScenario.model_validate_json(db_mod.problem_scenario),
        mini_assessment=payload.mini_assessment or MiniAssessment.model_validate_json(db_mod.questions_json),
        citations=payload.citations or [Citation.model_validate(c) for c in json.loads(db_mod.citations_json or "[]")]
    )

    # Validate pedagogical constraints
    is_valid, errors = PedagogicalValidator.validate_module(current_module)
    if not is_valid:
        raise HTTPException(
            status_code=422,
            detail={"message": "Manual override violates pedagogical rules", "errors": errors}
        )

    # Commit updates
    if payload.module_title:
        db_mod.module_title = payload.module_title
    if payload.theory:
        db_mod.theory_content = payload.theory.model_dump_json()
    if payload.practical_application:
        db_mod.practical_project = payload.practical_application.model_dump_json()
    if payload.problem_solving_scenario:
        db_mod.problem_scenario = payload.problem_solving_scenario.model_dump_json()
    if payload.mini_assessment:
        db_mod.questions_json = payload.mini_assessment.model_dump_json()
    if payload.citations is not None:
        db_mod.citations_json = json.dumps([c.model_dump() for c in payload.citations])

    _persist_supplemental_assets_for_db_module(db, db_mod, current_module)
    author_label = current_user.name if current_user else (
        db_mod.course.creator.name if (db_mod.course and db_mod.course.creator) else "Educator"
    )
    record_module_version_snapshot(db, db_mod, payload.change_summary or "Manual educator edit", author_label)
    db.commit()
    db.refresh(db_mod)
    return _serialize_module_response(db_mod)


def _insert_module_at_position(
    db: Session,
    course: Course,
    mod: CourseModuleSchema,
    insert_after_sequence: Optional[int] = None
) -> CourseModule:
    """
    Inserts a validated CourseModule into `course` at the requested sequence position
    (or appends at N + 1 when insert_after_sequence is None), shifting subsequent modules
    atomically so sequence_order stays contiguous (1..N).
    """
    sorted_existing = sorted(course.modules, key=lambda x: x.sequence_order)
    for idx, existing_m in enumerate(sorted_existing, start=1):
        existing_m.sequence_order = idx

    if insert_after_sequence is None or insert_after_sequence >= len(sorted_existing):
        target_seq = len(sorted_existing) + 1
    else:
        target_seq = max(1, int(insert_after_sequence) + 1)
        for existing_m in sorted_existing:
            if existing_m.sequence_order >= target_seq:
                existing_m.sequence_order += 1

    db_module = CourseModule(
        course_id=course.course_id,
        module_title=mod.module_title,
        sequence_order=target_seq,
        theory_content=mod.theory.model_dump_json(),
        practical_project=mod.practical_application.model_dump_json(),
        problem_scenario=mod.problem_solving_scenario.model_dump_json(),
        quiz_type=mod.mini_assessment.questions[0].question_type if mod.mini_assessment.questions else "multiple_choice",
        questions_json=mod.mini_assessment.model_dump_json(),
        citations_json=json.dumps([c.model_dump() for c in mod.citations])
    )
    db.add(db_module)
    db.flush()
    _persist_supplemental_assets_for_db_module(db, db_module, mod)
    author_name = course.creator.name if course.creator else "Educator"
    record_module_version_snapshot(db, db_module, "Added module to course", author_name)
    return db_module


def _build_prior_course_context_prompt(course: Course) -> str:
    """
    Extracts existing module titles, taught foundational concepts, and core rules from a Course
    so newly added topics build seamlessly on prior material without duplicating earlier lessons.
    """
    sorted_mods = sorted(course.modules, key=lambda x: x.sequence_order)
    if not sorted_mods:
        return ""

    lines = [
        "[PRIOR COURSE CONTEXT — CONTINUITY & NON-DUPLICATION DIRECTIVE]",
        f"Parent Course Title: {course.course_title}",
        f"Parent Course Academic Level: {course.target_complexity}",
        "Existing Modules Already Covered in This Course:"
    ]
    all_prior_concepts: List[str] = []
    for m in sorted_mods:
        try:
            theory = TheorySection.model_validate_json(m.theory_content)
            concepts = list(theory.foundational_concepts or [])
            all_prior_concepts.extend(concepts)
            lines.append(
                f"  - Module {m.sequence_order}: {m.module_title} "
                f"(Concepts already taught: {', '.join(concepts[:6])})"
            )
        except Exception:
            lines.append(f"  - Module {m.sequence_order}: {m.module_title}")

    dedup_concepts = list(dict.fromkeys(all_prior_concepts))[:18]
    if dedup_concepts:
        lines.append(f"Cumulative Prior Knowledge Assumed: {', '.join(dedup_concepts)}")
    lines.append(
        "PEDAGOGICAL CONTINUITY RULES:\n"
        "1. Do NOT re-teach the prior modules above from scratch; build progressively upon them.\n"
        "2. Match the exact discipline, programming language/domain conventions, and academic level "
        f"({course.target_complexity}) of '{course.course_title}'.\n"
        "3. Explicitly connect the new topic's concepts and hands-on lab to the established course progression."
    )
    return "\n".join(lines)


@router.post("/{course_id}/modules", response_model=CourseDetailResponse, status_code=status.HTTP_201_CREATED)
def append_module_to_course(
    course_id: int,
    mod: CourseModuleSchema,
    insert_after_sequence: Optional[int] = Query(
        None,
        description="Optional sequence position to insert after (None = append at end)"
    ),
    db: Session = Depends(get_db)
):
    """
    Appends or inserts a newly generated 4-tier module into an existing course,
    and automatically populates its 3 Supplemental Study Assets in the `supplemental_assets` table.
    """
    course = db.query(Course).filter(Course.course_id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail=f"Course with ID {course_id} not found.")

    is_valid, errors = PedagogicalValidator.validate_module(mod)
    if not is_valid:
        raise HTTPException(
            status_code=422,
            detail=f"Module '{mod.module_title}' failed pedagogical validation: {errors}"
        )

    _insert_module_at_position(db, course, mod, insert_after_sequence=insert_after_sequence)
    db.commit()
    db.refresh(course)

    return CourseDetailResponse(
        course_id=course.course_id,
        user_id=course.user_id,
        creator_name=course.creator.name if course.creator else f"Educator #{course.user_id}",
        course_title=course.course_title,
        target_complexity=course.target_complexity,
        is_published=bool(course.is_published),
        source_type=_resolve_source_type(course),
        created_at=course.created_at,
        modules=[
            _serialize_module_response(m)
            for m in sorted(course.modules, key=lambda x: x.sequence_order)
        ]
    )


@router.post("/{course_id}/generate-module", status_code=status.HTTP_201_CREATED)
async def generate_and_add_topic_to_course(
    course_id: int,
    payload: AddTopicToCourseRequest,
    db: Session = Depends(get_db)
):
    """
    Context-Aware Incremental Course Expansion:
    1. Reads all existing modules of `course_id` to construct a PRIOR COURSE CONTEXT directive.
    2. Inherits the parent course's `target_complexity` and domain continuity.
    3. Executes the full Stage 1 -> Stage 2 -> Stage 3A/3B CourseGenerationPipeline.
    4. Atomically inserts the new module at `insert_after_sequence` (or end) and syncs supplemental assets.
    """
    course = db.query(Course).filter(Course.course_id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail=f"Course with ID {course_id} not found.")

    prior_context = _build_prior_course_context_prompt(course)
    combined_notes = "\n\n".join(
        part for part in [prior_context, (payload.additional_notes or "").strip()] if part
    )

    gen_req = GenerationRequest(
        topic=payload.topic.strip(),
        target_complexity=course.target_complexity or "Foundational",
        additional_notes=combined_notes,
        provider=payload.provider,
        model=payload.model,
        allow_low_sources=bool(payload.allow_low_sources)
    )

    try:
        gen_pipeline = CourseGenerationPipeline()
        gen_result = await gen_pipeline.execute(gen_req)
    except UnidentifiableTopicError as topic_err:
        raise HTTPException(status_code=422, detail=str(topic_err))
    except InsufficientSourcesError as src_err:
        raise HTTPException(status_code=409, detail=src_err.payload)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to generate new topic for course: {exc}")

    if not gen_result.success or not gen_result.module:
        raise HTTPException(
            status_code=422,
            detail=f"New topic failed pedagogical validation: {gen_result.validation_messages}"
        )

    db_new_mod = _insert_module_at_position(
        db, course, gen_result.module, insert_after_sequence=payload.insert_after_sequence
    )
    db.commit()
    db.refresh(course)
    db.refresh(db_new_mod)

    course_resp = CourseDetailResponse(
        course_id=course.course_id,
        user_id=course.user_id,
        creator_name=course.creator.name if course.creator else f"Educator #{course.user_id}",
        course_title=course.course_title,
        target_complexity=course.target_complexity,
        is_published=bool(course.is_published),
        source_type=_resolve_source_type(course),
        created_at=course.created_at,
        modules=[
            _serialize_module_response(m)
            for m in sorted(course.modules, key=lambda x: x.sequence_order)
        ]
    )

    return {
        "status": "success",
        "course": course_resp.model_dump(),
        "new_module": _serialize_module_response(db_new_mod).model_dump(),
        "prior_modules_count": max(0, len(course.modules) - 1),
        "generation_telemetry": {
            "provider_used": gen_result.provider_used,
            "model_used": gen_result.model_used,
            "validator_model_used": gen_result.validator_model_used,
            "peer_validation_report": gen_result.peer_validation_report.model_dump() if gen_result.peer_validation_report else None,
            "latency_seconds": gen_result.latency_seconds,
            "retry_count": gen_result.retry_count,
            "retrieval_source_used": gen_result.retrieval_source_used,
            "external_resources_found": gen_result.external_resources_found
        }
    }


@router.delete("/{course_id}")
def delete_course(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Deletes a course and cascades deletion of its modules, version history, and supplemental assets.
    """
    course = db.query(Course).filter(Course.course_id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail=f"Course with ID {course_id} not found.")
    enforce_course_ownership(current_user, course.user_id)
    title = course.course_title
    db.delete(course)
    db.commit()
    return {"status": "deleted", "course_id": course_id, "course_title": title}


@router.delete("/{course_id}/modules/{module_id}")
def delete_course_module(
    course_id: int,
    module_id: int,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Deletes a single module from a course and re-normalizes remaining sequence_order values (1..N).
    """
    db_mod = db.query(CourseModule).filter(
        CourseModule.course_id == course_id,
        CourseModule.module_id == module_id
    ).first()
    if not db_mod:
        raise HTTPException(status_code=404, detail="Module not found in this course.")
    if db_mod.course:
        enforce_course_ownership(current_user, db_mod.course.user_id)

    title = db_mod.module_title
    db.delete(db_mod)
    db.flush()

    remaining = db.query(CourseModule).filter(
        CourseModule.course_id == course_id
    ).order_by(CourseModule.sequence_order.asc()).all()
    for idx, m in enumerate(remaining, start=1):
        m.sequence_order = idx

    db.commit()
    return {
        "status": "deleted",
        "course_id": course_id,
        "deleted_module_id": module_id,
        "deleted_module_title": title,
        "remaining_modules": len(remaining)
    }


@router.get("/{course_id}/modules/{module_id}/versions", response_model=List[ModuleVersionSummary])
def list_module_versions(
    course_id: int,
    module_id: int,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Returns non-destructive version history snapshots for a module (newest first, Proposal Page 15).
    Automatically backfills a v1 baseline snapshot for legacy modules that predate version tracking.
    """
    db_mod = db.query(CourseModule).filter(
        CourseModule.course_id == course_id,
        CourseModule.module_id == module_id
    ).first()
    if not db_mod:
        raise HTTPException(status_code=404, detail="Module not found in this course.")
    if db_mod.course:
        enforce_course_read_access(current_user, db_mod.course.user_id, bool(db_mod.course.is_published))

    versions = db.query(ModuleVersion).filter(
        ModuleVersion.module_id == module_id
    ).order_by(ModuleVersion.version_number.desc()).all()

    if not versions:
        author = db_mod.course.creator.name if (db_mod.course and db_mod.course.creator) else "Educator"
        baseline = record_module_version_snapshot(db, db_mod, "Initial baseline snapshot", author)
        db.commit()
        db.refresh(baseline)
        versions = [baseline]

    out: List[ModuleVersionSummary] = []
    for v in versions:
        ch_count = 0
        q_count = 0
        try:
            th = TheorySection.model_validate_json(v.theory_content)
            ch_count = len(th.slide_breakdown_notes or [])
        except Exception:
            pass
        try:
            qz = MiniAssessment.model_validate_json(v.questions_json)
            q_count = len(qz.questions or [])
        except Exception:
            pass
        out.append(ModuleVersionSummary(
            version_id=v.version_id,
            module_id=v.module_id,
            course_id=v.course_id,
            version_number=v.version_number,
            change_summary=v.change_summary,
            author_name=v.author_name,
            module_title=v.module_title,
            chapter_count=ch_count,
            quiz_question_count=q_count,
            created_at=v.created_at
        ))
    return out


@router.post("/{course_id}/modules/{module_id}/versions/{version_id}/restore", response_model=CourseModuleResponse)
def restore_module_version(
    course_id: int,
    module_id: int,
    version_id: int,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Non-destructively restores a CourseModule to any previous snapshot from `module_versions`,
    refreshes supplemental_assets, and records a new version entry (`Restored from vN`).
    """
    db_mod = db.query(CourseModule).filter(
        CourseModule.course_id == course_id,
        CourseModule.module_id == module_id
    ).first()
    if not db_mod:
        raise HTTPException(status_code=404, detail="Module not found in this course.")
    if db_mod.course:
        enforce_course_ownership(current_user, db_mod.course.user_id)

    snap = db.query(ModuleVersion).filter(
        ModuleVersion.version_id == version_id,
        ModuleVersion.module_id == module_id
    ).first()
    if not snap:
        raise HTTPException(status_code=404, detail=f"Version snapshot #{version_id} not found for this module.")

    db_mod.module_title = snap.module_title
    db_mod.theory_content = snap.theory_content
    db_mod.practical_project = snap.practical_project
    db_mod.problem_scenario = snap.problem_scenario
    db_mod.questions_json = snap.questions_json
    db_mod.citations_json = snap.citations_json

    restored_schema = CourseModuleSchema(
        module_title=db_mod.module_title,
        sequence_order=db_mod.sequence_order,
        theory=TheorySection.model_validate_json(db_mod.theory_content),
        practical_application=PracticalApplication.model_validate_json(db_mod.practical_project),
        problem_solving_scenario=ProblemSolvingScenario.model_validate_json(db_mod.problem_scenario),
        mini_assessment=MiniAssessment.model_validate_json(db_mod.questions_json),
        citations=[Citation.model_validate(c) for c in json.loads(db_mod.citations_json or "[]")]
    )
    _persist_supplemental_assets_for_db_module(db, db_mod, restored_schema)
    author_label = current_user.name if current_user else (
        db_mod.course.creator.name if (db_mod.course and db_mod.course.creator) else "Educator"
    )
    record_module_version_snapshot(db, db_mod, f"Restored from v{snap.version_number}", author_label)
    db.commit()
    db.refresh(db_mod)
    return _serialize_module_response(db_mod)


@router.get("/{course_id}/export")
def export_full_course_package(
    course_id: int,
    format_type: str = Query("zip", description="'zip' (Complete Bundle), 'pptx' (Master Course Deck), or 'pdf' (Course Handbook)"),
    slides_per_chapter: int = Query(5, ge=3, le=10),
    template_id: Optional[str] = Query(None, description="Optional uploaded .pptx slide template_id"),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    """
    Multi-Module Course Combined Export (Proposal Page 15):
    Exports an entire course (all sequential modules combined) as:
      - `zip`  : Complete Teaching Bundle (Handbook PDF + Master PPTX + per-module slides/quizzes/Google Forms/CSV)
      - `pptx` : Combined Master Course PowerPoint Deck
      - `pdf`  : Complete Multi-Module Course Handbook PDF
    Private/unpublished courses require the authenticated owner's Bearer JWT token.
    """
    course = db.query(Course).filter(Course.course_id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail=f"Course with ID {course_id} not found.")
    enforce_course_read_access(current_user, course.user_id, bool(course.is_published))

    sorted_db_mods = sorted(course.modules, key=lambda x: x.sequence_order)
    if not sorted_db_mods:
        raise HTTPException(status_code=400, detail="This course has no modules to export yet.")

    mod_schemas: List[CourseModuleSchema] = []
    for m in sorted_db_mods:
        mod_schemas.append(CourseModuleSchema(
            module_title=m.module_title,
            sequence_order=m.sequence_order,
            target_complexity=course.target_complexity or "Intermediate",
            theory=TheorySection.model_validate_json(m.theory_content),
            practical_application=PracticalApplication.model_validate_json(m.practical_project),
            problem_solving_scenario=ProblemSolvingScenario.model_validate_json(m.problem_scenario),
            mini_assessment=MiniAssessment.model_validate_json(m.questions_json),
            citations=[Citation.model_validate(c) for c in json.loads(m.citations_json or "[]")]
        ))

    creator_name = course.creator.name if course.creator else f"Educator #{course.user_id}"
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", (course.course_title or "scholar_ai_course").lower()).strip("_")[:50] or "course"
    fmt = (format_type or "zip").strip().lower()

    if fmt == "pptx":
        content = LessonResourceExporter.generate_course_master_pptx_bytes(
            course_title=course.course_title,
            target_complexity=course.target_complexity or "Intermediate",
            creator_name=creator_name,
            modules=mod_schemas,
            slides_per_chapter=slides_per_chapter,
            template_id=template_id
        )
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            headers={"Content-Disposition": f'attachment; filename="{slug}_master_course.pptx"'}
        )

    if fmt == "pdf":
        content = LessonResourceExporter.generate_course_handbook_pdf_bytes(
            course_title=course.course_title,
            target_complexity=course.target_complexity or "Intermediate",
            creator_name=creator_name,
            modules=mod_schemas
        )
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{slug}_course_handbook.pdf"'}
        )

    if fmt == "zip":
        content = LessonResourceExporter.generate_course_bundle_zip_bytes(
            course_title=course.course_title,
            target_complexity=course.target_complexity or "Intermediate",
            creator_name=creator_name,
            modules=mod_schemas,
            slides_per_chapter=slides_per_chapter,
            template_id=template_id
        )
        return Response(
            content=content,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{slug}_complete_course_bundle.zip"'}
        )

    raise HTTPException(status_code=400, detail=f"Unsupported export format '{fmt}'. Use 'zip', 'pptx', or 'pdf'.")


@router.post("/{course_id}/modules/{module_id}/assets", response_model=List[SupplementalAssetResponse])
def regenerate_module_supplemental_assets(
    course_id: int,
    module_id: int,
    db: Session = Depends(get_db)
):
    """
    Generates or refreshes the 3 Supplemental Study Assets ('flashcard', 'slides', 'lecture_script')
    for a persisted CourseModule in the SQLite `supplemental_assets` table (Proposal Page 20 ERD).
    """
    db_mod = db.query(CourseModule).filter(
        CourseModule.module_id == module_id,
        CourseModule.course_id == course_id
    ).first()
    if not db_mod:
        raise HTTPException(status_code=404, detail="Module not found in this course.")

    mod_schema = CourseModuleSchema(
        module_title=db_mod.module_title,
        sequence_order=db_mod.sequence_order,
        theory=TheorySection.model_validate_json(db_mod.theory_content),
        practical_application=PracticalApplication.model_validate_json(db_mod.practical_project),
        problem_solving_scenario=ProblemSolvingScenario.model_validate_json(db_mod.problem_scenario),
        mini_assessment=MiniAssessment.model_validate_json(db_mod.questions_json),
        citations=[Citation.model_validate(c) for c in json.loads(db_mod.citations_json or "[]")]
    )
    _persist_supplemental_assets_for_db_module(db, db_mod, mod_schema)
    db.commit()
    db.refresh(db_mod)

    return [
        SupplementalAssetResponse(
            asset_id=a.asset_id,
            module_id=a.module_id,
            asset_type=a.asset_type,
            generated_text=a.generated_text,
            file_type=a.file_type
        )
        for a in db_mod.supplemental_assets
    ]
