import csv
import html as _html
import io
import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple
import httpx

from app.schemas.curriculum import CourseModuleSchema
from app.services.exporter import LessonResourceExporter, _strip_markdown_and_polish
from app.services.synthesizer import SynthesizerService

logger = logging.getLogger(__name__)

# Allowed safe text/data file extensions for AI-synthesized exports
ALLOWED_EXTENSIONS = {
    ".txt", ".csv", ".tsv", ".xml", ".gift", ".json", ".md",
    ".tex", ".html", ".htm", ".yaml", ".yml", ".gs", ".qti", ".rtf",
}

EXTENSION_TO_MIME = {
    ".txt": "text/plain; charset=utf-8",
    ".gift": "text/plain; charset=utf-8",
    ".tsv": "text/tab-separated-values; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".xml": "application/xml; charset=utf-8",
    ".qti": "application/xml; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".tex": "application/x-tex; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".yaml": "application/x-yaml; charset=utf-8",
    ".yml": "application/x-yaml; charset=utf-8",
    ".gs": "text/javascript; charset=utf-8",
    ".rtf": "application/rtf",
}

# Verified reference specifications for popular LMS & quiz platforms so the AI always
# follows official import schemas even when live web snippets are brief.
KNOWN_FORMAT_SPECS: List[Dict[str, Any]] = [
    {
        "key": "moodle_gift",
        "name": "Moodle GIFT",
        "keywords": ["gift", "moodle gift"],
        "ext": ".txt",
        "instructions": "In Moodle, open Question Bank -> Import -> choose GIFT format -> upload this .txt file.",
        "spec": (
            "Moodle GIFT format (.txt UTF-8): Each question starts with optional title ::Q1:: Question text {\n"
            "  =Correct option #Feedback\n"
            "  ~Incorrect option 1\n"
            "  ~Incorrect option 2\n"
            "  ####General explanation\n"
            "}\n"
            "Short answer questions use: ::Q2:: Prompt {=Model answer ####Explanation}.\n"
            "Escape special GIFT characters (~ = # { } :) inside question/answer text with a backslash (\\)."
        ),
    },
    {
        "key": "moodle_xml",
        "name": "Moodle XML",
        "keywords": ["moodle xml", "moodle"],
        "ext": ".xml",
        "instructions": "In Moodle, open Question Bank -> Import -> choose Moodle XML format -> upload this .xml file.",
        "spec": (
            "Moodle XML format (.xml UTF-8): Root <quiz> containing <question type=\"multichoice\"> or "
            "<question type=\"shortanswer\"> with <name><text>...</text></name>, "
            "<questiontext format=\"html\"><text><![CDATA[...]]></text></questiontext>, "
            "<generalfeedback format=\"html\"><text><![CDATA[...]]></text></generalfeedback>, "
            "<single>true</single>, and <answer fraction=\"100\"|\"0\"><text>...</text></answer>."
        ),
    },
    {
        "key": "aiken",
        "name": "Aiken Format (Moodle / Canvas / Brightspace)",
        "keywords": ["aiken"],
        "ext": ".txt",
        "instructions": "Import via Question Bank -> Import -> Aiken format (supports multiple-choice questions).",
        "spec": (
            "Aiken format (.txt UTF-8): Question prompt on a single line (no line breaks), followed immediately by "
            "uppercase letter choices 'A. Text', 'B. Text', 'C. Text', 'D. Text', followed immediately by "
            "'ANSWER: A' (single uppercase letter), then one blank line before the next question."
        ),
    },
    {
        "key": "kahoot",
        "name": "Kahoot! Quiz Import CSV",
        "keywords": ["kahoot"],
        "ext": ".csv",
        "instructions": "In Kahoot! Creator, click Add question -> Import spreadsheet -> upload this CSV (or open in Excel and save as .xlsx).",
        "spec": (
            "Kahoot spreadsheet CSV columns: Question,Answer 1,Answer 2,Answer 3,Answer 4,Time limit (sec),Correct answer(s)\n"
            "Constraints: Question <= 120 chars, each Answer <= 75 chars, Time limit in {5,10,20,30,60,90,120}, "
            "Correct answer(s) is the 1-based answer number (1, 2, 3, or 4)."
        ),
    },
    {
        "key": "quizizz",
        "name": "Quizizz / Wayground Bulk Import CSV",
        "keywords": ["quizizz", "wayground"],
        "ext": ".csv",
        "instructions": "In Quizizz, create a Quiz -> Import from spreadsheet -> upload this CSV.",
        "spec": (
            "Quizizz CSV columns: Question Text,Question Type,Option 1,Option 2,Option 3,Option 4,Option 5,"
            "Correct Answer,Time in seconds,Image Link,Answer explanation\n"
            "Question Type is 'Multiple Choice' or 'Open-Ended'. For Multiple Choice, Correct Answer is 1..4."
        ),
    },
    {
        "key": "blooket",
        "name": "Blooket Question Set CSV",
        "keywords": ["blooket"],
        "ext": ".csv",
        "instructions": "In Blooket, click Create -> CSV Import -> Upload CSV and select this file.",
        "spec": (
            "Blooket CSV columns: Question #,Question Text,Answer 1,Answer 2,Answer 3 (Optional),Answer 4 (Optional),"
            "Time Limit (sec) (Max: 300 seconds),Correct Answer(s) (Only include Answer #)\n"
            "Correct Answer(s) uses 1-based integer index (1..4)."
        ),
    },
    {
        "key": "gimkit",
        "name": "Gimkit Kit Import CSV",
        "keywords": ["gimkit"],
        "ext": ".csv",
        "instructions": "In Gimkit, create a New Kit -> Import from Spreadsheet -> upload this CSV.",
        "spec": (
            "Gimkit CSV columns: Question,Correct Answer,Incorrect Answer 1,Incorrect Answer 2,Incorrect Answer 3"
        ),
    },
    {
        "key": "canvas_qti",
        "name": "Canvas / IMS QTI 1.2 XML",
        "keywords": ["canvas", "qti", "ims qti", "brightspace", "d2l", "schoology"],
        "ext": ".xml",
        "instructions": "In Canvas/D2L/Schoology, go to Course Settings -> Import Course Content -> QTI XML package.",
        "spec": (
            "IMS QTI 1.2 XML (<questestinterop><assessment ident=\"...\" title=\"...\"><section ident=\"root_section\">"
            "<item ident=\"Q1\" title=\"Question 1\">...</item></section></assessment></questestinterop>) with "
            "<presentation><material><mattext>...</mattext></material><response_lid>...</response_lid></presentation> "
            "and <resprocessing> marking the correct <varequal> with score 100."
        ),
    },
    {
        "key": "anki",
        "name": "Anki Flashcards Import TSV",
        "keywords": ["anki", "quizlet"],
        "ext": ".txt",
        "instructions": "In Anki, click File -> Import -> choose this tab-separated .txt file (Fields separated by Tab).",
        "spec": (
            "Anki tab-separated text file (.txt) starting with headers:\n"
            "#separator:tab\n#html:false\n#columns:Front\tBack\tTags\n"
            "Each row: Question + options on Front<TAB>Correct Answer + Explanation on Back<TAB>topic_tag (no tabs or raw newlines inside fields)."
        ),
    },
    {
        "key": "latex",
        "name": "LaTeX Exam Class (.tex)",
        "keywords": ["latex", ".tex", "overleaf"],
        "ext": ".tex",
        "instructions": "Open in Overleaf or compile with pdflatex using the standard LaTeX 'exam' document class.",
        "spec": (
            "LaTeX exam format: \\documentclass[answers]{exam} with \\begin{questions}, \\question ..., "
            "\\begin{choices} ... \\choice ... \\CorrectChoice ... \\end{choices}, and \\begin{solution}...\\end{solution}."
        ),
    },
    {
        "key": "json",
        "name": "Structured Quiz JSON",
        "keywords": ["json", "api"],
        "ext": ".json",
        "instructions": "Ready for programmatic import into custom LMS apps, web quizzes, or grading scripts.",
        "spec": (
            "Clean UTF-8 JSON object with keys: title, module_title, question_count, questions[] "
            "(each containing id, type, prompt, options, correct_answer, explanation)."
        ),
    },
    {
        "key": "markdown",
        "name": "Markdown Quiz & Answer Key (.md)",
        "keywords": ["markdown", ".md", "notion", "obsidian", "github"],
        "ext": ".md",
        "instructions": "Paste or import directly into Notion, Obsidian, GitHub, or any Markdown editor.",
        "spec": (
            "Clean GitHub-Flavored Markdown with numbered questions, lettered options, and a separated Answer Key section."
        ),
    },
    {
        "key": "html",
        "name": "Interactive Self-Contained HTML Quiz",
        "keywords": ["html", "web page", "webpage", "interactive web"],
        "ext": ".html",
        "instructions": "Open this .html file in any web browser to run the quiz offline with instant answer checking.",
        "spec": (
            "Self-contained HTML5 document with clean CSS and vanilla JS allowing students to select answers and click Check Score."
        ),
    },
]


class QuizFormatExporterAgent:
    """
    Universal AI Quiz Format Search & Export Agent (v2.0.4).
    Allows educators to type ANY desired quiz export format (e.g., Moodle GIFT, Kahoot CSV,
    Canvas QTI XML, Quizizz CSV, Blooket, Aiken, Anki, LaTeX, Blackboard, PowerPoint, etc.).
    1. Routes exact native binary/deterministic formats directly to verified exporters.
    2. Searches live web format specifications + verified LMS spec reference templates.
    3. Synthesizes the exact import-ready file via Scholar.AI's multi-provider AI failover chain,
       with deterministic fallbacks so exports remain 100% reliable even offline.
    """

    @staticmethod
    def _safe_slug(text: str, max_len: int = 32) -> str:
        clean = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "custom").lower()).strip("_")
        return clean[:max_len] or "custom"

    @staticmethod
    def _match_native_format(requested_format: str) -> Optional[str]:
        """
        Detects if the user's free-text format prompt explicitly asks for one of the
        native binary or deterministic formats so binary files (.pptx / .pdf) are always
        produced by real binary libraries rather than plain text.
        """
        q = (requested_format or "").lower().strip()
        if not q:
            return None

        # PowerPoint / Q&A slides
        if any(k in q for k in ("pptx", "powerpoint", "power point", "slide deck", "quiz slides")):
            return "quiz_pptx"
        # Blackboard Learn native tab-delimited format
        if "blackboard" in q or "bb learn" in q:
            return "blackboard"
        # Google Forms native Apps Script
        if "google form" in q or "apps script" in q or q.endswith(".gs"):
            return "gforms"
        # Native PDF handouts
        if "pdf" in q:
            if any(k in q for k in ("answer", "key", "teacher", "solution", "marking", "grading")):
                return "quiz_answer_key"
            return "quiz_student"
        return None

    @staticmethod
    def _match_known_spec(requested_format: str) -> Optional[Dict[str, Any]]:
        q = (requested_format or "").lower().strip()
        for entry in KNOWN_FORMAT_SPECS:
            if any(kw in q for kw in entry["keywords"]):
                return entry
        return None

    @classmethod
    async def search_format_specification_online(cls, requested_format: str) -> Tuple[str, bool]:
        """
        Performs a fast, timeout-safe live web lookup for the requested quiz import format
        specification (DuckDuckGo Instant Answer + Lite search snippets).
        Returns (snippet_text, web_lookup_succeeded).
        """
        query = f"{requested_format.strip()} quiz import file format template syntax"
        snippets: List[str] = []

        try:
            async with httpx.AsyncClient(
                timeout=4.5,
                follow_redirects=True,
                headers={"User-Agent": "ScholarAI-FormatLookup/2.0 (Educational LMS Exporter)"}
            ) as client:
                # 1. DuckDuckGo Instant Answer JSON API
                try:
                    ia_resp = await client.get(
                        "https://api.duckduckgo.com/",
                        params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"}
                    )
                    if ia_resp.status_code == 200:
                        ia_data = ia_resp.json()
                        if ia_data.get("AbstractText"):
                            snippets.append(f"Summary: {ia_data['AbstractText'][:420]}")
                        for rt in (ia_data.get("RelatedTopics") or [])[:3]:
                            if isinstance(rt, dict) and rt.get("Text"):
                                snippets.append(rt["Text"][:240])
                except Exception:
                    pass

                # 2. DuckDuckGo HTML search snippets for concrete column headers / import rules
                try:
                    html_resp = await client.get(
                        "https://html.duckduckgo.com/html/",
                        params={"q": query}
                    )
                    if html_resp.status_code == 200 and html_resp.text:
                        found = re.findall(
                            r'class="result__snippet"[^>]*>(.*?)</a>',
                            html_resp.text,
                            flags=re.IGNORECASE | re.DOTALL,
                        )
                        for raw_snip in found[:4]:
                            clean_snip = re.sub(r"<[^>]+>", "", raw_snip)
                            clean_snip = _html.unescape(re.sub(r"\s+", " ", clean_snip)).strip()
                            if clean_snip and len(clean_snip) > 25:
                                snippets.append(clean_snip[:320])
                except Exception:
                    pass
        except Exception as exc:
            logger.debug(f"Live web format lookup skipped/timed out for '{requested_format}': {exc}")

        if snippets:
            deduped = list(dict.fromkeys(snippets))[:5]
            return "\n- ".join(["Live Web Format Lookup Findings:"] + deduped), True
        return "", False

    @staticmethod
    def _sanitize_extension(raw_ext: str, fallback_ext: str = ".txt") -> str:
        ext = (raw_ext or "").strip().lower()
        if ext and not ext.startswith("."):
            ext = "." + ext
        ext = re.sub(r"[^a-z0-9.]", "", ext)
        if ext in ALLOWED_EXTENSIONS:
            return ext
        return fallback_ext if fallback_ext in ALLOWED_EXTENSIONS else ".txt"

    @classmethod
    def _deterministic_format_fallback(
        cls,
        requested_format: str,
        quiz_title: str,
        module_title: str,
        q_list: List[Dict[str, Any]],
        known_spec: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Generates clean, import-ready deterministic output for popular LMS formats (or structured
        CSV/plain text for arbitrary formats) when external AI gateways are offline or in mock mode.
        """
        spec_key = known_spec["key"] if known_spec else ""
        q_low = (requested_format or "").lower()

        def clean(s: str) -> str:
            return re.sub(r"\s+", " ", _strip_markdown_and_polish(s or "")).strip()

        def find_correct_index_and_text(q: Dict[str, Any]) -> Tuple[int, str, List[str]]:
            opts = q.get("options") or []
            ans_raw = clean(q.get("correct_answer", ""))
            ans_up = ans_raw.upper()
            opt_texts = [clean(o.get("text", "")) for o in opts]
            for idx, o in enumerate(opts, start=1):
                if str(o.get("key", "")).strip().upper() == ans_up:
                    return idx, opt_texts[idx - 1], opt_texts
            return 1, (opt_texts[0] if opt_texts else ans_raw), opt_texts

        # 1. Moodle GIFT
        if spec_key == "moodle_gift" or "gift" in q_low:
            def g_esc(s: str) -> str:
                s = clean(s)
                for ch in ("\\", "~", "=", "#", "{", "}", ":"):
                    s = s.replace(ch, "\\" + ch)
                return s

            blocks: List[str] = [f"// Moodle GIFT Export — {clean(quiz_title)}"]
            for i, q in enumerate(q_list, start=1):
                prompt = g_esc(q.get("prompt", ""))
                exp = g_esc(q.get("explanation", ""))
                opts = q.get("options") or []
                ans_up = clean(q.get("correct_answer", "")).upper()
                if opts:
                    lines = [f"::Q{i}:: {prompt} {{"]
                    for o in opts:
                        prefix = "=" if str(o.get("key", "")).strip().upper() == ans_up else "~"
                        lines.append(f"  {prefix}{g_esc(o.get('text', ''))}")
                    if exp:
                        lines.append(f"  ####{exp}")
                    lines.append("}")
                    blocks.append("\n".join(lines))
                else:
                    ans = g_esc(q.get("correct_answer", ""))
                    blocks.append(f"::Q{i}:: {prompt} {{={ans} ####{exp}}}")
            return {
                "format_name": "Moodle GIFT",
                "file_extension": ".txt",
                "mime_type": "text/plain; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[0]["instructions"],
                "file_content": "\n\n".join(blocks) + "\n",
            }

        # 2. Moodle XML
        if spec_key == "moodle_xml":
            parts = ['<?xml version="1.0" encoding="UTF-8"?>', "<quiz>"]
            for i, q in enumerate(q_list, start=1):
                prompt = clean(q.get("prompt", ""))
                exp = clean(q.get("explanation", ""))
                opts = q.get("options") or []
                ans_up = clean(q.get("correct_answer", "")).upper()
                if opts:
                    parts.append('  <question type="multichoice">')
                    parts.append(f"    <name><text>Q{i}</text></name>")
                    parts.append(f'    <questiontext format="html"><text><![CDATA[<p>{_html.escape(prompt)}</p>]]></text></questiontext>')
                    parts.append(f'    <generalfeedback format="html"><text><![CDATA[<p>{_html.escape(exp)}</p>]]></text></generalfeedback>')
                    parts.append("    <single>true</single><shuffleanswers>true</shuffleanswers>")
                    for o in opts:
                        frac = "100" if str(o.get("key", "")).strip().upper() == ans_up else "0"
                        parts.append(f'    <answer fraction="{frac}" format="html"><text><![CDATA[{_html.escape(clean(o.get("text", "")))}]]></text></answer>')
                    parts.append("  </question>")
                else:
                    ans = clean(q.get("correct_answer", ""))
                    parts.append('  <question type="shortanswer">')
                    parts.append(f"    <name><text>Q{i}</text></name>")
                    parts.append(f'    <questiontext format="html"><text><![CDATA[<p>{_html.escape(prompt)}</p>]]></text></questiontext>')
                    parts.append(f'    <generalfeedback format="html"><text><![CDATA[<p>{_html.escape(exp)}</p>]]></text></generalfeedback>')
                    parts.append(f'    <answer fraction="100" format="moodle_auto_format"><text>{_html.escape(ans)}</text></answer>')
                    parts.append("  </question>")
            parts.append("</quiz>\n")
            return {
                "format_name": "Moodle XML",
                "file_extension": ".xml",
                "mime_type": "application/xml; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[1]["instructions"],
                "file_content": "\n".join(parts),
            }

        # 3. Aiken Format
        if spec_key == "aiken" or "aiken" in q_low:
            blocks = []
            for q in q_list:
                opts = q.get("options") or []
                if not opts:
                    continue
                lines = [clean(q.get("prompt", ""))]
                for o in opts:
                    key = str(o.get("key", "A")).strip().upper()[:1]
                    lines.append(f"{key}. {clean(o.get('text', ''))}")
                ans_letter = clean(q.get("correct_answer", "A")).upper()[:1] or "A"
                lines.append(f"ANSWER: {ans_letter}")
                blocks.append("\n".join(lines))
            if not blocks:
                blocks.append("No multiple-choice questions available for Aiken format.")
            return {
                "format_name": "Aiken Format",
                "file_extension": ".txt",
                "mime_type": "text/plain; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[2]["instructions"],
                "file_content": "\n\n".join(blocks) + "\n",
            }

        # 4. Kahoot CSV
        if spec_key == "kahoot" or "kahoot" in q_low:
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["Question", "Answer 1", "Answer 2", "Answer 3", "Answer 4", "Time limit (sec)", "Correct answer(s)"])
            for q in q_list:
                c_idx, c_txt, opt_texts = find_correct_index_and_text(q)
                padded = (opt_texts + ["", "", "", ""])[:4]
                if not any(padded):
                    padded = [c_txt[:75], "Alternative answer", "", ""]
                    c_idx = 1
                w.writerow([
                    clean(q.get("prompt", ""))[:120],
                    padded[0][:75], padded[1][:75], padded[2][:75], padded[3][:75],
                    30, c_idx
                ])
            return {
                "format_name": "Kahoot! Quiz Import CSV",
                "file_extension": ".csv",
                "mime_type": "text/csv; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[3]["instructions"],
                "file_content": buf.getvalue(),
            }

        # 5. Quizizz CSV
        if spec_key == "quizizz" or "quizizz" in q_low:
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow([
                "Question Text", "Question Type", "Option 1", "Option 2", "Option 3", "Option 4",
                "Option 5", "Correct Answer", "Time in seconds", "Image Link", "Answer explanation"
            ])
            for q in q_list:
                c_idx, c_txt, opt_texts = find_correct_index_and_text(q)
                is_mc = bool(opt_texts)
                padded = (opt_texts + ["", "", "", "", ""])[:5]
                w.writerow([
                    clean(q.get("prompt", "")),
                    "Multiple Choice" if is_mc else "Open-Ended",
                    padded[0], padded[1], padded[2], padded[3], padded[4],
                    c_idx if is_mc else c_txt,
                    30, "", clean(q.get("explanation", ""))
                ])
            return {
                "format_name": "Quizizz Bulk Import CSV",
                "file_extension": ".csv",
                "mime_type": "text/csv; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[4]["instructions"],
                "file_content": buf.getvalue(),
            }

        # 6. Blooket CSV
        if spec_key == "blooket" or "blooket" in q_low:
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow([
                "Question #", "Question Text", "Answer 1", "Answer 2",
                "Answer 3 (Optional)", "Answer 4 (Optional)",
                "Time Limit (sec) (Max: 300 seconds)", "Correct Answer(s) (Only include Answer #)"
            ])
            for i, q in enumerate(q_list, start=1):
                c_idx, c_txt, opt_texts = find_correct_index_and_text(q)
                padded = (opt_texts + ["", "", "", ""])[:4]
                if not any(padded):
                    padded = [c_txt, "Other response", "", ""]
                    c_idx = 1
                w.writerow([i, clean(q.get("prompt", "")), padded[0], padded[1], padded[2], padded[3], 25, c_idx])
            return {
                "format_name": "Blooket Question Set CSV",
                "file_extension": ".csv",
                "mime_type": "text/csv; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[5]["instructions"],
                "file_content": buf.getvalue(),
            }

        # 7. Gimkit CSV
        if spec_key == "gimkit" or "gimkit" in q_low:
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["Question", "Correct Answer", "Incorrect Answer 1", "Incorrect Answer 2", "Incorrect Answer 3"])
            for q in q_list:
                c_idx, c_txt, opt_texts = find_correct_index_and_text(q)
                wrongs = [t for idx, t in enumerate(opt_texts, start=1) if idx != c_idx]
                wrongs = (wrongs + ["", "", ""])[:3]
                w.writerow([clean(q.get("prompt", "")), c_txt, wrongs[0], wrongs[1], wrongs[2]])
            return {
                "format_name": "Gimkit Kit Import CSV",
                "file_extension": ".csv",
                "mime_type": "text/csv; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[6]["instructions"],
                "file_content": buf.getvalue(),
            }

        # 8. Canvas / IMS QTI 1.2 XML
        if spec_key == "canvas_qti" or "qti" in q_low or "canvas" in q_low:
            parts = [
                '<?xml version="1.0" encoding="UTF-8"?>',
                '<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2">',
                f'  <assessment ident="scholar_ai_quiz" title="{_html.escape(clean(quiz_title))}">',
                '    <section ident="root_section">',
            ]
            for i, q in enumerate(q_list, start=1):
                prompt = _html.escape(clean(q.get("prompt", "")))
                opts = q.get("options") or []
                ans_up = clean(q.get("correct_answer", "")).upper()
                parts.append(f'      <item ident="Q{i}" title="Question {i}">')
                parts.append("        <presentation>")
                parts.append(f'          <material><mattext texttype="text/plain">{prompt}</mattext></material>')
                if opts:
                    parts.append('          <response_lid ident="response1" rcardinality="Single"><render_choice>')
                    for o in opts:
                        key = _html.escape(str(o.get("key", "A")).strip().upper())
                        txt = _html.escape(clean(o.get("text", "")))
                        parts.append(f'            <response_label ident="{key}"><material><mattext texttype="text/plain">{txt}</mattext></material></response_label>')
                    parts.append("          </render_choice></response_lid>")
                else:
                    parts.append('          <response_str ident="response1" rcardinality="Single"><render_fib/></response_str>')
                parts.append("        </presentation>")
                parts.append("        <resprocessing><outcomes><decvar maxvalue=\"100\" minvalue=\"0\" varname=\"SCORE\" vartype=\"Decimal\"/></outcomes>")
                parts.append(f'          <respcondition continue="No"><conditionvar><varequal respident="response1">{_html.escape(ans_up or clean(q.get("correct_answer", "")))}</varequal></conditionvar><setvar action="Set" varname="SCORE">100</setvar></respcondition>')
                parts.append("        </resprocessing>")
                parts.append("      </item>")
            parts.extend(["    </section>", "  </assessment>", "</questestinterop>\n"])
            return {
                "format_name": "Canvas / IMS QTI 1.2 XML",
                "file_extension": ".xml",
                "mime_type": "application/xml; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[7]["instructions"],
                "file_content": "\n".join(parts),
            }

        # 9. Anki Flashcards TSV
        if spec_key == "anki" or "anki" in q_low or "quizlet" in q_low:
            tag = cls._safe_slug(module_title, max_len=24)
            lines = ["#separator:tab", "#html:false", "#columns:Front\tBack\tTags"]
            for q in q_list:
                opts = q.get("options") or []
                front = clean(q.get("prompt", ""))
                if opts:
                    front += " | " + " / ".join(f"{o.get('key')}. {clean(o.get('text', ''))}" for o in opts)
                _, c_txt, _ = find_correct_index_and_text(q)
                back = f"Answer: {clean(q.get('correct_answer', ''))} ({c_txt}) — {clean(q.get('explanation', ''))}"
                lines.append(f"{front.replace(chr(9), ' ')}\t{back.replace(chr(9), ' ')}\t{tag}")
            return {
                "format_name": "Anki Flashcards TSV",
                "file_extension": ".txt",
                "mime_type": "text/plain; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[8]["instructions"],
                "file_content": "\n".join(lines) + "\n",
            }

        # 10. LaTeX Exam
        if spec_key == "latex" or "latex" in q_low or ".tex" in q_low:
            lines = [
                r"\documentclass[answers]{exam}",
                r"\begin{document}",
                f"\\section*{{{clean(quiz_title)}}}",
                r"\begin{questions}",
            ]
            for q in q_list:
                lines.append(f"  \\question {clean(q.get('prompt', ''))}")
                opts = q.get("options") or []
                ans_up = clean(q.get("correct_answer", "")).upper()
                if opts:
                    lines.append(r"  \begin{choices}")
                    for o in opts:
                        cmd = r"\CorrectChoice" if str(o.get("key", "")).strip().upper() == ans_up else r"\choice"
                        lines.append(f"    {cmd} {clean(o.get('text', ''))}")
                    lines.append(r"  \end{choices}")
                lines.append(f"  \\begin{{solution}} {clean(q.get('correct_answer', ''))}: {clean(q.get('explanation', ''))} \\end{{solution}}")
            lines.extend([r"\end{questions}", r"\end{document}", ""])
            return {
                "format_name": "LaTeX Exam (.tex)",
                "file_extension": ".tex",
                "mime_type": "application/x-tex; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[9]["instructions"],
                "file_content": "\n".join(lines),
            }

        # 11. JSON
        if spec_key == "json" or "json" in q_low:
            payload = {
                "quiz_title": clean(quiz_title),
                "module_title": clean(module_title),
                "question_count": len(q_list),
                "questions": q_list,
            }
            return {
                "format_name": "Structured Quiz JSON",
                "file_extension": ".json",
                "mime_type": "application/json; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[10]["instructions"],
                "file_content": json.dumps(payload, indent=2, ensure_ascii=False),
            }

        # 12. Markdown
        if spec_key == "markdown" or "markdown" in q_low or ".md" in q_low:
            md_lines = [f"# {clean(quiz_title)}", ""]
            for i, q in enumerate(q_list, start=1):
                md_lines.append(f"### Question {i}")
                md_lines.append(clean(q.get("prompt", "")))
                for o in q.get("options") or []:
                    md_lines.append(f"- **{o.get('key')}.** {clean(o.get('text', ''))}")
                md_lines.append("")
            md_lines.extend(["---", "## Answer Key", ""])
            for i, q in enumerate(q_list, start=1):
                md_lines.append(f"- **Q{i}**: `{clean(q.get('correct_answer', ''))}` — {clean(q.get('explanation', ''))}")
            return {
                "format_name": "Markdown Quiz (.md)",
                "file_extension": ".md",
                "mime_type": "text/markdown; charset=utf-8",
                "import_instructions": KNOWN_FORMAT_SPECS[11]["instructions"],
                "file_content": "\n".join(md_lines) + "\n",
            }

        # 13. Default Universal Clean Text Format
        out_lines = [f"QUIZ EXPORT ({requested_format.strip()}) — {clean(quiz_title)}", "=" * 68, ""]
        for i, q in enumerate(q_list, start=1):
            out_lines.append(f"Q{i}. {clean(q.get('prompt', ''))}")
            for o in q.get("options") or []:
                out_lines.append(f"   {o.get('key')}. {clean(o.get('text', ''))}")
            out_lines.append(f"   Correct Answer: {clean(q.get('correct_answer', ''))}")
            if q.get("explanation"):
                out_lines.append(f"   Explanation: {clean(q.get('explanation', ''))}")
            out_lines.append("")
        return {
            "format_name": requested_format.strip() or "Custom Quiz Export",
            "file_extension": ".txt",
            "mime_type": "text/plain; charset=utf-8",
            "import_instructions": f"Downloaded formatted quiz for '{requested_format.strip()}'. Review and import into your target tool.",
            "file_content": "\n".join(out_lines),
        }

    @classmethod
    async def export_custom_format(
        cls,
        module: CourseModuleSchema,
        requested_format: str,
        target_chapters: int = 12,
        chapter_index: Optional[int] = None,
        template_id: Optional[str] = None,
        synthesizer: Optional[SynthesizerService] = None,
    ) -> Dict[str, Any]:
        """
        Main entry point: accepts any educator free-text format prompt, checks native binary routes,
        performs live web format spec lookup + verified LMS reference matching, and synthesizes the
        import-ready quiz file via Scholar.AI's live AI failover chain (with deterministic fallback).
        """
        req_fmt = (requested_format or "").strip()
        if len(req_fmt) < 2:
            raise ValueError("Please enter the quiz format you want to export (e.g., Moodle GIFT, Kahoot CSV, Canvas QTI, Blackboard).")

        base_name = cls._safe_slug(module.module_title, max_len=44)
        scope_sfx = f"_chapter_{chapter_index}" if chapter_index else "_full_quiz"

        # 1. Native binary/exact format fast-path (guarantees genuine .pptx / .pdf / .gs / Blackboard .txt)
        native_route = cls._match_native_format(req_fmt)
        if native_route == "quiz_pptx":
            data = LessonResourceExporter.generate_quiz_pptx_bytes(
                module, target_chapters=target_chapters, chapter_index=chapter_index, template_id=template_id
            )
            return {
                "file_bytes": data,
                "filename": f"{base_name}{scope_sfx}_quiz_slides.pptx",
                "mime_type": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                "format_name": "Interactive Quiz Slides (.pptx — Q&A)",
                "engine_used": "Native PowerPoint Exporter",
                "import_instructions": "Open directly in PowerPoint or Google Slides; each question slide is followed by its answer slide.",
                "web_lookup_used": False,
            }
        if native_route == "blackboard":
            data = LessonResourceExporter.generate_blackboard_quiz_txt_bytes(
                module, target_chapters=target_chapters, chapter_index=chapter_index
            )
            return {
                "file_bytes": data,
                "filename": f"{base_name}{scope_sfx}_blackboard_quiz.txt",
                "mime_type": "text/plain; charset=utf-8",
                "format_name": "Blackboard Learn Quiz (.txt)",
                "engine_used": "Native Blackboard Exporter",
                "import_instructions": "In Blackboard Learn, go to Tests, Surveys, and Pools -> Upload Questions and select this .txt file.",
                "web_lookup_used": False,
            }
        if native_route == "gforms":
            gs_str = LessonResourceExporter.generate_google_forms_script(
                module, target_chapters=target_chapters, chapter_index=chapter_index
            )
            return {
                "file_bytes": gs_str.encode("utf-8"),
                "filename": f"{base_name}{scope_sfx}_google_forms_quiz.gs",
                "mime_type": "text/javascript; charset=utf-8",
                "format_name": "Google Forms Auto-Builder (.gs)",
                "engine_used": "Native Google Apps Script Exporter",
                "import_instructions": "Paste into script.google.com and click Run to automatically create your graded Google Form.",
                "web_lookup_used": False,
            }
        if native_route in ("quiz_student", "quiz_answer_key"):
            pdf_bytes = LessonResourceExporter.generate_pdf_bytes(
                module, doc_type=native_route, target_chapters=target_chapters, chapter_index=chapter_index
            )
            label = "Teacher Answer Key (.pdf)" if native_route == "quiz_answer_key" else "Printable Student Quiz (.pdf)"
            return {
                "file_bytes": pdf_bytes,
                "filename": f"{base_name}{scope_sfx}_{native_route}.pdf",
                "mime_type": "application/pdf",
                "format_name": label,
                "engine_used": "Native PDF Exporter",
                "import_instructions": "Ready to print or distribute to students/graders.",
                "web_lookup_used": False,
            }

        # 2. Extract quiz questions (full quiz or chapter mini-quiz, respecting educator manual edits)
        quiz_title, q_list = LessonResourceExporter._collect_quiz_questions(
            module, target_chapters=target_chapters, chapter_index=chapter_index
        )
        known_spec = cls._match_known_spec(req_fmt)

        # 3. Live web format specification search
        web_context, web_used = await cls.search_format_specification_online(req_fmt)

        synth = synthesizer or SynthesizerService()
        failover_chain = [] if synth.use_mock else synth._build_failover_chain()

        # 4. AI Format Research & Conversion via live multi-provider failover chain
        if failover_chain:
            system_instruction = (
                "You are an expert LMS & Assessment Format Conversion Specialist for educators.\n"
                "Your task is to convert the provided quiz questions into the EXACT target import format requested by the user.\n"
                "RULES:\n"
                "1. Follow the official syntax, headers, delimiters, tags, and escaping rules of the requested format strictly "
                "so the educator can import the resulting file directly without manual cleanup.\n"
                "2. Include EVERY SINGLE question, option, correct answer, and explanation (where supported by the target format).\n"
                "3. Never include markdown code fences (```...```) inside `file_content` unless the user literally requested Markdown.\n"
                "4. Return ONLY a single valid JSON object with exactly these 5 string keys:\n"
                '   {"format_name": "Canonical format name", '
                '"file_extension": ".txt|.csv|.xml|.gift|.json|.md|.tex|.html|.tsv", '
                '"mime_type": "text/plain; charset=utf-8", '
                '"import_instructions": "1 concise sentence telling the teacher how to import this file into the platform.", '
                '"file_content": "The complete ready-to-import file text"}\n'
            )

            spec_sections: List[str] = [f"USER REQUESTED EXPORT FORMAT: {req_fmt}"]
            if known_spec:
                spec_sections.append(
                    f"VERIFIED PLATFORM SPECIFICATION ({known_spec['name']}):\n{known_spec['spec']}"
                )
            if web_context:
                spec_sections.append(web_context)
            spec_sections.append(
                f"QUIZ TITLE: {quiz_title}\n"
                f"MODULE TITLE: {module.module_title}\n"
                f"QUIZ QUESTIONS JSON:\n{json.dumps(q_list, ensure_ascii=False)}"
            )
            user_content = "\n\n".join(spec_sections)

            for cand_endpoint, cand_key, cand_model, cand_provider in failover_chain[:6]:
                try:
                    async with httpx.AsyncClient(timeout=45.0) as client:
                        if "generativelanguage.googleapis.com" in cand_endpoint:
                            gen_cfg: Dict[str, Any] = {
                                "responseMimeType": "application/json",
                                "temperature": 0.1,
                            }
                            if "gemma-4" in cand_model:
                                gen_cfg["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}
                            resp = await synth._post_with_exponential_backoff(
                                client,
                                f"{cand_endpoint}?key={cand_key}",
                                headers={"Content-Type": "application/json"},
                                json_payload={
                                    "system_instruction": {"parts": [{"text": system_instruction}]},
                                    "contents": [{"role": "user", "parts": [{"text": user_content}]}],
                                    "generationConfig": gen_cfg,
                                },
                                max_attempts=2,
                            )
                            raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                        else:
                            headers = {
                                "Authorization": f"Bearer {cand_key}",
                                "Content-Type": "application/json",
                            }
                            if "openrouter.ai" in cand_endpoint:
                                headers["HTTP-Referer"] = "https://scholar-ai.local"
                                headers["X-Title"] = "Scholar.AI Quiz Format Exporter"
                            resp = await synth._post_with_exponential_backoff(
                                client,
                                cand_endpoint,
                                headers=headers,
                                json_payload={
                                    "model": cand_model,
                                    "messages": [
                                        {"role": "system", "content": system_instruction},
                                        {"role": "user", "content": user_content},
                                    ],
                                    "temperature": 0.1,
                                    "max_tokens": 4096,
                                },
                                max_attempts=2,
                            )
                            raw_text = resp.json()["choices"][0]["message"]["content"]

                    parsed_res = synth._repair_and_parse_json(raw_text)
                    parsed = parsed_res[0] if isinstance(parsed_res, tuple) else parsed_res
                    if not isinstance(parsed, dict):
                        raise ValueError("AI format response was not a JSON object.")
                    content_str = str(parsed.get("file_content") or "").strip()
                    if len(content_str) >= 20:
                        fallback_ext = known_spec["ext"] if known_spec else ".txt"
                        ext = cls._sanitize_extension(str(parsed.get("file_extension") or ""), fallback_ext)
                        mime = EXTENSION_TO_MIME.get(ext, "text/plain; charset=utf-8")
                        fmt_name = str(parsed.get("format_name") or (known_spec["name"] if known_spec else req_fmt)).strip()
                        instructions = str(
                            parsed.get("import_instructions")
                            or (known_spec["instructions"] if known_spec else f"Ready to import into {fmt_name}.")
                        ).strip()
                        fmt_slug = cls._safe_slug(fmt_name, max_len=24)
                        engine_label = (
                            f"Web Spec Search + {cand_model}" if web_used else f"AI Format Synthesizer ({cand_model})"
                        )
                        return {
                            "file_bytes": (content_str + ("\n" if not content_str.endswith("\n") else "")).encode("utf-8"),
                            "filename": f"{base_name}{scope_sfx}_{fmt_slug}{ext}",
                            "mime_type": mime,
                            "format_name": fmt_name,
                            "engine_used": engine_label,
                            "import_instructions": instructions,
                            "web_lookup_used": web_used,
                        }
                except Exception as exc:
                    safe_err = re.sub(r'key=[^&\s\'"]+', "key=***", str(exc))
                    logger.warning(f"AI custom quiz format export failed on {cand_provider} ({cand_model}): {safe_err}")
                    continue

        # 5. Deterministic reliable fallback (offline / mock / all providers busy)
        fb = cls._deterministic_format_fallback(req_fmt, quiz_title, module.module_title, q_list, known_spec=known_spec)
        ext = cls._sanitize_extension(fb["file_extension"], ".txt")
        fmt_slug = cls._safe_slug(fb["format_name"], max_len=24)
        return {
            "file_bytes": fb["file_content"].encode("utf-8"),
            "filename": f"{base_name}{scope_sfx}_{fmt_slug}{ext}",
            "mime_type": fb["mime_type"],
            "format_name": fb["format_name"],
            "engine_used": "Verified Format Specification Converter" + (" (Web Lookup)" if web_used else ""),
            "import_instructions": fb["import_instructions"],
            "web_lookup_used": web_used,
        }
