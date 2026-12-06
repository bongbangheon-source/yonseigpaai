import csv
import hashlib
import subprocess
import sys
from pathlib import Path

import pymupdf
from openpyxl import Workbook
from PIL import Image

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "phase00_inventory.py"


def test_inventory_reconciles_and_repeats(tmp_path):
    source = tmp_path / "source"
    files = source / "A"
    files.mkdir(parents=True)
    register = tmp_path / "register.md"
    register.write_text(
        "- A01_synthetic.csv\n- A02_synthetic.xlsx\n- A03_synthetic.pdf\n"
        "- A04_synthetic.png\n- A05_missing.csv\n",
        encoding="utf-8",
    )
    data = b"code,name\nSYN101,Synthetic\n"
    (files / "A01_synthetic.csv").write_bytes(data)
    (files / "extra.csv").write_bytes(data)
    workbook = Workbook()
    workbook.active.append(["synthetic"])
    workbook.create_sheet("synthetic revised")
    workbook.save(files / "A02_synthetic.xlsx")
    with pymupdf.open() as document:
        document.new_page(width=72, height=72)
        document.save(files / "A03_synthetic.pdf")
    Image.new("RGB", (8, 6)).save(files / "A04_synthetic.png")

    results = []
    for name in ("first.csv", "second.csv"):
        output = tmp_path / name
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--source", str(source), "--register",
             str(register), "--output", str(output)],
            check=False, capture_output=True,
        )
        assert result.returncode == 1, result.stderr.decode(errors="replace")
        assert output.exists()
        results.append(output.read_bytes())

    assert results[0] == results[1]
    with (tmp_path / "first.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = {row["relative_path"]: row for row in csv.DictReader(stream)}
    assert rows["A/A01_synthetic.csv"]["sha256"] == hashlib.sha256(data).hexdigest()
    assert rows["A/A01_synthetic.csv"]["duplicate_count"] == "2"
    assert rows["A/A02_synthetic.xlsx"]["sheet_count"] == "2"
    assert rows["A/A03_synthetic.pdf"]["page_count"] == "1"
    assert rows["A/A03_synthetic.pdf"]["extraction"] == "needs_review"
    assert rows["A/A04_synthetic.png"]["image_dimensions"] == "8x6"
    assert rows["A/A05_missing.csv"]["access"] == "missing"
    assert rows["A/extra.csv"]["match"] == "unregistered"


def test_rejects_output_inside_source(tmp_path):
    register = tmp_path / "register.md"
    register.write_text("- A01_synthetic.csv\n", encoding="utf-8")
    source = tmp_path / "source"
    source.mkdir()
    output = source / "inventory.csv"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--source", str(source), "--register",
         str(register), "--output", str(output)],
        check=False, capture_output=True,
    )
    assert result.returncode == 2
    assert b"Inventory unavailable" in result.stderr
    assert not output.exists()
