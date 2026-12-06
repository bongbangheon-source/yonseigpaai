from io import BytesIO

import pymupdf
import pytest
from openpyxl import Workbook
from PIL import Image

from apps.api.student_import_csv import ImportFileError
from apps.api.student_import_files import parse_upload

HEADER = ("term", "course_code", "course_name", "credits", "grade", "status", "student_number")
DATA = ("2026-2", "SYN1001", "Synthetic course", "0.5", "P", "completed", "9999999999")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def test_workbook_and_pdf_allowlist_review_fields():
    workbook = Workbook()
    workbook.active.append(HEADER)
    workbook.active.append(DATA)
    spreadsheet = BytesIO()
    workbook.save(spreadsheet)
    xlsx = parse_upload(spreadsheet.getvalue(), XLSX)
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((20, 40), " | ".join(HEADER), fontsize=7)
        page.insert_text((20, 60), " | ".join(DATA), fontsize=7)
        pdf = parse_upload(document.tobytes(), "application/pdf")
    assert pdf.records == xlsx.records
    assert len(pdf.records) == 1
    assert "9999999999" not in repr(pdf)
    assert pdf.file_hash != xlsx.file_hash


def test_image_goes_to_manual_review_and_invalid_content_is_rejected():
    data = BytesIO()
    Image.new("RGB", (5, 5)).save(data, format="PNG")
    image = parse_upload(data.getvalue(), "image/png")
    assert image.records == ()
    assert image.issues[0].code == "image_manual_review"
    with pytest.raises(ImportFileError, match="invalid_image"):
        parse_upload(data.getvalue(), "image/jpeg")
    with pytest.raises(ImportFileError, match="invalid_pdf"):
        parse_upload(b"%PDF-1.7\ninvalid", "application/pdf")
    with pytest.raises(ImportFileError, match="invalid_workbook"):
        parse_upload(b"broken workbook", XLSX)


def test_certification_values_are_structured_and_conflicts_require_review():
    content = (
        b"term,course_code,course_name,credits,grade,status,rc,english\n"
        b"2026-2,SYN1001,One,0.5,P,completed,true,false\n"
        b"2026-2,SYN1002,Two,0.5,P,completed,true,true"
    )
    result = parse_upload(content, "text/csv")
    assert result.certificates == (("rc", True),)
    assert result.issues[0].code == "conflicting_english_certificate"


def test_image_decoder_is_restricted_to_declared_upload_type(monkeypatch):
    data = BytesIO()
    Image.new("RGB", (5, 5)).save(data, format="JPEG")
    original = Image.open

    def limited(file, *, formats):
        assert formats == ("JPEG",)
        return original(file, formats=formats)

    monkeypatch.setattr(Image, "open", limited)
    assert parse_upload(data.getvalue(), "image/jpeg").issues[0].code == "image_manual_review"
