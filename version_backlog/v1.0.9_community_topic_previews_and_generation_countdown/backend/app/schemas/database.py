import datetime
from typing import List, Optional
from pydantic import BaseModel, Field
from app.schemas.curriculum import (
    CourseModuleSchema, TheorySection, PracticalApplication,
    ProblemSolvingScenario, MiniAssessment, Citation
)

class UserRegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100, description="Full name of the educator")
    email: str = Field(..., min_length=5, max_length=150, description="Unique institutional email")
    password: str = Field(default="scholar123", min_length=4, description="Account password")

class UserLoginRequest(BaseModel):
    email: str = Field(..., description="Registered educator email")
    password: str = Field(default="scholar123", description="Account password")

class UserResponse(BaseModel):
    user_id: int
    name: str
    email: str
    course_count: int = 0
    created_at: datetime.datetime
    access_token: Optional[str] = None
    token_type: str = "bearer"

class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6)

class ApiKeyVaultRequest(BaseModel):
    provider: str = Field(..., description="'gemini', 'groq', 'openrouter', 'openai', 'xai', or 'perplexity'")
    api_key: str = Field(..., min_length=8, description="Plaintext provider API key (encrypted immediately with AES-256-GCM)")

class ApiKeyVaultItem(BaseModel):
    key_id: int
    provider: str
    key_hint: str
    encryption_cipher: str = "AES-256-GCM"
    updated_at: datetime.datetime

class ModuleVersionSummary(BaseModel):
    version_id: int
    module_id: int
    course_id: int
    version_number: int
    change_summary: str
    author_name: str
    module_title: str
    chapter_count: int = 0
    quiz_question_count: int = 0
    created_at: datetime.datetime

class CourseCreateRequest(BaseModel):
    course_title: str = Field(..., min_length=3, description="Title of the STEM course")
    target_complexity: str = Field(default="Intermediate", description="'Foundational', 'Intermediate', or 'Advanced'")
    user_id: Optional[int] = Field(default=1, description="ID of the creating educator")
    modules: List[CourseModuleSchema] = Field(default_factory=list, description="Initial list of generated 4-tier modules")

class SupplementalAssetResponse(BaseModel):
    asset_id: int
    module_id: int
    asset_type: str = Field(..., description="'flashcard', 'slides', or 'lecture_script'")
    generated_text: str
    file_type: str = "markdown"

class CourseModuleResponse(BaseModel):
    module_id: int
    course_id: int
    module_title: str
    sequence_order: int
    theory: TheorySection
    practical_application: PracticalApplication
    problem_solving_scenario: ProblemSolvingScenario
    mini_assessment: MiniAssessment
    citations: List[Citation] = Field(default_factory=list)
    supplemental_assets: List[SupplementalAssetResponse] = Field(default_factory=list)

class TopicPreviewItem(BaseModel):
    module_id: int
    sequence_order: int
    module_title: str

class CourseSummaryResponse(BaseModel):
    course_id: int
    user_id: int
    creator_name: str = "Educator"
    course_title: str
    target_complexity: str
    is_published: bool
    source_type: str = "self_made"
    module_count: int
    topic_previews: List[TopicPreviewItem] = Field(default_factory=list)
    created_at: datetime.datetime

class CourseDetailResponse(BaseModel):
    course_id: int
    user_id: int
    creator_name: str = "Educator"
    course_title: str
    target_complexity: str
    is_published: bool
    source_type: str = "self_made"
    created_at: datetime.datetime
    modules: List[CourseModuleResponse]

class ModuleReorderItem(BaseModel):
    module_id: int = Field(..., description="ID of the module to reorder")
    new_sequence_order: int = Field(..., ge=1, description="Target sequence index")

class ReorderModulesRequest(BaseModel):
    reorder_list: List[ModuleReorderItem] = Field(..., min_length=1)

class ModuleUpdateRequest(BaseModel):
    module_title: Optional[str] = None
    theory: Optional[TheorySection] = None
    practical_application: Optional[PracticalApplication] = None
    problem_solving_scenario: Optional[ProblemSolvingScenario] = None
    mini_assessment: Optional[MiniAssessment] = None
    citations: Optional[List[Citation]] = None
    change_summary: Optional[str] = Field(default="Manual educator edit", description="Label recorded in module version history")
