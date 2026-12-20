import asyncio
import json
import random
import re
import logging
import httpx
from typing import Dict, Any, List, Optional, Tuple
from app.core.config import settings
from app.schemas.curriculum import (
    CourseModuleSchema, TheorySection, PracticalApplication, PracticalStep,
    ProblemSolvingScenario, MiniAssessment, AssessmentQuestion, QuizOption, Citation
)
from app.services.cache_fallback import SafeCurriculumCache

logger = logging.getLogger(__name__)


class SynthesizerService:
    """
    Multi-Provider Gateway for deterministic text synthesis with strict JSON schema enforcement
    and ACM/IEEE CS2023 Course Outline & Authoritative Resource grounding (v0.5).
    Supported Providers & Models:
    - 'gemini'     : gemini-3-flash-preview, gemini-3.1-flash-lite-preview, gemma-4-26b-a4b-it
    - 'groq'       : openai/gpt-oss-120b, openai/gpt-oss-20b, llama-3.3-70b-versatile
    - 'openrouter' : nvidia/nemotron-3-ultra-550b-a55b:free, google/gemma-4-31b-it:free
    - 'xai'        : grok-3-mini, grok-4
    - 'openai'     : gpt-4o, gpt-4o-mini
    """
    def __init__(self):
        self.endpoint, self.api_key, self.model, self.provider_name = self._resolve_provider()
        self.use_mock = settings.USE_MOCK_AI or not self.api_key
        self.last_provider_used: str = self.provider_name
        self.last_model_used: str = self.model
        self.last_had_markdown_fluff: bool = False
        self.last_system_prompt: str = ""
        self.last_user_prompt: str = ""
        self.last_raw_response: str = ""
        self.last_backoff_retries: int = 0
        self.last_used_cached_fallback: bool = False
        self.last_fallback_reason: Optional[str] = None

    async def _post_with_exponential_backoff(
        self,
        client: httpx.AsyncClient,
        url: str,
        headers: Dict[str, str],
        json_payload: Dict[str, Any],
        max_attempts: int = 2,
        base_delay: float = 0.75
    ) -> httpx.Response:
        """
        Explicit Exponential Backoff with Jitter (Proposal Pages 9, 16 & 22):
        Retries transient rate-limit (HTTP 429), upstream server errors (500/502/503/504),
        and transient network timeouts before allowing failover to the next model or Safe Cached Fallback.
        """
        retryable_codes = {429, 500, 502, 503, 504}
        last_exc: Optional[Exception] = None
        for attempt in range(max_attempts):
            try:
                resp = await client.post(url, headers=headers, json=json_payload)
                if resp.status_code in retryable_codes and attempt < max_attempts - 1:
                    retry_after = resp.headers.get("Retry-After")
                    if retry_after and retry_after.replace(".", "", 1).isdigit():
                        delay = min(3.0, max(0.25, float(retry_after)))
                    else:
                        delay = min(3.5, base_delay * (2 ** attempt) + random.uniform(0.05, 0.25))
                    self.last_backoff_retries += 1
                    logger.warning(
                        f"Transient HTTP {resp.status_code} from AI gateway; exponential backoff sleeping {delay:.2f}s "
                        f"(attempt {attempt + 1}/{max_attempts})."
                    )
                    await asyncio.sleep(delay)
                    continue
                resp.raise_for_status()
                return resp
            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                last_exc = exc
                if attempt < max_attempts - 1:
                    delay = min(3.5, base_delay * (2 ** attempt) + random.uniform(0.05, 0.25))
                    self.last_backoff_retries += 1
                    logger.warning(
                        f"Network/timeout error ({exc}); exponential backoff sleeping {delay:.2f}s "
                        f"(attempt {attempt + 1}/{max_attempts})."
                    )
                    await asyncio.sleep(delay)
                    continue
                raise
            except Exception as exc:
                last_exc = exc
                raise
        if last_exc:
            raise last_exc
        raise RuntimeError("Exponential backoff exhausted without response.")

    def _resolve_provider(
        self,
        provider_override: Optional[str] = None,
        model_override: Optional[str] = None
    ) -> Tuple[str, Optional[str], str, str]:
        prov = (provider_override or "").lower().strip()

        if prov == "gemini" or (not prov and settings.GEMINI_API_KEY and not settings.OPENAI_API_KEY):
            if settings.GEMINI_API_KEY:
                model = model_override or settings.GEMINI_MODEL or "gemini-3-flash-preview"
                label = "Google Gemma 4 (via Gemini API)" if "gemma" in model.lower() else "Google Gemini Free Tier"
                return (
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    settings.GEMINI_API_KEY,
                    model,
                    label
                )

        if prov == "groq" or (not prov and settings.GROQ_API_KEY):
            if settings.GROQ_API_KEY:
                model = model_override or settings.GROQ_MODEL or "openai/gpt-oss-120b"
                return (
                    "https://api.groq.com/openai/v1/chat/completions",
                    settings.GROQ_API_KEY,
                    model,
                    "Groq Cloud Free Tier"
                )

        if prov == "openrouter" or (not prov and settings.OPENROUTER_API_KEY):
            if settings.OPENROUTER_API_KEY:
                model = model_override or settings.OPENROUTER_MODEL or "nvidia/nemotron-3-ultra-550b-a55b:free"
                return (
                    "https://openrouter.ai/api/v1/chat/completions",
                    settings.OPENROUTER_API_KEY,
                    model,
                    "OpenRouter Free Tier"
                )

        if prov == "xai" or (not prov and settings.XAI_API_KEY):
            if settings.XAI_API_KEY:
                model = model_override or settings.XAI_MODEL or "grok-3-mini"
                return (
                    "https://api.x.ai/v1/chat/completions",
                    settings.XAI_API_KEY,
                    model,
                    "xAI Grok API"
                )

        if prov == "openai" or (not prov and settings.OPENAI_API_KEY):
            if settings.OPENAI_API_KEY:
                model = model_override or settings.OPENAI_MODEL or "gpt-4o"
                return (
                    "https://api.openai.com/v1/chat/completions",
                    settings.OPENAI_API_KEY,
                    model,
                    "OpenAI Platform"
                )

        if prov == "perplexity" or (not prov and settings.PERPLEXITY_API_KEY):
            if settings.PERPLEXITY_API_KEY:
                model = model_override or settings.PERPLEXITY_MODEL or "sonar"
                return (
                    "https://api.perplexity.ai/chat/completions",
                    settings.PERPLEXITY_API_KEY,
                    model,
                    "Perplexity Sonar API"
                )

        return ("", None, model_override or "mock", "Mock Generator")

    def _build_failover_chain(
        self,
        provider_override: Optional[str] = None,
        model_override: Optional[str] = None
    ) -> List[Tuple[str, str, str, str]]:
        """
        Builds an ordered list of (endpoint, api_key, model, provider_name) candidates.
        If the primary model hits rate limits (HTTP 429) or version deprecation (HTTP 404),
        the synthesizer automatically fails over to secondary free models and evergreen aliases
        ('gemini-flash-latest') before ever touching the offline fallback.
        """
        chain: List[Tuple[str, str, str, str]] = []
        seen = set()

        def add_candidate(ep: str, key: Optional[str], mdl: str, label: str):
            if ep and key and (ep, mdl) not in seen:
                seen.add((ep, mdl))
                chain.append((ep, key, mdl, label))

        primary_ep, primary_key, primary_mdl, primary_label = self._resolve_provider(
            provider_override=provider_override,
            model_override=model_override
        )
        add_candidate(primary_ep, primary_key, primary_mdl, primary_label)

        # Free-tier multi-model & evergreen alias failover pool on Google AI Studio
        if settings.GEMINI_API_KEY:
            for backup_model in [
                "gemini-3-flash-preview",
                "gemini-3.1-flash-lite-preview",
                "gemini-flash-latest",
                "gemma-4-26b-a4b-it",
            ]:
                lbl = "Google Gemma 4 (via Gemini API)" if "gemma" in backup_model else "Google Gemini Free Tier"
                add_candidate(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{backup_model}:generateContent",
                    settings.GEMINI_API_KEY,
                    backup_model,
                    lbl
                )

        # Additional free cloud gateways if configured
        if settings.GROQ_API_KEY:
            add_candidate(
                "https://api.groq.com/openai/v1/chat/completions",
                settings.GROQ_API_KEY,
                settings.GROQ_MODEL or "openai/gpt-oss-120b",
                "Groq Cloud Free Tier"
            )
        if settings.OPENROUTER_API_KEY:
            add_candidate(
                "https://openrouter.ai/api/v1/chat/completions",
                settings.OPENROUTER_API_KEY,
                settings.OPENROUTER_MODEL or "nvidia/nemotron-3-ultra-550b-a55b:free",
                "OpenRouter Free Tier"
            )
        if settings.XAI_API_KEY:
            add_candidate(
                "https://api.x.ai/v1/chat/completions",
                settings.XAI_API_KEY,
                settings.XAI_MODEL or "grok-3-mini",
                "xAI Grok API"
            )
        if settings.OPENAI_API_KEY:
            add_candidate(
                "https://api.openai.com/v1/chat/completions",
                settings.OPENAI_API_KEY,
                settings.OPENAI_MODEL or "gpt-4o",
                "OpenAI Platform"
            )

        return chain

    @staticmethod
    def _clean_json_text(raw_text: str) -> Tuple[str, bool]:
        """
        Strips accidental markdown code fences, <think>...</think> blocks, or conversational
        prefix/suffix if present, returning (cleaned_json_str, had_fluff_boolean).
        """
        stripped = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            return stripped, False

        fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, re.DOTALL)
        if fence_match:
            return fence_match.group(1).strip(), True

        first_brace = stripped.find("{")
        last_brace = stripped.rfind("}")
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            return stripped[first_brace:last_brace + 1], True

        return stripped, True

    @classmethod
    def _repair_and_parse_json(cls, raw_text: str) -> Tuple[Dict[str, Any], bool]:
        """
        Cleans and parses JSON from LLM output, automatically repairing common 550B/open-weight
        JSON syntax glitches (unescaped newlines inside multiline code strings, trailing commas,
        missing commas between adjacent fields, or token-limit truncation).
        """
        cleaned, had_fluff = cls._clean_json_text(raw_text)
        try:
            return json.loads(cleaned), had_fluff
        except json.JSONDecodeError:
            pass

        # Step 1: Escape raw control characters (\n, \r, \t) inside JSON string literals
        repaired_chars: List[str] = []
        in_string = False
        escape_next = False
        for ch in cleaned:
            if escape_next:
                repaired_chars.append(ch)
                escape_next = False
                continue
            if ch == "\\":
                repaired_chars.append(ch)
                escape_next = True
                continue
            if ch == '"':
                in_string = not in_string
                repaired_chars.append(ch)
                continue
            if in_string:
                if ch == "\n":
                    repaired_chars.append("\\n")
                    continue
                if ch == "\r":
                    repaired_chars.append("\\r")
                    continue
                if ch == "\t":
                    repaired_chars.append("\\t")
                    continue
            repaired_chars.append(ch)

        candidate = "".join(repaired_chars)

        # Step 2: Remove stray leading commas, duplicate commas (,,), and trailing commas before '}' or ']'
        candidate = re.sub(r"^[,\s]+", "", candidate)
        candidate = re.sub(r",\s*,+", ",", candidate)
        candidate = re.sub(r",\s*([}\]])", r"\1", candidate)

        # Step 3: Insert missing commas between adjacent values/objects/arrays across newlines
        candidate = re.sub(r'(["}\]\d]|true|false|null)\s*\n(\s*["{\[])', r"\1,\n\2", candidate)
        candidate = re.sub(r'(\})\s*\n(\s*\{)', r"\1,\n\2", candidate)

        # Step 4: Parser-guided repair loop for unescaped quotes or missing commas (e.g. char 31889)
        for _ in range(20):
            try:
                return json.loads(candidate), True
            except json.JSONDecodeError as err:
                pos = err.pos
                if "Expecting ',' delimiter" in err.msg and 0 < pos < len(candidate):
                    # Check if a newline precedes pos (genuinely missing comma at end of previous line)
                    prefix = candidate[:pos]
                    if "\n" in prefix[max(0, pos - 40):pos]:
                        candidate = candidate[:pos] + "," + candidate[pos:]
                        continue
                    # Otherwise an unescaped quote '"' just before pos prematurely closed the string literal
                    last_quote = candidate.rfind('"', 0, pos)
                    if last_quote != -1 and last_quote > 0 and candidate[last_quote - 1] != "\\":
                        candidate = candidate[:last_quote] + '\\"' + candidate[last_quote + 1:]
                        continue
                    candidate = candidate[:pos] + "," + candidate[pos:]
                    continue
                break

        # Step 5: If truncated mid-stream near max_tokens, close open strings and brackets/braces
        if in_string:
            candidate += '"'
        candidate = re.sub(r"[,:\s]+$", "", candidate)
        open_stack: List[str] = []
        in_str = False
        esc = False
        for ch in candidate:
            if esc:
                esc = False
                continue
            if ch == "\\":
                esc = True
                continue
            if ch == '"':
                in_str = not in_str
                continue
            if not in_str:
                if ch in "{[":
                    open_stack.append("}" if ch == "{" else "]")
                elif ch in "}]" and open_stack:
                    open_stack.pop()
        if open_stack:
            candidate += "".join(reversed(open_stack))
            candidate = re.sub(r",\s*([}\]])", r"\1", candidate)

        return json.loads(candidate), True

    @staticmethod
    def _clean_prose_text(text: Optional[str], strip_markdown: bool = False) -> str:
        """
        Polishes generated educational prose to eliminate common AI punctuation/grammar glitches
        (doubled periods, awkward spacing before punctuation, stray unmatched markdown tokens).
        """
        if not text:
            return ""
        s = str(text)
        # Normalize Windows line endings and stray non-breaking spaces
        s = s.replace("\r\n", "\n").replace("\u00a0", " ")
        if strip_markdown:
            # Convert **bold**, __bold__, *italic*, ### heading into clean plain text
            s = re.sub(r"^\s{0,3}#{1,6}\s+", "", s, flags=re.MULTILINE)
            s = re.sub(r"\*\*([^\*\n]+?)\*\*", r"\1", s)
            s = re.sub(r"__([^_\n]+?)__", r"\1", s)
            s = re.sub(r"(?<!\*)\*([^\*\n]+?)\*(?!\*)", r"\1", s)
            s = s.replace("**", "")
        # Fix space before punctuation (e.g. "word ." -> "word.")
        s = re.sub(r"[ \t]+([,.;:?!])", r"\1", s)
        # Fix accidental double periods (preserve ellipsis '...')
        s = re.sub(r"(?<!\.)\.\.(?!\.)", ".", s)
        # Fix awkward ".,", "?.", "!." combinations
        s = re.sub(r"([?!])\.", r"\1", s)
        # Collapse excessive inline spaces while keeping paragraph breaks
        s = re.sub(r"[ \t]{2,}", " ", s)
        s = re.sub(r"\n{3,}", "\n\n", s)
        return s.strip()

    @classmethod
    def _polish_module_text(cls, module: CourseModuleSchema) -> CourseModuleSchema:
        """
        Post-processes a validated CourseModuleSchema to remove raw markdown clutter from
        plain-text fields and fix common punctuation/spacing glitches across all 4 tiers.
        """
        module.module_title = cls._clean_prose_text(module.module_title, strip_markdown=True)
        if module.theory:
            module.theory.title = cls._clean_prose_text(module.theory.title, strip_markdown=True)
            module.theory.detailed_explanation = cls._clean_prose_text(
                module.theory.detailed_explanation, strip_markdown=False
            )
            module.theory.foundational_concepts = [
                cls._clean_prose_text(c, strip_markdown=True)
                for c in (module.theory.foundational_concepts or [])
                if cls._clean_prose_text(c, strip_markdown=True)
            ]
            module.theory.core_syntax_or_rules = [
                cls._clean_prose_text(r, strip_markdown=True)
                for r in (module.theory.core_syntax_or_rules or [])
                if cls._clean_prose_text(r, strip_markdown=True)
            ]
            module.theory.slide_breakdown_notes = [
                cls._clean_prose_text(n, strip_markdown=True)
                for n in (module.theory.slide_breakdown_notes or [])
                if cls._clean_prose_text(n, strip_markdown=True)
            ]
        if module.practical_application:
            module.practical_application.project_title = cls._clean_prose_text(
                module.practical_application.project_title, strip_markdown=True
            )
            module.practical_application.prerequisites_covered = [
                cls._clean_prose_text(p, strip_markdown=True)
                for p in (module.practical_application.prerequisites_covered or [])
                if cls._clean_prose_text(p, strip_markdown=True)
            ]
            for st in (module.practical_application.steps or []):
                st.instruction = cls._clean_prose_text(st.instruction, strip_markdown=True)
                st.expected_outcome = cls._clean_prose_text(st.expected_outcome, strip_markdown=True)
        if module.problem_solving_scenario:
            module.problem_solving_scenario.scenario_title = cls._clean_prose_text(
                module.problem_solving_scenario.scenario_title, strip_markdown=True
            )
            module.problem_solving_scenario.background_context = cls._clean_prose_text(
                module.problem_solving_scenario.background_context, strip_markdown=False
            )
            module.problem_solving_scenario.unguided_challenge = cls._clean_prose_text(
                module.problem_solving_scenario.unguided_challenge, strip_markdown=False
            )
            module.problem_solving_scenario.hints = [
                cls._clean_prose_text(h, strip_markdown=True)
                for h in (module.problem_solving_scenario.hints or [])
                if cls._clean_prose_text(h, strip_markdown=True)
            ]
            module.problem_solving_scenario.evaluation_criteria = [
                cls._clean_prose_text(c, strip_markdown=True)
                for c in (module.problem_solving_scenario.evaluation_criteria or [])
                if cls._clean_prose_text(c, strip_markdown=True)
            ]
        if module.mini_assessment:
            module.mini_assessment.assessment_title = cls._clean_prose_text(
                module.mini_assessment.assessment_title, strip_markdown=True
            )
            for q in (module.mini_assessment.questions or []):
                q.prompt = cls._clean_prose_text(q.prompt, strip_markdown=True)
                q.explanation = cls._clean_prose_text(q.explanation, strip_markdown=True)
                if q.options:
                    for opt in q.options:
                        opt.text = cls._clean_prose_text(opt.text, strip_markdown=True)
        if module.citations:
            from app.services.retrieval import deduplicate_citations
            module.citations = deduplicate_citations(module.citations)
        cls._enforce_safety_first_ordering(module)
        cls._sanitize_non_coding_practical_code(module)
        return module

    @staticmethod
    def _is_coding_or_software_topic(text: str) -> bool:
        """
        Determines whether a course/module genuinely involves software programming, scripting,
        databases, CLI tooling, or microcontroller firmware where code blocks belong.
        """
        t = (text or "").lower()
        coding_re = re.compile(
            r"\b(python|java|javascript|typescript|c\+\+|c#|golang|rust|ruby|php|swift|kotlin|"
            r"html|css|sql|nosql|database|normalization|postgres|mysql|sqlite|mongodb|"
            r"algorithm|algorithms|data\s+structure|data\s+structures|linked\s+list|binary\s+tree|hash\s+table|"
            r"oop|object[- ]oriented|programming|coding|code|software|script|scripting|shell|bash|linux|git|"
            r"docker|kubernetes|api|rest|http|tcp|network|web\s+dev|frontend|backend|react|vue|angular|node\.?js|"
            r"fastapi|flask|django|compiler|operating\s+system|concurrency|multithreading|recursion|"
            r"machine\s+learning|deep\s+learning|neural\s+network|nlp|llm|rag|data\s+science|"
            r"cryptography|cybersecurity|rsa|encryption|jwt|owasp|blockchain|distributed\s+consensus|raft|"
            r"arduino|microcontroller|esp32|raspberry\s+pi|verilog|vhdl|fpga|embedded\s+c|firmware|"
            r"mind\+|scratch|matlab|simulink|pid\s+control|autonomous\s+drone)\b",
            flags=re.IGNORECASE
        )
        return bool(coding_re.search(t))

    @staticmethod
    def _is_placeholder_or_stub_code(snippet: Optional[str]) -> bool:
        """Returns True for empty, N/A, or comment-only placeholder code stubs."""
        raw = (snippet or "").strip()
        if not raw:
            return True
        if raw.lower() in {"none", "null", "n/a", "na", "not applicable", "no code required", "none required"}:
            return True
        # Check if every non-empty line is purely a comment stub (e.g., '# Solution included in steps above')
        non_empty = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if non_empty and all(ln.startswith(("#", "//", "/*", "*")) for ln in non_empty):
            return True
        return False

    @staticmethod
    def _looks_like_programming_snippet(snippet: str) -> bool:
        """Detects unmistakable programming/shell code syntax."""
        s = (snippet or "").strip()
        if not s:
            return False
        return bool(
            re.search(
                r"(?m)(^\s*(?:def\s+\w+|class\s+\w+|import\s+\w+|from\s+\w+\s+import|"
                r"function\s+\w+|const\s+\w+|let\s+\w+|var\s+\w+|#include|public\s+class|"
                r"SELECT\s+|CREATE\s+TABLE|mkdir\s+|cd\s+|npm\s+|pip\s+|python\s+|#!/)|"
                r"print\s*\(|console\.log\s*\(|return\s+|export\s+function|if\s+__name__\s*==)",
                s
            )
        )

    @classmethod
    def _sanitize_non_coding_practical_code(cls, module: CourseModuleSchema) -> None:
        """
        Cleans irrelevant or placeholder coding snippets from Tier 2 practical labs (v2.1.1):
          - Always removes placeholder stubs (e.g. '# Solution included in steps above', 'N/A', comment-only blocks).
          - For non-programming subjects (e.g., Drones for Pupils, Chemistry, Biology, Physics, DIY Mechanics),
            strips stray LLM-fabricated programming snippets from `code_or_command` and `complete_solution_code`.
        """
        if not module or not module.practical_application:
            return
        topic_ctx = " ".join(
            part for part in [
                module.module_title or "",
                module.theory.title if module.theory else "",
                module.practical_application.project_title or "",
            ] if part
        )
        is_coding = cls._is_coding_or_software_topic(topic_ctx)

        for st in (module.practical_application.steps or []):
            raw_c = st.code_or_command
            if cls._is_placeholder_or_stub_code(raw_c):
                st.code_or_command = None
            elif not is_coding and cls._looks_like_programming_snippet(raw_c or ""):
                st.code_or_command = None

        raw_sol = module.practical_application.complete_solution_code
        if cls._is_placeholder_or_stub_code(raw_sol):
            module.practical_application.complete_solution_code = None
        elif not is_coding and cls._looks_like_programming_snippet(raw_sol or ""):
            module.practical_application.complete_solution_code = None

    @staticmethod
    def _enforce_safety_first_ordering(module: CourseModuleSchema) -> None:
        """
        Deterministic Safety-First Pedagogical Ordering Guard (v2.1.0):
        For physical, hardware, drone, robotics, electronics, mechanical, or lab topics,
        if a Safety / Pre-Flight / Hazard chapter appears AFTER an active Flight / Launch /
        Hands-On Operation chapter in `slide_breakdown_notes`, move the Safety chapter
        immediately BEFORE the first active Operation chapter and renumber cleanly.
        """
        if not module or not module.theory or not module.theory.slide_breakdown_notes:
            return
        notes = list(module.theory.slide_breakdown_notes)
        if len(notes) < 2:
            return

        safety_re = re.compile(
            r"\b(safety|safe|pre-?flight|preflight|hazard|hazards|checklist|ppe|protective|lab\s+rules|emergency)\b",
            flags=re.IGNORECASE
        )
        operation_re = re.compile(
            r"\b(fly|flying|flight|takeoff|take-off|launch|hover|hovering|pilot|piloting|"
            r"maneuver|manoeuvre|operate|operating|operation|power\s+on|wire|wiring|solder|soldering|heat|heating|titrat)\b",
            flags=re.IGNORECASE
        )

        safety_indices = [i for i, n in enumerate(notes) if safety_re.search(n or "")]
        op_indices = [
            i for i, n in enumerate(notes)
            if operation_re.search(n or "") and not safety_re.search(n or "")
        ]
        if not safety_indices or not op_indices:
            return

        first_op = op_indices[0]
        late_safety = [i for i in safety_indices if i > first_op]
        if not late_safety:
            return

        # Pull late safety chapters immediately ahead of the first hands-on operation chapter
        late_set = set(late_safety)
        moved_items = [notes[i] for i in late_safety]
        remaining = [n for idx, n in enumerate(notes) if idx not in late_set]
        reordered = remaining[:first_op] + moved_items + remaining[first_op:]

        # Cleanly renumber any leading 'Chapter N:', 'Unit N:', or 'Slide N:' labels to match the new sequence
        prefix_re = re.compile(r"^(Slide|Unit|Chapter|Week)\s*\d+(\s*[:\-—]\s*)", flags=re.IGNORECASE)
        renumbered: List[str] = []
        for idx, item in enumerate(reordered, start=1):
            m = prefix_re.match(item or "")
            if m:
                renumbered.append(f"{m.group(1)} {idx}{m.group(2)}{item[m.end():]}")
            else:
                renumbered.append(item)
        module.theory.slide_breakdown_notes = renumbered

    async def generate_course_module(
        self,
        topic: str,
        target_complexity: str,
        retrieved_context: str,
        citations: List[Citation],
        correction_feedback: Optional[str] = None,
        provider_override: Optional[str] = None,
        model_override: Optional[str] = None,
        disable_failover: bool = False
    ) -> CourseModuleSchema:
        """
        Synthesizes the 4-tier pedagogical module enforcing CourseModuleSchema and
        incorporating ACM/IEEE CS2023 Course Outlines & Recognized Resources.
        """
        endpoint, api_key, model, provider_name = self._resolve_provider(
            provider_override=provider_override,
            model_override=model_override
        )
        self.last_provider_used = provider_name
        self.last_model_used = model
        self.last_had_markdown_fluff = False
        self.last_backoff_retries = 0
        self.last_used_cached_fallback = False
        self.last_fallback_reason = None

        failover_candidates = (
            [(endpoint, api_key, model, provider_name)]
            if (disable_failover and api_key)
            else self._build_failover_chain(
                provider_override=provider_override,
                model_override=model_override
            )
        )

        if self.use_mock or not failover_candidates:
            cached = SafeCurriculumCache.lookup_safe_fallback(topic, target_complexity)
            if cached:
                mod, src_desc = cached
                self.last_provider_used = f"Safe Cached Fallback ({src_desc})"
                self.last_model_used = "safe-cached-fallback"
                self.last_used_cached_fallback = True
                self.last_fallback_reason = f"Served verified curriculum from Safe Cached Fallback ({src_desc})."
                return mod
            self.last_provider_used = "Mock Generator"
            self.last_model_used = "mock"
            return self._mock_generation(topic, target_complexity, citations)

        json_schema = CourseModuleSchema.model_json_schema()

        system_instruction = (
            "You are an expert AI Learning Engineer specializing in University & STEM curriculum development across all "
            "disciplines (Computer Science, Mechanical/Materials/DIY Engineering, Natural Sciences, Mathematics, Economics, "
            "and General Academic Domains) grounded in ACM/IEEE CS2023, Bruner's Spiral Curriculum (Harden, 1999), and "
            "Bloom's Revised 2D Taxonomy (Anderson & Krathwohl, 2001; Olaniyan et al., 2025).\n"
            "Your task is to ingest the provided Course Outline, Pedagogical Reframing Directives (if any), and Recognized "
            "Authoritative Resources, and synthesize a comprehensive, sequential 4-tier learning module tailored to the "
            "detected discipline and target complexity tier:\n"
            "  - Tier 1 (Theory): Thorough conceptual explanation, formal rules/equations/syntax, and slide breakdown notes covering all units in the Course Outline.\n"
            "  - Tier 2 (Practical Application): Step-by-step hands-on practical lab (software implementation, physical engineering build/experiment, or quantitative simulation appropriate to the discipline) implementing the Theory concepts.\n"
            "  - Tier 3 (Problem-Solving Scenario): Realistic unguided domain challenge with hints and evaluation criteria.\n"
            "  - Tier 4 (Mini-Assessment): 3 to 5 diagnostic questions (multiple_choice or fill_in_the_blank) with answer keys and detailed pedagogical rationales.\n\n"
            "CRITICAL PEDAGOGICAL RULE: The Practical project must NEVER introduce complex concepts untaught in the Theory section. "
            "Every string in practical_application.prerequisites_covered MUST exactly match one of the strings in theory.foundational_concepts.\n"
            "CRITICAL SAFETY-FIRST & CHAPTER ALIGNMENT RULE: For any physical, hardware, drone, robotics, electronics, mechanical, workshop, or laboratory science topic, "
            "ALWAYS place Safety Rules, Pre-Flight/Pre-Operation Checks, and Hazard Prevention BEFORE any chapter or practical step that instructs learners to fly, launch, power on, wire, heat, or operate equipment. "
            "Ensure `foundational_concepts`, `core_syntax_or_rules`, and `slide_breakdown_notes` align directly with each other so every chapter (including Safety chapters) has matching concepts and rules.\n"
            "CRITICAL SUBJECT-APPROPRIATE PRACTICAL RULE: Only populate `code_or_command` and `complete_solution_code` when the topic genuinely involves software programming, coding, SQL, CLI tools, or microcontroller firmware. "
            "For non-coding subjects (e.g., chemistry, biology, physics, drones/flight basics, mechanical/DIY activities, math, economics, humanities), set `code_or_command` and `complete_solution_code` to null and write clear hands-on activity instructions in `instruction` and `expected_outcome` instead.\n"
            "CRITICAL WRITING, GRAMMAR & SYNTAX RULE: Write every title, explanation, bullet, hint, and quiz item in fluent, grammatically correct, "
            "publication-ready English with accurate spelling, subject-verb agreement, and clean punctuation (no fragmented sentences, typos, or doubled punctuation). "
            "Write `detailed_explanation` in clean, well-spaced paragraphs WITHOUT raw Markdown clutter like `**`, `__`, or `###` symbols. "
            "Verify that every code snippet in `code_or_command` and `complete_solution_code` has 100% valid, runnable syntax for its programming language with matching brackets, quotes, and indentation.\n"
            "CRITICAL RESOURCE RULE: You MUST incorporate and cite the provided peer-reviewed and authoritative references in the module's citations list. NEVER fabricate fake DOIs or citations.\n"
            "CRITICAL JSON SYNTAX & LENGTH RULE: Keep the total JSON response concise and well-structured (under 14,000 characters total) so it never truncates at token limits. "
            "Properly escape all double quotes (\\\") and newlines (\\n) inside JSON string values, and ensure every field is separated by a valid comma delimiter.\n"
            "CRITICAL JSON SCHEMA RULE: Your output must be a single valid JSON object conforming strictly to this JSON Schema "
            "(do not return the schema definition itself, return the populated data object without markdown code fences):\n"
            f"{json.dumps(json_schema)}"
        )

        user_content = (
            f"Target Topic: {topic}\n"
            f"Target Complexity Level: {target_complexity}\n\n"
            f"ALL MANDATED RESOURCES & COURSE OUTLINE TO INCORPORATE:\n"
            f"{retrieved_context}\n"
        )
        if correction_feedback:
            user_content += (
                f"\n[SELF-CORRECTION REQUIRED]\n"
                f"The previous attempt failed validation with the following errors:\n{correction_feedback}\n"
                f"Please fix all reported errors and regenerate the complete schema correctly."
            )

        self.last_system_prompt = system_instruction
        self.last_user_prompt = user_content

        failover_chain = failover_candidates

        for idx, (cand_endpoint, cand_key, cand_model, cand_provider) in enumerate(failover_chain):
            try:
                if idx > 0:
                    print(f"    -> [AUTO-FAILOVER #{idx}] Retrying synthesis via {cand_provider} ({cand_model})...")
                else:
                    print(f"    -> Dispatching live synthesis via {cand_provider} ({cand_model})...")

                async with httpx.AsyncClient(timeout=90.0) as client:
                    if "generativelanguage.googleapis.com" in cand_endpoint:
                        gen_config: Dict[str, Any] = {
                            "responseMimeType": "application/json",
                            "temperature": 0.2
                        }
                        if "gemma-4" in cand_model:
                            gen_config["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}

                        gemini_payload = {
                            "system_instruction": {
                                "parts": [{"text": system_instruction}]
                            },
                            "contents": [
                                {"role": "user", "parts": [{"text": user_content}]}
                            ],
                            "generationConfig": gen_config
                        }
                        response = await self._post_with_exponential_backoff(
                            client,
                            f"{cand_endpoint}?key={cand_key}",
                            headers={"Content-Type": "application/json"},
                            json_payload=gemini_payload
                        )
                        data = response.json()
                        parts = data["candidates"][0]["content"]["parts"]
                        non_thought_parts = [p["text"] for p in parts if not p.get("thought") and "text" in p]
                        raw_json = non_thought_parts[-1] if non_thought_parts else parts[-1]["text"]
                    else:
                        headers = {
                            "Authorization": f"Bearer {cand_key}",
                            "Content-Type": "application/json"
                        }
                        payload: Dict[str, Any] = {
                            "model": cand_model,
                            "messages": [
                                {"role": "system", "content": system_instruction},
                                {"role": "user", "content": user_content}
                            ],
                            "temperature": 0.2,
                            "max_tokens": 8192
                        }
                        if cand_provider != "OpenRouter Free Tier":
                            payload["response_format"] = {"type": "json_object"}

                        response = await self._post_with_exponential_backoff(
                            client,
                            cand_endpoint,
                            headers=headers,
                            json_payload=payload
                        )
                        data = response.json()
                        raw_json = data["choices"][0]["message"]["content"]

                    self.last_raw_response = raw_json
                    parsed, had_fluff = self._repair_and_parse_json(raw_json)
                    self.last_had_markdown_fluff = had_fluff
                    module = self._polish_module_text(CourseModuleSchema.model_validate(parsed))

                    # Strictly prioritize Stage 1 live-verified citations first and drop any unverified
                    # Stage 2 LLM-invented URLs or duplicate DOIs/titles (eliminates [4] vs [9] duplicates!)
                    from app.services.retrieval import deduplicate_citations as _dedup_cits
                    verified_urls = {
                        re.sub(r"^https?://(www\.|dx\.)?", "", (c.url or "").strip().lower()).split("?")[0].rstrip("/")
                        for c in (citations or [])
                        if (c.url or "").strip()
                    }
                    safe_model_cits = []
                    for mc in (module.citations or []):
                        m_url = (mc.url or "").strip()
                        norm_mu = re.sub(r"^https?://(www\.|dx\.)?", "", m_url.lower()).split("?")[0].rstrip("/") if m_url else ""
                        if (norm_mu and norm_mu in verified_urls) or not m_url:
                            safe_model_cits.append(mc)
                    module.citations = _dedup_cits(list(citations or []) + safe_model_cits)

                    self.last_provider_used = cand_provider if idx == 0 else f"{cand_provider} (Auto-Failover #{idx})"
                    self.last_model_used = cand_model
                    return module
            except Exception as e:
                logger.warning(f"{cand_provider} ({cand_model}) synthesis attempt failed ({e}).")
                continue

        logger.warning("All configured live AI providers exhausted exponential backoff retries; consulting Safe Cached Fallback.")
        cached = SafeCurriculumCache.lookup_safe_fallback(topic, target_complexity)
        if cached:
            cached_mod, src_desc = cached
            self.last_provider_used = f"Safe Cached Fallback ({src_desc})"
            self.last_model_used = "safe-cached-fallback"
            self.last_used_cached_fallback = True
            self.last_fallback_reason = (
                f"All live AI providers exhausted exponential-backoff retries; served verified curriculum from {src_desc}."
            )
            return cached_mod

        self.last_provider_used = f"{provider_name} (Safe Deterministic Fallback)"
        self.last_model_used = "deterministic-fallback"
        self.last_used_cached_fallback = True
        self.last_fallback_reason = (
            "All live AI providers exhausted exponential-backoff retries and no prior topic cache was found; "
            "served schema-validated ACM/IEEE deterministic fallback module."
        )
        return self._mock_generation(topic, target_complexity, citations)

    @staticmethod
    def _build_regeneration_intent_directive(educator_feedback: str) -> str:
        """
        Translates the educator's regeneration instruction into strict behavioral constraints so
        'make it simpler' simplifies existing content without replacing topics, and 'make it more in depth'
        genuinely expands depth and length instead of shortening.
        """
        fb = (educator_feedback or "").strip()
        fb_lower = fb.lower()

        base_rule = (
            "STRICT EDIT-PRESERVATION RULE:\n"
            "- Treat the CURRENT CONTENT provided below as the educator's approved working draft "
            "(it may include manual edits written by the educator).\n"
            "- DO NOT replace the section with completely new, unrelated topics or discard the educator's manual edits.\n"
            "- Retain the same core structure, chapter topics, and educator-written details, applying ONLY the requested changes.\n"
            "- NEVER invent fake citations, DOIs, or filler buzzwords.\n"
            "- Write in fluent, grammatically spotless English with valid code syntax and NO raw Markdown symbols (`**`, `__`, `###`) in plain-text fields.\n"
        )

        depth_keywords = (
            "in depth", "in-depth", "more depth", "deeper", "detailed", "more detail",
            "expand", "elaborate", "longer", "thorough", "rigorous", "advanced", "comprehensive"
        )
        simple_keywords = (
            "simpler", "simplify", "easier", "beginner", "plain", "basic",
            "less jargon", "kid", "student-friendly", "layman", "clearer"
        )
        concise_keywords = ("shorter", "concise", "brief", "summarize", "trim")

        intent_rules: List[str] = []
        if any(k in fb_lower for k in depth_keywords):
            intent_rules.append(
                "STRICT DEPTH & LENGTH EXPANSION RULE (CRITICAL):\n"
                "- The educator explicitly requested MORE IN-DEPTH content.\n"
                "- You MUST keep every existing point/edit AND expand the explanations, mechanisms, worked examples, "
                "and technical detail so the output is noticeably MORE thorough (at least 1.35x to 1.6x richer and more detailed than the input).\n"
                "- DO NOT shorten, compress, or drop existing bullets, steps, or explanations."
            )
        if any(k in fb_lower for k in simple_keywords):
            intent_rules.append(
                "STRICT SIMPLIFICATION RULE (CRITICAL):\n"
                "- The educator explicitly requested SIMPLER content.\n"
                "- Keep the EXACT same concepts, manual edits, and topic scope from the existing content, "
                "but rewrite complex jargon into clear, plain everyday language with approachable examples and analogies.\n"
                "- DO NOT swap in unrelated new topics or erase the educator's custom content."
            )
        if any(k in fb_lower for k in concise_keywords):
            intent_rules.append(
                "STRICT CONCISENESS RULE:\n"
                "- Tighten wording while keeping every core concept and manual edit intact."
            )

        if not intent_rules:
            intent_rules.append(
                "TARGETED REFINEMENT RULE:\n"
                "- Follow the educator's exact instruction closely while preserving all existing topics and manual edits."
            )

        return base_rule + "\n".join(intent_rules)

    async def regenerate_module_section(
        self,
        module: CourseModuleSchema,
        section_name: str,
        educator_feedback: str = "",
        provider_override: Optional[str] = None,
        model_override: Optional[str] = None
    ) -> CourseModuleSchema:
        """
        Single-Section Local AI Regeneration (Proposal Pages 15 & 22):
        Refines ONLY the requested pedagogical section ('theory', 'practical_application',
        'problem_solving_scenario', or 'mini_assessment') while strictly preserving existing
        manual edits, chapter_overrides, and following educator instructions accurately.
        """
        section_models = {
            "theory": TheorySection,
            "practical_application": PracticalApplication,
            "problem_solving_scenario": ProblemSolvingScenario,
            "mini_assessment": MiniAssessment,
        }
        if section_name not in section_models:
            raise ValueError(f"Unsupported section_name: {section_name}")

        target_model_cls = section_models[section_name]
        section_schema = target_model_cls.model_json_schema()

        endpoint, api_key, model, provider_name = self._resolve_provider(
            provider_override=provider_override,
            model_override=model_override
        )
        self.last_provider_used = provider_name
        self.last_model_used = model

        updated_module = module.model_copy(deep=True)
        existing_chapter_overrides = dict(updated_module.theory.chapter_overrides or {})
        existing_slide_notes = list(updated_module.theory.slide_breakdown_notes or [])
        # Exclude bulky chapter_overrides from the prompt JSON so the LLM focuses cleanly on the section text
        if section_name == "theory":
            prompt_theory = updated_module.theory.model_copy(deep=True)
            prompt_theory.chapter_overrides = {}
            current_section_json = prompt_theory.model_dump_json(indent=2)
        else:
            current_section_json = getattr(updated_module, section_name).model_dump_json(indent=2)
        theory_concepts = list(updated_module.theory.foundational_concepts or [])

        if self.use_mock or not api_key:
            self.last_provider_used = "Mock Section Regenerator"
            self.last_model_used = "mock"
            return self._mock_section_regeneration(updated_module, section_name, educator_feedback)

        constraint_note = ""
        if section_name == "practical_application":
            constraint_note = (
                "CRITICAL PREREQUISITE RULE: Every single string inside `prerequisites_covered` MUST be chosen "
                f"verbatim from the existing Theory foundational concepts list: {json.dumps(theory_concepts)}. "
                "Do NOT invent any untaught prerequisite."
            )
        elif section_name == "theory":
            existing_prereqs = list(updated_module.practical_application.prerequisites_covered or [])
            constraint_note = (
                "CRITICAL PREREQUISITE RULE: `foundational_concepts` MUST retain all concepts already required by "
                f"the Practical Lab (`{json.dumps(existing_prereqs)}`) so downstream prerequisites remain valid. "
                f"Preserve the existing number of chapters in `slide_breakdown_notes` ({len(existing_slide_notes)} items) unless the educator asks to add/remove chapters."
            )
        elif section_name == "mini_assessment":
            constraint_note = (
                "CRITICAL QUIZ RULE: Keep the existing question topics/manual edits unless asked to change them; "
                "provide at least 3 accurate diagnostic questions (`multiple_choice` with options A-D "
                "or `fill_in_the_blank`), ensuring every `correct_answer` and `explanation` is 100% factually verified."
            )
        else:
            constraint_note = (
                "CRITICAL SCENARIO RULE: Preserve the core scenario theme and manual edits while improving per educator instructions; "
                "include at least 2 scaffolded hints and at least 2 clear evaluation rubric criteria."
            )

        intent_directive = self._build_regeneration_intent_directive(educator_feedback)

        system_instruction = (
            "You are an expert AI Learning Engineer refining a SINGLE SECTION of an educator's lesson.\n"
            f"Target Section to Refine: `{section_name}`\n"
            f"{intent_directive}\n"
            f"{constraint_note}\n"
            "Return ONLY a single valid JSON object conforming strictly to the JSON Schema below "
            "(no markdown fences, no commentary, properly escaped quotes and newlines):\n"
            f"{json.dumps(section_schema)}"
        )

        user_content = (
            f"Module Title: {updated_module.module_title}\n"
            f"Academic Level: {updated_module.target_complexity}\n"
            f"Established Key Concepts: {json.dumps(theory_concepts)}\n\n"
            f"CURRENT `{section_name}` DRAFT (PRESERVE MANUAL EDITS & REFINE IN-PLACE):\n{current_section_json}\n\n"
            f"EDUCATOR INSTRUCTION (FOLLOW EXACTLY):\n"
            f"{(educator_feedback or '').strip() or 'Polish clarity and readability while preserving all existing topics and educator edits.'}"
        )

        failover_chain = self._build_failover_chain(
            provider_override=provider_override,
            model_override=model_override
        )

        for idx, (cand_endpoint, cand_key, cand_model, cand_provider) in enumerate(failover_chain):
            try:
                async with httpx.AsyncClient(timeout=75.0) as client:
                    if "generativelanguage.googleapis.com" in cand_endpoint:
                        gen_config: Dict[str, Any] = {
                            "responseMimeType": "application/json",
                            "temperature": 0.25
                        }
                        if "gemma-4" in cand_model:
                            gen_config["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}
                        gemini_payload = {
                            "system_instruction": {"parts": [{"text": system_instruction}]},
                            "contents": [{"role": "user", "parts": [{"text": user_content}]}],
                            "generationConfig": gen_config
                        }
                        response = await self._post_with_exponential_backoff(
                            client,
                            f"{cand_endpoint}?key={cand_key}",
                            headers={"Content-Type": "application/json"},
                            json_payload=gemini_payload
                        )
                        data = response.json()
                        parts = data["candidates"][0]["content"]["parts"]
                        non_thought = [p["text"] for p in parts if not p.get("thought") and "text" in p]
                        raw_json = non_thought[-1] if non_thought else parts[-1]["text"]
                    else:
                        headers = {
                            "Authorization": f"Bearer {cand_key}",
                            "Content-Type": "application/json"
                        }
                        payload: Dict[str, Any] = {
                            "model": cand_model,
                            "messages": [
                                {"role": "system", "content": system_instruction},
                                {"role": "user", "content": user_content}
                            ],
                            "temperature": 0.25,
                            "max_tokens": 8192
                        }
                        if cand_provider != "OpenRouter Free Tier":
                            payload["response_format"] = {"type": "json_object"}
                        response = await self._post_with_exponential_backoff(
                            client,
                            cand_endpoint,
                            headers=headers,
                            json_payload=payload
                        )
                        data = response.json()
                        raw_json = data["choices"][0]["message"]["content"]

                parsed, _ = self._repair_and_parse_json(raw_json)
                new_section = target_model_cls.model_validate(parsed)

                # Enforce strict Stage 3A prerequisite grounding & preserve educator chapter_overrides
                if section_name == "practical_application" and theory_concepts:
                    valid_lower = {c.lower(): c for c in theory_concepts}
                    aligned = [valid_lower[p.lower()] for p in new_section.prerequisites_covered if p.lower() in valid_lower]
                    new_section.prerequisites_covered = aligned or theory_concepts[:min(3, len(theory_concepts))]
                elif section_name == "theory":
                    existing_prereqs = list(updated_module.practical_application.prerequisites_covered or [])
                    lower_set = {c.lower() for c in new_section.foundational_concepts}
                    for ep in existing_prereqs:
                        if ep.lower() not in lower_set:
                            new_section.foundational_concepts.append(ep)
                            lower_set.add(ep.lower())
                    # Always preserve manual chapter overrides so they are never wiped out
                    if existing_chapter_overrides:
                        merged_overrides = dict(existing_chapter_overrides)
                        if new_section.chapter_overrides:
                            merged_overrides.update(new_section.chapter_overrides)
                        new_section.chapter_overrides = merged_overrides
                    if not new_section.slide_breakdown_notes and existing_slide_notes:
                        new_section.slide_breakdown_notes = existing_slide_notes

                setattr(updated_module, section_name, new_section)
                updated_module = self._polish_module_text(updated_module)
                self.last_provider_used = cand_provider if idx == 0 else f"{cand_provider} (Auto-Failover #{idx})"
                self.last_model_used = cand_model
                return updated_module
            except Exception as e:
                logger.warning(f"Section regen via {cand_provider} ({cand_model}) failed: {e}")
                continue

        self.last_provider_used = f"{provider_name} (Fallback -> Local Section Regenerator)"
        return self._mock_section_regeneration(updated_module, section_name, educator_feedback)

    def _mock_section_regeneration(
        self,
        module: CourseModuleSchema,
        section_name: str,
        educator_feedback: str = ""
    ) -> CourseModuleSchema:
        note = f" (Refined per educator guidance: {educator_feedback.strip()[:90]})" if educator_feedback.strip() else " (Refreshed Version)"
        if section_name == "theory":
            module.theory.title = f"{module.theory.title}{note}"
        elif section_name == "practical_application":
            module.practical_application.project_title = f"{module.practical_application.project_title}{note}"
        elif section_name == "problem_solving_scenario":
            module.problem_solving_scenario.scenario_title = f"{module.problem_solving_scenario.scenario_title}{note}"
        elif section_name == "mini_assessment":
            module.mini_assessment.assessment_title = f"{module.mini_assessment.assessment_title}{note}"
        return module

    async def regenerate_specific_chapter(
        self,
        module: CourseModuleSchema,
        section_name: str,
        chapter_index: int,
        chapter_key: Optional[str] = None,
        slides_per_chapter: int = 5,
        educator_feedback: str = "",
        provider_override: Optional[str] = None,
        model_override: Optional[str] = None
    ) -> CourseModuleSchema:
        """
        Regenerates ONLY a specific chapter's Slides ('theory'), Chapter Lab ('practical_application'),
        Mini Challenge ('problem_solving_scenario'), or Mini Quiz ('mini_assessment'), storing the result
        inside `module.theory.chapter_overrides[ch_key]` so all other chapters remain untouched and overrides
        travel cleanly with the chapter if reordered.
        """
        updated_module = module.model_copy(deep=True)
        notes = list(updated_module.theory.slide_breakdown_notes or [])
        ch_idx = max(0, int(chapter_index) - 1)
        ch_key = (chapter_key or "").strip()
        if not ch_key:
            ch_key = notes[ch_idx] if ch_idx < len(notes) else f"Chapter {chapter_index}: {updated_module.module_title}"
        if ch_idx < len(notes):
            ch_key = notes[ch_idx]

        num_slides = max(3, min(10, int(slides_per_chapter or 5)))
        concepts = list(updated_module.theory.foundational_concepts or ["Core Concept"])
        concept = concepts[ch_idx % len(concepts)]
        feedback_str = (educator_feedback or "").strip() or "Create a clearer, fresh, engaging version tailored specifically for this chapter."

        if section_name == "theory":
            override_field = "slides"
            schema_hint = {
                "slides": [
                    {
                        "slide_title": "Concise Slide Title",
                        "bullets": ["Bullet 1", "Bullet 2", "Bullet 3", "Bullet 4"],
                        "speaker_notes": "Brief teacher speaking notes"
                    }
                ]
            }
            task_desc = f"Generate EXACTLY {num_slides} detailed presentation slides for Chapter {chapter_index} ('{ch_key}')."
        elif section_name == "practical_application":
            override_field = "lab"
            is_coding_topic = self._is_coding_or_software_topic(
                f"{module.module_title or ''} {module.theory.title if module.theory else ''} {ch_key or ''}"
            )
            schema_hint = {
                "lab": {
                    "lab_title": "Focused Hands-On Chapter Lab Title",
                    "duration_mins": "20-30 min",
                    "prerequisites": [concept],
                    "steps": [
                        {
                            "step_number": 1,
                            "instruction": "Clear step instruction",
                            "code_or_command": "# Code or command" if is_coding_topic else "",
                            "expected_outcome": "Observable verification result"
                        },
                        {
                            "step_number": 2,
                            "instruction": "Second implementation/verification step",
                            "code_or_command": "# Verification test" if is_coding_topic else "",
                            "expected_outcome": "Expected passing check"
                        }
                    ],
                    "reference_code": "# Complete compact chapter lab solution" if is_coding_topic else ""
                }
            }
            task_desc = (
                f"Generate a focused 20-30 minute hands-on practical lab specifically for Chapter {chapter_index} ('{ch_key}'). "
                + (
                    "Include runnable code snippets relevant to this chapter."
                    if is_coding_topic
                    else "This is a non-programming topic: leave `code_or_command` and `reference_code` empty strings (\"\") and focus on clear physical/classroom hands-on instructions."
                )
            )
        elif section_name == "problem_solving_scenario":
            override_field = "challenge"
            schema_hint = {
                "challenge": {
                    "duration_mins": "10-15 min",
                    "mini_scenario": "Brief realistic in-class context",
                    "prompt": "Focused unguided mini-challenge prompt for students",
                    "hints": ["Hint 1", "Hint 2"],
                    "rubric_criteria": ["Rubric criterion 1", "Rubric criterion 2"]
                }
            }
            task_desc = f"Generate a focused 10-15 minute in-class mini problem-solving challenge specifically for Chapter {chapter_index} ('{ch_key}')."
        else:
            override_field = "quiz"
            schema_hint = {
                "quiz": [
                    {
                        "question_id": 1,
                        "question_type": "multiple_choice",
                        "prompt": "Question 1 prompt",
                        "options": [
                            {"key": "A", "text": "Option A"},
                            {"key": "B", "text": "Option B"},
                            {"key": "C", "text": "Option C"},
                            {"key": "D", "text": "Option D"}
                        ],
                        "correct_answer": "A",
                        "explanation": "Clear rationale"
                    },
                    {
                        "question_id": 2,
                        "question_type": "multiple_choice",
                        "prompt": "Question 2 prompt",
                        "options": [
                            {"key": "A", "text": "Option A"},
                            {"key": "B", "text": "Option B"},
                            {"key": "C", "text": "Option C"},
                            {"key": "D", "text": "Option D"}
                        ],
                        "correct_answer": "B",
                        "explanation": "Clear rationale"
                    },
                    {
                        "question_id": 3,
                        "question_type": "fill_in_blank",
                        "prompt": "Short-answer exit ticket question",
                        "options": [],
                        "correct_answer": "Expected concise answer",
                        "explanation": "Grading rubric rationale"
                    }
                ]
            }
            task_desc = f"Generate EXACTLY 3 chapter mini-quiz questions (2 multiple_choice + 1 fill_in_blank) specifically for Chapter {chapter_index} ('{ch_key}')."

        # Collect the chapter's CURRENT existing content (including any educator manual edits)
        # so regeneration refines it in-place rather than replacing it with unrelated material
        from app.services.exporter import LessonResourceExporter
        current_chapter_content: Any = None
        existing_override_entry = (updated_module.theory.chapter_overrides or {}).get(ch_key) or {}
        if isinstance(existing_override_entry, dict) and existing_override_entry.get(override_field):
            current_chapter_content = existing_override_entry.get(override_field)
        else:
            total_ch = max(len(notes), int(chapter_index), 1)
            try:
                if section_name == "theory":
                    sets = LessonResourceExporter.build_chapter_slide_sets(
                        updated_module, target_chapters=total_ch, slides_per_chapter=num_slides
                    )
                    if ch_idx < len(sets):
                        current_chapter_content = sets[ch_idx].get("slides", [])
                elif section_name == "practical_application":
                    labs = LessonResourceExporter.build_chapter_practical_labs(updated_module, target_chapters=total_ch)
                    if ch_idx < len(labs):
                        current_chapter_content = labs[ch_idx]
                elif section_name == "problem_solving_scenario":
                    chals = LessonResourceExporter.build_chapter_mini_challenges(updated_module, target_chapters=total_ch)
                    if ch_idx < len(chals):
                        current_chapter_content = chals[ch_idx]
                else:
                    quizzes = LessonResourceExporter.build_chapter_mini_quizzes(updated_module, target_chapters=total_ch)
                    if ch_idx < len(quizzes):
                        current_chapter_content = quizzes[ch_idx].get("questions", [])
            except Exception:
                current_chapter_content = None

        endpoint, api_key, model, provider_name = self._resolve_provider(
            provider_override=provider_override,
            model_override=model_override
        )
        self.last_provider_used = provider_name
        self.last_model_used = model

        intent_directive = self._build_regeneration_intent_directive(educator_feedback)

        system_instruction = (
            "You are an expert AI Learning Engineer refining content for ONE SPECIFIC CHAPTER of an educator's lesson.\n"
            f"{task_desc}\n"
            f"{intent_directive}\n"
            "Return ONLY a valid JSON object matching this exact structure (no markdown fences, no commentary):\n"
            f"{json.dumps(schema_hint)}"
        )
        current_draft_block = (
            f"\nCURRENT CHAPTER {chapter_index} DRAFT (PRESERVE EDUCATOR EDITS & APPLY ONLY REQUESTED CHANGES):\n"
            f"{json.dumps({override_field: current_chapter_content}, indent=2)}\n"
            if current_chapter_content else ""
        )
        user_content = (
            f"Course Module: {updated_module.module_title}\n"
            f"Academic Level: {updated_module.target_complexity}\n"
            f"Target Chapter #{chapter_index}: {ch_key}\n"
            f"Primary Concept Focus: {concept}\n"
            f"Course Key Concepts: {json.dumps(concepts)}\n"
            f"{current_draft_block}\n"
            f"EDUCATOR INSTRUCTION FOR CHAPTER {chapter_index} (FOLLOW EXACTLY):\n{feedback_str}"
        )

        if not self.use_mock and api_key:
            failover_chain = self._build_failover_chain(
                provider_override=provider_override,
                model_override=model_override
            )
            for idx, (cand_endpoint, cand_key, cand_model, cand_provider) in enumerate(failover_chain):
                try:
                    async with httpx.AsyncClient(timeout=75.0) as client:
                        if "generativelanguage.googleapis.com" in cand_endpoint:
                            gen_config: Dict[str, Any] = {
                                "responseMimeType": "application/json",
                                "temperature": 0.25
                            }
                            if "gemma-4" in cand_model:
                                gen_config["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}
                            resp = await self._post_with_exponential_backoff(
                                client,
                                f"{cand_endpoint}?key={cand_key}",
                                headers={"Content-Type": "application/json"},
                                json_payload={
                                    "system_instruction": {"parts": [{"text": system_instruction}]},
                                    "contents": [{"role": "user", "parts": [{"text": user_content}]}],
                                    "generationConfig": gen_config
                                }
                            )
                            parts = resp.json()["candidates"][0]["content"]["parts"]
                            non_thought = [p["text"] for p in parts if not p.get("thought") and "text" in p]
                            raw_json = non_thought[-1] if non_thought else parts[-1]["text"]
                        else:
                            payload: Dict[str, Any] = {
                                "model": cand_model,
                                "messages": [
                                    {"role": "system", "content": system_instruction},
                                    {"role": "user", "content": user_content}
                                ],
                                "temperature": 0.25,
                                "max_tokens": 8192
                            }
                            if cand_provider != "OpenRouter Free Tier":
                                payload["response_format"] = {"type": "json_object"}
                            resp = await self._post_with_exponential_backoff(
                                client,
                                cand_endpoint,
                                headers={"Authorization": f"Bearer {cand_key}", "Content-Type": "application/json"},
                                json_payload=payload
                            )
                            raw_json = resp.json()["choices"][0]["message"]["content"]

                    parsed, _ = self._repair_and_parse_json(raw_json)
                    val = parsed.get(override_field)
                    if val:
                        overrides = dict(updated_module.theory.chapter_overrides or {})
                        entry = dict(overrides.get(ch_key) or {})
                        entry[override_field] = val
                        overrides[ch_key] = entry
                        updated_module.theory.chapter_overrides = overrides
                        self.last_provider_used = cand_provider if idx == 0 else f"{cand_provider} (Auto-Failover #{idx})"
                        self.last_model_used = cand_model
                        return updated_module
                except Exception as e:
                    logger.warning(f"Chapter {chapter_index} regen via {cand_provider} ({cand_model}) failed: {e}")
                    continue

        # Safe deterministic edit-preserving fallback if offline/exhausted
        overrides = dict(updated_module.theory.chapter_overrides or {})
        entry = dict(overrides.get(ch_key) or {})
        if current_chapter_content:
            preserved = json.loads(json.dumps(current_chapter_content))
            tag_note = f" [{feedback_str[:60]}]" if feedback_str else ""
            if section_name == "theory" and isinstance(preserved, list) and preserved:
                preserved[0]["speaker_notes"] = (preserved[0].get("speaker_notes") or "") + tag_note
            elif section_name == "practical_application" and isinstance(preserved, dict):
                preserved["lab_title"] = (preserved.get("lab_title") or f"Chapter {chapter_index} Lab") + tag_note
            elif section_name == "problem_solving_scenario" and isinstance(preserved, dict):
                preserved["prompt"] = (preserved.get("prompt") or "") + tag_note
            entry[override_field] = preserved
        else:
            entry[override_field] = schema_hint[override_field]
        overrides[ch_key] = entry
        updated_module.theory.chapter_overrides = overrides
        self.last_provider_used = f"{provider_name} (Fallback -> Local Chapter Regenerator)"
        return updated_module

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
