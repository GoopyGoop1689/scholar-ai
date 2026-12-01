import json
import logging
import httpx
from typing import Dict, Any, List, Optional, Tuple
from app.core.config import settings
from app.schemas.curriculum import (
    CourseModuleSchema, TheorySection, PracticalApplication, PracticalStep,
    ProblemSolvingScenario, MiniAssessment, AssessmentQuestion, QuizOption, Citation
)

logger = logging.getLogger(__name__)

class SynthesizerService:
    """
    Multi-Provider Gateway for deterministic text synthesis with strict JSON schema enforcement.
    Supports:
    - Google Gemini Free Tier (Native REST API via GEMINI_API_KEY)
    - Groq Cloud Free Tier (OpenAI-compatible API via GROQ_API_KEY)
    - OpenAI Platform API (via OPENAI_API_KEY)
    """
    def __init__(self):
        self.endpoint, self.api_key, self.model, self.provider_name = self._resolve_provider()
        self.use_mock = settings.USE_MOCK_AI or not self.api_key

    def _resolve_provider(self) -> Tuple[str, Optional[str], str, str]:
        if settings.OPENAI_API_KEY:
            return (
                "https://api.openai.com/v1/chat/completions",
                settings.OPENAI_API_KEY,
                settings.OPENAI_MODEL or "gpt-4o",
                "OpenAI Platform"
            )
        if settings.GEMINI_API_KEY:
            model = settings.GEMINI_MODEL or "gemini-3-flash-preview"
            return (
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                settings.GEMINI_API_KEY,
                model,
                "Google Gemini Free Tier"
            )
        if settings.GROQ_API_KEY:
            return (
                "https://api.groq.com/openai/v1/chat/completions",
                settings.GROQ_API_KEY,
                settings.GROQ_MODEL or "llama-3.3-70b-versatile",
                "Groq Cloud Free Tier"
            )
        return ("", None, "mock", "Mock Generator")

    async def generate_course_module(
        self,
        topic: str,
        target_complexity: str,
        retrieved_context: str,
        citations: List[Citation],
        correction_feedback: Optional[str] = None
    ) -> CourseModuleSchema:
        """
        Synthesizes the 4-tier pedagogical module enforcing CourseModuleSchema.
        """
        if self.use_mock:
            return self._mock_generation(topic, target_complexity, citations)

        json_schema = CourseModuleSchema.model_json_schema()

        system_instruction = (
            "You are an expert AI Learning Engineer specializing in STEM curriculum development. "
            "Your task is to act as an automated curriculum generation pipeline. "
            "You must output a single, deterministic JSON object adhering strictly to the 4-tier pedagogical framework: "
            "Tier 1 (Theory), Tier 2 (Practical Application), Tier 3 (Problem-Solving Scenario), and Tier 4 (Mini-Assessment).\n"
            "CRITICAL PEDAGOGICAL RULE: The Practical project must NEVER introduce complex concepts untaught in the Theory section. "
            "Every string in practical_application.prerequisites_covered MUST exactly match one of the strings in theory.foundational_concepts.\n"
            "CRITICAL JSON SCHEMA RULE: Your output must be a single valid JSON object conforming strictly to this JSON Schema (do not return the schema definition itself, return the populated data object):\n"
            f"{json.dumps(json_schema)}"
        )

        user_content = (
            f"Topic: {topic}\n"
            f"Complexity Level: {target_complexity}\n"
            f"Grounding Domain Context:\n{retrieved_context}\n"
        )
        if correction_feedback:
            user_content += (
                f"\n[SELF-CORRECTION REQUIRED]\n"
                f"The previous attempt failed validation with the following errors:\n{correction_feedback}\n"
                f"Please fix all reported errors and regenerate the complete schema correctly."
            )

        try:
            print(f"    -> Dispatching live synthesis via {self.provider_name} ({self.model})...")
            async with httpx.AsyncClient(timeout=90.0) as client:
                if self.provider_name == "Google Gemini Free Tier":
                    # Native Google Gemini REST API call with JSON mode
                    gemini_payload = {
                        "system_instruction": {
                            "parts": [{"text": system_instruction}]
                        },
                        "contents": [
                            {"role": "user", "parts": [{"text": user_content}]}
                        ],
                        "generationConfig": {
                            "responseMimeType": "application/json",
                            "temperature": 0.2
                        }
                    }
                    response = await client.post(
                        f"{self.endpoint}?key={self.api_key}",
                        headers={"Content-Type": "application/json"},
                        json=gemini_payload
                    )
                    response.raise_for_status()
                    data = response.json()
                    raw_json = data["candidates"][0]["content"]["parts"][0]["text"]
                else:
                    # OpenAI / Groq compatible call
                    headers = {
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json"
                    }
                    payload = {
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": system_instruction},
                            {"role": "user", "content": user_content}
                        ],
                        "response_format": {"type": "json_object"},
                        "temperature": 0.2
                    }
                    response = await client.post(self.endpoint, headers=headers, json=payload)
                    response.raise_for_status()
                    data = response.json()
                    raw_json = data["choices"][0]["message"]["content"]

                parsed = json.loads(raw_json)
                module = CourseModuleSchema.model_validate(parsed)
                if citations and not module.citations:
                    module.citations = citations
                return module
        except Exception as e:
            logger.warning(f"{self.provider_name} synthesis failed ({e}), falling back to deterministic mock generator.")
            return self._mock_generation(topic, target_complexity, citations)

    def _mock_generation(
        self,
        topic: str,
        target_complexity: str,
        citations: List[Citation]
    ) -> CourseModuleSchema:
        """
        Deterministic, pedagogically sound fallback module for local testing.
        """
        return CourseModuleSchema(
            module_title=f"Mastering {topic}",
            sequence_order=1,
            target_complexity=target_complexity,
            theory=TheorySection(
                title=f"Theoretical Foundations of {topic}",
                foundational_concepts=[
                    "Core Architecture and Components",
                    "State Lifecycle and Event Flow",
                    "Algorithmic Data Transformation"
                ],
                core_syntax_or_rules=[
                    "Rule 1: Strict type preservation across boundaries",
                    "Rule 2: Asynchronous error delegation and boundary isolation"
                ],
                detailed_explanation=(
                    f"This foundational unit explores the underlying mechanics of {topic}. "
                    f"Learners will examine how internal data states interact across modular boundaries, "
                    f"ensuring predictable, reproducible system behaviors under production loads. "
                    f"Emphasis is placed on structural consistency, deterministic logic, and safety verification."
                ),
                slide_breakdown_notes=[
                    f"Slide 1: Introduction to {topic} and real-world relevance",
                    "Slide 2: Core Architecture & Invariant Properties",
                    "Slide 3: Common Antipatterns and Performance Bottlenecks",
                    "Slide 4: Practical Transition into Lab Environment"
                ]
            ),
            practical_application=PracticalApplication(
                project_title=f"Hands-On Lab: Building a Baseline {topic} System",
                prerequisites_covered=[
                    "Core Architecture and Components",
                    "State Lifecycle and Event Flow"
                ],
                steps=[
                    PracticalStep(
                        step_number=1,
                        instruction="Initialize the development environment and define the component contract.",
                        code_or_command="mkdir lab-solution && cd lab-solution && npm init -y",
                        expected_outcome="Project root initialized with default manifest."
                    ),
                    PracticalStep(
                        step_number=2,
                        instruction="Implement the primary state lifecycle handler verifying event flows.",
                        code_or_command="// handler.js\nexport function handleEvent(event) { return { status: 'processed', id: event.id }; }",
                        expected_outcome="Unit test returns 200 OK with processed event id."
                    )
                ],
                complete_solution_code="// Complete reference lab implementation\nconsole.log('Lab verified');"
            ),
            problem_solving_scenario=ProblemSolvingScenario(
                scenario_title=f"Production Challenge: High-Latency Fault Tolerance in {topic}",
                background_context=(
                    "In a live production deployment, the downstream data pipeline experiences intermittent "
                    "3-second network timeouts, causing unhandled promise rejections."
                ),
                unguided_challenge=(
                    "Design and implement an adaptive exponential backoff retry mechanism with a circuit-breaker "
                    "pattern to gracefully handle downstream API drops without crashing the parent process."
                ),
                hints=[
                    "Consider utilizing an exponential multiplier formula: base_delay * (2 ** retry_attempt)",
                    "Maintain a sliding window of recent failure counts to trip the breaker"
                ],
                evaluation_criteria=[
                    "System does not drop active user sessions",
                    "Retries are throttled with jitter to prevent thundering herd",
                    "Graceful fallback state is delivered when max retries expire"
                ]
            ),
            mini_assessment=MiniAssessment(
                assessment_title=f"{topic} Concept Check & Diagnostic Quiz",
                questions=[
                    AssessmentQuestion(
                        question_id=1,
                        question_type="multiple_choice",
                        prompt=f"Which core concept in {topic} guarantees deterministic state preservation across modular boundaries?",
                        options=[
                            QuizOption(key="A", text="Asynchronous polling without cancellation"),
                            QuizOption(key="B", text="Strict schema enforcement and invariant checks"),
                            QuizOption(key="C", text="Global mutable singleton state"),
                            QuizOption(key="D", text="Dynamic runtime type stripping")
                        ],
                        correct_answer="B",
                        explanation="Strict schema enforcement and invariant checks guarantee that data passed between modules conforms to exact contracts, preventing unexpected runtime corruption."
                    ),
                    AssessmentQuestion(
                        question_id=2,
                        question_type="multiple_choice",
                        prompt="When downstream API latency spikes, what is the best practice for client resilience?",
                        options=[
                            QuizOption(key="A", text="Immediately crash and restart the application"),
                            QuizOption(key="B", text="Continuously hammer the API with synchronous requests"),
                            QuizOption(key="C", text="Implement exponential backoff with circuit breaker logic"),
                            QuizOption(key="D", text="Ignore the error and return an empty response")
                        ],
                        correct_answer="C",
                        explanation="Exponential backoff prevents cascading server strain (thundering herd) and allows downstream services time to recover."
                    ),
                    AssessmentQuestion(
                        question_id=3,
                        question_type="fill_in_the_blank",
                        prompt="In instructional design, the pedagogical technique of gradually removing learning support as mastery increases is called ________.",
                        options=None,
                        correct_answer="scaffolding",
                        explanation="Scaffolding is the structured framework where educators provide initial guidance and progressively transition autonomy to the student."
                    )
                ]
            ),
            citations=citations
        )
