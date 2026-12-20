from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

class Citation(BaseModel):
    title: str = Field(..., description="Title of the cited reference or paper")
    url: Optional[str] = Field(None, description="Direct URL if available")
    snippet: str = Field(..., description="Key excerpt or contextual fact from source")

class TheorySection(BaseModel):
    title: str = Field(..., description="Clear title for the theoretical concept")
    foundational_concepts: List[str] = Field(..., description="List of primary concepts and principles introduced")
    core_syntax_or_rules: List[str] = Field(..., description="Core mathematical formulas, rules, or syntax definitions")
    detailed_explanation: str = Field(..., description="In-depth conceptual explanation in markdown")
    slide_breakdown_notes: List[str] = Field(default_factory=list, description="Slide bullet points or outline for presentation mode")
    chapter_overrides: Dict[str, Any] = Field(default_factory=dict, description="Optional per-chapter regenerated content overrides keyed by chapter title")

class PracticalStep(BaseModel):
    step_number: int = Field(..., description="Sequential step index")
    instruction: str = Field(..., description="Actionable hands-on instruction appropriate to the subject")
    code_or_command: Optional[str] = Field(
        None,
        description="ONLY for programming, software, SQL, CLI, or firmware topics: runnable code snippet or command. MUST be null for non-coding subjects (e.g., chemistry, biology, physics, drones/flight basics, mechanics, humanities)."
    )
    expected_outcome: str = Field(..., description="Expected observable output or verification check")

class PracticalApplication(BaseModel):
    project_title: str = Field(..., description="Hands-on mini-project, experiment, or lab title")
    prerequisites_covered: List[str] = Field(..., description="List of concepts from Theory that this project utilizes")
    steps: List[PracticalStep] = Field(..., min_length=1, description="Step-by-step practical instructions")
    complete_solution_code: Optional[str] = Field(
        None,
        description="ONLY for programming, software, SQL, CLI, or firmware topics: complete runnable reference code. MUST be null for non-coding subjects."
    )

class ProblemSolvingScenario(BaseModel):
    scenario_title: str = Field(..., description="Realistic challenge title")
    background_context: str = Field(..., description="Real-world engineering context or industry issue")
    unguided_challenge: str = Field(..., description="The unguided objective that tests independent critical thinking")
    hints: List[str] = Field(default_factory=list, description="Scaffolded hints if learner gets stuck")
    evaluation_criteria: List[str] = Field(..., description="Criteria for success")

class QuizOption(BaseModel):
    key: str = Field(..., description="Option identifier e.g., 'A', 'B', 'C', 'D'")
    text: str = Field(..., description="Option content")

class AssessmentQuestion(BaseModel):
    question_id: int = Field(..., description="Question index (1-3)")
    question_type: str = Field(default="multiple_choice", description="'multiple_choice' or 'fill_in_the_blank'")
    prompt: str = Field(..., description="Question text or code prompt")
    options: Optional[List[QuizOption]] = Field(None, description="Choices for multiple-choice questions")
    correct_answer: str = Field(..., description="Key of the correct option or expected blank word")
    explanation: str = Field(..., description="Pedagogical rationale explaining why the answer is correct")

class MiniAssessment(BaseModel):
    assessment_title: str = Field(..., description="Title of the 3-question evaluation")
    questions: List[AssessmentQuestion] = Field(..., min_length=3, max_length=5, description="Target 3-question quiz")

class CourseModuleSchema(BaseModel):
    """
    Mandated 4-tier pedagogical curriculum module in Scholar.AI
    """
    module_title: str = Field(..., description="Title of the pedagogical module")
    sequence_order: int = Field(..., description="Positional index in the curriculum pathway")
    target_complexity: str = Field(default="Intermediate", description="'Foundational', 'Intermediate', or 'Advanced'")
    
    # 4 Mandated Tiers
    theory: TheorySection = Field(..., description="Tier 1: Foundational theory & slide notes")
    practical_application: PracticalApplication = Field(..., description="Tier 2: Guided hands-on project implementing Theory")
    problem_solving_scenario: ProblemSolvingScenario = Field(..., description="Tier 3: Realistic unguided technical challenge")
    mini_assessment: MiniAssessment = Field(..., description="Tier 4: Dynamic 3-question assessment with rationale")
    
    citations: List[Citation] = Field(default_factory=list, description="Traceable external citations from retrieval")

class GenerationRequest(BaseModel):
    topic: str = Field(..., description="Abstract topic prompt or specialized domain name")
    target_complexity: str = Field(default="Intermediate", description="'Foundational', 'Intermediate', or 'Advanced'")
    additional_notes: Optional[str] = Field(None, description="Optional teacher instructions, constraints, or syllabus guidelines")
    uploaded_text: Optional[str] = Field(None, description="Raw text extracted from uploaded PDF/TXT files")
    provider: Optional[str] = Field(None, description="Optional explicit AI provider ('gemini', 'groq', 'openrouter', 'xai', 'openai')")
    model: Optional[str] = Field(None, description="Optional explicit model ID override (e.g. 'openai/gpt-oss-120b', 'gemini-3.1-flash-lite-preview')")
    allow_low_sources: bool = Field(default=False, description="Set True when educator explicitly confirms proceeding despite limited verified academic sources")

class PeerValidationReport(BaseModel):
    """
    Structured output from the Secondary Cross-Model AI Pedagogical Auditor (Stage 3B).
    Provides an independent AI perspective checking prerequisite consistency, factual/quiz accuracy,
    and Bloom's Revised Taxonomy progression.
    """
    auditor_provider: str = Field(default="Google Gemini Free Tier", description="Provider of the secondary auditor AI")
    auditor_model: str = Field(..., description="Model ID of the secondary AI auditor (distinct from synthesizer)")
    prerequisite_consistency_passed: bool = Field(..., description="True if all practical concepts are taught in Theory")
    factual_and_quiz_accuracy_passed: bool = Field(..., description="True if code snippets and quiz answer keys are accurate")
    blooms_taxonomy_alignment_passed: bool = Field(..., description="True if cognitive progression moves Understand -> Apply -> Analyze")
    confidence_score: float = Field(default=5.0, description="Auditor confidence rating from 1.0 to 5.0")
    critique_notes: List[str] = Field(default_factory=list, description="Specific pedagogical or factual issues flagged, or verification notes")

class GenerationResult(BaseModel):
    success: bool
    module: Optional[CourseModuleSchema] = None
    validation_passed: bool
    validation_messages: List[str] = Field(default_factory=list)
    retry_count: int = 0
    latency_seconds: float = 0.0
    provider_used: str = "default"
    model_used: str = "default"
    validator_model_used: str = "deterministic+peer-ai"
    peer_validation_report: Optional[PeerValidationReport] = None
    retrieval_source_used: str = "ACM/IEEE CS2023"
    external_resources_found: int = 0
    used_fallback_cache: bool = False
    fallback_reason: Optional[str] = None
    backoff_retries_performed: int = 0
    retrieval_source_used: str = "ACM/IEEE CS2023 + Live Stage 1 AI Research"
    external_resources_found: int = 0
