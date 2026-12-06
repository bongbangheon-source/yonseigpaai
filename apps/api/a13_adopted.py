"""Compile project-adopted, scope-specific A13 rules."""

import json
from decimal import Decimal
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from apps.api.credit_engine import calculate_credits
from apps.api.graduation_engine import Rule, RulePack, audit

Route = Literal["regular_single", "general_transfer", "commerce_undecided", "global_basic_education",
                "economics_primary_double", "economics_secondary_double", "degree_transfer",
                "expected_graduate_double", "minor", "advanced_major", "micro_major"]
ROUTE_FOR_MAJOR = {"single": "regular_single", "transfer": "general_transfer", "minor": "minor"}
ROUTE_TYPES = {
    "regular_single": "single", "global_basic_education": "single", "general_transfer": "transfer",
    "degree_transfer": "transfer", "minor": "minor", "advanced_major": "other", "micro_major": "other",
    "commerce_undecided": "double", "economics_primary_double": "double",
    "economics_secondary_double": "double", "expected_graduate_double": "double",
}
STATISTICS = {"MAT2013", "MAT2103", "STA2105"}
PROGRAMMING = {"ECO1003", "ECO1105"}
CALCULUS_OPTIONS = {"MAT1001", "MAT1002", "MAT1011", "MAT1012", "MAT1016", "MAT1017"}
ECONOMICS_INTRO = {"ECO1001", "ECO1002"}
CALCULUS_SOURCE = "연세대 경제학부 미분적분학 과목인정 공지 2026-06-18"
ENGLISH_SOURCE = "https://universitycollege.yonsei.ac.kr/uc/notice/student-notice.do?articleNo=12421&mode=view"
MINOR_CREDIT_NOTICE = "https://economics.yonsei.ac.kr/economics/community/under_notice.do?articleNo=198919&mode=view"
BUSINESS = {"BIZ1101", "BIZ3108", "BIZ2119"}
BUSINESS_OUTBOUND = {"ECO1103", "ECO1104"}
CROSS_CREDIT_CAP = 6
BUSINESS_COURSE_CAP = 2
MAJOR_CATEGORIES = ("전공기초", "전공필수", "전공선택")
LIBERAL_CATEGORIES = ("교양", "교양기초", "공통기초", "대학교양", "필수교양", "글쓰기", "기독교의이해",
                      "채플", "RC101", "사회참여", "자율선택")
GRADUATION_AREAS = ("문학과예술", "인간과역사", "언어와표현", "가치와윤리", "국가와사회", "지역과세계",
                    "논리와수리", "자연과우주", "생명과환경", "정보와기술")
LIBERAL_AREA_CATEGORIES = ("교양", "대학교양", "필수교양")
RC101_CODE = "UCR1007"
ALIASES = {"전기": "전공기초", "전필": "전공필수", "전선": "전공선택", "대교": "대학교양",
           "교기": "교양기초", "공기": "공통기초", "필교": "필수교양", "SE": "사회참여"}
STATISTICS_REQUIRED = ("STA2102", "STA1002", "STA2105", "STA3126", "STA3109")


class RecognitionScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    other_major: Literal["applied_statistics", "business", "other"] | None = None
    transfer_year: Literal[2, 3] | None = None
    # These are student-specific approved decisions used as evidence in the calculation.
    approved_calculus: Literal["MAT1001", "MAT1002", "MAT1011", "MAT1012", "MAT1016", "MAT1017"] | None = None
    approved_math_waiver: str | None = Field(default=None, pattern=r"^[A-Z]{3}[0-9]{4}$")
    designated_business_cross: frozenset[str] | None = Field(default=None, max_length=5)


@lru_cache(maxsize=1)
def bundle():
    return json.loads(Path(__file__).with_name("a13_rules.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def liberal_catalog():
    return json.loads(Path(__file__).with_name("a06_liberal_catalog.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def liberal_catalog_2026():
    return json.loads(Path(__file__).with_name("a07_liberal_catalog.json").read_text(encoding="utf-8"))


def recognition_status(row):
    if row.term.endswith("-3"):
        return row.term[:4] + "-1"
    if row.term.endswith("-4"):
        return row.term[:4] + "-2"
    return row.term


def recognized_courses(courses, cohort, route, scope, equivalences=()):
    credits = calculate_credits(courses, cohort, equivalences=equivalences)
    entries = {item["id"]: Decimal(item["earned"]) for item in credits["entries"]}
    passed = {row.course_code: row for row in courses if entries[row.id] > 0}
    awards = []
    for code, row in sorted(passed.items()):
        if code == "STA3126" and scope.other_major != "applied_statistics" and route != "commerce_undecided":
            if ROUTE_TYPES[route] in {"double", "minor"} and scope.other_major is None:
                awards.append({"kind": "credit_recognition", "code": code, "status": "UNVERIFIED", "credits": "0"})
            else:
                awards.append({"kind": "credit_recognition", "code": code, "status": "ADOPTED", "credits": str(row.credits)})
    paired = (route == "commerce_undecided" or route in {"economics_primary_double", "economics_secondary_double"}
              and scope.other_major == "applied_statistics")
    statistics_pair = paired and cohort >= 2025
    if statistics_pair:
        remaining = Decimal(CROSS_CREDIT_CAP)
        for code in ("STA1002", "STA2105"):
            if code in passed and recognition_status(passed[code]) >= "2021-2":
                amount = passed[code].credits
                awards.append({"kind": "cross_recognition", "code": code, "status": "ADOPTED",
                               "credits": str(amount if amount <= remaining else 0), "destination": "both_majors",
                               "applied": amount <= remaining})
                if amount <= remaining:
                    remaining -= amount
        programming = sorted(PROGRAMMING & passed.keys())
        if programming:
            known_direction = route in {"economics_primary_double", "commerce_undecided"}
            awards.append({"kind": "course_recognition", "code": programming[0],
                           "status": "ADOPTED" if known_direction else "UNVERIFIED", "credits": "0",
                           "destination": "applied_statistics", "additional_elective_credits": 3})
    business_pair = ROUTE_TYPES[route] == "double" and scope.other_major == "business"
    if route not in {"minor", "micro_major", "advanced_major"} and not statistics_pair:
        allowed = scope.designated_business_cross
        if allowed is not None and not allowed <= BUSINESS | BUSINESS_OUTBOUND:
            raise ValueError("invalid_cross_recognition_selection")
        codes = ((BUSINESS | BUSINESS_OUTBOUND) if business_pair else BUSINESS) & passed.keys()
        candidates = []
        for code in sorted(codes if allowed is None else codes & allowed):
            row = passed[code]
            if row.institution == "prior_university":
                continue
            conflicting_term = route in {"regular_single", "general_transfer", "economics_primary_double",
                                        "economics_secondary_double", "commerce_undecided", "expected_graduate_double",
                                        "degree_transfer"} and recognition_status(row) < "2021-2"
            unspecified_pair = ROUTE_TYPES[route] == "double" and scope.other_major is None
            if conflicting_term or row.institution is None or unspecified_pair or (business_pair and allowed is None):
                awards.append({"kind": "cross_recognition", "code": code, "credits": "0",
                               "status": "CONFLICT" if conflicting_term else "UNVERIFIED", "applied": False})
                continue
            candidates.append(code)
        subsets = [group for size in range(len(candidates) + 1) for group in combinations(candidates, size)
                   if sum(passed[code].credits for code in group) <= CROSS_CREDIT_CAP
                   and len(set(group) & BUSINESS) <= BUSINESS_COURSE_CAP]
        selected = max(subsets, key=lambda group: (sum(passed[code].credits for code in group), group))
        for code in candidates:
            awards.append({"kind": "cross_recognition", "code": code, "status": "ADOPTED", "applied": code in selected,
                           "credits": str(passed[code].credits if code in selected else 0),
                           "destination": "economics" if code in BUSINESS else "business"})
    return passed, awards


def nominal_category(row, categorized, editions):
    category = categorized.get(row.course_code, ALIASES.get(row.category, row.category))
    if row.course_code in categorized or row.category not in {"학필", "학선"}:
        return category, None
    edition = editions.get(int(row.term[:4]))
    catalogued = edition["courses"].get(row.course_code) if edition else None
    if not catalogued or ("title" in catalogued and (
        row.institution == "prior_university"
        or "".join((row.course_name or "").casefold().split()) != catalogued["title"]
    )):
        return category, None
    source = f"{edition['source']} {edition['year']} 대학요람 PDF {catalogued['page']}쪽"
    if "identity_page" in catalogued:
        source += f" · A06 PDF {catalogued['identity_page']}쪽 학정번호"
    return catalogued["category"], source


def economics_elective_category(category, code, categorized, approved):
    if (category in MAJOR_CATEGORIES and not code.startswith("ECO")
            and code not in categorized and code not in approved):
        return "일반선택"
    return category


def adopted_audit(courses, *, cohort, major_type, route=None, certificates=None, recognition=None, include_trace=False,
                  equivalences=()):
    route = route or ROUTE_FOR_MAJOR.get(major_type)
    recognition = recognition or RecognitionScope()
    packs = bundle()
    match = next((item for item in packs["packs"] if item["route"] == route and item["first"] <= cohort <= item["last"]), None)
    if match is None or ROUTE_TYPES.get(route) != major_type:
        return audit(None, courses, cohort=cohort, major_type=major_type)
    original_courses = {row.id: row for row in courses} if include_trace else {}
    found = []
    substitutions = {}
    additional = Decimal(0)
    source = f"A13 시트 {match['sheet']}"

    def rule(key, kind, cell, *, evidence_status="ADOPTED", **fields):
        return Rule(id=key, label=LABELS.get(key, key), kind=kind, source=f"{source} {cell}",
                    evidence_status=evidence_status, **fields)

    def unknown(key, cell, status="UNVERIFIED"):
        found.append(rule(key, "cert", cell, evidence_status=status, code=key))

    if "prior_university_excluded" in match["flags"]:
        courses = [row for row in courses if row.institution != "prior_university" and row.status != "recognized"]
    passed, awards = recognized_courses(courses, cohort, route, recognition, equivalences)
    if "standard_general" in match["flags"]:
        chapel_count = 4
        if route == "general_transfer":
            chapel_count = {2: 3, 3: 2}.get(recognition.transfer_year)
        if chapel_count is None:
            unknown("transfer_chapel", "D5:I5")
            unknown("transfer_liberal_scope", "B20:I23")
        else:
            found.append(rule("chapel", "count", "D5:I5", category="채플", target=chapel_count))
        for key, category, cell, amount in (("writing", "글쓰기", "C6:F6", 3), ("christianity", "기독교의이해", "C7:F7", 3)):
            found.append(rule(key, "category", cell, category=category, target=amount))
        if route != "general_transfer":
            for key, category, cell in (("rc", "RC101", "B20:F20"), ("se", "사회참여", "C21:F21")):
                found.append(rule(key, "category", cell, category=category, target=1))
        found.append(rule("areas", "area", "B10:I19", categories=LIBERAL_AREA_CATEGORIES, areas=GRADUATION_AREAS,
                          target=8, minimum_area_credits=3))
        found.append(rule("information_technology", "area", "C19:I19", areas=("정보와기술",),
                          categories=LIBERAL_AREA_CATEGORIES, target=1, minimum_area_credits=3))
    if "transfer_chapel" in match["flags"]:
        found.append(rule("chapel", "count", "C6:I6", category="채플", target=2))
    if "statistics_requirement" in match["flags"] or "standard_general" in match["flags"]:
        found.append(rule("statistics", "required", "통계학입문", code="STA1001"))
        if route in {"economics_secondary_double", "expected_graduate_double"}:
            alternate = next(iter(sorted(STATISTICS & passed.keys())), None)
            if "STA1001" not in passed and alternate:
                substitutions["STA1001"] = frozenset({alternate})
                additional += 3
                awards.append({"kind": "substitution", "code": alternate, "target": "STA1001", "status": "ADOPTED",
                               "additional_elective_credits": 3, "primary_liberal_credit": False})
        elif "YHL1009" in passed:
            substitutions["STA1001"] = frozenset({"YHL1009"})
            awards.append({"kind": "substitution", "code": "YHL1009", "target": "STA1001", "status": "ADOPTED"})
    if (route == "economics_secondary_double" and cohort <= 2024 and "ECO1102" in passed
            and "ECO1101" not in passed):
        substitutions["ECO1101"] = frozenset({"ECO1102"})
        awards.append({"kind": "substitution", "code": "ECO1102", "target": "ECO1101", "status": "VERIFIED",
                       "source": "A13 시트 11 G13 및 연세대 경제학부 교과목소개"})
    elif (recognition.approved_math_waiver and recognition.approved_math_waiver in passed and "ECO1101" not in passed
          and not recognition.approved_math_waiver.startswith("ECO")
          and route in {"economics_secondary_double", "expected_graduate_double", "degree_transfer"}):
        substitutions["ECO1101"] = frozenset({recognition.approved_math_waiver})
        additional += 3
        awards.append({"kind": "waiver", "code": recognition.approved_math_waiver, "target": "ECO1101",
                       "status": "ADOPTED", "additional_elective_credits": 3})
    elif route == "economics_secondary_double" and cohort <= 2024 and "ECO1101" not in passed:
        substitutions["ECO1101"] = frozenset({"ECO1102"})
    if (cohort >= 2025 and "STA1002" not in passed
            and route in {"regular_single", "general_transfer", "global_basic_education", "economics_primary_double",
                          "economics_secondary_double", "expected_graduate_double", "commerce_undecided"}):
        if recognition.approved_calculus in passed:
            substitutions["STA1002"] = frozenset({recognition.approved_calculus})
            additional += 3
            awards.append({"kind": "course_recognition", "code": recognition.approved_calculus, "target": "STA1002",
                           "credits": "0", "status": "VERIFIED", "additional_elective_credits": 3,
                           "additional_statistics_elective_credits": 3 if route == "commerce_undecided" else 0,
                           "source": CALCULUS_SOURCE})
        elif CALCULUS_OPTIONS & passed.keys():
            unknown("calculus_approval", "유의사항")
    if "minor_overlap" in match["flags"]:
        required = {code for entry in match["rules"] for code in entry.get("codes", ())}
        recognition_codes = {item["code"] for item in awards if item["status"] in {"ADOPTED", "UNVERIFIED"}}
        excluded = ECONOMICS_INTRO | {"ECO1101"} | (PROGRAMMING if cohort <= 2024 else set())
        overlap = [row for row in passed.values()
                   if row.course_code not in excluded
                   and (row.course_code in required | recognition_codes
                        or (row.course_code.startswith("ECO")
                            and ALIASES.get(row.category, row.category) in MAJOR_CATEGORIES))]
        additional += sum(row.credits for row in overlap if row.major_overlap is True)
        if any(row.major_overlap is None for row in overlap):
            unknown("minor_overlap", "A16")
    categorized = {}
    for entry in match["rules"]:
        key = entry["id"]
        src = entry["source"]
        if entry["kind"] == "minimum":
            kind, fields = {
                "major": ("category", {"categories": MAJOR_CATEGORIES}),
                "major_electives": ("category", {"category": "전공선택"}),
                "liberal": ("category", {"categories": LIBERAL_CATEGORIES}),
                "advanced": ("level", {"levels": (3, 4)}),
                "total": ("total", {}),
            }[key]
            if route == "general_transfer" and key == "liberal":
                unknown("transfer_liberal_credit", "B20:I23")
                continue
            target = Decimal(entry["target"])
            if route == "minor" and key == "major":
                target = Decimal(21)
                src = f"A13 시트 18 D9:F13 · {MINOR_CREDIT_NOTICE}"
            if key == "major_electives":
                target += additional
            if route == "general_transfer" and key == "advanced":
                target = Decimal(30)
            found.append(Rule(id=key, label=LABELS.get(key, key), kind=kind, source=src, target=target,
                              evidence_status="ADOPTED", **fields))
            continue
        codes = entry["codes"]
        group = entry.get("group")
        if group:
            for code in codes:
                if len(codes) == 1:
                    categorized[code] = "전공기초" if group == "major_foundation" else "전공필수"
            if len(codes) > 1:
                first = next((code for code in sorted(codes) if code in passed), None)
                if first:
                    categorized[first] = "전공기초"
        children = tuple(Rule(id=f"{key}_{code}", label=code, kind="required", source=src, code=code,
                              evidence_status="ADOPTED") for code in codes)
        if len(children) == 1:
            child = children[0]
            found.append(child.model_copy(update={"id": key}))
        else:
            label = "프로그래밍 택1" if set(codes) == PROGRAMMING else LABELS.get(key, key)
            found.append(Rule(id="programming" if set(codes) == PROGRAMMING else key, label=label,
                              kind="choose_n", source=src, children=children, target=entry["target"], evidence_status="ADOPTED"))
    approved_elective = {entry["code"] for entry in awards if entry["status"] == "ADOPTED"
                         and entry.get("applied", True)
                         and (entry["kind"] == "credit_recognition" or entry.get("destination") == "economics")}
    changed = []
    category_sources = {}
    catalogue = liberal_catalog()
    following = liberal_catalog_2026()
    editions = {catalogue["year"]: catalogue, following["year"]: following}
    for row in courses:
        category, origin = nominal_category(row, categorized, editions)
        if origin:
            category_sources[row.id] = origin
        if (row.course_code == RC101_CODE and row.category == "RC" and "standard_general" in match["flags"]
                and route != "general_transfer"):
            category = "RC101"
            category_sources[row.id] = "2025-2 수강편람 RC101 학정번호 안내"
        if row.course_code == "ECO1102" and substitutions.get("ECO1101") == frozenset({"ECO1102"}):
            category = categorized.get("ECO1101", category)
        if row.course_code in approved_elective:
            category = "전공선택"
        if row.course_code in (substitutions.get("STA1001", frozenset()) & STATISTICS) and category in LIBERAL_CATEGORIES:
            category = "일반선택"
        if (cohort <= 2024 and row.course_code in PROGRAMMING | {"STA1002", "STA2105"}
                or route == "minor" and row.course_code == "ECO1101"
                or row.course_code in ECONOMICS_INTRO):
            category = "일반선택"
        if row.course_code == "STA3126" and row.course_code not in approved_elective:
            category = "일반선택"
        economic_category = economics_elective_category(category, row.course_code, categorized, approved_elective)
        if economic_category != category:
            category = economic_category
            category_sources[row.id] = f"{source} · 경제학부 전공 미산입 (D45)"
        if category in MAJOR_CATEGORIES and row.course_code in {
            recognition.approved_calculus, recognition.approved_math_waiver,
        } and any(entry["code"] == row.course_code and entry["kind"] in {"course_recognition", "waiver"} for entry in awards):
            category = "일반선택"
        changed.append(row.model_copy(update={"category": category}))
    for key in ("primary_requirements_unverified", "glc_general_unverified", "base_degree_unverified"):
        if key in match["flags"]:
            unknown(key, "적용 범위")
    if route in {"economics_primary_double", "expected_graduate_double"}:
        unknown("other_degree_requirements", "전공별 독립 요건")
    if any(item["status"] == "UNVERIFIED" for item in awards):
        unknown("recognition_review", "유의사항")
    if any(item["status"] == "CONFLICT" for item in awards):
        unknown("recognition_conflict", "유의사항", "CONFLICT")
    if (route == "degree_transfer" and cohort >= 2025 and recognition.other_major == "applied_statistics"
            and any(recognition_status(passed[code]) >= "2021-2" for code in PROGRAMMING & passed.keys())):
        unknown("degree_transfer_cross_additional", "A23", "CONFLICT")
    root = rule("degree", "all", "졸업요건", children=tuple(found))
    version = f"a13-{route}-{match['first']}-{match['last']}-adopted"
    if route == "minor":
        version += "-v2"
    pack = RulePack(version, match["first"], match["last"], root, True, substitutions, route, "ADOPTED")
    result = audit(pack, changed, cohort=cohort, major_type=major_type, certificates=certificates,
                   include_trace=include_trace, equivalences=equivalences)
    result["classification_catalogue"] = {"source": catalogue["source"], "year": catalogue["year"],
                                          "sha256": catalogue["sha256"],
                                          "following_year": {key: following[key] for key in ("source", "year", "sha256")}}
    if route == "regular_single":
        foundation, required_credits = (15, 9) if cohort >= 2025 else (9, 6)
        result["credit_breakdown"]["major_foundation"].update(required=str(foundation),
                                                              source_locator=f"{source} D24:I28")
        result["credit_breakdown"]["major_required"].update(required=str(required_credits),
                                                            source_locator=f"{source} D29:I31")
    statistics_awards = [item for item in awards if item.get("destination") in {"applied_statistics", "both_majors"}
                         and item["status"] == "ADOPTED"]
    extra_statistics = sum(item.get("additional_elective_credits", 0) for item in statistics_awards) + sum(
        item.get("additional_statistics_elective_credits", 0) for item in awards)
    if "commerce_statistics" in match["flags"]:
        required = tuple(rule(code, "required", f"D{row}", code=code)
                         for code, row in zip(STATISTICS_REQUIRED, (34, 35, 36, 39, 40), strict=True))
        programming = rule("statistics_programming", "choose_n", "D37:D38", children=tuple(
            rule(f"statistics_{code}", "required", "D37:D38", code=code) for code in sorted(PROGRAMMING)))
        electives = rule("statistics_elective_credits", "category", "F41", category="응용통계 전공선택",
                         target=18 + extra_statistics)
        major = rule("statistics_major", "category", "F42", categories=("응용통계 전공선택", "응용통계 필수"), target=36)
        statistics_courses = []
        eligible_cross = {item["code"] for item in statistics_awards if item["kind"] == "cross_recognition"
                          and item.get("applied", True)}
        for row in courses:
            category = None
            if row.course_code in STATISTICS_REQUIRED:
                shared = row.course_code in {"STA1002", "STA2105"}
                if shared and row.course_code not in eligible_cross and row.course_code in passed:
                    continue
                category = "응용통계 필수"
            elif row.course_code.startswith("STA") and ALIASES.get(row.category, row.category) == "전공선택":
                category = "응용통계 전공선택"
            statistics_courses.append(row.model_copy(update={"category": category}))
        statistics = audit(RulePack(version, match["first"], match["last"],
                                    rule("statistics_degree", "all", "D34:F42",
                                         children=(*required, programming, electives, major)),
                                    True, substitutions, route, "ADOPTED"),
                           statistics_courses, cohort=cohort, major_type=major_type, include_trace=include_trace)
        if include_trace:
            statistics_trace = {row["id"]: row["rules"] for row in statistics["credit_trace"]}
            for row in result["credit_trace"]:
                row["rules"].extend(statistics_trace.get(row["id"], ()))
        result["assessment"]["children"].append(statistics["assessment"])
        if result["status"] == "met" and statistics["status"] != "met":
            result["status"] = result["assessment"]["status"] = statistics["status"]
    exclusions = [{"id": "english", "status": "VERIFIED", "source": ENGLISH_SOURCE}] if "standard_general" in match["flags"] else []
    recognition_limits = []
    if route not in {"minor", "micro_major", "advanced_major"}:
        recognition_limits.append({"id": "business_cross_recognition", "max_credits": CROSS_CREDIT_CAP,
                                   "max_inbound_courses": BUSINESS_COURSE_CAP, "inbound_codes": sorted(BUSINESS),
                                   "outbound_codes": sorted(BUSINESS_OUTBOUND), "source_locator": f"{source} 유의사항"})
    if cohort >= 2025 and route in {"commerce_undecided", "economics_primary_double", "economics_secondary_double"}:
        recognition_limits.append({"id": "statistics_cross_recognition", "max_credits": CROSS_CREDIT_CAP,
                                   "requires_other_major": "applied_statistics", "codes": ["STA1002", "STA2105"],
                                   "source_locator": f"{source} 유의사항"})
    if include_trace:
        awards_by_code = {}
        for award in awards:
            awards_by_code.setdefault(award["code"], []).append(award)
        for row in result["credit_trace"]:
            original = original_courses.pop(row["id"])
            row["original_category"] = original.category
            row["recognitions"] = awards_by_code.get(row["course_code"], [])
            if row["id"] in category_sources:
                row["category_source"] = category_sources[row["id"]]
        for row in original_courses.values():
            result["credit_trace"].append({
                "id": row.id, "course_code": row.course_code, "course_name": row.course_name, "term": row.term,
                "original_category": row.category, "normalized_category": None, "area": row.area, "earned": "0",
                "decision": "excluded_prior_university", "cohort": cohort, "rules": [], "recognitions": [],
            })
    return {**result, "source_sha256": packs["version"], "recognitions": awards, "scope_exclusions": exclusions,
            "recognition_limits": recognition_limits,
            "additional_economics_elective_credits": str(additional),
            "additional_statistics_elective_credits": extra_statistics,
            "recognized_statistics_credits": str(sum((Decimal(item["credits"]) for item in statistics_awards), Decimal(0)))}


LABELS = {
    "degree": "경제학부 채택 졸업요건", "major": "경제학 전공 학점", "major_electives": "경제학 전공선택",
    "total": "졸업 학점", "liberal": "교양 학점", "advanced": "3000·4000단위", "areas": "교양 영역",
    "information_technology": "정보와기술 필수 영역", "chapel": "채플", "statistics": "통계학입문",
    "recognition_review": "인정 조건 확인",
    "writing": "글쓰기", "christianity": "기독교의 이해", "rc": "RC101", "se": "사회참여",
    "degree_transfer_cross_additional": "학사편입 경제학·응용통계 프로그래밍 인정에 따른 추가 이수 확인",
    "statistics_degree": "응용통계학 제2전공", "statistics_major": "응용통계학 전공 학점",
    "statistics_programming": "응용통계학 프로그래밍 인정", "statistics_elective_credits": "응용통계학 전공선택",
}
