"""Phase 04 review candidates. Activation requires approved source evidence."""

from decimal import Decimal

from apps.api.graduation_engine import Rule, RulePack


def candidate(cohort: int) -> RulePack | None:
    if cohort not in {2023, 2024, 2025, 2026}:
        return None
    later = cohort >= 2025

    def node(key, label, kind, locator, **fields):
        return Rule(id=key, label=label, kind=kind, source=f"A13 시트 2 {locator}", **fields)

    def required(code, locator):
        return node(code, code, "required", locator, code=code)

    foundational = ("ECO1103", "ECO1104", "STA1002", "STA2105") if later else (
        "ECO1103", "ECO1104", "ECO1101"
    )
    foundational_ref = "D24:F28" if later else "G24:I26"
    major_required = ("ECO2101", "ECO2102", "ECO1101") if later else ("ECO2101", "ECO2102")
    major_ref = "D29:F31" if later else "G29:I30"
    children = [
        node("total", "졸업 학점", "total", "F36/I36", target=126),
        node("liberal", "교양 학점", "category", "F23/I23", category="교양", target=34),
        node("areas", "교양 영역", "area", "B10:I19", category="교양", target=8,
             minimum_area_credits=Decimal(3)),
        node("advanced", "3000·4000단위", "level", "A34:I34", levels=(3, 4), target=45),
        node("chapel", "채플", "count", "C5:I7", category="채플", target=4),
        node("rc", "RC 이수", "cert", "C20:I21", code="rc"),
        node("english", "영어 인증", "cert", "C8", code="english", verified=False),
        node("major_foundation", "전공기초", "all", foundational_ref,
             children=tuple(required(code, foundational_ref) for code in foundational)),
        node("major_required", "전공필수", "all", major_ref,
             children=tuple(required(code, major_ref) for code in major_required)),
        node("major_electives", "전공선택", "category", "F32" if later else "I32",
             category="전공선택", target=24 if later else 33),
    ]
    if later:
        children.append(node("programming", "프로그래밍 택1", "choose_n", "D28",
                             children=(required("ECO1003", "D28"), required("ECO1105", "D28"))))
    children.append(node("recognition", "대체·교차인정 적용 여부", "recognition", "A38", verified=False))
    start, end = (2025, 2026) if later else (2023, 2024)
    return RulePack(f"a13-economics-{start}-{end}-candidate", start, end,
                    node("degree", "경제학 단일전공 후보 요건", "all", "B5:I38", children=tuple(children)),
                    False)
