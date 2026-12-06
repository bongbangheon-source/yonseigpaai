"""Evaluate scoped official rules against facts from an owned student snapshot."""

from collections import defaultdict
from decimal import Decimal
from operator import eq, ge, le

from apps.api.academic_context import official_predecessors
from apps.api.credit_engine import period
from apps.api.registration_policy import registration_window

DIMENSIONS = ("year", "major", "other", "prerequisites")
COMPARISONS = {"eq": eq, "gte": ge, "lte": le, "in": lambda value, target: value in target,
               "has": lambda value, target: target in value}


def year_restriction(row, year):
    policy = row.get("eligibility") or {}
    allowed = row.get("target_years") or []
    if policy.get("year_policy") == "unrestricted":
        return "SATISFIED"
    if policy.get("year_policy") == "restricted" and allowed and year is not None:
        return "SATISFIED" if year in allowed else "NOT_SATISFIED"
    return "UNKNOWN"


def evaluate(condition, facts):
    """Return a three-valued truth and only the inputs that could change it."""
    if type(condition) is bool:
        return condition, set()
    if not isinstance(condition, dict):
        return None, {"unresolved_condition"}
    for name, decisive in (("all", False), ("any", True)):
        if name in condition:
            parts = condition[name]
            if not isinstance(parts, list) or not parts:
                return None, {"unresolved_condition"}
            results = [evaluate(part, facts) for part in parts]
            if any(value is decisive for value, _ in results):
                return decisive, set()
            missing = set().union(*(missing for _, missing in results))
            return (None if missing else not decisive), missing
    if "not" in condition:
        result, missing = evaluate(condition["not"], facts)
        return (None if result is None else not result), missing
    field = condition.get("fact")
    operations = COMPARISONS.keys() & condition.keys()
    if not isinstance(field, str) or len(operations) != 1:
        return None, {"unresolved_condition"}
    operation, = operations
    value = facts.get(field)
    if value is None:
        return None, {field}
    try:
        result = COMPARISONS[operation](value, condition[operation])
        if not result and field in facts.get("_partial", ()):
            return None, {field}
        return result, set()
    except TypeError:
        return None, {field}


def rules_for(row, phase):
    return [rule for rule in row.get("registration_rules", ())
            if rule.get("phase") in {None, phase}]


def scoped_prerequisites(row):
    """Keep the full condition, evidence and conflict state for each section."""
    from json import dumps

    groups = defaultdict(list)
    for rule in rules_for(row, None):
        if rule["dimension"] == "prerequisites" and rule["strength"] in {"required", "recommended"}:
            groups[rule["key"]].append(rule)
    result = []
    for key, versions in sorted(groups.items()):
        rule = versions[0]
        strength = "required" if any(item["strength"] == "required" for item in versions) else "recommended"
        condition = rule.get("condition") if len(versions) == 1 and rule["state"] == "verified" else None
        sources = " · ".join(sorted({item["source"]["locator"] for item in versions}))
        result.append((key, strength, dumps(condition, sort_keys=True), sources))
    return tuple(result)


def section_prerequisites(row):
    """Return only unconditional, mandatory course-code edges usable by the roadmap."""
    groups = defaultdict(list)
    for rule in rules_for(row, None):
        if rule["dimension"] == "prerequisites":
            groups[rule["key"]].append(rule)
    codes, locators = set(), set()
    for versions in groups.values():
        if len(versions) != 1:
            continue
        rule = versions[0]
        condition = rule.get("condition")
        if (rule["state"] == "verified" and rule["strength"] == "required" and isinstance(condition, dict)
                and condition.get("fact") == "completed" and isinstance(condition.get("has"), str)):
            codes.add(condition["has"])
            locators.add(rule["source"]["locator"])
    return tuple(sorted(codes)), " · ".join(sorted(locators)) or None


def student_registration_facts(profile, term=None):
    academic = profile.get("academic_profile") or {}
    majors = defaultdict(set)
    for item in academic.get("student_majors") or ():
        department = (item.get("departments") or {}).get("code")
        if department and item.get("status") in {"confirmed", "verified"}:
            majors[item["major_role"]].add(department)
    primary = majors["primary"] | majors["first"]
    registration = academic.get("registration_facts") or {}
    term_facts = registration if term and registration.get("term") == term else {}
    return {**{key: term_facts.get(key) for key in ("over_term", "return_status", "return_approved",
                                                    "academic_status", "enrolled_terms", "transcript_complete",
                                                    "return_requested", "return_approved_on")},"primary_major": next(iter(primary)) if len(primary) == 1 else None,
            "secondary_majors": sorted(majors["secondary"] | majors["second"]) or None,
            "minors": sorted(majors["minor"]) or None,
            "admission_year": profile.get("cohort"),
            "admission_semester": academic.get("admission_semester"),
            "admission_type": academic.get("admission_type")}


def retake_status(row, attempts, *, complete=False, relations=()):
    """Course identity is independent of the grade-based right to repeat."""
    completed_states = {"completed", "failed", "retake_excluded", "replaced"}
    uncertain = False
    offering_term = row.get("term")
    originals = official_predecessors(row["course_code"], offering_term, relations) if relations and offering_term else ()
    for item in attempts:
        if (item["course_code"] in originals and item["status"] in completed_states and item.get("term")
                and period(item["term"]) < period(offering_term)):
            return True
        if item["course_code"] != row.get("course_code") or item["status"] in {"withdrawn", "recognized"}:
            continue
        name, official_name = item.get("course_name"), row.get("name")
        same_name = bool(name and official_name) and "".join(name.split()) == "".join(official_name.split())
        if item["status"] in completed_states and same_name and Decimal(str(item["credits"])) == Decimal(str(row["credits"])):
            return True
        uncertain = True
    return False if complete and not uncertain else None


def section_eligibility(row, *, phase=None, registration_required=False, registration_at=None, **inputs):
    course = _scope_eligibility(row, phase=None, **inputs)
    scoped = _scope_eligibility(row, phase=phase, **inputs) if phase else course
    terms = (row.get("eligibility") or {}).get("verified_registration_phases") or ()
    phase_covered = phase in terms or DIMENSIONS == tuple(
        dimension for dimension in DIMENSIONS if any(
            rule["dimension"] == dimension and rule.get("covers") and rule.get("state") == "verified"
            and rule.get("strength") == "required" and rule.get("phase") == phase
            for rule in row.get("registration_rules", ()) if phase
        )
    )
    phase_status = scoped["status"] if phase and (scoped["status"] != "ELIGIBLE" or phase_covered) else "UNKNOWN"
    status = phase_status if (phase or registration_required) and scoped["status"] != "INELIGIBLE" else scoped["status"]
    window = registration_window(row, phase, registration_at, inputs.get("year"), inputs.get("facts") or {})
    if "econ-priority-uic" in scoped["reasons"] and row.get("registration_archive"):
        evidence = {"id": "C01", "locator": "공식 편람 기타유의사항", "sha256": row["registration_archive"]["sha256"]}
        scoped["official_evidence"].append(evidence)
    return {**scoped, "status": status, "course_eligibility": course["status"], "phase_eligibility": phase_status,
            "eligibility_scope": "registration_phase" if phase or registration_required else "course",
            "registration_window_status": window,
            "unresolved_phase_conditions": (["registration_phase"] if registration_required and not phase else
                                           ["official_phase_coverage"] if phase and not phase_covered else [])}


def _scope_eligibility(row, *, completed, year=None, prerequisites=(), prerequisite_source=None,
                        records_incomplete=False, phase=None, facts=None):
    policy = row.get("eligibility") or {}
    checks = {dimension: "UNKNOWN" for dimension in DIMENSIONS}
    checks["year"] = year_restriction(row, year)
    for dimension in ("major", "other"):
        if policy.get(f"{dimension}_policy") == "unrestricted" and not (dimension == "other" and policy.get("uic")):
            checks[dimension] = "SATISFIED"
    reasons = ["cancelled"] if row.get("status") == "cancelled" else []
    if checks["year"] == "NOT_SATISFIED":
        reasons.append("year_restriction")
    missing_inputs, sources = set(), []
    if checks["year"] == "UNKNOWN" and policy.get("year_policy") == "restricted" and row.get("target_years"):
        missing_inputs.add("progression_year_for_term")
    if prerequisite_source:
        sources.append(prerequisite_source)
        if set(prerequisites) <= completed:
            checks["prerequisites"] = "SATISFIED"
        elif records_incomplete:
            missing_inputs.add("confirmed_prerequisite_completion")
        else:
            checks["prerequisites"] = "NOT_SATISFIED"
            reasons.append("prerequisite_missing")

    uic = policy.get("uic")
    archive = row.get("registration_archive") or {}
    archived_uic = archive.get("uic") or ()
    uic_first = True if "UIC First" in (uic or ()) or "UIC First" in archived_uic and not uic else None
    known = {**(facts or {}), "completed": completed, "year": year,
             "_partial": ("completed",) if records_incomplete else (),
             "level": int(row["course_code"][-4]) if (row.get("course_code") or "")[-4:-3].isdigit() else None,
             "uic_first": uic_first}
    groups = defaultdict(list)
    for rule in rules_for(row, phase):
        groups[rule["key"]].append(rule)
    evidence, recommendations, unresolved = [], [], set()
    coverage, failed_dimensions, pending_dimensions = set(), set(), set()
    for key, versions in groups.items():
        rule = versions[0]
        dimension = rule["dimension"]
        if len(versions) != 1 or rule["state"] != "verified":
            unresolved.add(key)
            pending_dimensions.add(dimension)
            continue
        if rule["source"] not in evidence:
            evidence.append(rule["source"])
        if rule["strength"] == "recommended":
            recommendations.append(key)
            continue
        if rule["strength"] != "required":
            continue
        satisfied, missing = evaluate(rule["condition"], known)
        if satisfied is False:
            failed_dimensions.add(dimension)
            reasons.append(rule.get("failure") or key)
        elif satisfied is None:
            unresolved.add(key)
            pending_dimensions.add(dimension)
            missing_inputs.update(missing)
        elif rule.get("covers"):
            coverage.add(dimension)
    for dimension in coverage.difference(pending_dimensions):
        if checks[dimension] == "UNKNOWN":
            checks[dimension] = "SATISFIED"
    for dimension in pending_dimensions:
        if checks[dimension] == "SATISFIED":
            checks[dimension] = "UNKNOWN"
    for dimension in failed_dimensions:
        checks[dimension] = "NOT_SATISFIED"

    missing_sources = []
    if checks["year"] == "UNKNOWN" and not (policy.get("year_policy") == "restricted" and row.get("target_years")):
        missing_sources.append("official_year_restriction")
    if checks["prerequisites"] == "UNKNOWN" and not prerequisite_source:
        missing_sources.append("official_section_prerequisites")
    if any(checks[dimension] == "UNKNOWN" for dimension in ("major", "other")):
        missing_sources.append("official_major_and_other_restrictions")
    status = ("INELIGIBLE" if reasons else "ELIGIBLE" if row.get("eligible_for_selection") and
              all(value == "SATISFIED" for value in checks.values()) and not missing_inputs else "UNKNOWN")
    return {"status": status, "term": row.get("term"), "phase": phase, "checks": checks,
            "reasons": sorted(set(reasons)), "prerequisites": list(prerequisites), "sources": sources,
            "missing_inputs": sorted(missing_inputs), "missing_sources": missing_sources,
            "applicable_rule_ids": sorted(groups), "unresolved_conditions": sorted(unresolved),
            "official_evidence": evidence, "recommended_conditions": sorted(recommendations)}
