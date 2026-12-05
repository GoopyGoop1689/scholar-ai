/**
 * Scholar.AI 4-Tier Pedagogical Curriculum Type Definitions
 * Directly aligned with Pydantic Backend Schemas
 */

export interface Citation {
  title: string;
  url?: string;
  snippet: string;
}

export interface TheorySection {
  title: string;
  foundational_concepts: string[];
  core_syntax_or_rules: string[];
  detailed_explanation: string;
  slide_breakdown_notes: string[];
}

export interface PracticalStep {
  step_number: number;
  instruction: string;
  code_or_command?: string;
  expected_outcome: string;
}

export interface PracticalApplication {
  project_title: string;
  prerequisites_covered: string[];
  steps: PracticalStep[];
  complete_solution_code?: string;
}

export interface ProblemSolvingScenario {
  scenario_title: string;
  background_context: string;
  unguided_challenge: string;
  hints: string[];
  evaluation_criteria: string[];
}

export interface QuizOption {
  key: string;
  text: string;
}

export interface AssessmentQuestion {
  question_id: number;
  question_type: 'multiple_choice' | 'fill_in_the_blank';
  prompt: string;
  options?: QuizOption[];
  correct_answer: string;
  explanation: string;
}

export interface MiniAssessment {
  assessment_title: string;
  questions: AssessmentQuestion[];
}

export interface CourseModule {
  module_title: string;
  sequence_order: number;
  target_complexity: 'Foundational' | 'Intermediate' | 'Advanced';
  theory: TheorySection;
  practical_application: PracticalApplication;
  problem_solving_scenario: ProblemSolvingScenario;
  mini_assessment: MiniAssessment;
  citations: Citation[];
}

export interface GenerationRequest {
  topic: string;
  target_complexity?: 'Foundational' | 'Intermediate' | 'Advanced';
  additional_notes?: string;
  uploaded_text?: string;
}

export interface GenerationResult {
  success: boolean;
  module?: CourseModule;
  validation_passed: boolean;
  validation_messages: string[];
  retry_count: number;
  latency_seconds: number;
}
