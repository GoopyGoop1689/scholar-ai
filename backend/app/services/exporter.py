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


# Progressive academic sub-themes used when expanding a course into an 8, 10, or 12-Chapter Full Semester Syllabus
SEMESTER_CHAPTER_PROGRESSION = [
    "Foundational Paradigm, Core Definitions & Architectural Motivation",
    "State Representation, Memory Model & Data Lifecycle",
    "Formal Syntax Rules, Type Contracts & Boundary Invariants",
    "Modular Abstraction, Encapsulation & Interface Design",
    "Hierarchical Composition, Code Reuse & Polymorphic Dispatch",
    "Guided Implementation Patterns & Standard Library Mechanics",
    "Algorithmic Complexity, Time/Space Trade-Offs & Profiling",
    "Error Handling, Defensive Programming & Fault Isolation",
    "Testing Strategies, Unit Verification & Invariant Assertions",
    "Concurrency, Asynchronous State & Edge-Case Resilience",
    "Production Architecture, Refactoring & Design Patterns",
    "Capstone Problem-Solving Synthesis & Diagnostic Mastery"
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
    def _load_presentation(cls, template_id: Optional[str] = None) -> Tuple[Presentation, bool]:
        """
        Loads a user-uploaded .pptx template (clearing any sample slides while keeping master themes,
        backgrounds, fonts, and layouts) or falls back to a clean 16:9 widescreen Presentation.
        """
        tpl_path = cls.resolve_template_path(template_id)
        if tpl_path:
            try:
                prs = Presentation(tpl_path)
                # Remove any pre-existing sample slides cleanly so only generated slides appear
                xml_slides = prs.slides._sldIdLst
                for sld_id in list(xml_slides):
                    r_id = sld_id.rId
                    xml_slides.remove(sld_id)
                    try:
                        prs.part.drop_rel(r_id)
                    except Exception:
                        pass
                return prs, True
            except Exception:
                pass

        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        return prs, False

    @staticmethod
    def _pick_template_layouts(prs: Presentation) -> Tuple[Any, Any, Any]:
        """Selects (title_layout, content_layout, blank_layout) safely from any .pptx template."""
        layouts = list(prs.slide_layouts)
        if not layouts:
            raise ValueError("Presentation has no slide layouts.")
        title_layout = layouts[0]
        content_layout = layouts[1] if len(layouts) > 1 else layouts[0]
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
            if "blank" in lname:
                blank_layout = lay
                break

        return title_layout, content_layout, blank_layout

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
        accent_rgb: Tuple[int, int, int] = (79, 70, 229),
        title_rgb: Tuple[int, int, int] = (15, 23, 42)
    ):
        title_text = _strip_markdown_and_polish(title_text)
        subtitle_tag = _strip_markdown_and_polish(subtitle_tag)
        body_bullets = [_strip_markdown_and_polish(b) for b in (body_bullets or []) if _strip_markdown_and_polish(b)]
        speaker_notes = _strip_markdown_and_polish(speaker_notes)
        title_layout, content_layout, blank_layout = cls._pick_template_layouts(prs)

        if is_templated:
            layout = title_layout if is_cover else content_layout
            slide = prs.slides.add_slide(layout)

            # Populate Title placeholder if present
            title_shape = getattr(slide.shapes, "title", None)
            if title_shape is not None and title_shape.has_text_frame:
                title_shape.text = title_text
            else:
                tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.45), Inches(11.5), Inches(1.0))
                tf = tb.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                p.text = title_text
                p.font.size = Pt(24)
                p.font.bold = True

            # Find best body/subtitle placeholder (excluding title placeholder)
            body_placeholder = None
            for ph in slide.placeholders:
                if title_shape is not None and ph.placeholder_format.idx == title_shape.placeholder_format.idx:
                    continue
                if ph.has_text_frame:
                    body_placeholder = ph
                    break

            lines_to_render: List[str] = []
            if subtitle_tag:
                lines_to_render.append(subtitle_tag)
            lines_to_render.extend(body_bullets or [])

            if body_placeholder is not None:
                tf_b = body_placeholder.text_frame
                tf_b.clear()
                tf_b.word_wrap = True
                for idx, item in enumerate(lines_to_render):
                    p = tf_b.paragraphs[0] if idx == 0 else tf_b.add_paragraph()
                    p.text = item if (idx == 0 and subtitle_tag) else f"• {item}"
                    if idx == 0 and subtitle_tag:
                        p.font.bold = True
                    p.space_after = Pt(8)
            else:
                # Fallback textbox inside template bounds
                w_in = max(6.0, (prs.slide_width / 914400) - 1.4)
                h_in = max(3.5, (prs.slide_height / 914400) - 2.2)
                body_box = slide.shapes.add_textbox(Inches(0.7), Inches(1.8), Inches(w_in), Inches(h_in))
                tf_b = body_box.text_frame
                tf_b.word_wrap = True
                for idx, item in enumerate(lines_to_render):
                    p = tf_b.paragraphs[0] if idx == 0 else tf_b.add_paragraph()
                    p.text = item if (idx == 0 and subtitle_tag) else f"• {item}"
                    p.font.size = Pt(15)
                    p.space_after = Pt(8)

            if speaker_notes:
                notes_slide = slide.notes_slide
                notes_slide.notes_text_frame.text = speaker_notes
            return slide

        # Default clean Scholar.AI widescreen slide when no custom template is uploaded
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
        Constructs a list of Chapter Slide Sets (1 set per chapter, `slides_per_chapter` detailed slides per set,
        configurable from 3 to 10 slides per chapter).
        """
        raw_notes = list(module.theory.slide_breakdown_notes or [])
        concepts = list(module.theory.foundational_concepts or ["Core Architecture"])
        rules = list(module.theory.core_syntax_or_rules or ["Enforce strict modular boundaries"])
        steps = list(module.practical_application.steps or [])
        questions = list(module.mini_assessment.questions or [])
        hints = list(module.problem_solving_scenario.hints or ["Decompose state transitions"])
        criteria = list(module.problem_solving_scenario.evaluation_criteria or ["Verify boundary invariants"])

        # Split detailed explanation into sentences for rich per-chapter theory slides
        sentences = [
            s.strip() for s in re.split(r"(?<=[.!?])\s+", module.theory.detailed_explanation or "")
            if len(s.strip()) > 20
        ]
        if not sentences:
            sentences = [module.theory.detailed_explanation or f"Core principles of {module.module_title}."]

        num_chapters = max(1, min(target_chapters or len(raw_notes) or 5, 16))
        num_slides = max(1, min(int(slides_per_chapter or 5), 10))

        chapter_sets: List[Dict[str, Any]] = []
        for ch_idx in range(num_chapters):
            ch_num = ch_idx + 1
            concept = concepts[ch_idx % len(concepts)]
            next_concept = concepts[(ch_idx + 1) % len(concepts)]
            rule = rules[ch_idx % len(rules)]
            alt_rule = rules[(ch_idx + 1) % len(rules)]
            step = steps[ch_idx % len(steps)] if steps else None
            alt_step = steps[(ch_idx + 1) % len(steps)] if steps else None
            quiz_q = questions[ch_idx % len(questions)] if questions else None
            hint = hints[ch_idx % len(hints)]
            criterion = criteria[ch_idx % len(criteria)]

            if ch_idx < len(raw_notes):
                clean_note = re.sub(r"^(Slide|Unit|Chapter|Week)\s*\d+\s*[:\-—]\s*", "", raw_notes[ch_idx], flags=re.IGNORECASE).strip()
                ch_title = clean_note[:85]
                ch_focus = raw_notes[ch_idx]
            else:
                theme = SEMESTER_CHAPTER_PROGRESSION[ch_idx % len(SEMESTER_CHAPTER_PROGRESSION)]
                ch_title = f"{concept} — {theme}"
                ch_focus = f"Chapter {ch_num}: Applying {theme} to {concept} in {module.module_title}."

            s1 = sentences[ch_idx % len(sentences)]
            s2 = sentences[(ch_idx + 1) % len(sentences)]
            s3 = sentences[(ch_idx + 2) % len(sentences)]

            candidate_pool = [
                {
                    "slide_title": f"Chapter {ch_num}: {ch_title}",
                    "tag": "Chapter Overview & Learning Objectives",
                    "bullets": [
                        f"Chapter Focus: {ch_focus}",
                        f"Primary Concept Node: {concept} ({module.target_complexity} Tier)",
                        f"Objective 1 (Understand): Explain the architecture and formal invariants of {concept}.",
                        f"Objective 2 (Apply): Implement {concept} within '{module.practical_application.project_title}'.",
                        f"Objective 3 (Analyze & Evaluate): Diagnose edge cases and verify '{criterion}'."
                    ],
                    "speaker_notes": f"Welcome to Chapter {ch_num}. In this {num_slides}-slide lecture set, we cover {ch_title} with a focus on {concept}."
                },
                {
                    "slide_title": f"Ch {ch_num} Theory: Conceptual Foundations of {concept}",
                    "tag": "Theoretical Foundations",
                    "bullets": [
                        f"Core Principle: {s1}",
                        f"Architectural Mechanics: {s2}",
                        f"Role in {module.theory.title}: Connects '{concept}' to downstream practical execution.",
                        f"Cognitive Scaffolding: Transitions learners from conceptual mental models to formal rules."
                    ],
                    "speaker_notes": f"{s1} {s2}"
                },
                {
                    "slide_title": f"Ch {ch_num} Formal Rules & Syntax Contracts",
                    "tag": "Formal Specification & Invariants",
                    "bullets": [
                        f"Mandated Rule / Syntax: {rule}",
                        f"Prerequisite Anchor: '{concept}' must be verified before practical composition.",
                        f"Verification Criterion: {criterion}",
                        f"Engineering Best Practice: Enforce deterministic state transitions and explicit type/boundary contracts."
                    ],
                    "speaker_notes": f"Emphasize rule: {rule}. Students should verify {criterion}."
                },
                {
                    "slide_title": f"Ch {ch_num} Hands-On Implementation Walkthrough",
                    "tag": "Guided Coding Lab",
                    "bullets": [
                        f"Lab Project: {module.practical_application.project_title}",
                        f"Implementation Step: {step.instruction if step else f'Implement {concept} module'}",
                        f"Code / Command: {(step.code_or_command or '')[:180] if step else '# See reference solution'}",
                        f"Expected Verification: {step.expected_outcome if step else 'All unit assertions pass.'}"
                    ],
                    "speaker_notes": step.code_or_command if (step and step.code_or_command) else (module.practical_application.complete_solution_code or "")
                },
                {
                    "slide_title": f"Ch {ch_num} Problem-Solving & Concept Check",
                    "tag": "Challenge & Review Quiz",
                    "bullets": [
                        f"Scenario Application ({module.problem_solving_scenario.scenario_title}): {hint}",
                        f"Review Question: {quiz_q.prompt if quiz_q else f'How does {concept} enforce {rule}?'}",
                        f"Verified Answer Key ({quiz_q.correct_answer if quiz_q else 'Key'}): {(quiz_q.explanation if quiz_q else s1)[:180]}",
                        f"Chapter {ch_num} Takeaway: Mastery of {concept} prepares learners for Chapter {min(ch_num + 1, num_chapters)}."
                    ],
                    "speaker_notes": f"Review question rationale: {quiz_q.explanation if quiz_q else s1}"
                },
                {
                    "slide_title": f"Ch {ch_num} Deep Dive: State Representation & Data Flow",
                    "tag": "Architectural Deep Dive",
                    "bullets": [
                        f"Structural Mechanics: {s3}",
                        f"Cross-Concept Coupling: Interaction between '{concept}' and '{next_concept}'.",
                        f"Secondary Invariant: {alt_rule}",
                        f"Design Trade-off: Balancing abstraction clarity with runtime predictability in {module.target_complexity} systems."
                    ],
                    "speaker_notes": f"Deep dive into {concept} and how it interacts with {next_concept}."
                },
                {
                    "slide_title": f"Ch {ch_num} Extended Lab: Verification & Integration",
                    "tag": "Extended Lab Practice",
                    "bullets": [
                        f"Integration Task: {alt_step.instruction if alt_step else f'Integrate {concept} with {next_concept}'}",
                        f"Verification Command: {(alt_step.code_or_command or '')[:180] if alt_step else '# Run integration test suite'}",
                        f"Expected Outcome: {alt_step.expected_outcome if alt_step else 'Deterministic output verified across boundary cases.'}",
                        f"Rubric Alignment: Satisfies '{criterion}'."
                    ],
                    "speaker_notes": f"Walk students through integrating {concept} in the lab environment."
                },
                {
                    "slide_title": f"Ch {ch_num} Common Pitfalls, Anti-Patterns & Debugging",
                    "tag": "Diagnostics & Anti-Patterns",
                    "bullets": [
                        f"Pitfall 1: Violating '{rule}' during state initialization or mutation.",
                        f"Pitfall 2: Skipping prerequisite verification for '{concept}' before invoking downstream dependencies.",
                        f"Debugging Strategy: Isolate '{concept}' inputs and assert '{criterion}'.",
                        f"Remediation Hint: {hint}"
                    ],
                    "speaker_notes": f"Highlight common student mistakes when working with {concept}."
                },
                {
                    "slide_title": f"Ch {ch_num} Real-World Industry Case Study",
                    "tag": "Applied Case Study",
                    "bullets": [
                        f"Scenario Context: {(module.problem_solving_scenario.background_context or s1)[:180]}",
                        f"Engineering Challenge: {(module.problem_solving_scenario.unguided_challenge or ch_focus)[:180]}",
                        f"Role of {concept}: Provides modular isolation and verifiable correctness.",
                        f"Evaluation Metric: {criterion}"
                    ],
                    "speaker_notes": module.problem_solving_scenario.background_context or s1
                },
                {
                    "slide_title": f"Ch {ch_num} Summary & Synthesis Bridge",
                    "tag": "Chapter Synthesis",
                    "bullets": [
                        f"Key Concept Mastered: {concept} ({ch_title})",
                        f"Core Rule Enforced: {rule}",
                        f"Practical Deliverable Verified: {module.practical_application.project_title}",
                        f"Next Chapter Preview: Transitioning from '{concept}' to '{next_concept}'."
                    ],
                    "speaker_notes": f"Conclude Chapter {ch_num} and preview the next unit."
                }
            ]

            selected_pool = candidate_pool[:num_slides]
            ch_key = raw_notes[ch_idx] if ch_idx < len(raw_notes) else ch_title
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
        prs, is_templated = cls._load_presentation(template_id)

        def add_styled_slide(
            title_text: str,
            subtitle_tag: str,
            body_bullets: list,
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
                accent_rgb=(79, 70, 229),
                title_rgb=(15, 23, 42)
            )

        num_slides = max(1, min(int(slides_per_chapter or 5), 10))
        all_sets = cls.build_chapter_slide_sets(
            module, target_chapters=target_chapters, slides_per_chapter=num_slides
        )
        if chapter_index is not None and 1 <= chapter_index <= len(all_sets):
            selected_sets = [all_sets[chapter_index - 1]]
            deck_subtitle = f"Chapter {chapter_index} Presentation Deck ({num_slides} Slides) • {module.target_complexity} Tier"
        else:
            selected_sets = all_sets
            deck_subtitle = f"Complete {len(all_sets)}-Chapter Master Presentation ({len(all_sets) * num_slides} Chapter Slides) • {module.target_complexity} Tier"

        # Master Cover Slide
        add_styled_slide(
            title_text=module.module_title if not chapter_index else selected_sets[0]["chapter_title"],
            subtitle_tag=f"Scholar.AI Lesson Slides • {deck_subtitle}",
            body_bullets=[
                f"Course Module: {module.module_title}",
                f"Included Chapter Sets: {len(selected_sets)} Chapter(s) × {num_slides} Slides per Chapter = {len(selected_sets) * num_slides} Lecture Slides",
                f"Hands-On Practical Project: {module.practical_application.project_title}",
                f"Problem-Solving Challenge: {module.problem_solving_scenario.scenario_title}",
                f"Academic Citations: {len(module.citations)} Verified References Grounded",
            ],
            speaker_notes=module.theory.detailed_explanation,
            is_cover=True
        )

        # Render all slides for each selected Chapter Set
        for ch_set in selected_sets:
            for sl in ch_set["slides"]:
                add_styled_slide(
                    title_text=f"[Slide {sl['slide_code']}] {sl['slide_title']}",
                    subtitle_tag=sl["subtitle"],
                    body_bullets=sl["bullets"],
                    speaker_notes=sl["speaker_notes"]
                )

        # Reference Slide at the end
        cit_bullets = [
            f"[{i+1}] {c.title} ({c.url or 'ACM/IEEE Standard'})"
            for i, c in enumerate(module.citations[:6])
        ]
        if cit_bullets:
            add_styled_slide(
                title_text="Verified Peer-Reviewed Citations & Curriculum Sources",
                subtitle_tag="ACM/IEEE CS2023 & OpenAlex / CrossRef Grounding",
                body_bullets=cit_bullets
            )

        buf = io.BytesIO()
        prs.save(buf)
        return buf.getvalue()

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
            write_paragraph(f"Complexity Tier: {module.target_complexity} | ACM/IEEE CS2023 Grounded", bold=True)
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
                f"Contains {len(selected_sets)} Chapter Set(s) ({len(selected_sets) * num_slides} Presentation Slides)",
                bold=True
            )
            for ch_set in selected_sets:
                write_heading(ch_set["chapter_title"], size=14)
                for sl in ch_set["slides"]:
                    write_subheading(f"Slide {sl['slide_code']}: {sl['slide_title']}")
                    for b in sl["bullets"]:
                        write_paragraph(f"• {b}")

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
                    if st.get("code_or_command"):
                        write_code_block(st["code_or_command"])
                    write_paragraph(f"Expected Verification: {st['expected_outcome']}")
                if lab.get("reference_code"):
                    write_subheading("Starter / Reference Implementation", size=11)
                    write_code_block(lab["reference_code"])
            else:
                write_heading(f"Practical Lab Guide: {module.practical_application.project_title}")
                write_paragraph(f"Course: {module.module_title}  |  Academic Level: {module.target_complexity}", bold=True)
                write_paragraph("Prerequisites: " + ", ".join(module.practical_application.prerequisites_covered), bold=True)
                for st in module.practical_application.steps:
                    write_subheading(f"Step {st.step_number}: {st.instruction}", size=11)
                    if st.code_or_command:
                        write_code_block(st.code_or_command)
                    write_paragraph(f"Expected Verification: {st.expected_outcome}")
                if module.practical_application.complete_solution_code:
                    write_subheading("Complete Reference Solution Code", size=11)
                    write_code_block(module.practical_application.complete_solution_code)

        else:
            # Default: Complete Lesson Handout PDF
            write_heading(f"Scholar.AI Lesson Handout: {module.module_title}")
            write_paragraph(f"Target Complexity: {module.target_complexity} | ACM/IEEE CS2023 Validated Curriculum", bold=True)

            write_subheading(f"Tier 1: Theory — {module.theory.title}")
            write_paragraph("Foundational Concepts: " + ", ".join(module.theory.foundational_concepts), bold=True)
            for r in module.theory.core_syntax_or_rules:
                write_paragraph(f"• {r}")
            write_paragraph(module.theory.detailed_explanation)

            write_subheading(f"Tier 2: Practical Application — {module.practical_application.project_title}")
            write_paragraph("Prerequisites Covered: " + ", ".join(module.practical_application.prerequisites_covered), bold=True)
            for st in module.practical_application.steps:
                write_paragraph(f"Step {st.step_number}: {st.instruction}")
                if st.code_or_command:
                    write_code_block(st.code_or_command)
                write_paragraph(f"Expected Outcome: {st.expected_outcome}")
            if module.practical_application.complete_solution_code:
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
                write_subheading("Verified Peer-Reviewed Citations & References")
                for i, c in enumerate(module.citations, start=1):
                    write_paragraph(f"[{i}] {c.title} ({c.url or ''}) — {c.snippet}")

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

        labs: List[Dict[str, Any]] = []
        for ch_idx in range(num_chapters):
            ch_num = ch_idx + 1
            concept = concepts[ch_idx % len(concepts)]
            rule = rules[ch_idx % len(rules)]
            step1 = steps[ch_idx % len(steps)] if steps else None
            step2 = steps[(ch_idx + 1) % len(steps)] if steps else None
            criterion = criteria[ch_idx % len(criteria)]

            if ch_idx < len(raw_notes):
                clean_note = re.sub(
                    r"^(Slide|Unit|Chapter|Week)\s*\d+\s*[:\-—]\s*", "", raw_notes[ch_idx], flags=re.IGNORECASE
                ).strip()
                ch_title = clean_note[:85]
                ch_key = raw_notes[ch_idx]
            else:
                theme = SEMESTER_CHAPTER_PROGRESSION[ch_idx % len(SEMESTER_CHAPTER_PROGRESSION)]
                ch_title = f"{concept} — {theme}"
                ch_key = ch_title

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

            lab_steps = [
                {
                    "step_number": 1,
                    "instruction": step1.instruction if step1 else f"Implement the core structure for {concept} following '{rule}'.",
                    "code_or_command": (step1.code_or_command or "") if step1 else f"# Chapter {ch_num} starter for {concept}",
                    "expected_outcome": step1.expected_outcome if step1 else f"Core {concept} component executes without errors."
                },
                {
                    "step_number": 2,
                    "instruction": (
                        f"Extend and test '{concept}' against boundary rule '{rule}'"
                        + (f" — building toward: {step2.instruction}" if step2 else ".")
                    ),
                    "code_or_command": (step2.code_or_command or "") if step2 else f"# Verify {criterion}",
                    "expected_outcome": (
                        f"All assertions pass and satisfy '{criterion}'"
                        + (f" ({step2.expected_outcome})" if step2 else ".")
                    )
                }
            ]
            labs.append({
                "chapter_number": ch_num,
                "chapter_key": ch_key,
                "chapter_title": f"Chapter {ch_num}: {ch_title}",
                "concept_focus": concept,
                "lab_title": f"Chapter {ch_num} Hands-On Lab: Implementing {concept}",
                "duration_mins": "20-30 min",
                "prerequisites": [concept],
                "steps": lab_steps,
                "reference_code": (
                    (step1.code_or_command if (step1 and step1.code_or_command) else "")
                    or (module.practical_application.complete_solution_code or "")[:600]
                )
            })
        return labs

    @classmethod
    def build_chapter_mini_challenges(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12
    ) -> List[Dict[str, Any]]:
        """
        Generates 1 focused 10-15 minute formative mini problem-solving challenge for each chapter.
        """
        raw_notes = list(module.theory.slide_breakdown_notes or [])
        concepts = list(module.theory.foundational_concepts or ["Core Concept"])
        rules = list(module.theory.core_syntax_or_rules or ["Enforce formal boundaries"])
        steps = list(module.practical_application.steps or [])
        hints = list(module.problem_solving_scenario.hints or ["Decompose state transitions carefully."])
        criteria = list(module.problem_solving_scenario.evaluation_criteria or ["Verify all boundary invariants."])
        num_chapters = max(1, min(target_chapters or len(raw_notes) or 5, 16))
        overrides = module.theory.chapter_overrides or {}

        challenges: List[Dict[str, Any]] = []
        for ch_idx in range(num_chapters):
            ch_num = ch_idx + 1
            concept = concepts[ch_idx % len(concepts)]
            rule = rules[ch_idx % len(rules)]
            step = steps[ch_idx % len(steps)] if steps else None
            hint_primary = hints[ch_idx % len(hints)]
            hint_secondary = hints[(ch_idx + 1) % len(hints)]
            crit_primary = criteria[ch_idx % len(criteria)]
            crit_secondary = criteria[(ch_idx + 1) % len(criteria)]

            if ch_idx < len(raw_notes):
                clean_note = re.sub(
                    r"^(Slide|Unit|Chapter|Week)\s*\d+\s*[:\-—]\s*", "", raw_notes[ch_idx], flags=re.IGNORECASE
                ).strip()
                ch_title = clean_note[:85]
                ch_key = raw_notes[ch_idx]
            else:
                theme = SEMESTER_CHAPTER_PROGRESSION[ch_idx % len(SEMESTER_CHAPTER_PROGRESSION)]
                ch_title = f"{concept} — {theme}"
                ch_key = ch_title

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

            challenges.append({
                "chapter_number": ch_num,
                "chapter_key": ch_key,
                "chapter_title": f"Chapter {ch_num}: {ch_title}",
                "concept_focus": concept,
                "duration_mins": "10-15 min",
                "mini_scenario": (
                    f"Following the Chapter {ch_num} lecture on '{concept}', learners apply the chapter's rule "
                    f"('{rule}') to a focused sub-problem from '{module.problem_solving_scenario.scenario_title}'."
                ),
                "prompt": (
                    f"Design or diagnose a compact solution demonstrating '{concept}' that strictly enforces '{rule}'"
                    + (f" while extending: {step.instruction}" if step else ".")
                ),
                "hints": [
                    hint_primary,
                    f"Double-check that your implementation satisfies '{rule}' ({hint_secondary})."
                ],
                "rubric_criteria": [
                    f"Correctly applies '{concept}' without violating '{rule}'.",
                    f"Meets verification target: {crit_primary} ({crit_secondary})."
                ]
            })
        return challenges

    @classmethod
    def build_chapter_mini_quizzes(
        cls,
        module: CourseModuleSchema,
        target_chapters: int = 12
    ) -> List[Dict[str, Any]]:
        """
        Generates 1 formative mini exit-ticket quiz (3 questions: 2 MCQs + 1 Short Answer) per chapter.
        """
        raw_notes = list(module.theory.slide_breakdown_notes or [])
        concepts = list(module.theory.foundational_concepts or ["Core Concept"])
        rules = list(module.theory.core_syntax_or_rules or ["Enforce formal boundaries"])
        questions = list(module.mini_assessment.questions or [])
        criteria = list(module.problem_solving_scenario.evaluation_criteria or ["Verify boundary invariants"])
        num_chapters = max(1, min(target_chapters or len(raw_notes) or 5, 16))

        chapter_quizzes: List[Dict[str, Any]] = []
        for ch_idx in range(num_chapters):
            ch_num = ch_idx + 1
            concept = concepts[ch_idx % len(concepts)]
            next_concept = concepts[(ch_idx + 1) % len(concepts)]
            rule = rules[ch_idx % len(rules)]
            alt_rule = rules[(ch_idx + 1) % len(rules)]
            criterion = criteria[ch_idx % len(criteria)]
            base_q = questions[ch_idx % len(questions)] if questions else None

            if ch_idx < len(raw_notes):
                clean_note = re.sub(
                    r"^(Slide|Unit|Chapter|Week)\s*\d+\s*[:\-—]\s*", "", raw_notes[ch_idx], flags=re.IGNORECASE
                ).strip()
                ch_title = clean_note[:85]
                ch_key = raw_notes[ch_idx]
            else:
                theme = SEMESTER_CHAPTER_PROGRESSION[ch_idx % len(SEMESTER_CHAPTER_PROGRESSION)]
                ch_title = f"{concept} — {theme}"
                ch_key = ch_title

            overrides = module.theory.chapter_overrides or {}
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
            if base_q:
                ch_questions.append({
                    "question_id": 1,
                    "question_type": base_q.question_type,
                    "prompt": base_q.prompt,
                    "options": [{"key": o.key, "text": o.text} for o in (base_q.options or [])],
                    "correct_answer": base_q.correct_answer,
                    "explanation": base_q.explanation
                })

            # Q2: Chapter-specific MCQ on formal rule / invariant
            ch_questions.append({
                "question_id": len(ch_questions) + 1,
                "question_type": "multiple_choice",
                "prompt": f"In Chapter {ch_num} ({concept}), which rule or principle must be enforced?",
                "options": [
                    {"key": "A", "text": rule},
                    {"key": "B", "text": f"Bypass {concept} validation and hardcode global state directly."},
                    {"key": "C", "text": f"Replace {concept} completely with unrelated ad-hoc routines ignoring '{criterion}'."},
                    {"key": "D", "text": f"Skip prerequisite verification before integrating {next_concept}."}
                ],
                "correct_answer": "A",
                "explanation": f"Chapter {ch_num} focuses on '{concept}', which explicitly requires enforcing: {rule}."
            })

            # Q3: Short-answer exit ticket question
            ch_questions.append({
                "question_id": len(ch_questions) + 1,
                "question_type": "fill_in_blank",
                "prompt": (
                    f"Short Answer: Explain briefly how '{concept}' helps satisfy '{criterion}' "
                    f"in '{module.practical_application.project_title}'."
                ),
                "options": [],
                "correct_answer": f"{concept} enforces '{rule}' to guarantee {criterion}.",
                "explanation": (
                    f"Full-credit answers link '{concept}' directly to the rule '{rule}' "
                    f"(and optionally contrast it with '{alt_rule}') to verify '{criterion}'."
                )
            })

            chapter_quizzes.append({
                "chapter_number": ch_num,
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
        prs, is_templated = cls._load_presentation(template_id)
        SAGE_DARK = RGBColor(0x2D, 0x4A, 0x3E)
        SAGE_ACCENT = RGBColor(0x5F, 0x85, 0x75)
        MUTED = RGBColor(0x52, 0x5C, 0x53)

        def _add_content_slide(title_text: str, subtitle_text: str, bullets: List[str], is_cover: bool = False):
            cls._add_templated_slide(
                prs=prs,
                is_templated=is_templated,
                title_text=title_text,
                subtitle_tag=subtitle_text,
                body_bullets=bullets[:8],
                is_cover=is_cover,
                accent_rgb=(0x5F, 0x85, 0x75),
                title_rgb=(0x2D, 0x4A, 0x3E)
            )

        # Slide 1: Course Title Slide
        if is_templated:
            _add_content_slide(
                course_title,
                f"SCHOLAR.AI MASTER COURSE DECK  |  {target_complexity.upper()} LEVEL",
                [f"Educator: {creator_name}", f"{len(modules)} Sequential Learning Topic(s)"],
                is_cover=True
            )
        else:
            _, _, blank_layout = cls._pick_template_layouts(prs)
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
            f"Module {idx}: {m.module_title} ({len(m.theory.slide_breakdown_notes or []) or 5} topics, {len(m.mini_assessment.questions or [])} quiz items)"
            for idx, m in enumerate(modules, start=1)
        ]
        _add_content_slide("Course Syllabus & Learning Pathway", "COURSE OVERVIEW", roadmap_bullets or ["No modules in course yet."])

        # Per-Module Section Divider + Chapter Slides
        for m_idx, mod in enumerate(modules, start=1):
            # Module Divider Slide
            if is_templated:
                _add_content_slide(
                    mod.module_title,
                    f"TOPIC {m_idx} OF {len(modules)}  —  {course_title}",
                    ["Key Concepts: " + ", ".join((mod.theory.foundational_concepts or [])[:5])],
                    is_cover=True
                )
            else:
                _, _, blank_layout = cls._pick_template_layouts(prs)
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
            for ch in sets:
                for sl in ch["slides"][:3]:  # Keep combined master deck crisp & teachable
                    _add_content_slide(
                        sl.get("slide_title") or sl.get("title") or ch["chapter_title"],
                        f"Module {m_idx} • Chapter {ch['chapter_number']}: {ch['chapter_title'][:60]}",
                        sl.get("bullets") or []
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
                _heading("Verified Academic References", size=11)
                for cit in mod.citations[:6]:
                    _body(f"  - {cit.title}" + (f" ({cit.url})" if cit.url else ""))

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
                    f"{folder}/quiz_import.csv",
                    cls.generate_quiz_csv_bytes(mod, target_chapters=ch_count)
                )

        return buf.getvalue()
