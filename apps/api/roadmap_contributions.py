"""Project independent A13 course contributions using one owned audit."""

from decimal import Decimal

from apps.api.a13_adopted import (
    BUSINESS,
    BUSINESS_OUTBOUND,
    CALCULUS_OPTIONS,
    ECONOMICS_INTRO,
    PROGRAMMING,
    ROUTE_FOR_MAJOR,
    STATISTICS,
    bundle,
    economics_elective_category,
    liberal_catalog,
    liberal_catalog_2026,
    nominal_category,
)
from apps.api.academic_context import apply_curriculum
from apps.api.graduation_engine import Rule, course_units, matches

SPECIAL_CODES = (BUSINESS | BUSINESS_OUTBOUND | CALCULUS_OPTIONS | ECONOMICS_INTRO | PROGRAMMING | STATISTICS
                 | {"ECO1101", "ECO1102", "STA1001", "STA1002", "STA2105", "STA3126", "UCR1007", "YHL1009"})


def ordinary_projection(profile, settings, basis, baseline):
    route = settings.route or ROUTE_FOR_MAJOR.get(profile["major_type"])
    if route != "regular_single" or not baseline or not baseline["assessment"]:
        return None
    cohort = profile["cohort"]
    pack = next((row for row in bundle()["packs"] if row["route"] == route and row["first"] <= cohort <= row["last"]), None)
    if not pack:
        return None
    excluded = SPECIAL_CODES | {row.course_code for row in basis}
    excluded.update(code for rule in pack["rules"] for code in rule.get("codes", ()))
    substitutions = baseline["course_substitutions"]
    excluded.update(substitutions)
    excluded.update(code for codes in substitutions.values() for code in codes)
    for relation in profile.get("equivalences", ()):
        excluded.update((relation["original"], relation["replacement"]))
    if settings.recognition:
        excluded.update((settings.recognition.approved_calculus, settings.recognition.approved_math_waiver))
    editions = {row["year"]: row for row in (liberal_catalog(), liberal_catalog_2026())}
    rules = []
    for node in baseline["assessment"]["children"]:
        conditions = node["conditions"]
        if conditions["exclusive_group"] or node["kind"] not in {"total", "category", "level", "count", "area"}:
            continue
        if node["evidence_status"] in {"UNVERIFIED", "CONFLICT"}:
            continue
        rule = Rule(id=node["id"], label=node["label"], kind=node["kind"], source=node["source_locator"], **conditions)
        balances = {area: Decimal(value) for area, value in node.get("area_balances", {}).items()}
        rules.append((rule, balances))
    if any(node["conditions"]["exclusive_group"] for node in baseline["assessment"]["children"]):
        return None

    def project(fact):
        if fact.course_code in excluded or fact.repeatable or fact.retake:
            return None
        row, = apply_curriculum([fact], profile.get("curriculum_evidence", ()))
        category, _ = nominal_category(row, {}, editions)
        category = economics_elective_category(category, row.course_code, {}, ())
        row = row.model_copy(update={"category": category})
        effects = {}
        for rule, balances in rules:
            if not matches(rule, row, substitutions):
                continue
            if rule.kind == "area" and (not row.area or balances.get(row.area, Decimal(0)) + row.credits < rule.minimum_area_credits):
                continue
            effects[rule.id] = course_units(rule, row)
        return effects, None, row.category, row.area

    return project
