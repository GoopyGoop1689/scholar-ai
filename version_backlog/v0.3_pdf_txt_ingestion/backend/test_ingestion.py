import io
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, ArrayObject
from app.main import app
from app.api.ingestion import pipeline as ingestion_pipeline


def _build_sample_pdf_with_text(text: str) -> bytes:
    """Builds a minimal valid 1-page PDF containing an embedded text stream."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)

    # Register standard Helvetica font on the page resources
    font_dict = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    resources = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_dict})
    })
    page[NameObject("/Resources")] = resources

    # Escape parentheses in PDF text literal
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream_data = f"BT /F1 12 Tf 72 720 Td ({safe_text}) Tj ET".encode("latin-1")
    content_stream = DecodedStreamObject()
    content_stream.set_data(stream_data)
    content_ref = writer._add_object(content_stream)
    page[NameObject("/Contents")] = ArrayObject([content_ref])

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _build_blank_scanned_pdf() -> bytes:
    """Builds a 1-page blank PDF with no text layer (simulating un-OCR'd physical scan)."""
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def run_ingestion_verification():
    print("=" * 70)
    print("      SCHOLAR.AI: VERSION v0.3 PDF / TXT INGESTION VERIFICATION")
    print("=" * 70)

    client = TestClient(app)

    # 1. Test TXT Syllabus Extraction
    print("\n[1] Testing POST /api/ingest/extract with .txt syllabus file...")
    txt_content = (
        "Course Syllabus: Solar-Powered Autonomous Rover Engineering\n"
        "Module 1 covers Photovoltaic MPPT charge controllers, LiFePO4 battery management, "
        "and PWM motor driver kinematics."
    ).encode("utf-8")

    res_txt = client.post(
        "/api/ingest/extract",
        files={"file": ("solar_rover_syllabus.txt", txt_content, "text/plain")}
    )
    assert res_txt.status_code == 200, f"TXT extraction failed: {res_txt.text}"
    txt_data = res_txt.json()
    print(f"    [PASS] Extracted {txt_data['char_count']} chars from '{txt_data['filename']}' (Type: {txt_data['file_type']})")

    # 2. Test PDF Extraction
    print("\n[2] Testing POST /api/ingest/extract with .pdf lecture notes...")
    pdf_bytes = _build_sample_pdf_with_text(
        "PID Controller Tuning for Quadcopter Drone Attitude Stabilization: "
        "Proportional, Integral, and Derivative gain equations."
    )
    res_pdf = client.post(
        "/api/ingest/extract",
        files={"file": ("drone_pid_notes.pdf", pdf_bytes, "application/pdf")}
    )
    assert res_pdf.status_code == 200, f"PDF extraction failed: {res_pdf.text}"
    pdf_data = res_pdf.json()
    assert "PID Controller Tuning" in pdf_data["extracted_text"]
    print(f"    [PASS] Extracted {pdf_data['char_count']} chars across {pdf_data['page_count']} page(s) from '{pdf_data['filename']}'")
    print(f"    Preview: {pdf_data['extracted_text'][:95]}...")

    # 3. Test Out-of-Scope Multimedia File Rejection (Proposal Page 8 Boundary)
    print("\n[3] Testing Out-of-Scope Multimedia Rejection (.mp4 video upload)...")
    res_mp4 = client.post(
        "/api/ingest/extract",
        files={"file": ("lecture_recording.mp4", b"\x00\x00\x00\x18ftypmp42", "video/mp4")}
    )
    assert res_mp4.status_code == 400, "Should reject .mp4 multimedia file!"
    print(f"    [PASS] Multimedia upload rejected with 400: {res_mp4.json()['detail']}")

    # 4. Test Scanned/Empty PDF Without Text Layer Rejection (Proposal Page 8 Boundary)
    print("\n[4] Testing Blank/Un-extractable Physical Scan PDF Rejection...")
    blank_pdf = _build_blank_scanned_pdf()
    res_blank = client.post(
        "/api/ingest/extract",
        files={"file": ("scanned_textbook.pdf", blank_pdf, "application/pdf")}
    )
    assert res_blank.status_code == 400, "Should reject PDF with no extractable text!"
    print(f"    [PASS] Un-extractable PDF rejected with 400: {res_blank.json()['detail']}")

    # 5. Test End-to-End Ingestion + 4-Tier Generation (POST /api/ingest/generate)
    print("\n[5] Testing End-to-End POST /api/ingest/generate with PDF upload...")
    # Temporarily enable deterministic mock synthesis for fast unit verification
    original_mock = ingestion_pipeline.synthesizer_service.use_mock
    ingestion_pipeline.synthesizer_service.use_mock = True
    try:
        res_gen = client.post(
            "/api/ingest/generate",
            files={"file": ("drone_pid_notes.pdf", pdf_bytes, "application/pdf")},
            data={
                "topic": "PID Controller Tuning for Quadcopter Drone Stabilization",
                "target_complexity": "Intermediate",
                "additional_notes": "Focus on step-by-step PID gain tuning."
            }
        )
        assert res_gen.status_code == 200, f"Ingest+Generate failed: {res_gen.text}"
        gen_data = res_gen.json()
        assert gen_data["success"] is True
        assert gen_data["validation_passed"] is True
        print(f"    [PASS] End-to-end PDF ingestion generated validated 4-tier module: '{gen_data['module']['module_title']}'")
    finally:
        ingestion_pipeline.synthesizer_service.use_mock = original_mock

    print("\n" + "=" * 70)
    print("      ALL VERSION v0.3 INGESTION CHECKS PASSED (100%)")
    print("=" * 70)


if __name__ == "__main__":
    run_ingestion_verification()
