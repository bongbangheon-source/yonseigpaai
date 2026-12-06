"""Deterministic earned credits and GPA with auditable attempt decisions."""

from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

GRADE_SOURCE = "https://www.yonsei.ac.kr/sc/277/subview.do"
RETAKE_SOURCE = "https://www.yonsei.ac.kr/bbs/sc/61/1012667/download.do"
PORTAL_MARKS_SOURCE = "https://yonseirc.yonsei.ac.kr/uc/guidance/click-yonsei.do?articleNo=12472&attachNo=12827&mode=download"
POLICY_VERSION = "yonsei-seoul-2026-v3"
POINTS = {grade: Decimal(points) for grade, points in zip(
    ("A+", "A0", "A-", "B+", "B0", "B-", "C+", "C0", "C-", "D+", "D0", "D-", "F"),
    ("4.3", "4.0", "3.7", "3.3", "3.0", "2.7", "2.3", "2.0", "1.7", "1.3", "1.0", "0.7", "0"),
    strict=True,
)}
FINAL = {"completed", "recognized", "failed", "not_passed"}
PENDING = {"registered", "in_progress"}
ZERO = Decimal(0)
SEMESTER_ORDER = {"1": 0, "3": 1, "2": 2, "4": 3}
PASSING = (POINTS.keys() - {"F"}) | {"P", "S"}
NONPASSING = {"F", "NP", "U", "W", "I"}


class Attempt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=80)
    course_code: str = Field(pattern=r"^[A-Z]{2,8}[0-9]{3,6}$")
    term: str = Field(pattern=r"^[12][0-9]{3}-[1-4]$")
    credits: Decimal = Field(ge=0, max_digits=6, decimal_places=2)
    grade: str | None = Field(default=None, max_length=12)
    predicted_grade: str | None = Field(default=None, max_length=12)
    status: Literal["registered", "in_progress", "completed", "recognized", "failed",
                    "not_passed", "withdrawn", "replaced", "retake_excluded", "unknown"]
    retake_group: str | None = Field(default=None, max_length=80)
    attempt_no: int | None = Field(default=None, ge=1)
    # Recorded, counted retake and the documented beyond-quota F/NP/U path differ.
    retake: Literal["counted", "exception"] | None = None
    previous_grade_finalized: bool | None = None
    exclude_gpa: bool = False
    exclude_credit: bool = False
    repeatable: bool = False


class CourseEquivalence(BaseModel):
    """A trusted registrar relationship with its own retake scope."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    original: str = Field(pattern=r"^[A-Z]{2,8}[0-9]{3,6}$")
    replacement: str = Field(pattern=r"^[A-Z]{2,8}[0-9]{3,6}$")
    from_term: str = Field(pattern=r"^[12][0-9]{3}-[1-4]$")
    through_term: str | None = Field(default=None, pattern=r"^[12][0-9]{3}-[1-4]$")
    retake: bool
    status: Literal["VERIFIED", "UNVERIFIED", "CONFLICT"]
    source: str = Field(min_length=1, max_length=250)


def period(term):
    return term[:4], SEMESTER_ORDER[term[-1]]


def apply_equivalences(attempts, relations):
    matches, sources = defaultdict(set), {}
    for relation in relations:
        if relation.status != "VERIFIED" or not relation.retake or relation.original == relation.replacement:
            continue
        for row in attempts:
            if (row.course_code != relation.replacement or row.retake is None or row.attempt_no is None
                    or period(row.term) < period(relation.from_term)
                    or relation.through_term and period(row.term) > period(relation.through_term)):
                continue
            for earlier in attempts:
                if (earlier.course_code == relation.original and earlier.attempt_no == row.attempt_no - 1
                        and period(earlier.term) < period(row.term) and not earlier.repeatable and not row.repeatable):
                    matches[row.id].add(earlier.id)
                    sources.setdefault(row.id, set()).add(relation.source)
    if any(len(values) > 1 for values in matches.values()):
        return attempts, {}, True
    identity = {}
    for row in sorted(attempts, key=lambda row: (period(row.term), row.id)):
        if row.id in matches:
            predecessor, = matches[row.id]
            identity[row.id] = identity.setdefault(predecessor, f"official:{predecessor}")
    return [row.model_copy(update={"retake_group": identity[row.id]}) if row.id in identity else row for row in attempts], {
        key: " · ".join(sorted(value)) for key, value in sources.items()
    }, False


def grade_key(grade):
    if grade in {"A", "B", "C", "D"}:
        return grade + "0"
    return grade


def course_identity(row):
    return row.retake_group or (f"{row.course_code}/{row.term}" if row.repeatable else row.course_code)


def attempt_decisions(attempts, policy_applicable):
    decisions = {row.id: row.status for row in attempts}
    groups = defaultdict(list)
    for row in attempts:
        if row.status in FINAL | PENDING:
            groups[course_identity(row)].append(row)
    counted = sum(row.retake == "counted" for row in attempts if row.status in FINAL)
    for rows in groups.values():
        final = [row for row in rows if row.status in FINAL]
        pending = [row for row in rows if row.status in PENDING]
        if final or len(pending) > 1:
            for row in pending:
                decisions[row.id] = "retake_projection_unverified"
        if len(final) < 2:
            continue
        numbers = [row.attempt_no for row in final]
        if (not policy_applicable or any(number is None for number in numbers)
                or len(set(numbers)) != len(final)):
            decisions.update((row.id, "retake_unverified") for row in final)
            continue
        ordered = sorted(final, key=lambda row: row.attempt_no)
        for previous, current in pairwise(ordered):
            invalid = (period(current.term) <= period(previous.term)
                       or current.retake is None or grade_key(current.grade) == "A+"
                       or (current.retake == "counted" and counted > 6)
                       or (current.term.endswith(("-3", "-4")) and current.previous_grade_finalized is not True))
            if invalid or (current.retake == "exception" and previous.grade not in {"F", "NP", "U"}):
                decisions.update((row.id, "retake_unverified") for row in ordered)
                break
            if current.retake == "counted":
                decisions[previous.id] = "retake_excluded"
    return decisions


def calculate_credits(attempts: list[Attempt], cohort: int, *, equivalences=()):
    if any(count > 1 for count in Counter(row.id for row in attempts).values()):
        raise ValueError("duplicate_attempt_id")
    attempts, sources, conflict = apply_equivalences(attempts, equivalences)
    applicable = 2013 <= cohort <= 2026
    decisions = attempt_decisions(attempts, applicable)
    earned = active = projected = weight = points = projected_weight = projected_points = ZERO
    term_totals = defaultdict(lambda: dict.fromkeys(("listed", "portal_accounted", "earned", "gpa_credits", "points"), ZERO))
    entries = []
    warnings = {"retake_equivalence_conflict"} if conflict else set()
    if not applicable:
        warnings.add("unsupported_retake_cohort")
    for row in sorted(attempts, key=lambda value: (value.term, value.course_code, value.id)):
        decision = decisions[row.id]
        key = grade_key(row.grade)
        credit = ZERO
        term = term_totals[row.term]
        term["listed"] += row.credits
        if decision in FINAL | PENDING:
            term["portal_accounted"] += row.credits
        if row.status in PENDING:
            active += row.credits
        if decision in PENDING and not row.exclude_credit:
            estimate = grade_key(row.predicted_grade)
            if estimate is None or estimate in PASSING:
                projected += row.credits
            if estimate in POINTS and not row.exclude_gpa:
                projected_points += POINTS[estimate] * row.credits
                projected_weight += row.credits
            elif estimate not in PASSING | NONPASSING | {None}:
                warnings.add("unknown_predicted_grade")
        elif decision in FINAL:
            passing = (decision == "recognized" and key is None) or key in PASSING
            conflicting = (decision in {"failed", "not_passed"} and passing
                           or decision == "completed" and key in NONPASSING
                           or decision == "failed" and key not in {"F", None}
                           or decision == "not_passed" and key not in {"NP", "U", None})
            if conflicting:
                warnings.add("grade_status_conflict")
                decision = "grade_status_conflict"
            if passing and decision in {"completed", "recognized"} and not row.exclude_credit:
                credit = row.credits
                earned += credit
                term["earned"] += credit
            if key in POINTS and decision in FINAL - {"recognized"} and not row.exclude_gpa:
                weight += row.credits
                points += POINTS[key] * row.credits
                term["gpa_credits"] += row.credits
                term["points"] += POINTS[key] * row.credits
            elif key not in {"P", "NP", "S", "U", "W", "I", *POINTS} and decision != "recognized":
                warnings.add("unknown_final_grade")
        elif decision.endswith("unverified") or decision == "unknown":
            warnings.add(decision)
        entries.append({"id": row.id, "course_code": row.course_code, "term": row.term,
                        "raw_grade": row.grade, "status": row.status, "decision": decision,
                        "earned": str(credit), **({"equivalence_source": sources[row.id]} if row.id in sources else {})})
    with localcontext() as context:
        context.prec = 28
        final_gpa = str(points / weight) if weight else None
        combined_weight = weight + projected_weight
        projected_gpa = str((points + projected_points) / combined_weight) if projected_weight else None
        running_earned = ZERO
        by_term = {}
        for key, totals in sorted(term_totals.items(), key=lambda item: (item[0][:4], SEMESTER_ORDER[item[0][-1]])):
            running_earned += totals["earned"]
            by_term[key] = {field: str(value) for field, value in totals.items() if field != "points"}
            by_term[key]["cumulative_earned"] = str(running_earned)
            by_term[key]["gpa"] = str(totals["points"] / totals["gpa_credits"]) if totals["gpa_credits"] else None
    return {"earned": str(earned), "in_progress": str(active), "projected_earned": str(earned + projected),
            "gpa": final_gpa, "gpa_credits": str(weight), "gpa_points": str(points), "projected_gpa": projected_gpa,
            "warnings": sorted(warnings), "entries": entries, "policy_version": POLICY_VERSION,
            "by_term": by_term, "source_refs": [GRADE_SOURCE, RETAKE_SOURCE, PORTAL_MARKS_SOURCE]}
