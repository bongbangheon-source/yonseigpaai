from openpyxl import Workbook

from scripts.import_catalog import read_catalog


def test_catalog_retains_sections_and_flags_duplicates(tmp_path):
    book = Workbook()
    sheet = book.active
    sheet.append(["Synthetic"])
    sheet.merge_cells("A1:E1")
    sheet.append(["학기", "캠퍼", "학정번호-분반-실습", "학점", "교과목명", "폐강여부", "강의시간"])
    sheet.append([None, "스"])
    sheet.append(["2026-2학기", "신촌", "SYN1001-01-00", 3, "Synthetic", None, "화5,6,목4"])
    sheet.append(["2026-2학기", "국제", "SYN1001-01-00", 3, "Synthetic", "폐강", "미정"])
    sheet.append(["2026-2학기", "신촌", "SYN1001-01-00", 3, "Synthetic"])
    path = tmp_path / "catalog.xlsx"
    book.save(path)
    book.close()

    result = read_catalog(path)
    first, second = [row["normalized"] for row in result["sections"]]
    assert (first["section_code"], first["lab_code"]) == ("01", "00")
    assert first["meetings"] == [{"day": "화", "periods": [5, 6]}, {"day": "목", "periods": [4]}]
    assert first["official_quota"] is None
    assert second["status"] == "cancelled" and second["campus"] == "international"
    assert result["issues"] == [{"row": 5, "issue": "unparsed_meeting"},
                                {"row": 6, "issue": "duplicate_section"}]
