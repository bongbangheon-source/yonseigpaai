"""Use the same course eligibility verdicts in planning and registration."""

from apps.api.academic_context import progression_for
from apps.api.credit_engine import POINTS, grade_key, period
from apps.api.section_eligibility import (
    retake_status,
    section_eligibility,
    student_registration_facts,
)


def inspect_offering(row, profile, context, latest, relations):
    term = row["term"]
    completed = {code for code, (before, _, confirmed) in context.completed.items()
                 if confirmed and (before is None or period(before) < period(term))}
    facts = student_registration_facts(profile, term)
    facts["in_progress"] = context.in_progress.get(term)
    facts.update({f"grade:{code}": POINTS.get(grade_key(context.completed[code][1])) for code in completed})
    facts["is_retake"] = retake_status(
        row, profile["courses"], complete=facts["transcript_complete"] is True and not context.records_incomplete,
        relations=relations,
    )
    result = section_eligibility(row, completed=completed, year=progression_for(profile, term, latest),
                                 records_incomplete=context.records_incomplete, facts=facts)
    if result["status"] == "INELIGIBLE" and {key for key, value in result["checks"].items()
                                            if value == "NOT_SATISFIED"} == {"prerequisites"}:
        return result | {"status": "CONDITIONAL", "current_status": "INELIGIBLE"}
    return result


def offering_status(option, review):
    if not option.section_ids:
        missing = "current_portal_registration_scope" if option.evidence == "ARCHIVE_OBSERVED" else "official_term_catalogue"
        return {"status": "UNKNOWN", "term": option.course.term, "missing_sources": [missing]}
    verdicts = option.eligibility
    if not verdicts:
        return {"status": "UNKNOWN", "term": option.course.term,
                "missing_sources": ["official_section_registration_eligibility"]}
    ranking = {"ELIGIBLE": 0, "UNKNOWN": 1, "CONDITIONAL": 2}
    best = min(verdicts, key=lambda row: ranking[row["status"]])
    prerequisite_unknown = any(row["code"] == "conditional_section_prerequisite"
                               and (row.get("course"), row.get("term")) == (option.course.code, option.course.term)
                               for row in review["issues"])
    status = "CONDITIONAL" if prerequisite_unknown else best["status"]
    return best | {"status": status, "sections": [
        {"section_id": row["section_id"], "status": row["status"], "reasons": row["reasons"],
         "current_status": row.get("current_status", row["status"])} for row in verdicts
    ]}
