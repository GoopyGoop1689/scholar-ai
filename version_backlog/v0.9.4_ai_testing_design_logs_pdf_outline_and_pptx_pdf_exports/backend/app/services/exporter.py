"""
Scholar.AI — Accessible Teacher Resource Exporter Service (v0.9.4)
Generates real Microsoft PowerPoint (.pptx) slide decks and printable PDF (.pdf) lesson handouts,
study flashcards, and instructor lecture scripts from any 4-tier CourseModuleSchema.
"""
import io
import re
from typing import Optional
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from fpdf import FPDF
from app.schemas.curriculum import CourseModuleSchema


def _sanitize_pdf_text(text: Optional[str]) -> str:
    """
    Normalizes Unicode punctuation/symbols to clean ASCII/Latin-1 equivalents so FPDF built-in
    Helvetica/Courier fonts render every character cleanly without encoding errors.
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
    out = str(text)
    for k, v in replacements.items():
        out = out.replace(k, v)
    return out.encode("latin-1", errors="replace").decode("latin-1")


class LessonResourceExporter:
    """
    Builds accessible .pptx (PowerPoint) and .pdf (Adobe PDF) files for teachers and students.
    """

    @classmethod
    def generate_pptx_bytes(cls, module: CourseModuleSchema) -> bytes:
        """
        Generates a complete, multi-slide widescreen (.pptx) PowerPoint presentation deck
        covering Tier 1 Theory Slides, Tier 2 Practical Lab, Tier 3 Problem-Solving Challenge,
        Tier 4 Diagnostic Quiz, and Peer-Reviewed Citations.
        """
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        blank_layout = prs.slide_layouts[6]  # Blank layout for deterministic custom positioning

        def add_styled_slide(title_text: str, subtitle_tag: str, body_bullets: list, speaker_notes: str = ""):
            slide = prs.slides.add_slide(blank_layout)

            # Top header bar banner
            header_box = slide.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(12.1), Inches(1.2))
            tf_h = header_box.text_frame
            tf_h.word_wrap = True

            p_tag = tf_h.paragraphs[0]
            p_tag.text = subtitle_tag.upper()
            p_tag.font.size = Pt(11)
            p_tag.font.bold = True
            p_tag.font.color.rgb = RGBColor(79, 70, 229)  # Indigo accent

            p_title = tf_h.add_paragraph()
            p_title.text = title_text
            p_title.font.size = Pt(24)
            p_title.font.bold = True
            p_title.font.color.rgb = RGBColor(15, 23, 42)  # Slate dark

            # Main content box
            body_box = slide.shapes.add_textbox(Inches(0.7), Inches(1.75), Inches(11.9), Inches(5.2))
            tf_b = body_box.text_frame
            tf_b.word_wrap = True

            for idx, item in enumerate(body_bullets):
                p = tf_b.paragraphs[0] if idx == 0 else tf_b.add_paragraph()
                p.text = f"• {item}"
                p.font.size = Pt(16)
                p.font.color.rgb = RGBColor(30, 41, 59)
                p.space_after = Pt(10)

            if speaker_notes:
                notes_slide = slide.notes_slide
                notes_slide.notes_text_frame.text = speaker_notes

        # Slide 1: Course Module Cover Slide
        add_styled_slide(
            title_text=module.module_title,
            subtitle_tag=f"Scholar.AI ACM/IEEE CS2023 Curriculum • {module.target_complexity} Tier",
            body_bullets=[
                f"Theory Unit: {module.theory.title}",
                f"Foundational Concepts: {', '.join(module.theory.foundational_concepts)}",
                f"Hands-On Practical Lab: {module.practical_application.project_title}",
                f"Problem-Solving Scenario: {module.problem_solving_scenario.scenario_title}",
                f"Diagnostic Mini-Assessment: {len(module.mini_assessment.questions)} Questions Included",
            ],
            speaker_notes=module.theory.detailed_explanation
        )

        # Slide 2: Foundational Concepts & Core Syntax Rules
        add_styled_slide(
            title_text="Foundational Concepts & Formal Syntax Rules",
            subtitle_tag="Tier 1 • Theoretical Foundations",
            body_bullets=[
                f"Concept: {c}" for c in module.theory.foundational_concepts
            ] + [
                f"Rule: {r}" for r in module.theory.core_syntax_or_rules[:4]
            ],
            speaker_notes=module.theory.detailed_explanation
        )

        # Slides 3..N: Individual Slide Breakdown Notes from Tier 1
        for idx, slide_note in enumerate(module.theory.slide_breakdown_notes, start=1):
            add_styled_slide(
                title_text=f"Lecture Breakdown — Part {idx}",
                subtitle_tag=f"Tier 1 • {module.theory.title}",
                body_bullets=[
                    slide_note,
                    f"Core Context: {module.theory.detailed_explanation[:280]}..."
                ],
                speaker_notes=module.theory.detailed_explanation
            )

        # Practical Application Slide
        add_styled_slide(
            title_text=module.practical_application.project_title,
            subtitle_tag="Tier 2 • Guided Hands-On Coding Lab",
            body_bullets=[
                f"Verified Prerequisites: {', '.join(module.practical_application.prerequisites_covered)}"
            ] + [
                f"Step {st.step_number}: {st.instruction} (Expected: {st.expected_outcome})"
                for st in module.practical_application.steps[:5]
            ],
            speaker_notes=module.practical_application.complete_solution_code or ""
        )

        # Problem-Solving Scenario Slide
        add_styled_slide(
            title_text=module.problem_solving_scenario.scenario_title,
            subtitle_tag="Tier 3 • Unguided Engineering Problem-Solving Challenge",
            body_bullets=[
                f"Context: {module.problem_solving_scenario.background_context}",
                f"Challenge: {module.problem_solving_scenario.unguided_challenge}",
            ] + [
                f"Hint: {h}" for h in module.problem_solving_scenario.hints[:2]
            ] + [
                f"Evaluation Criterion: {c}" for c in module.problem_solving_scenario.evaluation_criteria[:2]
            ]
        )

        # Mini-Assessment Quiz Slide
        quiz_bullets = []
        for q in module.mini_assessment.questions[:4]:
            quiz_bullets.append(f"Q{q.question_id}: {q.prompt} -> Answer: {q.correct_answer} ({q.explanation[:110]}...)")
        add_styled_slide(
            title_text=module.mini_assessment.assessment_title,
            subtitle_tag="Tier 4 • Diagnostic Mini-Assessment & Answer Key",
            body_bullets=quiz_bullets
        )

        # Citations Slide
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
    def generate_pdf_bytes(cls, module: CourseModuleSchema, doc_type: str = "full_lesson") -> bytes:
        """
        Generates an accessible, printable PDF document (.pdf) for teachers and students.
        Supported doc_type values:
          - 'full_lesson'    : Complete 4-Tier Course Module Handout + Quiz + Citations
          - 'flashcard'      : Active-Recall Study Flashcards & Exam Prep Q&A PDF
          - 'slides'         : Printable Slide Deck Handout PDF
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
            write_heading(f"Printable Slide Deck Handout: {module.module_title}")
            for idx, note in enumerate(module.theory.slide_breakdown_notes, start=1):
                write_subheading(f"Slide {idx}")
                write_paragraph(note)
            write_subheading(f"Lab Reference Code — {module.practical_application.project_title}")
            write_code_block(module.practical_application.complete_solution_code or "")

        else:
            # Default: Complete 4-Tier Lesson Handout PDF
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
