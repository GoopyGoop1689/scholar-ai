import json
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models.entities import Course, CourseModule, User
from app.schemas.database import (
    CourseCreateRequest, CourseSummaryResponse, CourseDetailResponse,
    CourseModuleResponse, ReorderModulesRequest, ModuleUpdateRequest
)
from app.schemas.curriculum import (
    TheorySection, PracticalApplication, ProblemSolvingScenario, MiniAssessment, Citation, CourseModuleSchema
)
from app.services.validator import PedagogicalValidator

router = APIRouter(prefix="/api/courses", tags=["Courses & Modules"])

def _serialize_module_response(db_mod: CourseModule) -> CourseModuleResponse:
    """Helper to deserialize database JSON columns into strongly typed 4-tier response."""
    return CourseModuleResponse(
        module_id=db_mod.module_id,
        course_id=db_mod.course_id,
        module_title=db_mod.module_title,
        sequence_order=db_mod.sequence_order,
        theory=TheorySection.model_validate_json(db_mod.theory_content),
        practical_application=PracticalApplication.model_validate_json(db_mod.practical_project),
        problem_solving_scenario=ProblemSolvingScenario.model_validate_json(db_mod.problem_scenario),
        mini_assessment=MiniAssessment.model_validate_json(db_mod.questions_json),
        citations=[Citation.model_validate(c) for c in json.loads(db_mod.citations_json or "[]")]
    )

@router.post("/", response_model=CourseDetailResponse, status_code=status.HTTP_201_CREATED)
def create_course(payload: CourseCreateRequest, db: Session = Depends(get_db)):
    """
    Creates a new course and persists its generated 4-tier modules with sequence_order.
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
        is_published=0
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

    db.commit()
    db.refresh(course)
    
    return CourseDetailResponse(
        course_id=course.course_id,
        user_id=course.user_id,
        creator_name=user.name if user else "Educator",
        course_title=course.course_title,
        target_complexity=course.target_complexity,
        is_published=bool(course.is_published),
        created_at=course.created_at,
        modules=[_serialize_module_response(m) for m in course.modules]
    )

@router.get("/", response_model=List[CourseSummaryResponse])
def list_courses(
    published_only: bool = Query(False, description="Filter for Community Library courses"),
    user_id: Optional[int] = Query(None, description="Filter courses belonging to a specific educator user_id"),
    search: Optional[str] = Query(None, description="Search course titles (< 1.0s target)"),
    db: Session = Depends(get_db)
):
    """
    Lists courses with optional per-user isolation (user_id), Community Library filtering (published_only),
    and indexed title search.
    """
    query = db.query(Course)
    if published_only:
        query = query.filter(Course.is_published == 1)
    if user_id is not None:
        query = query.filter(Course.user_id == user_id)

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
            module_count=len(c.modules),
            created_at=c.created_at
        )
        for c in courses
    ]

@router.get("/{course_id}", response_model=CourseDetailResponse)
def get_course_detail(course_id: int, db: Session = Depends(get_db)):
    """
    Retrieves full course detail with all 4-tier modules in sequence_order.
    """
    course = db.query(Course).filter(Course.course_id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail=f"Course with ID {course_id} not found.")

    return CourseDetailResponse(
        course_id=course.course_id,
        user_id=course.user_id,
        creator_name=course.creator.name if course.creator else f"Educator #{course.user_id}",
        course_title=course.course_title,
        target_complexity=course.target_complexity,
        is_published=bool(course.is_published),
        created_at=course.created_at,
        modules=[_serialize_module_response(m) for m in course.modules]
    )

@router.post("/{course_id}/clone", response_model=CourseDetailResponse, status_code=status.HTTP_201_CREATED)
def clone_course_to_user(
    course_id: int,
    target_user_id: int = Query(..., description="User ID of the educator cloning the course"),
    db: Session = Depends(get_db)
):
    """
    Clones a published Community Library course (and all of its 4-tier modules) into the target
    educator's private course repository so they can customize or reorder it independently.
    """
    source_course = db.query(Course).filter(Course.course_id == course_id).first()
    if not source_course:
        raise HTTPException(status_code=404, detail="Source course not found.")

    target_user = db.query(User).filter(User.user_id == target_user_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail=f"Target educator user_id {target_user_id} not found.")

    cloned_course = Course(
        user_id=target_user.user_id,
        course_title=f"{source_course.course_title} (Cloned Copy)",
        target_complexity=source_course.target_complexity,
        is_published=0
    )
    db.add(cloned_course)
    db.flush()

    for m in source_course.modules:
        db.add(CourseModule(
            course_id=cloned_course.course_id,
            module_title=m.module_title,
            sequence_order=m.sequence_order,
            theory_content=m.theory_content,
            practical_project=m.practical_project,
            problem_scenario=m.problem_scenario,
            quiz_type=m.quiz_type,
            questions_json=m.questions_json,
            citations_json=m.citations_json
        ))

    db.commit()
    db.refresh(cloned_course)

    return CourseDetailResponse(
        course_id=cloned_course.course_id,
        user_id=cloned_course.user_id,
        creator_name=target_user.name,
        course_title=cloned_course.course_title,
        target_complexity=cloned_course.target_complexity,
        is_published=bool(cloned_course.is_published),
        created_at=cloned_course.created_at,
        modules=[_serialize_module_response(m) for m in cloned_course.modules]
    )

@router.put("/{course_id}/publish")
def toggle_publish_status(course_id: int, db: Session = Depends(get_db)):
    """
    Publishes or unpublishes a course to the shared Community Library.
    """
    course = db.query(Course).filter(Course.course_id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found.")

    course.is_published = 0 if course.is_published == 1 else 1
    db.commit()
    db.refresh(course)
    return {
        "course_id": course.course_id,
        "is_published": bool(course.is_published),
        "message": "Course published to Community Library" if course.is_published else "Course changed to private draft"
    }

@router.put("/{course_id}/reorder")
def reorder_course_modules(course_id: int, payload: ReorderModulesRequest, db: Session = Depends(get_db)):
    """
    Updates the sequence_order attribute of modules to support dynamic drag-and-drop reorganization.
    """
    course = db.query(Course).filter(Course.course_id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found.")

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
    db: Session = Depends(get_db)
):
    """
    Manual Educator Override: Allows the educator to edit or update specific segments
    of a generated module, verifying pedagogical consistency before saving.
    """
    db_mod = db.query(CourseModule).filter(
        CourseModule.module_id == module_id,
        CourseModule.course_id == course_id
    ).first()
    if not db_mod:
        raise HTTPException(status_code=404, detail="Module not found in this course.")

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

    db.commit()
    db.refresh(db_mod)
    return _serialize_module_response(db_mod)

@router.delete("/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(course_id: int, db: Session = Depends(get_db)):
    """
    Deletes a course and all associated modules.
    """
    course = db.query(Course).filter(Course.course_id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found.")
    db.delete(course)
    db.commit()
    return None
