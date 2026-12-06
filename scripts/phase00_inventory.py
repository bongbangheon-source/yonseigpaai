"""Read-only inventory. Full metadata goes to a local, ignored CSV."""

import argparse
import csv
import hashlib
import json
import logging
import os
import re
import tempfile
import warnings
from collections import Counter
from contextlib import closing
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import pymupdf
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from PIL import Image

PROJECT = Path(__file__).resolve().parents[1]
GROUPS = "ABCDEFGH"
ENTRY = re.compile(r"^- ([A-H]\d{2}_[^\r\n]+?\.(?:csv|xlsx|pdf|png))(?: \(private\))?$", re.MULTILINE)
MIME = {
    ".csv": "text/csv",
    ".pdf": "application/pdf",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".png": "image/png",
}
PHASES = {
    "A": "04,09–11", "B": "08–11", "C": "05–07", "D": "12–13,16–21",
    "E": "14,27–28", "F": "15,27", "G": "26–29", "H": "06,24,27–28",
}
FIELDS = (
    "source_id", "relative_path", "match", "access", "size_bytes", "sha256",
    "duplicate_count", "extension", "mime", "page_count", "text_pages",
    "sheet_count", "sheet_names", "image_dimensions", "csv_rows", "encoding",
    "extraction", "review_reason", "content_validation", "privacy_risk", "permission",
    "use_phases",
)


def source_root(override, config):
    value = override or os.environ.get("SOURCE_DATA_DIR")
    base = Path.cwd()
    if not value and config.is_file():
        match = re.search(r"^\s*(?:export\s+)?SOURCE_DATA_DIR\s*=([^\r\n]*)",
                          config.read_text(encoding="utf-8-sig"), re.MULTILINE)
        if match:
            value = match[1].strip().strip("\"'")
            base = config.parent
    if not value:
        raise ValueError("source_data_dir_unconfigured")
    root = (base / value).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("source_data_dir_not_directory")
    return root


def register_paths(register):
    names = ENTRY.findall(register.read_text(encoding="utf-8-sig"))
    paths = [Path(name[0], name).as_posix() for name in names]
    if not paths or len(set(paths)) != len(paths):
        raise ValueError("invalid_source_register")
    return set(paths)


def csv_rows(path):
    for encoding in ("utf-8-sig", "cp949"):
        try:
            with path.open(encoding=encoding, newline="") as stream:
                return list(csv.reader(stream, strict=True)), encoding
        except UnicodeDecodeError:
            if encoding == "cp949":
                raise


def inspect_format(path, signature, row):
    extension = row["extension"]
    if extension == ".csv":
        rows, encoding = csv_rows(path)
        if not rows or not rows[0]:
            raise ValueError("empty_csv")
        row.update(mime=MIME[extension], csv_rows=len(rows) - 1, encoding=encoding)
    elif extension == ".pdf" and signature.startswith(b"%PDF-"):
        row["mime"] = MIME[extension]
        with pymupdf.open(path) as document:
            row["page_count"] = document.page_count
            row["text_pages"] = sum(bool(page.get_text().strip()) for page in document)
        if row["text_pages"] != row["page_count"] or not row["page_count"]:
            return "needs_review", "pdf_empty_text_pages"
    elif extension == ".xlsx" and signature.startswith(b"PK\x03\x04"):
        row["mime"] = MIME[extension]
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Workbook contains no default style")
            with closing(load_workbook(path, read_only=True, data_only=True,
                                       keep_links=False)) as book:
                row.update(sheet_count=len(book.sheetnames),
                           sheet_names=json.dumps(book.sheetnames, ensure_ascii=False))
                for sheet in book.worksheets:
                    sheet.reset_dimensions()
                    for _ in sheet.values:
                        pass
    elif extension == ".png" and signature == b"\x89PNG\r\n\x1a\n":
        row["mime"] = MIME[extension]
        with Image.open(path, formats=["PNG"]) as image:
            row["image_dimensions"] = f"{image.width}x{image.height}"
            image.verify()
        return "image_only", "ocr_not_run"
    else:
        return "needs_review", "unsupported_or_signature_mismatch"
    return "parsed", ""


def inspect(root, relative, registered):
    path = root / relative
    group = relative[0] if "/" in relative else ""
    match = re.match(r"[A-H]\d{2}", path.name) if registered else None
    source_id = match[0] if match else ""
    privacy = {
        "A": "potential", "B": "restricted", "C": "potential",
        "D": "restricted_content", "E": "potential", "F": "restricted_content",
        "G": "potential", "H": "potential",
    }
    row = {
        "source_id": source_id, "relative_path": relative,
        "match": "registered" if registered else "unregistered",
        "extension": path.suffix.lower(), "access": "accessible", "extraction": "not_run",
        "content_validation": "see_data_quality_report" if registered else "unreviewed",
        "privacy_risk": ("restricted" if source_id == "G12" or group == "C" and path.suffix.lower() == ".pdf"
                         else privacy.get(group, "unknown")),
        "permission": "external_use_unverified", "use_phases": PHASES.get(group, ""),
    }
    try:
        if not path.resolve().is_relative_to(root):
            row.update(access="blocked", review_reason="outside_source_root")
            return row
        with path.open("rb") as stream:
            signature = stream.read(8)
            stream.seek(0)
            row["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
            row["size_bytes"] = os.fstat(stream.fileno()).st_size
    except FileNotFoundError:
        row.update(access="missing", review_reason="file_not_found")
        return row
    except OSError as error:
        row.update(access="blocked", review_reason=type(error).__name__)
        return row
    try:
        row["extraction"], row["review_reason"] = inspect_format(path, signature, row)
    except (OSError, ValueError, RuntimeError, KeyError, IndexError, csv.Error, BadZipFile, ParseError,
            InvalidFileException, Image.DecompressionBombError) as error:
        # Parser messages can contain document content. Record only the error class.
        row.update(extraction="needs_review", review_reason=type(error).__name__)
    return row


def reconcile(root, register):
    expected = register_paths(register)
    observed = set()
    inaccessible = set()
    for group in root.iterdir():
        if group.name in GROUPS and len(group.name) == 1:
            if not group.resolve().is_relative_to(root):
                inaccessible.add(group.name)
                continue
            def listing_failed(_error, group_name=group.name):
                inaccessible.add(group_name)

            for directory, _, files in os.walk(group, onerror=listing_failed):
                observed.update((Path(directory) / name).relative_to(root).as_posix() for name in files)
        elif group.is_file():
            observed.add(group.name)
    rows = [inspect(root, relative, relative in expected)
            for relative in sorted(expected | observed)]
    for row in rows:
        if row["access"] == "missing" and row["relative_path"][0] in inaccessible:
            row.update(access="blocked", review_reason="group_listing_failed")
    hashes = Counter(row["sha256"] for row in rows if row.get("sha256"))
    for row in rows:
        if row.get("sha256"):
            row["duplicate_count"] = hashes[row["sha256"]]
    return rows


def write_inventory(output, rows):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="",
                                     dir=output.parent, delete=False) as stream:
        pending = Path(stream.name)
        try:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
            stream.close()
            pending.replace(output)
        finally:
            stream.close()
            pending.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", help="Overrides SOURCE_DATA_DIR")
    parser.add_argument("--register", type=Path, default=PROJECT / "docs/SOURCE_REGISTER.md")
    parser.add_argument("--output", type=Path, default=PROJECT / "artifacts/private/phase00_inventory.csv")
    args = parser.parse_args()
    # The CLI emits aggregate status only, including on parser failures.
    logging.disable(logging.CRITICAL)
    try:
        root = source_root(args.source, PROJECT / ".env")
        output = args.output.resolve()
        if output.is_relative_to(root) or output == args.register.resolve() or output.suffix != ".csv":
            raise ValueError("invalid_output_location")
        if output.is_relative_to(PROJECT) and not output.is_relative_to(PROJECT / "artifacts/private"):
            raise ValueError("project_output_must_be_private")
        if output.exists() and os.path.samefile(output, args.register):
            raise ValueError("output_is_register")
        rows = reconcile(root, args.register)
        write_inventory(output, rows)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Inventory unavailable ({type(error).__name__}).\n")

    access = Counter(row["access"] for row in rows)
    extraction = Counter(row["extraction"] for row in rows)
    unregistered = sum(row["match"] == "unregistered" for row in rows)
    duplicates = {row["sha256"] for row in rows if row.get("duplicate_count", 0) > 1}
    print(f"registered={len(rows) - unregistered} unregistered={unregistered} "
          f"duplicate_groups={len(duplicates)} access={dict(access)} extraction={dict(extraction)}")
    return int(bool(unregistered or duplicates or access["missing"] or access["blocked"]
                    or extraction["needs_review"]))


if __name__ == "__main__":
    raise SystemExit(main())
