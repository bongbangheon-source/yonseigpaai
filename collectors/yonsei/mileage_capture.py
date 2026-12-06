"""Validate and save official catalogue mileage aggregates."""

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from tempfile import mkdtemp

from collectors.yonsei.catalogue_capture import CAMPUS_LABELS, REGULAR_TERMS

TERM = "2025-2"
CAMPUS = "sinchon"
SECTION = "ECO1101-01-00"
PATH_PREFIX = "/sch/sles/SlessyCtr/"
TERM_PATH = PATH_PREFIX + "findMlgSyySmtDivCdList.do"
SUMMARY_PATH = PATH_PREFIX + "findMlgAppcsResltList.do"
RANK_PATH = PATH_PREFIX + "findMlgRankResltList.do"
SOURCE = "yonsei_public_mileage_summary"
IDENTITY = {"sysinstDivCd": "H1", "subjtnb": "ECO1101", "corseDvclsNo": "01", "prctsCorseDvclsNo": "00"}
SAMPLE = {"term": TERM, "campus": CAMPUS, "section": SECTION}
SECTION_PATTERN = r"[A-Z]{3}[0-9]{4}-[0-9]{2}-[0-9]{2}"
TERMS_DATASET_FIELDS = {"code", "fullNm", "syy", "smtDivCd"}
QUOTA_COLUMNS = {
    "atnlcPercpCnt": "total_quota",
    "mjrprPercpCnt": "major_quota",
    **{f"sy{year}PercpCnt": f"year_{year}_quota" for year in range(1, 7)},
}
MILEAGE_COLUMNS = {
    "usePosblMaxMlgVal": "per_course_cap",
    "cnt": "applicants",
    "minMlg": "application_min",
    "maxMlg": "application_max",
    "avgMlg": "application_mean",
}
SUMMARY_FIELDS = {
    *IDENTITY, *QUOTA_COLUMNS, *MILEAGE_COLUMNS, "syy", "smtDivCd", "subjtnbNo", "subjtNm", "subjtEngNm",
    "subjtSbtlNm", "subjtSbtlEngNm", "estblDeprtCd", "estblDeprtNm", "subsrtDivNm", "subsrtDivCdCm", "cdt",
    "oldCdt", "rcognHrs", "lctreHcnt", "prctsHcnt", "persLrnHcnt", "usubjtnb", "cgprfNm", "cgprfEngNm",
    "lctreTimeNm", "lctreTimeEngNm", "lecrmNm", "lecrmEngNm", "onppsPrttnAmt", "experPrctsAmt",
    "cmptPrctsAmt", "subjtUnitVal", "medcHyLisup", "syllaUnregTrgetDivCd", "lessnSessnDivCd",
    "gradeEvlMthdDivCd", "rmvlcYn", "rmvlcYnNm", "timtbDplctPermKindCd", "srclnLctreYn", "srclnLctreYnNm",
    "srclnLctreLangDivCd", "tmtcYn", "coprtEstblYn", "orgSysinstDivCd", "cgprfNndsYn", "atntnMattrDesc",
    "chngPosblYn", "regYn", "syllaLangDivCd", "campsDivCd", "campsDivNm", "excstPosblYn",
}


def term_key(row):
    return f'{row.get("syy")}-{str(row.get("smtDivCd")).removesuffix("0")}'


def valid_scope(scope):
    return (isinstance(scope, dict) and scope.keys() == SAMPLE.keys()
            and scope["term"] in REGULAR_TERMS and scope["campus"] in CAMPUS_LABELS
            and isinstance(scope["section"], str) and re.fullmatch(SECTION_PATTERN, scope["section"]) is not None)


def identity(scope):
    if not valid_scope(scope):
        raise ValueError("unexpected_mileage_scope")
    course, section, lab = scope["section"].split("-")
    return dict(zip(IDENTITY, ("H1", course, section, lab), strict=True))


def public_mileage_form(rows, *, summary, scope=SAMPLE):
    if len(rows) != 1:
        return False
    row = rows[0]
    if row.keys() != IDENTITY.keys() | {"syy", "smtDivCd", "syySmtDivCd"}:
        return False
    if any(row[key] != value for key, value in identity(scope).items()):
        return False
    if summary:
        code = scope["term"].replace("-", "")
        return term_key(row) == scope["term"] and row["syySmtDivCd"] in ("", code, code + "0")
    return row["syy"] == row["smtDivCd"] == row["syySmtDivCd"] == ""


def public_rows(document, *, summary):
    dataset = "dsSles251" if summary else "dsSyySmtDivCd"
    fields = SUMMARY_FIELDS if summary else TERMS_DATASET_FIELDS
    rows = document.get(dataset) if isinstance(document, dict) else None
    if (not isinstance(rows, list) or "dsSles440" in document
            or any(not isinstance(row, dict) or not row.keys() <= fields for row in rows)):
        raise ValueError("unexpected_public_mileage_dataset")
    return rows


def normalize_summary(rows, scope=SAMPLE):
    if len(rows) != 1:
        raise ValueError("unexpected_mileage_summary_count")
    row = rows[0]
    label = CAMPUS_LABELS[scope["campus"]]
    if (term_key(row) != scope["term"] or row.get("campsDivNm") not in {label, label + "캠퍼스"}
            or any(row.get(key) != val for key, val in identity(scope).items())):
        raise ValueError("unexpected_mileage_summary_identity")
    values = {}
    for column, field in (QUOTA_COLUMNS | MILEAGE_COLUMNS).items():
        value = row.get(column)
        if isinstance(value, str):
            value = value.strip()
            if not value:
                value = None
            elif re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,6})?", value):
                value = float(value) if "." in value else int(value)
            elif field == "major_quota":
                # The popup can supply display text for an unreported quota.
                value = None
        values[field] = value
    validate_summary_values(values)
    return values


def validate_summary_values(values):
    if not isinstance(values, dict) or values.keys() != set(QUOTA_COLUMNS.values()) | set(MILEAGE_COLUMNS.values()):
        raise ValueError("unexpected_mileage_summary_fields")
    for key, value in values.items():
        if value is None:
            continue
        if type(value) not in {int, float} or not 0 <= value <= 1_000_000:
            raise ValueError(f"unexpected_mileage_summary_value:{key}")
        if key != "application_mean" and int(value) != value:
            raise ValueError("unexpected_fractional_mileage_summary")


def save_summary(body, rows, *, source_url, root, scope=SAMPLE):
    values = normalize_summary(rows, scope)
    if all(value is None for value in values.values()):
        return None
    root = Path(root)
    directory = Path(mkdtemp(prefix="yonsei-mileage-", dir=root))
    capture = {
        "source": SOURCE,
        "source_url": source_url,
        "source_sha256": hashlib.sha256(body).hexdigest(),
        "observed_at": datetime.now(UTC).isoformat(),
        "scope": scope,
        "normalized": values,
    }
    path = directory / "mileage.json"
    path.write_text(json.dumps(capture, ensure_ascii=False), encoding="utf-8")
    return {"file": f"{directory.name}/{path.name}", "rows": 1}
