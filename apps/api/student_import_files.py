"""Validate uploaded academic documents without preserving original bytes."""

import csv
import re
from dataclasses import replace
from hashlib import sha256
from io import BytesIO, StringIO
from zipfile import BadZipFile, ZipFile

from apps.api.student_import_csv import (
    MAX_BYTES,
    MAX_ROWS,
    ImportFileError,
    ReviewIssue,
    ReviewPreview,
    parse_student_csv,
)
from apps.api.yonsei_transcript import parse_printout

MIME_TYPES = {
    "text/csv": "csv",
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "image/png": "png",
    "image/jpeg": "jpeg",
}
MAX_IMAGE_PIXELS = 20_000_000


def tabular_preview(rows, content, kind):
    stream = StringIO()
    writer = csv.writer(stream)
    for index, row in enumerate(rows):
        if index > MAX_ROWS:
            raise ImportFileError("too_many_rows")
        writer.writerow(row)
    preview = parse_student_csv(stream.getvalue().encode("utf-8"))
    return replace(preview, file_hash=sha256(content).hexdigest(), parser_version=f"student-{kind}-v1")


def xlsx_preview(content):
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    try:
        with ZipFile(BytesIO(content)) as archive:
            files = archive.infolist()
            if len(files) > 256 or sum(file.file_size for file in files) > 25 * 1024 * 1024:
                raise ImportFileError("workbook_too_large")
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
        try:
            if len(workbook.worksheets) != 1:
                raise ImportFileError("ambiguous_workbook")
            sheet = workbook.worksheets[0]
            if (sheet.max_column or 0) > 64:
                raise ImportFileError("too_many_columns")
            return tabular_preview(xlsx_rows(sheet), content, "xlsx")
        finally:
            workbook.close()
    except ImportFileError:
        raise
    except (BadZipFile, InvalidFileException, ValueError, KeyError, OSError, SyntaxError, IndexError):
        raise ImportFileError("invalid_workbook") from None


def xlsx_rows(sheet):
    for row in sheet.iter_rows(max_col=min(sheet.max_column or 64, 64)):
        if any(cell.data_type == "f" for cell in row):
            raise ImportFileError("workbook_formula")
        yield [cell.value for cell in row]


def pdf_preview(content):
    import pymupdf

    if not content.startswith(b"%PDF-"):
        raise ImportFileError("invalid_pdf")
    try:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            if document.needs_pass or document.is_repaired or not 1 <= len(document) <= 30:
                raise ImportFileError("invalid_pdf")
            lines = [line for page in document for line in page.get_text().splitlines()]
            if not any(line.startswith("term") and "|" in line for line in lines):
                printout = parse_printout(document, content)
                if printout is not None:
                    return printout
    except (pymupdf.FileDataError, RuntimeError):
        raise ImportFileError("invalid_pdf") from None

    # Recognize explicit headings. Unknown layouts remain review-only.
    heading = re.compile(r"^term\s*\|\s*course_code\s*\|\s*course_name\s*\|\s*credits\s*\|")
    rows = [line.split("|") for line in lines if heading.match(line) or re.match(r"^\d{4}-[1-4]\s*\|", line)]
    if rows and heading.match("|".join(rows[0])):
        return tabular_preview(([value.strip() for value in row] for row in rows), content, "pdf")
    return manual_preview(content, "pdf", "unrecognized_pdf_layout")


def manual_preview(content, kind, reason):
    return ReviewPreview(sha256(content).hexdigest(), (), (ReviewIssue(0, reason),),
                         parser_version=f"student-{kind}-v1")


def parse_upload(content: bytes, content_type: str) -> ReviewPreview:
    kind = MIME_TYPES.get(content_type)
    if not kind or not 0 < len(content) <= MAX_BYTES:
        raise ImportFileError("invalid_file")
    if kind == "csv":
        return parse_student_csv(content)
    if kind == "xlsx":
        return xlsx_preview(content)
    if kind == "pdf":
        return pdf_preview(content)

    from PIL import Image

    try:
        with Image.open(BytesIO(content), formats=(kind.upper(),)) as image:
            if image.format != kind.upper() or image.width * image.height > MAX_IMAGE_PIXELS:
                raise ImportFileError("invalid_image")
            image.verify()
    except (OSError, Image.DecompressionBombError, SyntaxError):
        raise ImportFileError("invalid_image") from None
    return manual_preview(content, kind, "image_manual_review")
