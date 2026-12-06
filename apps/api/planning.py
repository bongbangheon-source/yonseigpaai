"""Bounded OR-Tools planning over explicit academic constraints."""

from collections import Counter, defaultdict
from datetime import date as CalendarDate
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TERM = r"^(?:19|20)[0-9]{2}-[12]$"
VERSION = "planning-cpsat-v1"


class TermCap(BaseModel):
    term: str = Field(pattern=TERM)
    cap: Decimal = Field(ge=0, le=40, decimal_places=2)


class PlannedCourse(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    code: str = Field(min_length=1, max_length=30)
    term: str = Field(pattern=TERM)
    credits: Decimal = Field(ge=0, le=20, decimal_places=2)
    prerequisites: tuple[str, ...] = Field(default=(), max_length=12)
    category: str | None = None
    area: str | None = Field(default=None, max_length=80)
    level: int | None = Field(default=None, ge=1, le=9)
    offered: Literal["verified", "projected", "unavailable"]
    status: Literal["open", "cancelled"] = "open"
    rule_verified: bool = True
    eligible: bool = True
    repeatable: bool = False
    preference: int = Field(default=0, ge=-100, le=100)


class ChoiceRequirement(BaseModel):
    codes: frozenset[str] = Field(min_length=1, max_length=20)
    minimum: int = Field(ge=1, le=20)


class CategoryRequirement(BaseModel):
    category: str | None = None
    levels: frozenset[int] = Field(default_factory=frozenset)
    credits: Decimal = Field(ge=0, le=200, decimal_places=2)


class RoadmapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    terms: list[TermCap] = Field(min_length=1, max_length=12)
    courses: list[PlannedCourse] = Field(max_length=160)
    completed: frozenset[str] = Field(default_factory=frozenset, max_length=250)
    required: frozenset[str] = Field(default_factory=frozenset, max_length=100)
    choices: list[ChoiceRequirement] = Field(default_factory=list, max_length=30)
    requirements: list[CategoryRequirement] = Field(default_factory=list, max_length=20)
    minimum_credits: Decimal = Field(ge=0, le=200, decimal_places=2)
    unresolved_requirements: bool = False

    @model_validator(mode="after")
    def unique_keys(self):
        if len({term.term for term in self.terms}) != len(self.terms):
            raise ValueError("duplicate_term")
        if len({course.id for course in self.courses}) != len(self.courses):
            raise ValueError("duplicate_offering")
        return self


def applies(course, rule):
    return ((rule.category is None or rule.category == course.category)
            and (not rule.levels or course.level in rule.levels))


def hundredths(value):
    return int(value * 100)


def available_for_roadmap(course):
    return course.status == "open" and course.eligible and course.rule_verified and course.offered != "unavailable"


def valid_roadmap(request, selection):
    offers = {course.id: course for course in request.courses}
    if not set(selection).issubset(offers) or len(set(selection)) != len(selection):
        return False
    courses = [offers[key] for key in selection]
    by_code = {course.code: course for course in courses}
    identities = {(course.code, course.term if course.repeatable else None) for course in courses}
    if len(identities) != len(courses) or any(course.code in request.completed and not course.repeatable
                                             for course in courses):
        return False
    caps = {row.term: row.cap for row in request.terms}
    taken = request.completed | by_code.keys()
    if (not request.required.issubset(taken)
            or any(len(group.codes & taken) < group.minimum for group in request.choices)):
        return False
    totals = defaultdict(Decimal)
    for course in courses:
        if course.term not in caps or not available_for_roadmap(course):
            return False
        if any(required not in request.completed
               and (required not in by_code or by_code[required].term >= course.term)
               for required in course.prerequisites):
            return False
        totals[course.term] += course.credits
    return (all(total <= caps[term] for term, total in totals.items())
            and sum(totals.values()) >= request.minimum_credits
            and all(sum(course.credits for course in courses if applies(course, rule)) >= rule.credits
                    for rule in request.requirements))


def solver_options(cp_model, model, *, seconds=2, seed=0):
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.max_time_in_seconds = seconds
    status = solver.solve(model)
    return solver, status


def roadmap(request):
    from ortools.sat.python import cp_model

    if request.unresolved_requirements:
        return {"status": "requirements_unresolved", "version": VERSION}
    caps = {row.term: hundredths(row.cap) for row in request.terms}
    offers = sorted((item for item in request.courses if item.term in caps and item.code not in request.completed
                    and available_for_roadmap(item)),
                    key=lambda item: (item.term, item.code, item.id))
    model = cp_model.CpModel()
    choices = {course.id: model.new_bool_var(course.id) for course in offers}
    by_code = defaultdict(list)
    for course in offers:
        by_code[course.code].append(course)
    for rows in by_code.values():
        model.add(sum(choices[row.id] for row in rows) <= 1)
    for code in sorted(request.required - request.completed):
        model.add(sum(choices[row.id] for row in by_code[code]) == 1)
    for group in request.choices:
        remaining = max(0, group.minimum - len(group.codes & request.completed))
        model.add(sum(choices[row.id] for code in sorted(group.codes) for row in by_code[code]) >= remaining)
    for term, cap in caps.items():
        model.add(sum(hundredths(row.credits) * choices[row.id] for row in offers if row.term == term) <= cap)
    model.add(sum(hundredths(row.credits) * choices[row.id] for row in offers) >= hundredths(request.minimum_credits))
    for rule in request.requirements:
        model.add(sum(hundredths(row.credits) * choices[row.id] for row in offers if applies(row, rule))
                  >= hundredths(rule.credits))
    for row in offers:
        for prerequisite in row.prerequisites:
            if prerequisite not in request.completed:
                model.add(choices[row.id] <= sum(choices[prior.id] for prior in by_code[prerequisite] if prior.term < row.term))
    # Prefer fewer courses, then verified offerings and user preference.
    model.minimize(sum((100_000 + (500 if row.offered == "projected" else 0) - row.preference) * choices[row.id]
                       for row in offers))
    solver, status = solver_options(cp_model, model)
    if status not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
        return {"status": "infeasible" if status == cp_model.INFEASIBLE else "unsolved", "version": VERSION,
                "check": "required_courses_credit_caps_and_prerequisites"}
    selected = [row.id for row in offers if solver.value(choices[row.id])]
    if not valid_roadmap(request, selected):
        raise RuntimeError("invalid_solver_result")
    return {"status": "projected" if any(item.offered == "projected" for item in offers if item.id in selected)
            else "feasible", "selections": selected, "version": VERSION, "optimal": status == cp_model.OPTIMAL}


class Meeting(BaseModel):
    day: int = Field(ge=0, le=6)
    start: int = Field(ge=0, lt=1440)
    end: int = Field(ge=1, le=1440)
    mode: Literal["campus", "live", "video_free", "video_restricted", "exam"]
    campus: str | None = None
    room: str | None = Field(default=None, max_length=160)
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    starts_on: CalendarDate | None = None
    ends_on: CalendarDate | None = None

    @model_validator(mode="after")
    def coherent(self):
        if self.start >= self.end or self.mode == "exam" and not self.date:
            raise ValueError("invalid_meeting_window")
        if self.mode == "campus" and not self.campus:
            raise ValueError("unknown_campus")
        if self.date and CalendarDate.fromisoformat(self.date).weekday() != self.day:
            raise ValueError("exam_day_mismatch")
        if self.starts_on and self.ends_on and self.starts_on > self.ends_on:
            raise ValueError("invalid_meeting_date_range")
        return self


class TimetableSection(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    course: str = Field(min_length=1, max_length=30)
    credits: Decimal = Field(ge=0, le=20, decimal_places=2)
    meetings: tuple[Meeting, ...] = Field(default=(), max_length=20)
    status: Literal["open", "cancelled"] = "open"
    lab_required: bool = False
    lab: str | None = None
    eligible: bool = True
    timing_known: bool = True
    preferred: int = Field(default=0, ge=-100, le=100)


class TimetableRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sections: list[TimetableSection] = Field(max_length=150)
    target: Decimal = Field(ge=0, le=40, decimal_places=2)
    maximum: Decimal = Field(ge=0, le=40, decimal_places=2)
    free_days: frozenset[int] = Field(default_factory=frozenset)
    required: frozenset[str] = Field(default_factory=frozenset, max_length=30)
    travel_minutes: int = Field(ge=0, le=240)

    @model_validator(mode="after")
    def achievable_bounds(self):
        if self.target > self.maximum or not self.free_days.issubset(range(7)):
            raise ValueError("invalid_timetable_bounds")
        if len({row.id for row in self.sections}) != len(self.sections):
            raise ValueError("duplicate_section")
        return self


def meeting_conflict_reason(a, b, travel, *, same_campus=0, minimum_break=0):
    if "video_free" in {a.mode, b.mode} or a.day != b.day:
        return None
    windows = [(CalendarDate.fromisoformat(item.date),) * 2 if item.date else
               (item.starts_on or CalendarDate.min, item.ends_on or CalendarDate.max) for item in (a, b)]
    start, end = max(item[0] for item in windows), min(item[1] for item in windows)
    if (end - start).days < (a.day - start.weekday()) % 7:
        return None
    early, late = sorted((a, b), key=lambda item: (item.start, item.end))
    gap = late.start - early.end
    if gap < 0:
        return "exam_overlap" if "exam" in {a.mode, b.mode} else "class_overlap"
    if gap < minimum_break and "exam" not in {a.mode, b.mode}:
        return "minimum_break"
    if early.campus and late.campus:
        if early.campus != late.campus and (travel is None or gap < travel):
            return "campus_transfer_unverified" if travel is None else "campus_transfer"
        if early.campus == late.campus and gap < same_campus and (not early.room or early.room != late.room):
            return "building_transfer"
    return None


def meeting_conflicts(a, b, travel):
    return meeting_conflict_reason(a, b, travel) is not None


def allowed_section(section, request):
    from itertools import combinations

    return (section.eligible and section.status == "open" and section.timing_known and bool(section.meetings)
            and (not section.lab_required or bool(section.lab))
            and not any(row.day in request.free_days and row.mode != "video_free" for row in section.meetings)
            and not any(meeting_conflicts(a, b, request.travel_minutes) for a, b in combinations(section.meetings, 2)))


def section_conflicts(first, second, request):
    return first.course == second.course or any(meeting_conflicts(a, b, request.travel_minutes)
                                                for a in first.meetings for b in second.meetings)


def valid_timetable(request, selected):
    from itertools import combinations

    by_id = {section.id: section for section in request.sections}
    if len(set(selected)) != len(selected) or not set(selected).issubset(by_id):
        return False
    rows = [by_id[key] for key in selected]
    credits = sum(row.credits for row in rows)
    return (request.target <= credits <= request.maximum and request.required.issubset({row.course for row in rows})
            and all(allowed_section(row, request) for row in rows)
            and not any(section_conflicts(a, b, request) for a, b in combinations(rows, 2)))


def timetable_selection_model(cp_model, offers, required, conflicts, minimum, maximum):
    model = cp_model.CpModel()
    choices = {row.id: model.new_bool_var(row.id) for row in offers}
    credits = sum(hundredths(row.credits) * choices[row.id] for row in offers)
    model.add(credits >= hundredths(minimum))
    model.add(credits <= hundredths(maximum))
    by_code = defaultdict(list)
    for row in offers:
        by_code[row.course].append(choices[row.id])
    for options in by_code.values():
        model.add_at_most_one(options)
    for code in sorted(required):
        model.add(sum(choices[row.id] for row in offers if row.course == code) == 1)
    for first, second in conflicts:
        model.add(choices[first] + choices[second] <= 1)
    return model, choices, credits


def timetable(request):
    from itertools import combinations

    from ortools.sat.python import cp_model

    offers = sorted((row for row in request.sections if allowed_section(row, request)), key=lambda row: row.id)
    count = Counter(course.course for course in offers)
    conflicts = []
    for a, b in combinations(offers, 2):
        if section_conflicts(a, b, request):
            conflicts.append((a.id, b.id))
    model, choices, _ = timetable_selection_model(cp_model, offers, request.required, conflicts,
                                                   request.target, request.maximum)
    model.maximize(sum(row.preferred * choices[row.id] for row in offers))
    solver, status = solver_options(cp_model, model)
    if status not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
        return {"status": "infeasible" if status == cp_model.INFEASIBLE else "unsolved",
                "version": VERSION, "missing_required": sorted(request.required - count.keys())}
    selected = [row.id for row in offers if solver.value(choices[row.id])]
    if not valid_timetable(request, selected):
        raise RuntimeError("invalid_solver_result")
    return {"status": "feasible", "sections": selected, "version": VERSION, "optimal": status == cp_model.OPTIMAL}
