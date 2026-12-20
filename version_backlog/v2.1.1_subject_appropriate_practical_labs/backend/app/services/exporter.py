"""
Scholar.AI — Multi-Chapter Presentation & Teacher Resource Exporter Service (v0.9.7)
Expands every chapter/unit into a complete 5-Slide Presentation Set (e.g., 12 Chapters = 12 Slide Sets / 60 Slides)
and exports either the Master Multi-Chapter Deck or any individual Chapter Set as Microsoft PowerPoint (.pptx)
or printable Adobe PDF (.pdf).
"""
import csv
import io
import json
import os
import re
import uuid
import zipfile
from typing import Optional, List, Dict, Any, Tuple
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from fpdf import FPDF
from app.schemas.curriculum import CourseModuleSchema

UPLOADED_TEMPLATES_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "uploaded_templates")
)
DEFAULT_SLIDE_TEMPLATE_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "assets", "default_slide_template.pptx")
)
os.makedirs(UPLOADED_TEMPLATES_DIR, exist_ok=True)
_TEMPLATE_ID_RE = re.compile(r"^[a-f0-9]{12,36}$")


def _strip_markdown_and_polish(text: Optional[str]) -> str:
    """Removes raw Markdown formatting symbols (**bold**, __bold__, ###) and fixes double punctuation for clean slides/PDFs."""
    if not text:
        return ""
    s = str(text)
    s = re.sub(r"^\s{0,3}#{1,6}\s+", "", s, flags=re.MULTILINE)
    s = re.sub(r"\*\*([^\*\n]+?)\*\*", r"\1", s)
    s = re.sub(r"__([^_\n]+?)__", r"\1", s)
    s = re.sub(r"(?<!\*)\*([^\*\n]+?)\*(?!\*)", r"\1", s)
    s = s.replace("**", "")
    s = re.sub(r"(?<!\.)\.\.(?!\.)", ".", s)
    s = re.sub(r"([?!])\.", r"\1", s)
    return s.strip()


def _smart_truncate(text: Optional[str], max_len: int = 85) -> str:
    """
    Truncates a heading or label strictly on a word boundary without ever cutting mid-word
    or leaving an unclosed opening parenthesis (e.g., never outputs 'Battery (st').
    """
    s = _strip_markdown_and_polish(text or "")
    if not s or len(s) <= max_len:
        return s
    cut = s[:max_len]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    # Remove any trailing unclosed parenthetical fragment like 'Battery (st'
    if cut.count("(") > cut.count(")"):
        cut = cut.rsplit("(", 1)[0]
    cut = re.sub(r"[\s\-—:;,/\(\[]+$", "", cut).strip()
    return cut or s[:max_len].strip()


_SEMANTIC_STOPWORDS = {
    "the", "and", "for", "with", "from", "into", "that", "this", "how", "what", "why", "when",
    "where", "which", "chapter", "slide", "unit", "week", "lesson", "module", "using", "about",
    "your", "their", "over", "under", "through", "apply", "applying", "core", "key", "rule",
    "rules", "principle", "principles", "concept", "concepts", "introduction", "intro", "basics",
    "basic", "overview", "part", "step", "steps", "student", "students", "learners", "pupils",
    "understand", "understanding", "explain", "explaining", "works", "work", "real", "world"
}

_SAFETY_CHAPTER_RE = re.compile(
    r"\b(safety|safe|hazard|hazards|pre-?flight|preflight|checklist|protect|protection|guard|guards|"
    r"emergency|caution|warning|warnings|risk|risks|ppe|goggles|lab\s+rules)\b",
    flags=re.IGNORECASE
)


def _semantic_tokens(text: Optional[str]) -> set:
    if not text:
        return set()
    words = re.findall(r"[a-z0-9]{3,}", str(text).lower())
    return {w for w in words if w not in _SEMANTIC_STOPWORDS}


def _semantic_overlap_score(query_text: str, candidate_text: str) -> float:
    q_toks = _semantic_tokens(query_text)
    c_toks = _semantic_tokens(candidate_text)
    if not q_toks or not c_toks:
        return 0.0
    exact = len(q_toks & c_toks)
    # Stem prefix overlap catches plural/verb variants (e.g. 'propellers' <-> 'propeller', 'flying' <-> 'flight')
    stem_hits = 0
    q_stems = {w[:5] for w in q_toks if len(w) >= 5}
    c_stems = {w[:5] for w in c_toks if len(w) >= 5}
    if q_stems and c_stems:
        stem_hits = len(q_stems & c_stems)
    return float(exact * 2 + stem_hits)


def _match_best_index(
    query_text: str,
    candidates: List[str],
    fallback_idx: int,
    used_indices: Optional[set] = None
) -> int:
    """Returns the index of the candidate semantically closest to `query_text`."""
    if not candidates:
        return 0
    best_idx = fallback_idx % len(candidates)
    best_score = -1.0
    for idx, cand in enumerate(candidates):
        score = _semantic_overlap_score(query_text, cand)
        if used_indices is not None and idx in used_indices and score > 0:
            score -= 0.15  # Soft tie-breaker favoring unused items
        if score > best_score:
            best_score = score
            best_idx = idx
    if best_score <= 0:
        return fallback_idx % len(candidates)
    return best_idx


def _resolve_chapter_alignment(
    ch_idx: int,
    raw_notes: List[str],
    concepts: List[str],
    rules: List[str],
    steps: List[Any],
    module_title: str,
    used_concepts: Optional[set] = None,
    used_rules: Optional[set] = None
) -> Dict[str, Any]:
    """
    Semantically aligns each chapter's title, key concept, governing rule, and practical step
    so a chapter like 'Safety First' always gets safety concepts & rules rather than blind modulo hits.
    """
    if ch_idx < len(raw_notes):
        raw_note = _strip_markdown_and_polish(raw_notes[ch_idx])
        clean_note = re.sub(
            r"^(Slide|Unit|Chapter|Week)\s*\d+\s*[:\-—]\s*", "", raw_note, flags=re.IGNORECASE
        ).strip()
        ch_title = _smart_truncate(clean_note, 85)
        ch_focus = raw_note
        ch_key = raw_notes[ch_idx]
    else:
        fallback_concept = _strip_markdown_and_polish(concepts[ch_idx % len(concepts)])
        theme = SEMESTER_CHAPTER_PROGRESSION[ch_idx % len(SEMESTER_CHAPTER_PROGRESSION)]
        ch_title = _smart_truncate(f"{fallback_concept} — {theme}", 85)
        ch_focus = f"Exploring {fallback_concept} through {theme.lower()} in {module_title}."
        ch_key = ch_title

    query_str = f"{ch_title} {ch_focus}"
    is_safety = bool(_SAFETY_CHAPTER_RE.search(query_str))

    c_idx = _match_best_index(query_str, concepts, ch_idx, used_concepts)
    concept = _strip_markdown_and_polish(concepts[c_idx])
    c_score = _semantic_overlap_score(query_str, concept)

    r_idx = _match_best_index(f"{query_str} {concept}", rules, c_idx if c_idx < len(rules) else ch_idx, used_rules)
    rule = _strip_markdown_and_polish(rules[r_idx])
    r_score = _semantic_overlap_score(f"{query_str} {concept}", rule)

    if is_safety:
        if not _SAFETY_CHAPTER_RE.search(concept) and c_score <= 0:
            concept = ch_title if len(ch_title) <= 55 else "Safety Rules & Pre-Operation Checks"
        if not _SAFETY_CHAPTER_RE.search(rule) and r_score <= 0:
            rule = (
                f"Always complete safety checks, clear the area, and verify protective controls "
                f"before operating or testing equipment in {module_title}."
            )
    elif c_score <= 0 and ch_idx < len(raw_notes):
        # Chapter heading introduces a sub-topic not verbatim in foundational_concepts; keep concept aligned to heading
        short_head = _smart_truncate(re.split(r"[:\-—]", ch_title)[0].strip(), 55)
        if len(short_head) >= 4:
            concept = short_head

    if used_concepts is not None:
        used_concepts.add(c_idx)
    if used_rules is not None:
        used_rules.add(r_idx)

    next_concept = _strip_markdown_and_polish(concepts[(c_idx + 1) % len(concepts)])
    alt_rule = _strip_markdown_and_polish(rules[(r_idx + 1) % len(rules)])

    step = None
    alt_step = None
    if steps:
        step_texts = [
            f"{getattr(st, 'instruction', '')} {getattr(st, 'expected_outcome', '')}"
            for st in steps
        ]
        s_idx = _match_best_index(f"{query_str} {concept} {rule}", step_texts, ch_idx)
        step = steps[s_idx]
        alt_step = steps[(s_idx + 1) % len(steps)]

    return {
        "ch_title": ch_title,
        "ch_focus": ch_focus,
        "ch_key": ch_key,
        "concept": concept,
        "next_concept": next_concept,
        "rule": rule,
        "alt_rule": alt_rule,
        "step": step,
        "alt_step": alt_step,
        "is_safety": is_safety,
        "concept_idx": c_idx,
        "rule_idx": r_idx,
    }


def _match_rule_explanation(
    rule: str,
    concept: str,
    ch_title: str,
    sentences: List[str],
    matched_quiz_q: Optional[Any] = None
) -> str:
    """
    Finds a genuinely matching 'Why It Works' explanation for `rule` — never blindly reusing
    an unrelated quiz explanation (e.g., explaining 'Thrust > Drag' with motor torque).
    """
    candidates: List[str] = []
    if matched_quiz_q and getattr(matched_quiz_q, "explanation", None):
        q_exp = _strip_markdown_and_polish(matched_quiz_q.explanation)
        if _semantic_overlap_score(f"{rule} {concept}", q_exp) >= 2.0:
            return q_exp
        candidates.append(q_exp)
    candidates.extend(sentences or [])

    best_sent = ""
    best_score = 0.0
    for sent in candidates:
        sc = _semantic_overlap_score(f"{rule} {concept}", sent)
        if sc > best_score:
            best_score = sc
            best_sent = sent

    if best_sent and best_score >= 2.0:
        return best_sent
    return (
        f"Applying this rule ensures {concept} works reliably and helps learners predict "
        f"what will happen during {ch_title}."
    )


def _clean_code_snippet(snippet: Optional[str]) -> str:
    """Returns empty string for placeholder/comment-only code stubs so exports stay clean."""
    raw = (snippet or "").strip()
    if not raw or raw.lower() in {"none", "null", "n/a", "na", "not applicable", "no code required"}:
        return ""
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if lines and all(ln.startswith(("#", "//", "/*", "*")) for ln in lines):
        return ""
    return raw


def _sanitize_pdf_text(text: Optional[str]) -> str:
    """
    Strips raw markdown symbols and normalizes Unicode punctuation/symbols to clean ASCII/Latin-1
    equivalents so FPDF built-in Helvetica/Courier fonts render every character cleanly.
    """
    if not text:
        return ""
    replacements = {
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u2026": "...",
        "\u2192": "->",
        "\u2190": "<-",
        "\u21d2": "=>",
        "\u2713": "[PASS]",
        "\u2714": "[PASS]",
        "\u2264": "<=",
        "\u2265": ">=",
        "\u2260": "!=",
        "\u00a0": " ",
    }
    out = _strip_markdown_and_polish(str(text))
    for k, v in replacements.items():
        out = out.replace(k, v)
    return out.encode("latin-1", errors="replace").decode("latin-1")


# Subject-neutral progressive academic sub-themes (never injects CS-only jargon into Chemistry/Biology/Physics/etc.)
SEMESTER_CHAPTER_PROGRESSION = [
    "Core Concepts & Key Definitions",
    "Key Principles, Laws & Mechanisms",
    "Essential Rules, Equations & Notation",
    "Worked Examples & Step-by-Step Analysis",
    "Guided Practical Activity & Observations",
    "Comparing Related Concepts & Patterns",
    "Real-World Applications & Case Studies",
    "Common Misconceptions & How to Avoid Them",
    "Experimental Analysis & Evidence Evaluation",
    "Extended Practice & Problem Decomposition",
    "Cross-Topic Connections & Synthesis",
    "Comprehensive Review & Mastery Check"
]


class LessonResourceExporter:
    """
    Builds multi-chapter presentation slide sets (5 slides per chapter set) and exports
    accessible .pptx (PowerPoint) and .pdf (Adobe PDF) files for teachers and students.
    Supports optional user-uploaded .pptx slide templates.
    """

    @classmethod
    def save_slide_template(cls, filename: str, content_bytes: bytes) -> Dict[str, Any]:
        """Validates an uploaded .pptx slide template and stores it under uploaded_templates/."""
        if not content_bytes or len(content_bytes) < 256:
            raise ValueError("The uploaded file is empty or not a valid PowerPoint (.pptx) file.")
        if len(content_bytes) > 15 * 1024 * 1024:
            raise ValueError("Slide template exceeds the 15 MB upload limit.")
        try:
            prs = Presentation(io.BytesIO(content_bytes))
            layout_count = len(prs.slide_layouts)
            width_in = round(prs.slide_width / 914400, 2) if prs.slide_width else 13.33
            height_in = round(prs.slide_height / 914400, 2) if prs.slide_height else 7.5
        except Exception as exc:
            raise ValueError(f"Could not read PowerPoint template (.pptx): {exc}")

        if layout_count < 1:
            raise ValueError("The uploaded PowerPoint template does not contain any slide layouts.")

        os.makedirs(UPLOADED_TEMPLATES_DIR, exist_ok=True)
        template_id = uuid.uuid4().hex
        save_path = os.path.join(UPLOADED_TEMPLATES_DIR, f"{template_id}.pptx")
        with open(save_path, "wb") as f:
            f.write(content_bytes)

        clean_name = os.path.basename(filename or "custom_template.pptx")
        return {
            "template_id": template_id,
            "filename": clean_name,
            "layout_count": layout_count,
            "slide_width_in": width_in,
            "slide_height_in": height_in
        }

    @classmethod
    def resolve_template_path(cls, template_id: Optional[str]) -> Optional[str]:
        if not template_id:
            return None
        tid = str(template_id).strip().lower()
        if not _TEMPLATE_ID_RE.match(tid):
            return None
        path = os.path.join(UPLOADED_TEMPLATES_DIR, f"{tid}.pptx")
        return path if os.path.isfile(path) else None

    @classmethod
    def _load_presentation(cls, template_id: Optional[str] = None) -> Tuple[Presentation, bool, bool]:
        """
        Loads a presentation template in priority order:
          1. User-uploaded custom .pptx template (if `template_id` is provided & valid)
          2. Bundled default Scholar.AI template (`backend/app/assets/default_slide_template.pptx`)
          3. Fallback blank 16:9 presentation

        Returns `(prs, is_templated, has_preserved_cover_slide)`.
        If Slide 1 of the template contains decorative non-placeholder artwork (such as cover shapes
        and hero imagery) with empty title placeholder text, Slide 1 is preserved as the cover slide
        while sample slides 2..N are cleanly removed.
        """
        tpl_path = cls.resolve_template_path(template_id)
        if not tpl_path and os.path.isfile(DEFAULT_SLIDE_TEMPLATE_PATH):
            tpl_path = DEFAULT_SLIDE_TEMPLATE_PATH

        if tpl_path:
            try:
                prs = Presentation(tpl_path)
                preserve_first = False
                if len(prs.slides) > 0:
                    first_slide = prs.slides[0]
                    has_decorative_art = any(not sh.is_placeholder for sh in first_slide.shapes)
                    title_sh = getattr(first_slide.shapes, "title", None)
                    title_empty = (title_sh is not None) and (not (title_sh.text or "").strip())
                    if has_decorative_art and title_empty:
                        preserve_first = True

                xml_slides = prs.slides._sldIdLst
                slides_to_remove = list(xml_slides)[1:] if preserve_first else list(xml_slides)
                for sld_id in slides_to_remove:
                    r_id = sld_id.rId
                    xml_slides.remove(sld_id)
                    try:
                        prs.part.drop_rel(r_id)
                    except Exception:
                        pass
                return prs, True, preserve_first
            except Exception:
                pass

        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        return prs, False, False

    @staticmethod
    def _pick_template_layouts(prs: Presentation) -> Tuple[Any, Any, Any, Any]:
        """Selects (title_layout, content_layout, section_layout, blank_layout) safely from any .pptx template."""
        layouts = list(prs.slide_layouts)
        if not layouts:
            raise ValueError("Presentation has no slide layouts.")
        title_layout = layouts[0]
        content_layout = layouts[1] if len(layouts) > 1 else layouts[0]
        section_layout = layouts[2] if len(layouts) > 2 else title_layout
        blank_layout = layouts[6] if len(layouts) > 6 else layouts[-1]

        for lay in layouts:
            lname = (lay.name or "").lower()
            if "title and content" in lname or "content" in lname:
                content_layout = lay
                break
        for lay in layouts:
            lname = (lay.name or "").lower()
            if lname == "title slide" or ("title" in lname and "content" not in lname and "only" not in lname):
                title_layout = lay
                break
        for lay in layouts:
            lname = (lay.name or "").lower()
            if "section header" in lname or "section" in lname:
                section_layout = lay
                break
        for lay in layouts:
            lname = (lay.name or "").lower()
            if "blank" in lname:
                blank_layout = lay
                break

        return title_layout, content_layout, section_layout, blank_layout

    @staticmethod
    def _populate_preserved_cover_slide(slide: Any, title_text: str, subtitle_text: str, speaker_notes: str = ""):
        """Fills the Title & Subtitle placeholders on a template's preserved graphic Cover Slide."""
        title_text = _strip_markdown_and_polish(title_text)
        subtitle_text = _strip_markdown_and_polish(subtitle_text)
        speaker_notes = _strip_markdown_and_polish(speaker_notes)

        title_shape = getattr(slide.shapes, "title", None)
        if title_shape is not None and title_shape.has_text_frame:
            title_shape.text = title_text
            for p in title_shape.text_frame.paragraphs:
                if len(title_text) > 55:
                    p.font.size = Pt(28)
                elif len(title_text) > 35:
                    p.font.size = Pt(34)

        for ph in slide.placeholders:
            if title_shape is not None and ph.placeholder_format.idx == title_shape.placeholder_format.idx:
                continue
            if ph.placeholder_format.idx in (10, 11, 12):
                continue
            if ph.has_text_frame:
                ph.text = subtitle_text
                for p in ph.text_frame.paragraphs:
                    p.font.size = Pt(14)
                break

        if speaker_notes:
            slide.notes_slide.notes_text_frame.text = speaker_notes

    @classmethod
    def _add_templated_slide(
        cls,
        prs: Presentation,
        is_templated: bool,
        title_text: str,
        subtitle_tag: str,
        body_bullets: List[str],
        speaker_notes: str = "",
        is_cover: bool = False,
        is_section: bool = False,
        accent_rgb: Tuple[int, int, int] = (79, 70, 229),
        title_rgb: Tuple[int, int, int] = (15, 23, 42)
    ):
        title_text = _strip_markdown_and_polish(title_text)
        subtitle_tag = _strip_markdown_and_polish(subtitle_tag)
        body_bullets = [_strip_markdown_and_polish(b) for b in (body_bullets or []) if _strip_markdown_and_polish(b)]
        speaker_notes = _strip_markdown_and_polish(speaker_notes)
        title_layout, content_layout, section_layout, blank_layout = cls._pick_template_layouts(prs)

        if is_templated:
            layout = title_layout if is_cover else (section_layout if is_section else content_layout)
            slide = prs.slides.add_slide(layout)

            # Populate Title placeholder if present
            title_shape = getattr(slide.shapes, "title", None)
            if title_shape is not None and title_shape.has_text_frame:
                title_shape.text = title_text
                if len(title_text) > 58:
                    for p in title_shape.text_frame.paragraphs:
                        p.font.size = Pt(22)
            else:
                tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.45), Inches(11.5), Inches(1.0))
                tf = tb.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                p.text = title_text
                p.font.size = Pt(24)
                p.font.bold = True

            # Find best body/content placeholder (strictly excluding title, date=10, footer=11, slide_num=12)
            body_placeholder = None
            for ph in slide.placeholders:
                p_idx = ph.placeholder_format.idx
                if title_shape is not None and p_idx == title_shape.placeholder_format.idx:
                    continue
                if p_idx in (10, 11, 12):
                    continue
                if ph.has_text_frame:
                    body_placeholder = ph
                    break

            lines_to_render: List[str] = []
            if subtitle_tag and (is_cover or is_section):
                lines_to_render.append(subtitle_tag)
            lines_to_render.extend(body_bullets or [])

            if body_placeholder is not None:
                tf_b = body_placeholder.text_frame
                tf_b.clear()
                tf_b.word_wrap = True
                font_sz = Pt(14) if len(lines_to_render) >= 5 else Pt(16)
                for idx, item in enumerate(lines_to_render):
                    p = tf_b.paragraphs[0] if idx == 0 else tf_b.add_paragraph()
                    if is_cover or is_section:
                        p.text = item
                    else:
                        p.text = item
                    p.font.size = font_sz
                    if idx == 0 and subtitle_tag and (is_cover or is_section):
                        p.font.bold = True
                    p.space_after = Pt(8)
            else:
                w_in = max(6.0, (prs.slide_width / 914400) - 1.4)
                h_in = max(3.5, (prs.slide_height / 914400) - 2.2)
                body_box = slide.shapes.add_textbox(Inches(0.7), Inches(1.8), Inches(w_in), Inches(h_in))
                tf_b = body_box.text_frame
                tf_b.word_wrap = True
                for idx, item in enumerate(lines_to_render):
                    p = tf_b.paragraphs[0] if idx == 0 else tf_b.add_paragraph()
                    p.text = f"• {item}"
                    p.font.size = Pt(15)
                    p.space_after = Pt(8)

            if speaker_notes:
                notes_slide = slide.notes_slide
                notes_slide.notes_text_frame.text = speaker_notes
            return slide

        # Fallback clean widescreen slide if no template file exists on disk
        slide = prs.slides.add_slide(blank_layout)
        header_box = slide.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(12.1), Inches(1.25))
        tf_h = header_box.text_frame
        tf_h.word_wrap = True

        p_tag = tf_h.paragraphs[0]
        p_tag.text = (subtitle_tag or "").upper()
        p_tag.font.size = Pt(11)
        p_tag.font.bold = True
        p_tag.font.color.rgb = RGBColor(*accent_rgb)

        p_title = tf_h.add_paragraph()
        p_title.text = title_text
        p_title.font.size = Pt(22)
        p_title.font.bold = True
        p_title.font.color.rgb = RGBColor(*title_rgb)

        body_box = slide.shapes.add_textbox(Inches(0.7), Inches(1.8), Inches(11.9), Inches(5.1))
        tf_b = body_box.text_frame
        tf_b.word_wrap = True

        for idx, item in enumerate(body_bullets):
            p = tf_b.paragraphs[0] if idx == 0 else tf_b.add_paragraph()
            p.text = f"• {item}"
            p.font.size = Pt(15)
            p.font.color.rgb = RGBColor(30, 41, 59)
            p.space_after = Pt(10)

        if speaker_notes:
            notes_slide = slide.notes_slide
            notes_slide.notes_text_frame.text = speaker_notes
        return slide

    @classmethod
    def build_chapter_slide_sets(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12,
        slides_per_chapter: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Constructs subject-authentic Chapter Slide Sets (`slides_per_chapter` slides per chapter,
        3 to 10 slides) using the module's actual theory explanations, rules, worked examples,
        practical steps, and Q&A rationales — never injecting CS-only boilerplate or rubric lines.
        """
        raw_notes = list(module.theory.slide_breakdown_notes or [])
        concepts = list(module.theory.foundational_concepts or [module.module_title or "Key Concept"])
        rules = list(module.theory.core_syntax_or_rules or [f"Apply the core principles of {module.module_title}."])
        steps = list(module.practical_application.steps or [])
        questions = list(module.mini_assessment.questions or [])
        hints = list(module.problem_solving_scenario.hints or [f"Break down the problem using {concepts[0]}."])

        # Split detailed explanation into clean sentences for authentic subject slides
        clean_explanation = _strip_markdown_and_polish(module.theory.detailed_explanation or "")
        sentences = [
            s.strip() for s in re.split(r"(?<=[.!?])\s+", clean_explanation)
            if len(s.strip()) > 20
        ]
        if not sentences:
            sentences = [clean_explanation or f"Core principles and applications of {module.module_title}."]

        num_chapters = max(1, min(target_chapters or len(raw_notes) or 5, 16))
        num_slides = max(1, min(int(slides_per_chapter or 5), 10))

        # Pre-compute semantically aligned metadata per chapter
        used_concepts: set = set()
        used_rules: set = set()
        alignments = [
            _resolve_chapter_alignment(
                ch_idx=idx,
                raw_notes=raw_notes,
                concepts=concepts,
                rules=rules,
                steps=steps,
                module_title=module.module_title,
                used_concepts=used_concepts,
                used_rules=used_rules,
            )
            for idx in range(num_chapters)
        ]

        # Assign each base quiz question at most once to its single best-matching chapter
        assigned_quiz_by_ch: Dict[int, Any] = {}
        for q in questions:
            q_text = f"{q.prompt} {q.explanation or ''}"
            best_ch = -1
            best_sc = 0.0
            for idx, al in enumerate(alignments):
                if idx in assigned_quiz_by_ch:
                    continue
                sc = _semantic_overlap_score(f"{al['ch_title']} {al['concept']} {al['rule']}", q_text)
                if sc > best_sc:
                    best_sc = sc
                    best_ch = idx
            if best_ch >= 0 and best_sc >= 2.0:
                assigned_quiz_by_ch[best_ch] = q

        chapter_sets: List[Dict[str, Any]] = []
        for ch_idx in range(num_chapters):
            ch_num = ch_idx + 1
            al = alignments[ch_idx]
            concept = al["concept"]
            next_concept = al["next_concept"]
            rule = al["rule"]
            alt_rule = al["alt_rule"]
            step = al["step"]
            alt_step = al["alt_step"]
            ch_title = al["ch_title"]
            ch_focus = al["ch_focus"]
            quiz_q = assigned_quiz_by_ch.get(ch_idx)
            h_idx = _match_best_index(f"{ch_title} {concept} {rule}", hints, ch_idx)
            hint = _strip_markdown_and_polish(hints[h_idx])

            s_idx = _match_best_index(f"{ch_title} {concept} {rule}", sentences, ch_idx)
            s1 = sentences[s_idx]
            s2 = sentences[(s_idx + 1) % len(sentences)]
            s3 = sentences[(s_idx + 2) % len(sentences)]
            s4 = sentences[(s_idx + 3) % len(sentences)]
            # Always match 'Why It Works' specifically to THIS slide's rule & concept
            rule_why = _match_rule_explanation(rule, concept, ch_title, sentences, quiz_q)

            # Build Step 4 (Guided Activity) bullets without fake code placeholders on non-CS topics
            if al["is_safety"]:
                lab_bullets = [
                    f"Safety Activity: {_smart_truncate(ch_title, 70)}",
                    f"Pre-Operation Check: {rule}",
                    f"Checklist Verification: Inspect workspace, equipment, and emergency stop steps before proceeding.",
                    f"Expected Result: Every learner completes the safety check accurately before hands-on operation."
                ]
            else:
                lab_bullets = [
                    f"Activity: {_strip_markdown_and_polish(module.practical_application.project_title)}",
                    f"Guided Step: {_strip_markdown_and_polish(step.instruction) if step else f'Work through a structured example applying {concept}.'}",
                ]
                if step and _clean_code_snippet(step.code_or_command):
                    lab_bullets.append(f"Method / Example: {_smart_truncate(step.code_or_command, 180)}")
                lab_bullets.append(
                    f"Expected Result: {_strip_markdown_and_polish(step.expected_outcome) if step else f'Clear demonstration of {concept} in practice.'}"
                )

            ext_lab_bullets = [
                f"Follow-Up Task: {_strip_markdown_and_polish(alt_step.instruction) if alt_step else f'Connect {concept} with {next_concept} in a second example.'}",
            ]
            if alt_step and _clean_code_snippet(alt_step.code_or_command):
                ext_lab_bullets.append(f"Worked Method: {_smart_truncate(alt_step.code_or_command, 180)}")
            ext_lab_bullets.extend([
                f"Expected Outcome: {_strip_markdown_and_polish(alt_step.expected_outcome) if alt_step else f'Accurate application of both {concept} and {next_concept}.'}",
                f"Key Tip: {hint}"
            ])

            check_question = (
                _strip_markdown_and_polish(quiz_q.prompt)
                if quiz_q
                else f"How should you apply '{concept}' during {ch_title}?"
            )
            check_answer_label = _strip_markdown_and_polish(quiz_q.correct_answer) if quiz_q else concept
            check_explanation = (
                _strip_markdown_and_polish(quiz_q.explanation)
                if (quiz_q and quiz_q.explanation)
                else f"{rule} — {rule_why}"
            )

            candidate_pool = [
                {
                    "slide_title": f"Chapter {ch_num}: {ch_title}",
                    "tag": "Chapter Overview & Learning Goals",
                    "bullets": [
                        f"Topic Focus: {ch_focus}",
                        f"Key Concept: {concept} ({module.target_complexity} Level)",
                        f"Learning Goal 1: Explain {concept} clearly in your own words.",
                        f"Learning Goal 2: Apply the key principle — {rule}",
                        f"Learning Goal 3: Practice {concept} safely through '{_strip_markdown_and_polish(module.practical_application.project_title)}'."
                    ],
                    "speaker_notes": f"Introduce Chapter {ch_num}: {ch_title}. Focus students on {concept} and how it connects to the lesson."
                },
                {
                    "slide_title": f"Understanding {concept}",
                    "tag": "Core Concept Explanation",
                    "bullets": [
                        s1 if _semantic_overlap_score(f"{ch_title} {concept}", s1) > 0 else f"{concept} is the core focus of {ch_title} in {module.module_title}.",
                        s2 if (s2 != s1 and _semantic_overlap_score(f"{ch_title} {concept}", s2) > 0) else rule_why,
                        f"How It Connects: Understanding {concept} prepares learners for {next_concept}.",
                        f"Key Rule to Remember: {rule}"
                    ],
                    "speaker_notes": f"{s1} {rule_why}"
                },
                {
                    "slide_title": f"Key Principles & Worked Explanation: {concept}",
                    "tag": "Rules, Principles & Explanation",
                    "bullets": [
                        f"Core Rule / Principle: {rule}",
                        f"Why It Works: {rule_why}",
                        (
                            f"Supporting Principle: {alt_rule}"
                            if (alt_rule != rule and _semantic_overlap_score(f"{ch_title} {concept} {rule}", alt_rule) > 0)
                            else (
                                f"In Practice: {_smart_truncate(step.instruction, 150)}"
                                if (step and step.instruction and not al["is_safety"])
                                else f"Key Focus: {ch_focus}"
                            )
                        ),
                        f"Study Tip: {hint}"
                    ],
                    "speaker_notes": f"Walk through the rule '{rule}' and explain why: {rule_why}"
                },
                {
                    "slide_title": f"Guided Activity: Applying {concept}",
                    "tag": "Guided Practical Activity",
                    "bullets": lab_bullets,
                    "speaker_notes": (
                        step.code_or_command if (step and step.code_or_command and not al["is_safety"])
                        else f"Guide students step-by-step through {ch_title}."
                    )
                },
                {
                    "slide_title": "Concept Check & Worked Answer",
                    "tag": "Review Question & Explanation",
                    "bullets": [
                        f"Question: {check_question}",
                        f"Answer ({check_answer_label}): {check_explanation}",
                        f"Practical Clue: {hint}",
                        f"Up Next: Moving from {concept} into {next_concept}."
                    ],
                    "speaker_notes": f"Discuss the question with the class before revealing the explanation: {check_explanation}"
                },
                {
                    "slide_title": f"Closer Look: Linking {concept} & {next_concept}",
                    "tag": "Deeper Exploration",
                    "bullets": [
                        s3,
                        s4 if s4 != s3 else f"Connecting {concept} with {next_concept} clarifies how concepts build across {module.module_title}.",
                        f"Related Principle: {alt_rule}",
                        f"Key Comparison: Notice when to apply '{concept}' versus '{next_concept}'."
                    ],
                    "speaker_notes": f"Deepen student understanding by linking {concept} and {next_concept}."
                },
                {
                    "slide_title": f"Extended Practice: {ch_title}",
                    "tag": "Extended Practice",
                    "bullets": ext_lab_bullets,
                    "speaker_notes": f"Use this extended practice task to reinforce {concept}."
                },
                {
                    "slide_title": "Common Misconceptions & How to Avoid Them",
                    "tag": "Misconceptions & Study Tips",
                    "bullets": [
                        f"Common Mistake: Overlooking the core principle — {rule}",
                        f"Accurate Explanation: {rule_why}",
                        f"How to Check Your Work: {hint}",
                        f"Remember: Always distinguish clearly between {concept} and {next_concept}."
                    ],
                    "speaker_notes": f"Address common student mistakes related to {concept}."
                },
                {
                    "slide_title": f"Real-World Application: {_strip_markdown_and_polish(module.problem_solving_scenario.scenario_title)}",
                    "tag": "Applied Case Study",
                    "bullets": [
                        f"Context: {_smart_truncate(module.problem_solving_scenario.background_context or s1, 220)}",
                        f"Problem to Solve: {_smart_truncate(module.problem_solving_scenario.unguided_challenge or ch_focus, 220)}",
                        f"Applying {concept}: Use '{rule}' to analyze and justify your answer.",
                        f"Helpful Hint: {hint}"
                    ],
                    "speaker_notes": _strip_markdown_and_polish(module.problem_solving_scenario.background_context or s1)
                },
                {
                    "slide_title": f"Chapter {ch_num} Summary & Key Takeaways",
                    "tag": "Chapter Summary",
                    "bullets": [
                        f"Key Concept Covered: {concept}",
                        f"Core Rule / Takeaway: {rule}",
                        f"Explanation to Remember: {_smart_truncate(rule_why, 200)}",
                        f"Next Topic Preview: {next_concept}"
                    ],
                    "speaker_notes": f"Recap the core takeaways of Chapter {ch_num} and preview {next_concept}."
                }
            ]

            selected_pool = candidate_pool[:num_slides]
            ch_key = al["ch_key"]
            override_entry = (module.theory.chapter_overrides or {}).get(ch_key) or {}
            custom_slides = override_entry.get("slides") if isinstance(override_entry, dict) else None

            if custom_slides and isinstance(custom_slides, list):
                slides = []
                for s_idx, item in enumerate(custom_slides[:num_slides], start=1):
                    slides.append({
                        "slide_code": f"{ch_num}.{s_idx}",
                        "slide_title": item.get("slide_title") or f"Chapter {ch_num} Slide {s_idx}",
                        "subtitle": f"Chapter {ch_num} of {num_chapters} • Slide {s_idx} of {min(len(custom_slides), num_slides)} • Custom Regenerated",
                        "bullets": item.get("bullets") or [],
                        "speaker_notes": item.get("speaker_notes") or ""
                    })
            else:
                slides = []
                for s_idx, item in enumerate(selected_pool, start=1):
                    slides.append({
                        "slide_code": f"{ch_num}.{s_idx}",
                        "slide_title": item["slide_title"],
                        "subtitle": f"Chapter {ch_num} of {num_chapters} • Slide {s_idx} of {num_slides} • {item['tag']}",
                        "bullets": item["bullets"],
                        "speaker_notes": item["speaker_notes"]
                    })

            chapter_sets.append({
                "chapter_number": ch_num,
                "chapter_key": ch_key,
                "chapter_title": f"Chapter {ch_num}: {ch_title}",
                "concept_focus": concept,
                "slide_count": len(slides),
                "slides": slides
            })

        return chapter_sets

    @classmethod
    def generate_pptx_bytes(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12,
        chapter_index: Optional[int] = None,
        slides_per_chapter: int = 5,
        template_id: Optional[str] = None
    ) -> bytes:
        """
        Generates a widescreen (.pptx) PowerPoint presentation deck, optionally applying
        a user-uploaded PowerPoint slide template (`template_id`).
        - If chapter_index (1..N) is specified, generates the presentation set for that specific Chapter.
        - If chapter_index is None, generates the complete Master Multi-Chapter Presentation across all Chapter Sets.
        """
        prs, is_templated, has_preserved_cover = cls._load_presentation(template_id)

        def add_styled_slide(
            title_text: str,
            subtitle_tag: str,
            body_bullets: list,
            speaker_notes: str = "",
            is_cover: bool = False,
            is_section: bool = False
        ):
            cls._add_templated_slide(
                prs=prs,
                is_templated=is_templated,
                title_text=title_text,
                subtitle_tag=subtitle_tag,
                body_bullets=body_bullets,
                speaker_notes=speaker_notes,
                is_cover=is_cover,
                is_section=is_section,
                accent_rgb=(79, 70, 229),
                title_rgb=(15, 23, 42)
            )

        num_slides = max(1, min(int(slides_per_chapter or 5), 10))
        all_sets = cls.build_chapter_slide_sets(
            module, target_chapters=target_chapters, slides_per_chapter=num_slides
        )
        if chapter_index is not None and 1 <= chapter_index <= len(all_sets):
            selected_sets = [all_sets[chapter_index - 1]]
            deck_subtitle = f"Chapter {chapter_index} • {num_slides} Slides • {module.target_complexity} Level"
        else:
            selected_sets = all_sets
            deck_subtitle = f"{len(all_sets)} Chapters ({len(all_sets) * num_slides} Slides) • {module.target_complexity} Level"

        # Master Cover Slide (preserves custom hero graphic on Slide 1 of the default template!)
        cover_title = module.module_title if not chapter_index else selected_sets[0]["chapter_title"]
        if has_preserved_cover and len(prs.slides) > 0:
            cls._populate_preserved_cover_slide(
                prs.slides[0],
                title_text=cover_title,
                subtitle_text=f"Scholar.AI Lesson Slides\n{deck_subtitle}",
                speaker_notes=module.theory.detailed_explanation
            )
        else:
            add_styled_slide(
                title_text=cover_title,
                subtitle_tag=f"Scholar.AI Lesson Slides • {deck_subtitle}",
                body_bullets=[
                    f"Lesson: {module.module_title}",
                    f"Included Chapters: {len(selected_sets)} Chapter(s) × {num_slides} Slides",
                    f"Practical Activity: {module.practical_application.project_title}",
                    f"Problem Challenge: {module.problem_solving_scenario.scenario_title}",
                    f"References: {len(module.citations)} Academic Sources"
                ],
                speaker_notes=module.theory.detailed_explanation,
                is_cover=True
            )

        # Render all teaching slides for each selected Chapter Set, followed immediately by that chapter's
        # dedicated final References & Source Credits slide (e.g., 4 slides -> 5th slide is References).
        cit_bullets = cls._format_reference_bullets(module.citations)
        for ch_set in selected_sets:
            ch_num = ch_set["chapter_number"]
            ch_slides = ch_set["slides"]
            for sl in ch_slides:
                add_styled_slide(
                    title_text=f"{sl['slide_code']}  {sl['slide_title']}",
                    subtitle_tag=sl["subtitle"],
                    body_bullets=sl["bullets"],
                    speaker_notes=sl["speaker_notes"]
                )
            ref_slide_code = f"{ch_num}.{len(ch_slides) + 1}"
            add_styled_slide(
                title_text=f"{ref_slide_code}  References & Source Credits",
                subtitle_tag=f"{ch_set['chapter_title']} • Author Credits & Original Sources",
                body_bullets=cit_bullets,
                speaker_notes=f"Citations crediting the original sources used to generate {ch_set['chapter_title']}."
            )

        buf = io.BytesIO()
        prs.save(buf)
        return buf.getvalue()

    @staticmethod
    def _format_reference_bullets(citations: List[Any], max_items: int = 8) -> List[str]:
        """Formats strictly deduplicated verified citations cleanly for the final References & Source Credits slide."""
        bullets: List[str] = []
        seen_dois = set()
        seen_urls = set()
        seen_titles = set()
        for c in (citations or []):
            title = _strip_markdown_and_polish(getattr(c, "title", "") or (c.get("title", "") if isinstance(c, dict) else ""))
            url = (getattr(c, "url", "") or (c.get("url", "") if isinstance(c, dict) else "") or "").strip()
            if not title:
                continue
            doi_m = re.search(r"(10\.\d{4,9}/[^\s\"'<>]+)", url, flags=re.IGNORECASE)
            norm_doi = doi_m.group(1).rstrip(".,;)").lower() if doi_m else ""
            norm_url = re.sub(r"^https?://(www\.|dx\.)?", "", url.lower()).split("?")[0].rstrip("/") if url else ""
            if norm_url in {"openalex.org", "search.crossref.org", "dl.acm.org", "ieeexplore.ieee.org"}:
                norm_url = ""
            core_t = re.sub(
                r"^(?:journal/study paper|crossref peer-reviewed journal/book|perplexity academic reference)\s*:\s*",
                "", title, flags=re.IGNORECASE
            )
            core_t = re.sub(r"\s*\([^)]*\)\s*(?:—.*)?$", "", core_t)
            norm_title = re.sub(r"[^a-z0-9]+", " ", core_t.lower()).strip()

            if (norm_doi and norm_doi in seen_dois) or (norm_url and norm_url in seen_urls) or (norm_title and norm_title in seen_titles):
                continue
            if norm_doi:
                seen_dois.add(norm_doi)
            if norm_url:
                seen_urls.add(norm_url)
            if norm_title:
                seen_titles.add(norm_title)
            entry = f"[{len(bullets) + 1}] {title}" + (f" — {url}" if url else "")
            bullets.append(entry)
            if len(bullets) >= max_items:
                break
        if not bullets:
            bullets = [
                "[1] Content aligned to educator syllabus and peer-reviewed subject standards via Scholar.AI."
            ]
        return bullets

    @classmethod
    def generate_quiz_pptx_bytes(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12,
        chapter_index: Optional[int] = None,
        template_id: Optional[str] = None
    ) -> bytes:
        """
        Generates a classroom-ready interactive Quiz PowerPoint (.pptx) using the default or user-uploaded
        template in strict alternating order:
          Cover Slide -> [Question 1 Slide -> Answer 1 Slide] -> [Question 2 Slide -> Answer 2 Slide] -> ... -> References Slide.
        """
        quiz_title, q_list = cls._collect_quiz_questions(
            module, target_chapters=target_chapters, chapter_index=chapter_index
        )
        prs, is_templated, has_preserved_cover = cls._load_presentation(template_id)

        def add_quiz_slide(
            title_text: str,
            subtitle_tag: str,
            body_bullets: List[str],
            speaker_notes: str = "",
            is_cover: bool = False
        ):
            cls._add_templated_slide(
                prs=prs,
                is_templated=is_templated,
                title_text=title_text,
                subtitle_tag=subtitle_tag,
                body_bullets=body_bullets,
                speaker_notes=speaker_notes,
                is_cover=is_cover,
                accent_rgb=(85, 122, 102),
                title_rgb=(44, 53, 45)
            )

        total_q = len(q_list)
        cover_sub = (
            f"{module.module_title} • {module.target_complexity} Level\n"
            f"{total_q} Question(s) • Alternating Question Slide -> Answer Slide"
        )
        if has_preserved_cover and len(prs.slides) > 0:
            cls._populate_preserved_cover_slide(
                prs.slides[0],
                title_text=quiz_title,
                subtitle_text=cover_sub,
                speaker_notes=f"Interactive class quiz for {module.module_title}. Each question slide is followed immediately by its answer & explanation slide."
            )
        else:
            add_quiz_slide(
                title_text=quiz_title,
                subtitle_tag="Scholar.AI Classroom Quiz Deck",
                body_bullets=[
                    f"Lesson: {module.module_title}",
                    f"Academic Level: {module.target_complexity}",
                    f"Format: {total_q} Question Slide(s), each followed by its Answer & Explanation Slide"
                ],
                is_cover=True
            )

        for idx, q in enumerate(q_list, start=1):
            prompt_clean = _strip_markdown_and_polish(q.get("prompt", ""))
            opts = q.get("options") or []
            ans_clean = _strip_markdown_and_polish(q.get("correct_answer", ""))
            exp_clean = _strip_markdown_and_polish(q.get("explanation", ""))

            # Slide A: Question Slide (NO answer revealed)
            q_bullets = [prompt_clean]
            if opts:
                for opt in opts:
                    q_bullets.append(f"{opt['key']}. {_strip_markdown_and_polish(opt.get('text', ''))}")
            else:
                q_bullets.append("Short Answer: Write or discuss your response before advancing to the next slide.")

            add_quiz_slide(
                title_text=f"Question {idx} of {total_q}",
                subtitle_tag=quiz_title,
                body_bullets=q_bullets,
                speaker_notes=f"Give students time to answer Question {idx}. Correct answer on next slide: {ans_clean}."
            )

            # Slide B: Answer & Explanation Slide
            matched_opt_text = ""
            if opts:
                for opt in opts:
                    if str(opt.get("key", "")).strip().upper() == ans_clean.strip().upper():
                        matched_opt_text = f" — {_strip_markdown_and_polish(opt.get('text', ''))}"
                        break
            ans_bullets = [
                f"Question: {prompt_clean}",
                f"Correct Answer: {ans_clean}{matched_opt_text}",
                f"Explanation: {exp_clean or 'Review the core concept from the lesson notes.'}"
            ]
            add_quiz_slide(
                title_text=f"Answer {idx} of {total_q}",
                subtitle_tag=f"{quiz_title} • Answer Key",
                body_bullets=ans_bullets,
                speaker_notes=f"Explain why {ans_clean} is correct: {exp_clean}"
            )

        # Dedicated Final Slide: References & Source Credits
        add_quiz_slide(
            title_text="References & Source Credits",
            subtitle_tag="Author Credits & Academic Sources",
            body_bullets=cls._format_reference_bullets(module.citations),
            speaker_notes="References crediting the original authors and curriculum standards."
        )

        buf = io.BytesIO()
        prs.save(buf)
        return buf.getvalue()

    @classmethod
    def generate_flashcards_pptx_bytes(
        cls,
        module: CourseModuleSchema,
        template_id: Optional[str] = None
    ) -> bytes:
        """
        Generates an interactive Active-Recall Flashcards PowerPoint deck (.pptx) where:
          - Slide 1: Cover Slide (styled with default or user-uploaded .pptx template)
          - Alternating Pairs:
              * Slide A: Flashcard i of N — Front (Concept / Prompt ONLY, no answer revealed)
              * Slide B: Flashcard i of N — Back (Answer, Core Rule & Explanation)
          - Final Slide: Dedicated References & Source Credits slide.
        """
        prs, is_templated, has_preserved_cover = cls._load_presentation(template_id)

        def add_card_slide(title_text: str, subtitle_tag: str, body_bullets: list, speaker_notes: str = "", is_cover: bool = False):
            cls._add_templated_slide(
                prs=prs,
                is_templated=is_templated,
                title_text=title_text,
                subtitle_tag=subtitle_tag,
                body_bullets=body_bullets,
                speaker_notes=speaker_notes,
                is_cover=is_cover,
                is_section=False,
                accent_rgb=(53, 104, 78),
                title_rgb=(15, 23, 42)
            )

        cards: List[Dict[str, str]] = []
        concepts = module.theory.foundational_concepts or []
        rules = module.theory.core_syntax_or_rules or []
        for idx, concept in enumerate(concepts):
            c_clean = _strip_markdown_and_polish(concept)
            rule_hint = _strip_markdown_and_polish(rules[idx] if idx < len(rules) else (rules[0] if rules else f"Core principle of {module.module_title}."))
            cards.append({
                "tag": "Concept Recall",
                "front": f"Define '{c_clean}' and explain its key principle in {module.module_title}.",
                "back_title": c_clean,
                "back_body": rule_hint,
                "extra": f"Module Context: {module.theory.title}"
            })
        for q in (module.mini_assessment.questions or []):
            q_prompt = _strip_markdown_and_polish(q.prompt)
            q_ans = _strip_markdown_and_polish(q.correct_answer)
            q_exp = _strip_markdown_and_polish(q.explanation)
            matched_opt = ""
            for opt in (q.options or []):
                if str(opt.key).strip().upper() == q_ans.strip().upper():
                    matched_opt = f" — {_strip_markdown_and_polish(opt.text)}"
                    break
            cards.append({
                "tag": "Exam Prep Card",
                "front": q_prompt,
                "back_title": f"Answer: {q_ans}{matched_opt}",
                "back_body": q_exp or "Review the corresponding lesson principle.",
                "extra": f"Assessment: {module.mini_assessment.assessment_title}"
            })

        total_cards = len(cards)
        if has_preserved_cover and len(prs.slides) > 0:
            cls._populate_preserved_cover_slide(
                prs.slides[0],
                title_text=f"Study Flashcards: {module.module_title}",
                subtitle_text=f"{module.target_complexity} Level • {total_cards} Active-Recall Cards (Front -> Answer Next Slide)"
            )
        else:
            add_card_slide(
                title_text=f"Study Flashcards: {module.module_title}",
                subtitle_tag=f"SCHOLAR.AI ACTIVE-RECALL DECK  |  {module.target_complexity.upper()} LEVEL",
                body_bullets=[
                    f"Module: {module.module_title}",
                    f"Format: {total_cards} Front Prompt Slides, each followed immediately by its Answer Slide"
                ],
                is_cover=True
            )

        for idx, card in enumerate(cards, start=1):
            # Front Slide (Prompt ONLY — no answer spoiled!)
            add_card_slide(
                title_text=f"Flashcard {idx} of {total_cards} — Question",
                subtitle_tag=f"{card['tag']} • Think before advancing to the next slide",
                body_bullets=[
                    card["front"],
                    "Pause and recall the definition, rule, or worked reasoning before revealing the next slide."
                ],
                speaker_notes=f"Flashcard {idx} Front. Answer on next slide: {card['back_title']}."
            )
            # Back Slide (Answer revealed!)
            add_card_slide(
                title_text=f"Flashcard {idx} of {total_cards} — Answer",
                subtitle_tag=f"{card['tag']} • Answer Key",
                body_bullets=[
                    f"Key Answer: {card['back_title']}",
                    f"Explanation / Core Rule: {card['back_body']}",
                    card["extra"]
                ],
                speaker_notes=f"Answer for Flashcard {idx}: {card['back_body']}"
            )

        # Dedicated Final Slide: References & Source Credits
        add_card_slide(
            title_text="References & Source Credits",
            subtitle_tag="Author Credits & Academic Sources",
            body_bullets=cls._format_reference_bullets(module.citations),
            speaker_notes="References crediting the original authors and curriculum standards."
        )

        buf = io.BytesIO()
        prs.save(buf)
        return buf.getvalue()

    @classmethod
    def generate_blackboard_quiz_txt_bytes(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12,
        chapter_index: Optional[int] = None
    ) -> bytes:
        """
        Generates an official Blackboard Learn tab-delimited Upload Questions file (.txt):
          - Multiple Choice: MC<TAB>Question<TAB>Opt1<TAB>correct|incorrect<TAB>Opt2<TAB>correct|incorrect...
          - Short Response : SR<TAB>Question<TAB>Model Answer
        Educators import directly via Blackboard -> Tests, Surveys, and Pools -> Upload Questions.
        """
        _, q_list = cls._collect_quiz_questions(
            module, target_chapters=target_chapters, chapter_index=chapter_index
        )

        def _bb_clean(val: str) -> str:
            return re.sub(r"[\t\r\n]+", " ", _strip_markdown_and_polish(val or "")).strip()

        lines: List[str] = []
        for q in q_list:
            prompt_txt = _bb_clean(q.get("prompt", ""))
            opts = q.get("options") or []
            correct_key = str(q.get("correct_answer", "")).strip().upper()
            if opts:
                row = ["MC", prompt_txt]
                for opt in opts:
                    opt_text = _bb_clean(opt.get("text", ""))
                    is_corr = str(opt.get("key", "")).strip().upper() == correct_key
                    row.append(opt_text)
                    row.append("correct" if is_corr else "incorrect")
                lines.append("\t".join(row))
            else:
                ans_txt = _bb_clean(q.get("correct_answer", ""))
                lines.append("\t".join(["SR", prompt_txt, ans_txt]))

        return ("\n".join(lines) + "\n").encode("utf-8")

    @classmethod
    def generate_pdf_bytes(
        cls,
        module: CourseModuleSchema,
        doc_type: str = "full_lesson",
        target_chapters: int = 12,
        chapter_index: Optional[int] = None,
        slides_per_chapter: int = 5
    ) -> bytes:
        """
        Generates an accessible, printable PDF document (.pdf) for teachers and students.
        Supported doc_type values:
          - 'full_lesson'    : Complete 4-Tier Course Module Handout + Multi-Chapter Outline + Quiz + Citations
          - 'flashcard'      : Active-Recall Study Flashcards & Exam Prep Q&A PDF
          - 'slides'         : Printable Multi-Chapter Slide Deck Handout PDF (all chapters or specific chapter_index)
          - 'lecture_script' : Instructor Lecture Script & Lab Facilitation Guide PDF
        """
        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()

        def write_heading(text: str, size: int = 16):
            pdf.set_font("Helvetica", "B", size)
            pdf.set_text_color(15, 23, 42)
            pdf.multi_cell(0, 8, _sanitize_pdf_text(text), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)

        def write_subheading(text: str, size: int = 12):
            pdf.set_font("Helvetica", "B", size)
            pdf.set_text_color(79, 70, 229)
            pdf.multi_cell(0, 7, _sanitize_pdf_text(text), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)

        def write_paragraph(text: str, bold: bool = False, size: int = 10):
            pdf.set_font("Helvetica", "B" if bold else "", size)
            pdf.set_text_color(30, 41, 59)
            pdf.multi_cell(0, 5.5, _sanitize_pdf_text(text), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)

        def write_code_block(code_str: str):
            if not code_str:
                return
            pdf.set_font("Courier", "", 9)
            pdf.set_fill_color(241, 245, 249)
            pdf.set_text_color(15, 23, 42)
            pdf.multi_cell(0, 4.8, _sanitize_pdf_text(code_str), fill=True, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3)

        if doc_type == "flashcard":
            write_heading(f"Study Flashcards: {module.module_title}")
            write_paragraph(f"Academic Level: {module.target_complexity} | Scholar.AI Study Deck", bold=True)
            for idx, concept in enumerate(module.theory.foundational_concepts, start=1):
                rule_hint = (
                    module.theory.core_syntax_or_rules[idx - 1]
                    if idx - 1 < len(module.theory.core_syntax_or_rules)
                    else module.theory.core_syntax_or_rules[0]
                )
                write_subheading(f"Flashcard #{idx}: {concept}")
                write_paragraph(f"FRONT (Prompt): Define '{concept}' and explain its core rule in {module.module_title}.")
                write_paragraph(f"BACK (Answer): {rule_hint}")
            for q in module.mini_assessment.questions:
                write_subheading(f"Exam Prep Flashcard (Q{q.question_id})")
                write_paragraph(f"QUESTION: {q.prompt}")
                write_paragraph(f"ANSWER ({q.correct_answer}): {q.explanation}")

        elif doc_type == "lecture_script":
            write_heading(f"Instructor Lecture Script: {module.module_title}")
            write_subheading(f"Part 1: Theoretical Delivery — {module.theory.title}")
            write_paragraph(module.theory.detailed_explanation)
            write_subheading(f"Part 2: Guided Lab Facilitation — {module.practical_application.project_title}")
            for st in module.practical_application.steps:
                write_paragraph(
                    f"Step {st.step_number}: {st.instruction}\nExpected Verification: {st.expected_outcome}"
                )
            write_subheading(f"Part 3: Coaching the Unguided Challenge — {module.problem_solving_scenario.scenario_title}")
            write_paragraph(f"Challenge: {module.problem_solving_scenario.unguided_challenge}")
            write_paragraph("Hints: " + " | ".join(module.problem_solving_scenario.hints))
            write_paragraph("Evaluation Criteria: " + " | ".join(module.problem_solving_scenario.evaluation_criteria))

        elif doc_type == "slides":
            num_slides = max(1, min(int(slides_per_chapter or 5), 10))
            all_sets = cls.build_chapter_slide_sets(
                module, target_chapters=target_chapters, slides_per_chapter=num_slides
            )
            selected_sets = (
                [all_sets[chapter_index - 1]]
                if (chapter_index is not None and 1 <= chapter_index <= len(all_sets))
                else all_sets
            )
            write_heading(f"Multi-Chapter Slide Deck Handout: {module.module_title}")
            write_paragraph(
                f"Contains {len(selected_sets)} Chapter Set(s) ({num_slides} teaching slides + 1 References slide per chapter = {len(selected_sets) * (num_slides + 1)} slides total)",
                bold=True
            )
            pdf_ref_bullets = cls._format_reference_bullets(module.citations)
            for ch_set in selected_sets:
                write_heading(ch_set["chapter_title"], size=14)
                for sl in ch_set["slides"]:
                    write_subheading(f"Slide {sl['slide_code']}: {sl['slide_title']}")
                    for b in sl["bullets"]:
                        write_paragraph(f"• {b}")
                ref_code = f"{ch_set['chapter_number']}.{len(ch_set['slides']) + 1}"
                write_subheading(f"Slide {ref_code}: References & Source Credits")
                for ref_line in pdf_ref_bullets:
                    write_paragraph(ref_line)

        elif doc_type == "quiz_student":
            quiz_title, q_list = cls._collect_quiz_questions(
                module, target_chapters=target_chapters, chapter_index=chapter_index
            )
            write_heading(f"{quiz_title}")
            write_paragraph(
                f"Course: {module.module_title}  |  Academic Level: {module.target_complexity}",
                bold=True
            )
            # Clean Student Handout Header Box (No answers shown)
            pdf.set_fill_color(245, 242, 235)
            pdf.set_font("Helvetica", "B", 10)
            pdf.set_text_color(44, 53, 45)
            pdf.multi_cell(
                0,
                7,
                _sanitize_pdf_text(
                    "Student Name: ______________________________     Student ID: ___________________\n"
                    f"Class / Section: ___________________________     Date: _____________     Score: ____ / {len(q_list)}"
                ),
                border=1,
                fill=True,
                new_x="LMARGIN",
                new_y="NEXT"
            )
            pdf.ln(4)
            write_paragraph("Instructions: Answer all questions clearly. For multiple-choice items, tick or circle the single best option.", bold=False, size=9)
            pdf.ln(1)

            for idx, q in enumerate(q_list, start=1):
                write_paragraph(f"Q{idx}. {q['prompt']}", bold=True, size=10)
                opts = q.get("options") or []
                if opts:
                    for opt in opts:
                        write_paragraph(f"    [  ] {opt['key']}. {opt['text']}", bold=False, size=10)
                else:
                    write_paragraph("    Answer: ____________________________________________________________________", bold=False, size=10)
                    write_paragraph("            ____________________________________________________________________", bold=False, size=10)
                pdf.ln(1)

        elif doc_type == "quiz_answer_key":
            quiz_title, q_list = cls._collect_quiz_questions(
                module, target_chapters=target_chapters, chapter_index=chapter_index
            )
            write_heading(f"TEACHER ANSWER KEY: {quiz_title}")
            write_paragraph(
                f"Course: {module.module_title}  |  Academic Level: {module.target_complexity}  |  Total Questions: {len(q_list)}",
                bold=True
            )
            for idx, q in enumerate(q_list, start=1):
                write_subheading(f"Q{idx}. {q['prompt']}", size=11)
                opts = q.get("options") or []
                if opts:
                    for opt in opts:
                        marker = " [CORRECT]" if str(opt["key"]).strip().upper() == str(q.get("correct_answer", "")).strip().upper() else ""
                        write_paragraph(f"    {opt['key']}. {opt['text']}{marker}", bold=bool(marker), size=9)
                write_paragraph(f"Verified Answer: {q.get('correct_answer', '')}", bold=True, size=10)
                write_paragraph(f"Grading Rationale: {q.get('explanation', '')}", bold=False, size=9)

        elif doc_type == "challenge_handout":
            if chapter_index is not None:
                challenges = cls.build_chapter_mini_challenges(module, target_chapters=target_chapters)
                idx = max(0, min(chapter_index - 1, len(challenges) - 1))
                ch = challenges[idx]
                write_heading(f"In-Class Mini Challenge: {ch['chapter_title']}")
                write_paragraph(
                    f"Course: {module.module_title}  |  Estimated Duration: {ch['duration_mins']}  |  Focus: {ch['concept_focus']}",
                    bold=True
                )
                write_subheading("Context")
                write_paragraph(ch["mini_scenario"])
                write_subheading("Student Challenge Prompt")
                write_paragraph(ch["prompt"], bold=True)
                write_subheading("Scaffolded Hints")
                for h in ch["hints"]:
                    write_paragraph(f"- {h}")
                write_subheading("Evaluation Rubric")
                for c in ch["rubric_criteria"]:
                    write_paragraph(f"- {c}")
            else:
                write_heading(f"Problem-Solving Challenge: {module.problem_solving_scenario.scenario_title}")
                write_paragraph(f"Course: {module.module_title}  |  Academic Level: {module.target_complexity}", bold=True)
                write_subheading("Real-World Context")
                write_paragraph(module.problem_solving_scenario.background_context)
                write_subheading("Unguided Critical-Thinking Challenge")
                write_paragraph(module.problem_solving_scenario.unguided_challenge, bold=True)
                write_subheading("Scaffolded Hints")
                for h in module.problem_solving_scenario.hints:
                    write_paragraph(f"- {h}")
                write_subheading("Evaluation Criteria Rubric")
                for c in module.problem_solving_scenario.evaluation_criteria:
                    write_paragraph(f"- {c}")

        elif doc_type == "lab_handout":
            if chapter_index is not None:
                labs = cls.build_chapter_practical_labs(module, target_chapters=target_chapters)
                idx = max(0, min(chapter_index - 1, len(labs) - 1))
                lab = labs[idx]
                write_heading(f"Practical Lab Handout: {lab['chapter_title']}")
                write_paragraph(
                    f"Lab Title: {lab['lab_title']}  |  Estimated Time: {lab['duration_mins']}  |  Focus: {lab['concept_focus']}",
                    bold=True
                )
                write_paragraph("Prerequisites: " + ", ".join(lab.get("prerequisites") or []), bold=True)
                for st in lab.get("steps") or []:
                    write_subheading(f"Step {st['step_number']}: {st['instruction']}", size=11)
                    if _clean_code_snippet(st.get("code_or_command")):
                        write_code_block(st["code_or_command"])
                    write_paragraph(f"Expected Verification: {st['expected_outcome']}")
                if _clean_code_snippet(lab.get("reference_code")):
                    write_subheading("Starter / Reference Implementation", size=11)
                    write_code_block(lab["reference_code"])
            else:
                write_heading(f"Practical Lab Guide: {module.practical_application.project_title}")
                write_paragraph(f"Course: {module.module_title}  |  Academic Level: {module.target_complexity}", bold=True)
                write_paragraph("Prerequisites: " + ", ".join(module.practical_application.prerequisites_covered), bold=True)
                for st in module.practical_application.steps:
                    write_subheading(f"Step {st.step_number}: {st.instruction}", size=11)
                    if _clean_code_snippet(st.code_or_command):
                        write_code_block(st.code_or_command)
                    write_paragraph(f"Expected Verification: {st.expected_outcome}")
                if _clean_code_snippet(module.practical_application.complete_solution_code):
                    write_subheading("Complete Reference Solution Code", size=11)
                    write_code_block(module.practical_application.complete_solution_code)

        else:
            # Default: Complete Lesson Handout PDF
            write_heading(f"Scholar.AI Lesson Handout: {module.module_title}")
            write_paragraph(f"Academic Level: {module.target_complexity} | Complete Lesson Handout", bold=True)

            write_subheading(f"Tier 1: Theory — {module.theory.title}")
            write_paragraph("Foundational Concepts: " + ", ".join(module.theory.foundational_concepts), bold=True)
            for r in module.theory.core_syntax_or_rules:
                write_paragraph(f"• {r}")
            write_paragraph(module.theory.detailed_explanation)

            write_subheading(f"Tier 2: Practical Application — {module.practical_application.project_title}")
            write_paragraph("Prerequisites Covered: " + ", ".join(module.practical_application.prerequisites_covered), bold=True)
            for st in module.practical_application.steps:
                write_paragraph(f"Step {st.step_number}: {st.instruction}")
                if _clean_code_snippet(st.code_or_command):
                    write_code_block(st.code_or_command)
                write_paragraph(f"Expected Outcome: {st.expected_outcome}")
            if _clean_code_snippet(module.practical_application.complete_solution_code):
                write_paragraph("Complete Reference Solution Code:", bold=True)
                write_code_block(module.practical_application.complete_solution_code)

            write_subheading(f"Tier 3: Problem-Solving Scenario — {module.problem_solving_scenario.scenario_title}")
            write_paragraph(module.problem_solving_scenario.background_context)
            write_paragraph(f"Challenge: {module.problem_solving_scenario.unguided_challenge}", bold=True)
            for h in module.problem_solving_scenario.hints:
                write_paragraph(f"• Hint: {h}")

            write_subheading(f"Tier 4: Mini-Assessment — {module.mini_assessment.assessment_title}")
            for q in module.mini_assessment.questions:
                write_paragraph(f"Q{q.question_id}. {q.prompt}", bold=True)
                if q.options:
                    for opt in q.options:
                        write_paragraph(f"   {opt.key}) {opt.text}")
                write_paragraph(f"   Answer Key ({q.correct_answer}): {q.explanation}")

            if module.citations:
                write_subheading("References (Compact Educator List)", size=10)
                compact_refs = cls._format_reference_bullets(module.citations, max_items=5)
                for ref_line in compact_refs:
                    write_paragraph(_smart_truncate(ref_line, 155), bold=False, size=8)

        return bytes(pdf.output())

    @classmethod
    def build_chapter_practical_labs(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12
    ) -> List[Dict[str, Any]]:
        """
        Generates 1 focused hands-on practical lab exercise per chapter (20-30 min),
        honoring any per-chapter AI regeneration override in `module.theory.chapter_overrides`.
        """
        raw_notes = list(module.theory.slide_breakdown_notes or [])
        concepts = list(module.theory.foundational_concepts or ["Core Concept"])
        rules = list(module.theory.core_syntax_or_rules or ["Enforce formal boundaries"])
        steps = list(module.practical_application.steps or [])
        criteria = list(module.problem_solving_scenario.evaluation_criteria or ["Verify boundary invariants"])
        num_chapters = max(1, min(target_chapters or len(raw_notes) or 5, 16))
        overrides = module.theory.chapter_overrides or {}

        used_concepts: set = set()
        used_rules: set = set()
        labs: List[Dict[str, Any]] = []
        for ch_idx in range(num_chapters):
            ch_num = ch_idx + 1
            al = _resolve_chapter_alignment(
                ch_idx=ch_idx,
                raw_notes=raw_notes,
                concepts=concepts,
                rules=rules,
                steps=steps,
                module_title=module.module_title,
                used_concepts=used_concepts,
                used_rules=used_rules,
            )
            concept = al["concept"]
            rule = al["rule"]
            step1 = al["step"]
            step2 = al["alt_step"]
            ch_title = al["ch_title"]
            ch_key = al["ch_key"]

            custom_lab = (overrides.get(ch_key) or {}).get("lab") if isinstance(overrides.get(ch_key), dict) else None
            if custom_lab and isinstance(custom_lab, dict):
                labs.append({
                    "chapter_number": ch_num,
                    "chapter_key": ch_key,
                    "chapter_title": f"Chapter {ch_num}: {ch_title}",
                    "concept_focus": concept,
                    "lab_title": custom_lab.get("lab_title") or f"Chapter {ch_num} Lab: {concept}",
                    "duration_mins": custom_lab.get("duration_mins") or "20-30 min",
                    "prerequisites": custom_lab.get("prerequisites") or [concept],
                    "steps": custom_lab.get("steps") or [],
                    "reference_code": custom_lab.get("reference_code") or ""
                })
                continue

            if al["is_safety"]:
                lab_steps = [
                    {
                        "step_number": 1,
                        "instruction": f"Complete a pre-operation safety inspection for {ch_title}: inspect equipment, clear the workspace, and confirm emergency stop procedures.",
                        "code_or_command": "",
                        "expected_outcome": "All safety hazards are identified and mitigated before any power-on or hands-on operation."
                    },
                    {
                        "step_number": 2,
                        "instruction": f"Verify and sign off the safety rule: {rule}",
                        "code_or_command": "",
                        "expected_outcome": "Learners demonstrate safe setup habits and explain what to do if an unsafe condition occurs."
                    }
                ]
            else:
                lab_steps = [
                    {
                        "step_number": 1,
                        "instruction": step1.instruction if step1 else f"Complete the guided activity for {concept} applying: {rule}",
                        "code_or_command": _clean_code_snippet(step1.code_or_command) if step1 else "",
                        "expected_outcome": step1.expected_outcome if step1 else f"Clear demonstration and observation of {concept}."
                    },
                    {
                        "step_number": 2,
                        "instruction": (
                            f"Apply '{concept}' using the rule: {rule}"
                            + (f" — next: {step2.instruction}" if step2 else ".")
                        ),
                        "code_or_command": _clean_code_snippet(step2.code_or_command) if step2 else "",
                        "expected_outcome": (
                            step2.expected_outcome
                            if (step2 and step2.expected_outcome)
                            else f"Verified result showing accurate application of {concept}."
                        )
                    }
                ]
            labs.append({
                "chapter_number": ch_num,
                "chapter_key": ch_key,
                "chapter_title": f"Chapter {ch_num}: {ch_title}",
                "concept_focus": concept,
                "lab_title": f"Chapter {ch_num} Practical Activity: {concept}",
                "duration_mins": "20-30 min",
                "prerequisites": [concept],
                "steps": lab_steps,
                "reference_code": (
                    _clean_code_snippet(step1.code_or_command) if (step1 and not al["is_safety"]) else ""
                ) or ("" if al["is_safety"] else _clean_code_snippet(module.practical_application.complete_solution_code)[:600])
            })
        return labs

    @classmethod
    def build_chapter_mini_challenges(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12
    ) -> List[Dict[str, Any]]:
        """
        Generates 1 focused, chapter-aligned 10-15 minute mini problem-solving challenge per chapter.
        """
        raw_notes = list(module.theory.slide_breakdown_notes or [])
        concepts = list(module.theory.foundational_concepts or ["Core Concept"])
        rules = list(module.theory.core_syntax_or_rules or ["Apply the core principle accurately."])
        steps = list(module.practical_application.steps or [])
        hints = list(module.problem_solving_scenario.hints or ["Break the task into clear steps."])
        criteria = list(module.problem_solving_scenario.evaluation_criteria or ["Explain your reasoning clearly."])
        num_chapters = max(1, min(target_chapters or len(raw_notes) or 5, 16))
        overrides = module.theory.chapter_overrides or {}

        used_concepts: set = set()
        used_rules: set = set()
        challenges: List[Dict[str, Any]] = []
        for ch_idx in range(num_chapters):
            ch_num = ch_idx + 1
            al = _resolve_chapter_alignment(
                ch_idx=ch_idx,
                raw_notes=raw_notes,
                concepts=concepts,
                rules=rules,
                steps=steps,
                module_title=module.module_title,
                used_concepts=used_concepts,
                used_rules=used_rules,
            )
            concept = al["concept"]
            rule = al["rule"]
            step = al["step"]
            ch_title = al["ch_title"]
            ch_key = al["ch_key"]

            h_idx = _match_best_index(f"{ch_title} {concept} {rule}", hints, ch_idx)
            c_idx = _match_best_index(f"{ch_title} {concept} {rule}", criteria, ch_idx)
            hint_primary = _strip_markdown_and_polish(hints[h_idx])
            crit_primary = _strip_markdown_and_polish(criteria[c_idx])

            custom_ch = (overrides.get(ch_key) or {}).get("challenge") if isinstance(overrides.get(ch_key), dict) else None
            if custom_ch and isinstance(custom_ch, dict):
                challenges.append({
                    "chapter_number": ch_num,
                    "chapter_key": ch_key,
                    "chapter_title": f"Chapter {ch_num}: {ch_title}",
                    "concept_focus": concept,
                    "duration_mins": custom_ch.get("duration_mins") or "10-15 min",
                    "mini_scenario": custom_ch.get("mini_scenario") or "",
                    "prompt": custom_ch.get("prompt") or "",
                    "hints": custom_ch.get("hints") or [],
                    "rubric_criteria": custom_ch.get("rubric_criteria") or []
                })
                continue

            if al["is_safety"]:
                mini_scenario = (
                    f"Before starting hands-on work in '{module.module_title}', a student team rushes through "
                    f"setup and skips the checklist covered in Chapter {ch_num} ({ch_title})."
                )
                ch_prompt = (
                    f"Spot at least 3 safety risks a rushed team could miss during {ch_title}, and write a "
                    f"short step-by-step safety check that enforces: {rule}"
                )
                ch_hints = [
                    "Check the surrounding space, moving parts or hazards, and emergency stop steps before starting.",
                    f"Make sure your checklist clearly applies: {rule}"
                ]
                ch_rubric = [
                    f"Identifies realistic hazards linked to {ch_title}.",
                    f"Provides clear, actionable prevention steps enforcing: {rule}"
                ]
            else:
                step_note = (
                    f" Build on what you observed in: {_smart_truncate(step.instruction, 110)}."
                    if step else ""
                )
                mini_scenario = (
                    f"In Chapter {ch_num} ({ch_title}), learners apply '{concept}' to a focused real-world "
                    f"situation connected to '{module.problem_solving_scenario.scenario_title}'."
                )
                ch_prompt = (
                    f"Predict what would go wrong if someone ignored '{rule}' while working on '{ch_title}', "
                    f"and explain how to fix it using '{concept}'.{step_note}"
                )
                ch_hints = [
                    hint_primary,
                    f"Refer back to the key rule for Chapter {ch_num}: {rule}"
                ]
                ch_rubric = [
                    f"Accurately connects '{concept}' to '{rule}' in the context of {ch_title}.",
                    f"Satisfies quality check: {crit_primary}"
                ]

            challenges.append({
                "chapter_number": ch_num,
                "chapter_key": ch_key,
                "chapter_title": f"Chapter {ch_num}: {ch_title}",
                "concept_focus": concept,
                "duration_mins": "10-15 min",
                "mini_scenario": mini_scenario,
                "prompt": ch_prompt,
                "hints": ch_hints,
                "rubric_criteria": ch_rubric
            })
        return challenges

    @classmethod
    def build_chapter_mini_quizzes(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12
    ) -> List[Dict[str, Any]]:
        """
        Generates 1 non-repetitive, chapter-aligned mini exit-ticket quiz (3 questions: 2 MCQs + 1 Short Answer)
        per chapter:
          - Each base assessment question is assigned to at most ONE semantically matching chapter (never rotated blindly).
          - All MCQ distractors are plausible domain statements drawn from other rules/concepts in the module
            (never obviously-wrong boilerplate like 'None of the concepts apply').
          - Correct answer keys rotate deterministically across A/B/C/D rather than always being A.
        """
        raw_notes = list(module.theory.slide_breakdown_notes or [])
        concepts = list(module.theory.foundational_concepts or ["Core Concept"])
        rules = list(module.theory.core_syntax_or_rules or ["Apply the core principle accurately."])
        steps = list(module.practical_application.steps or [])
        questions = list(module.mini_assessment.questions or [])
        num_chapters = max(1, min(target_chapters or len(raw_notes) or 5, 16))
        overrides = module.theory.chapter_overrides or {}

        used_concepts: set = set()
        used_rules: set = set()
        alignments = [
            _resolve_chapter_alignment(
                ch_idx=idx,
                raw_notes=raw_notes,
                concepts=concepts,
                rules=rules,
                steps=steps,
                module_title=module.module_title,
                used_concepts=used_concepts,
                used_rules=used_rules,
            )
            for idx in range(num_chapters)
        ]

        # Assign each base question ONCE to its single strongest-matching chapter
        assigned_base_q: Dict[int, Any] = {}
        for q in questions:
            q_text = f"{q.prompt} {q.explanation or ''}"
            best_ch = -1
            best_sc = 0.0
            for idx, al in enumerate(alignments):
                if idx in assigned_base_q:
                    continue
                sc = _semantic_overlap_score(f"{al['ch_title']} {al['concept']} {al['rule']}", q_text)
                if sc > best_sc:
                    best_sc = sc
                    best_ch = idx
            if best_ch >= 0 and best_sc >= 2.0:
                assigned_base_q[best_ch] = q

        def _build_shuffled_options(correct_text: str, distractors: List[str], shift: int) -> Tuple[List[Dict[str, str]], str]:
            clean_corr = _strip_markdown_and_polish(correct_text)
            uniq_dist: List[str] = []
            seen = {clean_corr.lower()}
            for d in distractors:
                cd = _strip_markdown_and_polish(d)
                if cd and cd.lower() not in seen:
                    seen.add(cd.lower())
                    uniq_dist.append(cd)
                if len(uniq_dist) >= 3:
                    break
            fallback_plausible = [
                f"Focus only on recording final outputs without checking {module.module_title} conditions first.",
                f"Skip verification steps once the initial setup in {module.module_title} looks complete.",
                f"Adjust multiple variables at the same time instead of testing one change carefully."
            ]
            for fb in fallback_plausible:
                if len(uniq_dist) >= 3:
                    break
                if fb.lower() not in seen:
                    seen.add(fb.lower())
                    uniq_dist.append(fb)
            pool = [clean_corr] + uniq_dist[:3]
            pos = shift % 4
            ordered = pool[1:pos + 1] + [pool[0]] + pool[pos + 1:]
            keys = ["A", "B", "C", "D"]
            return [{"key": keys[k], "text": ordered[k]} for k in range(4)], keys[pos]

        all_rules_clean = [_strip_markdown_and_polish(r) for r in rules if _strip_markdown_and_polish(r)]
        all_concepts_clean = [_strip_markdown_and_polish(c) for c in concepts if _strip_markdown_and_polish(c)]

        chapter_quizzes: List[Dict[str, Any]] = []
        for ch_idx in range(num_chapters):
            ch_num = ch_idx + 1
            al = alignments[ch_idx]
            concept = al["concept"]
            rule = al["rule"]
            step = al["step"]
            ch_title = al["ch_title"]
            ch_key = al["ch_key"]

            custom_quiz = (overrides.get(ch_key) or {}).get("quiz") if isinstance(overrides.get(ch_key), dict) else None
            if custom_quiz and isinstance(custom_quiz, list):
                chapter_quizzes.append({
                    "chapter_number": ch_num,
                    "chapter_key": ch_key,
                    "chapter_title": f"Chapter {ch_num}: {ch_title}",
                    "concept_focus": concept,
                    "questions": custom_quiz
                })
                continue

            ch_questions: List[Dict[str, Any]] = []
            base_q = assigned_base_q.get(ch_idx)

            # Q1: Either uniquely matched base assessment question OR a chapter-specific application MCQ
            if base_q:
                ch_questions.append({
                    "question_id": 1,
                    "question_type": base_q.question_type,
                    "prompt": base_q.prompt,
                    "options": [{"key": o.key, "text": o.text} for o in (base_q.options or [])],
                    "correct_answer": base_q.correct_answer,
                    "explanation": base_q.explanation
                })
            elif al["is_safety"]:
                q1_opts, q1_ans = _build_shuffled_options(
                    "Inspect the equipment, clear the workspace, and confirm the emergency stop procedure before starting.",
                    [
                        "Test full-power operation immediately and check for loose parts afterward.",
                        "Begin the practical task right away as long as at least one person watches nearby.",
                        "Skip the pre-check whenever the equipment worked properly during the previous session."
                    ],
                    shift=ch_idx
                )
                ch_questions.append({
                    "question_id": 1,
                    "question_type": "multiple_choice",
                    "prompt": f"Before beginning any hands-on task in Chapter {ch_num} ({ch_title}), what is the most important first step?",
                    "options": q1_opts,
                    "correct_answer": q1_ans,
                    "explanation": f"In {ch_title}, completing a pre-operation safety check prevents accidents and equipment damage before powering on."
                })
            else:
                other_concepts = [c for c in all_concepts_clean if c.lower() != concept.lower()]
                step_action = (
                    _smart_truncate(step.expected_outcome, 120)
                    if (step and step.expected_outcome)
                    else f"Apply {concept} accurately using the guiding rule for {ch_title}."
                )
                q1_distractors = [
                    f"Use {oc} as the main rule even when the task specifically asks about {ch_title}."
                    for oc in other_concepts[:3]
                ]
                q1_opts, q1_ans = _build_shuffled_options(step_action, q1_distractors, shift=ch_idx)
                ch_questions.append({
                    "question_id": 1,
                    "question_type": "multiple_choice",
                    "prompt": f"When applying '{concept}' in Chapter {ch_num} ({ch_title}), what outcome should learners verify?",
                    "options": q1_opts,
                    "correct_answer": q1_ans,
                    "explanation": f"Chapter {ch_num} ({ch_title}) centers on {concept}: {step_action}"
                })

            # Q2: Chapter-specific principle MCQ using REAL contrasting rules from other chapters as plausible distractors
            other_rules = [r for r in all_rules_clean if r.lower() != rule.lower()]
            if al["is_safety"]:
                q2_distractors = other_rules[:2] + [
                    "Perform safety checks only after completing the main trial run to save class time."
                ]
            else:
                q2_distractors = other_rules[:3]
                if len(q2_distractors) < 3:
                    q2_distractors.append(
                        f"Rely on trial-and-error guesses rather than checking how {concept} behaves in {ch_title}."
                    )
            q2_opts, q2_ans = _build_shuffled_options(rule, q2_distractors, shift=ch_idx + 1)
            ch_questions.append({
                "question_id": len(ch_questions) + 1,
                "question_type": "multiple_choice",
                "prompt": f"Which rule or guideline best governs Chapter {ch_num}: {ch_title}?",
                "options": q2_opts,
                "correct_answer": q2_ans,
                "explanation": f"Chapter {ch_num} ({ch_title}) focuses on '{concept}', which is governed by: {rule}"
            })

            # Q3: Chapter-specific short-answer exit ticket
            if al["is_safety"]:
                q3_prompt = f"Short Answer: List two safety checks from Chapter {ch_num} ({ch_title}) that must happen before starting hands-on work, and explain why each matters."
                q3_ans = f"Verify workspace/equipment safety and follow: {rule}"
                q3_exp = f"Complete answers name concrete pre-operation checks from {ch_title} and explain how they prevent injury or damage."
            else:
                target_ctx = (
                    _smart_truncate(step.instruction, 80)
                    if (step and step.instruction)
                    else _strip_markdown_and_polish(module.practical_application.project_title)
                )
                q3_prompt = f"Short Answer: In your own words, explain how '{concept}' (Chapter {ch_num}: {ch_title}) guides this step: '{target_ctx}'."
                q3_ans = f"{concept} guides this step through the principle: {rule}"
                q3_exp = f"Strong answers connect '{concept}' directly to '{rule}' and explain what changes during '{target_ctx}'."

            ch_questions.append({
                "question_id": len(ch_questions) + 1,
                "question_type": "fill_in_blank",
                "prompt": q3_prompt,
                "options": [],
                "correct_answer": q3_ans,
                "explanation": q3_exp
            })

            chapter_quizzes.append({
                "chapter_number": ch_num,
                "chapter_key": ch_key,
                "chapter_title": f"Chapter {ch_num}: {ch_title}",
                "concept_focus": concept,
                "questions": ch_questions
            })

        return chapter_quizzes

    @classmethod
    def _collect_quiz_questions(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12,
        chapter_index: Optional[int] = None
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """Returns (quiz_title, normalized_question_dicts) for either a specific chapter mini-quiz or the full quiz."""
        if chapter_index is not None:
            ch_quizzes = cls.build_chapter_mini_quizzes(module, target_chapters=target_chapters)
            idx = max(0, min(chapter_index - 1, len(ch_quizzes) - 1))
            ch_q = ch_quizzes[idx]
            return f"Mini Quiz — {ch_q['chapter_title']}", ch_q["questions"]

        full_questions = [
            {
                "question_id": q.question_id,
                "question_type": q.question_type,
                "prompt": q.prompt,
                "options": [{"key": o.key, "text": o.text} for o in (q.options or [])],
                "correct_answer": q.correct_answer,
                "explanation": q.explanation
            }
            for q in module.mini_assessment.questions
        ]
        return module.mini_assessment.assessment_title or f"Quiz: {module.module_title}", full_questions

    @classmethod
    def generate_google_forms_script(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12,
        chapter_index: Optional[int] = None
    ) -> str:
        """
        Generates a ready-to-run Google Apps Script (.gs) that automatically builds a graded
        Google Form Quiz with all multiple-choice options, correct answers, point values, and feedback.
        """
        quiz_title, q_list = cls._collect_quiz_questions(
            module, target_chapters=target_chapters, chapter_index=chapter_index
        )
        form_desc = (
            f"Course: {module.module_title} ({module.target_complexity} Level). "
            f"Generated by Scholar.AI for instructor distribution."
        )
        lines = [
            "/**",
            f" * Scholar.AI -> Google Forms Quiz Auto-Builder ({quiz_title})",
            " * HOW TO IMPORT INTO GOOGLE FORMS (Takes ~15 seconds, 100% Free):",
            " *   1. Open https://script.google.com and click 'New project'.",
            " *   2. Delete any placeholder code and paste this entire script.",
            " *   3. Click 'Save', then click 'Run' (authorize Google Forms access once).",
            " *   4. Open the Execution Log at the bottom to get your ready-to-share Google Form Quiz links!",
            " */",
            "function createScholarAIQuizForm() {",
            f"  var form = FormApp.create({json.dumps(quiz_title)});",
            f"  form.setDescription({json.dumps(form_desc)});",
            "  form.setIsQuiz(true);",
            "  form.setCollectEmail(true);",
            "",
            "  // Student Identification Fields",
            "  form.addTextItem().setTitle('Student Full Name').setRequired(true);",
            "  form.addTextItem().setTitle('Student ID').setRequired(true);",
            ""
        ]

        for idx, q in enumerate(q_list, start=1):
            prompt_str = f"Q{idx}. {q['prompt']}"
            opts = q.get("options") or []
            correct_key = str(q.get("correct_answer", "")).strip().upper()
            explanation = q.get("explanation") or ""

            if opts:
                lines.append(f"  // Question {idx} (Multiple Choice)")
                lines.append(f"  var q{idx} = form.addMultipleChoiceItem();")
                lines.append(f"  q{idx}.setTitle({json.dumps(prompt_str)});")
                lines.append(f"  q{idx}.setPoints(1);")
                lines.append(f"  q{idx}.setRequired(true);")
                choice_exprs = []
                for opt in opts:
                    is_corr = "true" if str(opt["key"]).strip().upper() == correct_key else "false"
                    label = f"{opt['key']}. {opt['text']}"
                    choice_exprs.append(f"q{idx}.createChoice({json.dumps(label)}, {is_corr})")
                lines.append(f"  q{idx}.setChoices([")
                for ci, expr in enumerate(choice_exprs):
                    comma = "," if ci < len(choice_exprs) - 1 else ""
                    lines.append(f"    {expr}{comma}")
                lines.append("  ]);")
                if explanation:
                    lines.append(
                        f"  q{idx}.setFeedbackForCorrect(FormApp.createFeedback().setText({json.dumps('Correct! ' + explanation)}).build());"
                    )
                    lines.append(
                        f"  q{idx}.setFeedbackForIncorrect(FormApp.createFeedback().setText({json.dumps('Review: ' + explanation)}).build());"
                    )
                lines.append("")
            else:
                lines.append(f"  // Question {idx} (Short Answer / Manual Grade)")
                lines.append(f"  var q{idx} = form.addParagraphTextItem();")
                lines.append(f"  q{idx}.setTitle({json.dumps(prompt_str)});")
                lines.append(f"  q{idx}.setPoints(2);")
                lines.append(f"  q{idx}.setRequired(true);")
                if explanation:
                    lines.append(
                        f"  q{idx}.setGeneralFeedback(FormApp.createFeedback().setText({json.dumps('Model Answer: ' + str(q.get('correct_answer', '')) + ' — ' + explanation)}).build());"
                    )
                lines.append("")

        lines.extend([
            "  Logger.log('=======================================================');",
            "  Logger.log('SUCCESS! Your Google Form Quiz has been created:');",
            "  Logger.log('Teacher Edit URL  : ' + form.getEditUrl());",
            "  Logger.log('Student Share URL : ' + form.getPublishedUrl());",
            "  Logger.log('=======================================================');",
            "}"
        ])
        return "\n".join(lines)

    @classmethod
    def generate_quiz_csv_bytes(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12,
        chapter_index: Optional[int] = None
    ) -> bytes:
        """
        Generates a UTF-8 BOM CSV spreadsheet compatible with Google Sheets Form Builder add-ons,
        Kahoot, Quizizz, and LMS importers.
        """
        quiz_title, q_list = cls._collect_quiz_questions(
            module, target_chapters=target_chapters, chapter_index=chapter_index
        )
        scope_label = f"Chapter {chapter_index}" if chapter_index else "Full Module"
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "Quiz Scope",
            "Quiz Title",
            "Question #",
            "Question Type",
            "Question Prompt",
            "Option A",
            "Option B",
            "Option C",
            "Option D",
            "Correct Answer",
            "Points",
            "Explanation / Rubric"
        ])
        for idx, q in enumerate(q_list, start=1):
            opts_map = {str(o["key"]).strip().upper(): o["text"] for o in (q.get("options") or [])}
            q_type = "Multiple Choice" if opts_map else "Short Answer"
            writer.writerow([
                scope_label,
                quiz_title,
                idx,
                q_type,
                q["prompt"],
                opts_map.get("A", ""),
                opts_map.get("B", ""),
                opts_map.get("C", ""),
                opts_map.get("D", ""),
                q.get("correct_answer", ""),
                1 if opts_map else 2,
                q.get("explanation", "")
            ])
        return ("\ufeff" + buf.getvalue()).encode("utf-8")

    # -----------------------------------------------------------------------
    # MULTI-MODULE COURSE COMBINED EXPORTS (Proposal Page 15 — v1.0.6)
    # -----------------------------------------------------------------------

    @classmethod
    def generate_course_master_pptx_bytes(
        cls,
        course_title: str,
        target_complexity: str,
        creator_name: str,
        modules: List[CourseModuleSchema],
        slides_per_chapter: int = 5,
        template_id: Optional[str] = None
    ) -> bytes:
        """
        Builds a single combined Master Course PowerPoint (.pptx) spanning every module in sequence:
        Course Cover Slide -> Syllabus Roadmap -> For each module: Section Divider + Key Module Slides.
        Supports optional user-uploaded .pptx slide templates (`template_id`).
        """
        prs, is_templated, has_preserved_cover = cls._load_presentation(template_id)
        SAGE_DARK = RGBColor(0x2D, 0x4A, 0x3E)
        SAGE_ACCENT = RGBColor(0x5F, 0x85, 0x75)
        MUTED = RGBColor(0x52, 0x5C, 0x53)

        def _add_content_slide(
            title_text: str,
            subtitle_text: str,
            bullets: List[str],
            is_cover: bool = False,
            is_section: bool = False
        ):
            cls._add_templated_slide(
                prs=prs,
                is_templated=is_templated,
                title_text=title_text,
                subtitle_tag=subtitle_text,
                body_bullets=bullets[:8],
                is_cover=is_cover,
                is_section=is_section,
                accent_rgb=(0x5F, 0x85, 0x75),
                title_rgb=(0x2D, 0x4A, 0x3E)
            )

        # Slide 1: Course Title Slide
        if has_preserved_cover and len(prs.slides) > 0:
            cls._populate_preserved_cover_slide(
                prs.slides[0],
                title_text=course_title,
                subtitle_text=f"{target_complexity} Level • Educator: {creator_name}\n{len(modules)} Sequential Topic(s)"
            )
        elif is_templated:
            _add_content_slide(
                course_title,
                f"SCHOLAR.AI MASTER COURSE DECK  |  {target_complexity.upper()} LEVEL",
                [f"Educator: {creator_name}", f"{len(modules)} Sequential Learning Topic(s)"],
                is_cover=True
            )
        else:
            _, _, _, blank_layout = cls._pick_template_layouts(prs)
            cover = prs.slides.add_slide(blank_layout)
            cbox = cover.shapes.add_textbox(Inches(0.9), Inches(1.8), Inches(11.5), Inches(4.0))
            ctf = cbox.text_frame
            ctf.word_wrap = True
            cp0 = ctf.paragraphs[0]
            cp0.text = f"SCHOLAR.AI MASTER COURSE DECK  |  {target_complexity.upper()} LEVEL"
            cp0.font.size = Pt(14)
            cp0.font.bold = True
            cp0.font.color.rgb = SAGE_ACCENT
            cp1 = ctf.add_paragraph()
            cp1.text = course_title
            cp1.font.size = Pt(38)
            cp1.font.bold = True
            cp1.font.color.rgb = SAGE_DARK
            cp1.space_before = Pt(14)
            cp2 = ctf.add_paragraph()
            cp2.text = f"Educator: {creator_name}   •   {len(modules)} Sequential Learning Module(s)"
            cp2.font.size = Pt(18)
            cp2.font.color.rgb = MUTED
            cp2.space_before = Pt(18)

        # Slide 2: Course Syllabus Roadmap
        roadmap_bullets = [
            f"Topic {idx}: {m.module_title} ({len(m.theory.slide_breakdown_notes or []) or 5} chapters, {len(m.mini_assessment.questions or [])} quiz items)"
            for idx, m in enumerate(modules, start=1)
        ]
        _add_content_slide("Course Syllabus & Learning Pathway", "COURSE OVERVIEW", roadmap_bullets or ["No topics in course yet."])

        # Per-Module Section Divider + Chapter Slides
        for m_idx, mod in enumerate(modules, start=1):
            # Module Divider Slide (uses Section Header layout in template)
            if is_templated:
                _add_content_slide(
                    mod.module_title,
                    f"TOPIC {m_idx} OF {len(modules)}  —  {course_title}",
                    ["Key Concepts: " + ", ".join((mod.theory.foundational_concepts or [])[:5])],
                    is_section=True
                )
            else:
                _, _, _, blank_layout = cls._pick_template_layouts(prs)
                div_slide = prs.slides.add_slide(blank_layout)
                dbox = div_slide.shapes.add_textbox(Inches(0.9), Inches(2.2), Inches(11.5), Inches(3.2))
                dtf = dbox.text_frame
                dtf.word_wrap = True
                dp0 = dtf.paragraphs[0]
                dp0.text = f"MODULE {m_idx} OF {len(modules)}  —  {course_title}"
                dp0.font.size = Pt(14)
                dp0.font.bold = True
                dp0.font.color.rgb = SAGE_ACCENT
                dp1 = dtf.add_paragraph()
                dp1.text = mod.module_title
                dp1.font.size = Pt(32)
                dp1.font.bold = True
                dp1.font.color.rgb = SAGE_DARK
                dp1.space_before = Pt(12)
                dp2 = dtf.add_paragraph()
                dp2.text = "Core Concepts: " + ", ".join((mod.theory.foundational_concepts or [])[:5])
                dp2.font.size = Pt(16)
                dp2.font.color.rgb = MUTED
                dp2.space_before = Pt(14)

            ch_count = max(1, min(len(mod.theory.slide_breakdown_notes or []) or 5, 12))
            sets = cls.build_chapter_slide_sets(mod, target_chapters=ch_count, slides_per_chapter=min(slides_per_chapter, 5))
            mod_ref_bullets = cls._format_reference_bullets(mod.citations, max_items=6)
            for ch in sets:
                shown_slides = ch["slides"][:3]
                safe_ch_sub = _smart_truncate(ch["chapter_title"], 64)
                for sl in shown_slides:  # Keep combined master deck crisp & teachable
                    _add_content_slide(
                        sl.get("slide_title") or sl.get("title") or ch["chapter_title"],
                        f"Module {m_idx} • Chapter {ch['chapter_number']}: {safe_ch_sub}",
                        sl.get("bullets") or []
                    )
                _add_content_slide(
                    f"Chapter {ch['chapter_number']} References & Source Credits",
                    f"Module {m_idx} • {safe_ch_sub} • Original Sources",
                    mod_ref_bullets
                )

            # Lab & Assessment Summary Slide per Module
            _add_content_slide(
                f"Hands-On Lab & Assessment: {mod.practical_application.project_title}",
                f"Module {m_idx} • Applied Practice & Evaluation",
                [
                    f"Lab Prerequisites: {', '.join((mod.practical_application.prerequisites_covered or [])[:4])}",
                    f"Guided Steps: {len(mod.practical_application.steps or [])} structured implementation checkpoints",
                    f"Problem-Solving Challenge: {mod.problem_solving_scenario.scenario_title}",
                    f"Module Quiz: {mod.mini_assessment.assessment_title} ({len(mod.mini_assessment.questions or [])} diagnostic questions)"
                ]
            )

        # Final References & Source Credits Slide across all course modules
        all_cits = [c for m in modules for c in (m.citations or [])]
        _add_content_slide(
            "References & Source Credits",
            "Author Credits & Academic Sources",
            cls._format_reference_bullets(all_cits, max_items=8)
        )

        out = io.BytesIO()
        prs.save(out)
        return out.getvalue()

    @classmethod
    def generate_course_handbook_pdf_bytes(
        cls,
        course_title: str,
        target_complexity: str,
        creator_name: str,
        modules: List[CourseModuleSchema]
    ) -> bytes:
        """
        Builds a complete multi-module Course Handbook PDF (.pdf) combining syllabus TOC
        and every module's Theory, Practical Lab, Problem-Solving Scenario, Assessment & Citations.
        """
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()

        def _heading(text: str, size: int = 16, r: int = 45, g: int = 74, b: int = 62):
            pdf.set_font("Helvetica", "B", size)
            pdf.set_text_color(r, g, b)
            pdf.multi_cell(0, 8, _sanitize_pdf_text(text))
            pdf.ln(2)

        def _body(text: str, bold: bool = False, size: int = 10):
            pdf.set_font("Helvetica", "B" if bold else "", size)
            pdf.set_text_color(30, 36, 33)
            pdf.multi_cell(0, 5.5, _sanitize_pdf_text(text))
            pdf.ln(1.5)

        # Cover Header
        _heading("SCHOLAR.AI — COMPLETE COURSE HANDBOOK", size=11, r=95, g=133, b=117)
        _heading(course_title, size=20)
        _body(f"Academic Level: {target_complexity}   |   Educator: {creator_name}   |   Modules: {len(modules)}", bold=True)
        pdf.ln(4)

        # Table of Contents
        _heading("Course Syllabus Table of Contents", size=13)
        for idx, mod in enumerate(modules, start=1):
            _body(f"  Module {idx}: {mod.module_title}  ({len(mod.theory.foundational_concepts or [])} concepts, {len(mod.mini_assessment.questions or [])} quiz questions)")
        pdf.ln(4)

        # Detailed Module Sections
        for idx, mod in enumerate(modules, start=1):
            pdf.add_page()
            _heading(f"Module {idx}: {mod.module_title}", size=16)
            _body(f"Foundational Concepts: {', '.join(mod.theory.foundational_concepts or [])}", bold=True)
            _body(mod.theory.detailed_explanation or "")

            if mod.theory.core_syntax_or_rules:
                _heading("Core Syntax, Rules & Principles", size=12)
                for rule in mod.theory.core_syntax_or_rules:
                    _body(f"  - {rule}")

            _heading(f"Practical Lab: {mod.practical_application.project_title}", size=12)
            for st in mod.practical_application.steps or []:
                _body(f"Step {st.step_number}: {st.instruction}", bold=True)
                if st.code_or_command:
                    pdf.set_font("Courier", "", 8.5)
                    pdf.set_text_color(40, 48, 44)
                    pdf.multi_cell(0, 4.5, _sanitize_pdf_text(st.code_or_command))
                    pdf.ln(1)
                _body(f"Expected Outcome: {st.expected_outcome}")

            _heading(f"Problem-Solving Challenge: {mod.problem_solving_scenario.scenario_title}", size=12)
            _body(mod.problem_solving_scenario.background_context)
            _body(f"Challenge Prompt: {mod.problem_solving_scenario.unguided_challenge}", bold=True)
            if mod.problem_solving_scenario.evaluation_criteria:
                _body("Evaluation Rubric: " + "; ".join(mod.problem_solving_scenario.evaluation_criteria))

            _heading(f"Module Assessment & Answer Key: {mod.mini_assessment.assessment_title}", size=12)
            for q in mod.mini_assessment.questions or []:
                _body(f"Q{q.question_id}: {q.prompt}", bold=True)
                for opt in (q.options or []):
                    _body(f"   ({opt.key}) {opt.text}")
                _body(f"   Answer: {q.correct_answer} — {q.explanation}")

            if mod.citations:
                _heading("References (Compact List)", size=10)
                for ref_line in cls._format_reference_bullets(mod.citations, max_items=5):
                    _body(_smart_truncate(ref_line, 155), size=8.5)

        raw_pdf = pdf.output()
        return bytes(raw_pdf) if isinstance(raw_pdf, (bytes, bytearray)) else raw_pdf.encode("latin-1")

    @classmethod
    def generate_course_bundle_zip_bytes(
        cls,
        course_title: str,
        target_complexity: str,
        creator_name: str,
        modules: List[CourseModuleSchema],
        slides_per_chapter: int = 5,
        template_id: Optional[str] = None
    ) -> bytes:
        """
        Packages an entire multi-module course into a single ready-to-teach .zip bundle:
          - 00_Course_Handbook.pdf
          - 00_Master_Course_Slides.pptx
          - 00_Course_Metadata.json
          - module_01_<slug>/ (slides.pptx, student_quiz.pdf, teacher_answer_key.pdf, google_forms.gs, quiz_import.csv)
        """
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            handbook = cls.generate_course_handbook_pdf_bytes(course_title, target_complexity, creator_name, modules)
            zf.writestr("00_Course_Handbook.pdf", handbook)

            master_pptx = cls.generate_course_master_pptx_bytes(
                course_title, target_complexity, creator_name, modules,
                slides_per_chapter=slides_per_chapter, template_id=template_id
            )
            zf.writestr("00_Master_Course_Slides.pptx", master_pptx)

            meta = {
                "course_title": course_title,
                "target_complexity": target_complexity,
                "creator_name": creator_name,
                "module_count": len(modules),
                "modules": [m.model_dump() for m in modules]
            }
            zf.writestr("00_Course_Metadata.json", json.dumps(meta, indent=2).encode("utf-8"))

            for idx, mod in enumerate(modules, start=1):
                slug = re.sub(r"[^a-z0-9]+", "_", (mod.module_title or f"module_{idx}").lower()).strip("_")[:36] or f"module_{idx}"
                folder = f"module_{idx:02d}_{slug}"
                ch_count = max(1, min(len(mod.theory.slide_breakdown_notes or []) or 5, 12))

                zf.writestr(
                    f"{folder}/slides.pptx",
                    cls.generate_pptx_bytes(
                        mod, target_chapters=ch_count, slides_per_chapter=slides_per_chapter, template_id=template_id
                    )
                )
                zf.writestr(
                    f"{folder}/student_quiz.pdf",
                    cls.generate_pdf_bytes(mod, doc_type="quiz_student", target_chapters=ch_count)
                )
                zf.writestr(
                    f"{folder}/teacher_answer_key.pdf",
                    cls.generate_pdf_bytes(mod, doc_type="quiz_answer_key", target_chapters=ch_count)
                )
                zf.writestr(
                    f"{folder}/google_forms_quiz.gs",
                    cls.generate_google_forms_script(mod, target_chapters=ch_count).encode("utf-8")
                )
                zf.writestr(
                    f"{folder}/quiz_slides.pptx",
                    cls.generate_quiz_pptx_bytes(mod, target_chapters=ch_count, template_id=template_id)
                )
                zf.writestr(
                    f"{folder}/flashcards_slides.pptx",
                    cls.generate_flashcards_pptx_bytes(mod, template_id=template_id)
                )
                zf.writestr(
                    f"{folder}/blackboard_quiz.txt",
                    cls.generate_blackboard_quiz_txt_bytes(mod, target_chapters=ch_count)
                )
                zf.writestr(
                    f"{folder}/quiz_import.csv",
                    cls.generate_quiz_csv_bytes(mod, target_chapters=ch_count)
                )

        return buf.getvalue()
