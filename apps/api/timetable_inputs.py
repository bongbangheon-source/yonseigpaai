"""Bounded student inputs and adopted section snapshots for one academic term."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from apps.api.a13_adopted import RecognitionScope, Route
from apps.api.catalogue_routes import (
    TERM,
    CatalogueQuery,
    read_catalogue,
    section_details,
)
from apps.api.planning import Meeting, TimetableSection
from apps.api.review_evidence import ReviewWeights
from apps.api.roadmap_inputs import (
    Campus,
    Code,
    Credit,
    PersonalRoadmapRequest,
    RoadmapSelection,
    term_index,
)
from apps.api.section_eligibility import section_prerequisites
from apps.api.yonsei_timing import DAYS, exam_observations

CALENDAR = "https://www.yonsei.ac.kr/sc/272/subview.do"
SHUTTLE = "https://yonsei.ac.kr/sc/364/subview.do"
# Include the recorded formal exam window for weekly-vs-dated conflict checks.
CLASS_DATES = {"2026-1": ("2026-03-03", "2026-06-22"), "2026-2": ("2026-09-01", "2026-12-21")}
Weekday = Annotated[int, Field(ge=0, le=6)]
Clock = Annotated[int, Field(ge=0, le=1440)]
Professor = Annotated[str, StringConstraints(min_length=1, max_length=80, strip_whitespace=True)]
TimetableTerm = Annotated[str, Field(pattern=TERM)]


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: Clock
    end: Clock

    @model_validator(mode="after")
    def order(self):
        if self.start >= self.end:
            raise ValueError("invalid_window")
        return self


class BusyTime(Window):
    day: Weekday


class DraftRoadmap(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_id: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    settings: PersonalRoadmapRequest
    selection: RoadmapSelection | None = None


class PersonalTimetableRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    term: TimetableTerm
    registration_at: AwareDatetime | None = None
    registration_phase: Literal["general_mileage", "freshman_entry", "freshman_separate", "econ_priority",
                                "uic_first", "registration_change", "additional", "waitlist", "exception"] | None = None
    route: Route | None = None
    recognition: RecognitionScope | None = None
    roadmap_id: UUID | None = None
    draft_roadmap: DraftRoadmap | None = None
    required: frozenset[Code] = Field(default_factory=frozenset, max_length=24)
    preferred: frozenset[Code] = Field(default_factory=frozenset, max_length=60)
    excluded: frozenset[Code] = Field(default_factory=frozenset, max_length=60)
    retake: frozenset[Code] = Field(default_factory=frozenset, max_length=12)
    fixed_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=24)
    preferred_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=50)
    excluded_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=50)
    preferred_instructors: frozenset[Professor] = Field(default_factory=frozenset, max_length=20)
    excluded_instructors: frozenset[Professor] = Field(default_factory=frozenset, max_length=20)
    minimum: Credit = Decimal(0)
    target: Credit | None = None
    maximum: Credit | None = None
    major_target: Credit = Decimal(0)
    advanced_target: Credit = Decimal(0)
    free_days: frozenset[Weekday] = Field(default_factory=frozenset, max_length=7)
    preferred_free_days: frozenset[Weekday] = Field(default_factory=frozenset, max_length=7)
    unavailable: list[BusyTime] = Field(default_factory=list, max_length=40)
    hours: Window | None = None
    preferred_hours: Window | None = None
    lunch: Window | None = None
    lunch_required: bool = False
    max_daily_minutes: int | None = Field(default=None, ge=1, le=1440)
    max_daily_courses: int | None = Field(default=None, ge=1, le=24)
    max_attendance_days: int | None = Field(default=None, ge=1, le=7)
    minimize_attendance_days: bool = False
    minimize_idle: bool = False
    preferred_campus: Campus | None = None
    campus_only: Campus | None = None
    preferred_mode: Literal["campus", "online"] | None = None
    consecutive: Literal["neutral", "prefer", "avoid"] = "neutral"
    travel_minutes: int | None = Field(default=None, ge=1, le=240)
    building_minutes: int = Field(default=0, ge=0, le=120)
    minimum_break_minutes: int = Field(default=0, ge=0, le=180)
    allow_live: bool = True
    allow_unverified_schedule: bool = False
    allow_unknown_exams: bool = True
    allow_substitutions: bool = False
    unidentified_pending_credits: Credit | None = None
    previous_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=24)
    review_priority: bool = False
    review_weights: ReviewWeights | None = None
    teamwork_policy: Literal["any", "exclude_confirmed", "verified_none"] = "any"

    @model_validator(mode="after")
    def bounds(self):
        if self.roadmap_id and self.draft_roadmap:
            raise ValueError("multiple_roadmap_sources")
        if (self.maximum is not None and (self.minimum > self.maximum or
                                        self.target is not None and self.target > self.maximum)
                or self.target is not None and self.target < self.minimum
                or self.lunch_required and self.lunch is None):
            raise ValueError("invalid_preferences")
        return self


@dataclass(frozen=True)
class Option:
    section: TimetableSection
    row: dict
    warnings: tuple[str, ...]
    exams: tuple[dict, ...]
    prerequisites: tuple[str, ...]
    prerequisite_source: str | None
    major_units: int = 0
    audit_units: int = 0
    review_score: dict | None = None


def term_scope(page, term, *, today=None):
    latest, observed = page["latest_observed_term"], page["terms"]
    today = today or datetime.now(timezone(timedelta(hours=9))).date()
    dates = CLASS_DATES.get(term)
    if term not in observed:
        state = "awaiting_official" if not latest or term_index(term) > term_index(latest) else "unverified"
    else:
        state = "observed_partial"
    past = (date.fromisoformat(dates[1]) < today if dates else
            int(term[:4]) + int(term[-1] == "2") < today.year or
            int(term[:4]) < today.year and today.month >= 3)
    return {"term": term, "state": state, "latest_observed_term": latest,
            "observed_terms": observed, "historical_simulation": bool(past and term in observed),
            "registration_status": page.get("registration_status", "unknown"),
            "period_dates": dates, "calendar_source": CALENDAR if dates else None}


def term_catalogue(store, term):
    rows = []
    for offset in (0, 200, 400):
        page = read_catalogue(store, "sections", CatalogueQuery(term=term, history=True, limit=200, offset=offset))
        rows.extend(page["items"])
        if len(page["items"]) < 200:
            return rows, term_scope(page, term)
    raise ValueError("timetable_term_too_large")


def minute(value):
    hour, mins = (int(item) for item in value.split(":"))
    return hour * 60 + mins


def option_from_section(row):
    details = section_details(row)
    delivery = details["delivery_state"]
    warnings = []
    if delivery in {"unverified", "mixed"}:
        warnings.append("delivery_unverified")
    if details["schedule_state"] == "partially_unparsed":
        warnings.append("partial_class_time")
    if details["schedule_state"] == "unknown" and delivery != "video_free":
        warnings.append("class_time_unknown")
    if details["evening_period_source"]:
        warnings.append("evening_slot_applied_from_shared_class_grid")
    if delivery == "video_free" and details["meeting_blocks"]:
        warnings.append("video_reservation_only")
    if row.get("eligibility", {}).get("year_policy") == "unresolved":
        warnings.append("year_restriction_unverified")
    if len(row.get("rooms", [])) != 1 and delivery in {"campus", "unverified", "mixed"}:
        warnings.append("classroom_mapping_unverified")
    reference = CLASS_DATES.get(row["term"], (None, None))
    # Preserve portal reservation times when delivery mode has not been observed.
    mode = "campus" if delivery in {"unverified", "mixed"} else delivery
    room = row["rooms"][0] if len(row["rooms"]) == 1 and mode == "campus" else None
    meetings = [Meeting(day=DAYS.index(block["day"]), start=minute(block["starts_at"]),
                        end=minute(block["ends_at"]), mode=mode,
                        campus=row["campus"] if mode == "campus" else None,
                        room=room, starts_on=reference[0], ends_on=reference[1])
                for block in details["meeting_blocks"] if block["starts_at"] is not None]
    exams = exam_observations(row)
    if not exams or any(exam["end"] is None for exam in exams):
        warnings.append("exam_time_unverified")
    else:
        warnings.append("exam_location_unverified")
    meetings.extend(Meeting(day=date.fromisoformat(exam["date"]).weekday(), start=exam["start"],
                            end=exam["end"], mode="exam", date=exam["date"])
                    for exam in exams if exam["end"] is not None)
    prerequisites, basis = section_prerequisites(row)
    if basis is None:
        warnings.append("prerequisites_unverified")
    if row["lab"] != "00":
        warnings.append("lecture_lab_components_unlabelled")
    option = TimetableSection(id=row["id"], course=row["course_code"], credits=Decimal(str(row["credits"])),
                              meetings=tuple(meetings), lab=row["lab"], eligible=row["eligible_for_selection"],
                              status="cancelled" if row["status"] == "cancelled" else "open",
                              timing_known=not {"partial_class_time", "class_time_unknown"}.intersection(warnings))
    return Option(option, details, tuple(warnings), tuple(exams), prerequisites, basis)
