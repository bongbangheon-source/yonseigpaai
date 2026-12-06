"""Compare individual portal observations with versioned audit outputs."""

from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Metric = Literal["confirmed", "projected_increment", "shortage"]
Cause = Literal["parser", "rule", "unresolved"]
SummaryAmount = Annotated[Decimal, Field(max_digits=8, decimal_places=3)]
SummaryField = Literal["required", "confirmed", "in_progress", "recognized", "substitution_credit",
                       "cross_recognition", "portal_shortage", "remaining", "required_condition", "confirmed_condition"]


class PortalRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirement_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    metric: Metric
    value: Decimal | None = Field(ge=0, max_digits=8, decimal_places=2)
    reviewed_cause: Cause = "unresolved"


class PortalReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["synthetic", "portal_transcribed"]
    rows: list[PortalRow] = Field(min_length=1, max_length=100)


class PortalSummaryRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    area: str = Field(pattern=r"^[a-z_]{1,40}$")
    source_row: int = Field(ge=2, le=5000)
    page: int = Field(default=1, ge=1, le=30)
    table: int = Field(default=1, ge=1, le=100)
    required: SummaryAmount | None = None
    confirmed: SummaryAmount | None = None
    in_progress: SummaryAmount | None = None
    recognized: SummaryAmount | None = None
    substitution_credit: SummaryAmount | None = None
    cross_recognition: SummaryAmount | None = None
    portal_shortage: SummaryAmount | None = None
    remaining: SummaryAmount | None = None
    required_condition: bool | None = None
    confirmed_condition: bool | None = None
    parse_status: Literal["parsed", "review_required"] = "parsed"
    source_states: dict[SummaryField, Literal["value", "blank", "not_displayed", "not_applicable", "unconfirmed",
                                              "unrecognized"]] = Field(default_factory=dict, max_length=10)


class PortalTermTotal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    term: str = Field(pattern=r"^20\d{2}-[1-4]$")
    attempted: SummaryAmount | None = None
    earned: SummaryAmount | None = None
    gpa: Annotated[Decimal, Field(ge=0, le=Decimal("4.3"), max_digits=8, decimal_places=4)] | None = None


def compare_history(calculated, portal_terms):
    terms = calculated["by_term"]
    flagged = {row["term"] for row in calculated["entries"]
               if row["decision"] in {"unknown", "grade_status_conflict"} or row["decision"].endswith("unverified")}
    rows = []
    for observation in portal_terms:
        values = terms.get(observation.term, {})
        fields = {}
        for metric, key in (("attempted", "portal_accounted"), ("earned", "earned"), ("gpa", "gpa")):
            expected = getattr(observation, metric)
            got = values.get(key)
            if expected is None or got is None or observation.term in flagged:
                fields[metric] = printout_field(expected, None, reason="history_scope_unverified")
            elif metric == "gpa":
                observed = Decimal(got)
                # Compare display precision without changing the stored calculation.
                tolerance = Decimal("0.5").scaleb(expected.as_tuple().exponent)
                fields[metric] = {"state": "MATCH" if abs(observed - expected) <= tolerance else "MISMATCH",
                                  "portal": str(expected), "engine": str(observed)}
            else:
                fields[metric] = printout_field(expected, got)
        rows.append({"term": observation.term, "fields": fields})
    return rows


SUMMARY_RULES = {
    "total": "total", "major": "major", "major_electives": "major_electives", "liberal": "liberal",
    "advanced": "advanced", "liberal_areas": "areas", "writing": "writing", "christianity": "christianity",
}


def printout_field(portal, engine, *, evidence=None, reason=None):
    delta = None
    if engine is not None and portal is not None and reason is None:
        delta = Decimal(engine) - Decimal(portal)
        state = "MISMATCH" if delta else "PROVISIONAL" if evidence == "PROVISIONAL" else "MATCH"
    else:
        state = "NOT_APPLICABLE" if reason == "not_applicable" else "UNVERIFIED"
        reason = reason or ("missing_portal_value" if portal is None else "missing_comparable_rule")
    return {"state": state, "portal": None if portal is None else str(portal),
            "engine": None if engine is None or reason is not None else str(engine),
            "delta": None if delta is None else str(delta),
            "reason": "different_credit_scope_or_snapshot" if state == "MISMATCH" else reason,
            "evidence_status": evidence}


def compare_printout(audit_result, reference, *, has_pending, has_area_data=False, has_common_labels=False,
                     generation_relation="unverified"):
    indexed = index_requirements(audit_result["assessment"])
    buckets = audit_result.get("credit_breakdown", {})
    english_excluded = any(row["id"] == "english" for row in audit_result.get("scope_exclusions", ()))
    comparisons = []
    for row in reference:
        node = indexed.get(SUMMARY_RULES.get(row.area))
        evidence = node.get("evidence_status") if node else audit_result.get("rule_status")
        rule_source = node["source_locator"] if node else buckets.get(row.area, {}).get("source_locator")
        if row.area in {"english_certificate", "rc_certificate", "major_liberal_designated"}:
            reason = ("not_applicable" if row.area == "english_certificate" and english_excluded
                      and row.required_condition is False else "missing_independent_condition")
            if reason == "not_applicable":
                evidence = "VERIFIED"
            fields = {key: printout_field(getattr(row, key), None, evidence=evidence, reason=reason)
                      for key in ("required_condition", "confirmed_condition")}
        else:
            numbers = dict(buckets.get(row.area, {}))
            if row.area == "liberal_area_credits":
                areas = indexed.get("areas")
                if areas and areas["status"] != "unknown":
                    numbers["required"] = Decimal(areas["target"]) * Decimal(areas["conditions"]["minimum_area_credits"])
                    rule_source = areas["source_locator"]
            if row.area == "chapel":
                chapel = indexed.get("chapel")
                if chapel and chapel["kind"] == "count" and chapel["status"] != "unknown":
                    numbers["required"] = chapel["target"]
                    rule_source = chapel["source_locator"]
            if node and node["status"] != "unknown":
                numbers.update(required=node["target"], confirmed=node["current"], in_progress=node["in_progress"],
                               remaining=max(Decimal(0), Decimal(node["target"]) - Decimal(node["projected"])))
            fields = {}
            for key in ("required", "confirmed", "in_progress", "remaining", "recognized",
                        "substitution_credit", "cross_recognition", "portal_shortage"):
                value = getattr(row, key)
                if value is None:
                    continue
                reason = None
                if key in {"confirmed", "in_progress", "remaining"} and generation_relation == "different_print_days":
                    reason = "different_print_days"
                elif key in {"in_progress", "remaining"} and not has_pending and row.in_progress:
                    reason = "missing_pending_history"
                elif key in {"recognized", "substitution_credit", "cross_recognition"}:
                    reason = "missing_recognition_detail"
                elif key == "portal_shortage":
                    reason = "portal_shortage_definition"
                elif key != "required" and (
                    (row.area == "liberal_areas" and not has_area_data)
                    or (row.area in {"writing", "christianity"} and not has_common_labels)
                ):
                    reason = "missing_course_classification"
                fields[key] = printout_field(value, numbers.get(key), evidence=evidence, reason=reason)
        if not fields:
            fields["confirmed"] = printout_field(None, None, reason="source_row_requires_review")
        for key, field in fields.items():
            source_state = row.source_states.get(key, "value" if field["portal"] is not None else "unknown")
            field["source_state"] = source_state
            if field["state"] == "UNVERIFIED":
                field["cause_group"] = unverified_cause(row.area, key, source_state, field["reason"])
        comparisons.append({"area": row.area, "source_row": row.source_row, "page": row.page, "table": row.table,
                            "rule_source": rule_source,
                            "source_states": row.source_states, "fields": fields})
    return {"kind": "portal_printout", "rule_version": audit_result["rule_version"], "rows": comparisons}


def unverified_cause(area, key, source_state, reason):
    if source_state == "unrecognized" or area == "unmapped":
        return "A"
    if source_state == "blank":
        return "B"
    if reason == "missing_pending_history":
        return "D"
    if reason == "different_print_days":
        return "F"
    if reason in {"missing_course_classification", "missing_recognition_detail", "missing_independent_condition"}:
        return "C"
    if reason == "portal_shortage_definition" or area in {"chapel", "general_elective"}:
        return "G"
    if key == "required" and reason == "missing_comparable_rule":
        return "E"
    if reason == "missing_comparable_rule":
        return "G"
    return "H"


def index_requirements(root):
    indexed = {}
    pending = [root] if root else []
    while pending:
        node = pending.pop()
        if node["id"] in indexed:
            indexed[node["id"]] = None
        else:
            indexed[node["id"]] = node
        pending.extend(node["children"])
    return indexed


def metric_value(node, metric):
    if node is None or node["status"] == "unknown":
        return None
    try:
        if metric == "projected_increment":
            return Decimal(node["projected"]) - Decimal(node["current"])
        raw = node["current"] if metric == "confirmed" else node["gap"]
        return Decimal(raw) if raw is not None else None
    except InvalidOperation:
        return None


def compare_portal(audit_result, reference):
    indexed = index_requirements(audit_result["assessment"])
    seen = set()
    comparisons = []
    for row in reference.rows:
        key = (row.requirement_id, row.metric)
        if key in seen:
            raise ValueError("duplicate_portal_reference")
        seen.add(key)
        node = indexed.get(row.requirement_id)
        evidence = node.get("evidence_status") if node is not None else None
        observed = metric_value(node, row.metric)
        delta = observed - row.value if observed is not None and row.value is not None else None
        status = "unresolved" if delta is None else "match" if delta == 0 else "difference"
        comparisons.append({
            "requirement_id": row.requirement_id, "metric": row.metric, "status": status,
            "portal": str(row.value) if row.value is not None else None,
            "engine": str(observed) if observed is not None else None,
            "delta": str(delta) if delta is not None else None,
            "cause": row.reviewed_cause if status == "difference" else "unresolved" if delta is None else None,
            "source_locator": node["source_locator"] if node is not None else None,
            "evidence_status": evidence,
            "rule_review_required": evidence in {"PROVISIONAL", "CONFLICT", "UNVERIFIED"},
        })
    return {
        "kind": reference.kind, "rule_version": audit_result["rule_version"],
        "officially_verified": False, "rows": comparisons,
        "unresolved": sum(row["status"] == "unresolved"
                          or (row["status"] == "difference" and row["cause"] == "unresolved") for row in comparisons),
    }
