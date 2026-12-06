"""Bounded personal roadmap inputs and course-level official offering evidence."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from functools import partial
from hashlib import sha256
from json import dumps
from threading import RLock
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apps.api.a13_adopted import RecognitionScope, Route
from apps.api.academic_context import curriculum_matches
from apps.api.catalogue_routes import CatalogueQuery, read_catalogue
from apps.api.course_rules import offering_pattern
from apps.api.planning import TERM, PlannedCourse
from apps.api.review_evidence import ReviewWeights
from apps.api.roadmap_timing import observed_schedule
from apps.api.section_eligibility import scoped_prerequisites, section_prerequisites
from apps.api.student_store import StoreError, StudentStore

Code = Annotated[str, Field(pattern=r"^[A-Z]{3}[0-9]{4}$")]
Term = Annotated[str, Field(pattern=TERM)]
Credit = Annotated[Decimal, Field(ge=0, le=40, decimal_places=2)]
Campus = Literal["sinchon", "international"]
SeasonTerm = Annotated[str, Field(pattern=r"^20[0-9]{2}-[34]$")]
SeasonPolicy = Literal["allow", "exclude"]
SEMESTER = {"1": 0, "3": 1, "2": 2, "4": 3}


def term_index(term):
    year, semester = term.split("-")
    return int(year) * 4 + SEMESTER[semester]


class PlannedTerm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    term: Annotated[str, Field(pattern=r"^20[0-9]{2}-[1-4]$")]
    cap: Credit | None = None
    desired: Credit | None = None
    minimum: Credit | None = None
    mode: Literal["regular", "leave", "exchange", "summer", "winter"] = "regular"

    @model_validator(mode="after")
    def applicable_term(self):
        semester = self.term[-1]
        if ((semester in {"3", "4"} and self.mode != {"3": "summer", "4": "winter"}[semester])
                or (semester in {"1", "2"} and self.mode in {"summer", "winter"})):
            raise ValueError("term_mode_mismatch")
        if self.desired is not None and self.cap is not None and self.desired > self.cap:
            raise ValueError("desired_exceeds_cap")
        if self.minimum is not None and (self.cap is not None and self.minimum > self.cap
                                         or self.minimum > 0 and self.mode in {"leave", "exchange"}):
            raise ValueError("minimum_incompatible_with_term")
        return self


class PersonalRoadmapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms: list[PlannedTerm] = Field(min_length=1, max_length=12)
    target_term: Term
    route: Route | None = None
    recognition: RecognitionScope | None = None
    required: frozenset[Code] = Field(default_factory=frozenset, max_length=24)
    preferred: frozenset[Code] = Field(default_factory=frozenset, max_length=60)
    excluded: frozenset[Code] = Field(default_factory=frozenset, max_length=60)
    preferred_terms: dict[Code, Term] = Field(default_factory=dict, max_length=60)
    fixed_terms: dict[Code, Term] = Field(default_factory=dict, max_length=24)
    excluded_weekdays: frozenset[Annotated[int, Field(ge=0, le=5)]] = Field(default_factory=frozenset)
    earliest_start: Annotated[int, Field(ge=0, le=1439)] | None = None
    latest_end: Annotated[int, Field(ge=1, le=1440)] | None = None
    light_final_term: bool = False
    early_advanced: bool = False
    interests: frozenset[Literal["finance", "theory", "econometrics", "statistics", "data", "programming",
                                  "ai", "policy", "international"]] = Field(default_factory=frozenset)
    workload: frozenset[Literal["less_teamwork", "less_homework"]] = Field(default_factory=frozenset)
    seasonal_policy: SeasonPolicy | None = None
    seasonal_overrides: dict[SeasonTerm, SeasonPolicy] = Field(default_factory=dict, max_length=12)
    minimize_changes: bool = True
    preferred_campus: Campus | None = None
    campus_only: Campus | None = None
    early_required: bool = True
    include_in_progress: bool = True
    portal_pending_total: Credit | None = None
    review_priority: bool = False
    review_weights: ReviewWeights | None = None

    def season_enrollment_allowed(self, term):
        return self.seasonal_overrides.get(term, self.seasonal_policy) != "exclude"

    @model_validator(mode="after")
    def horizon(self):
        keys = {row.term for row in self.terms}
        if len(keys) != len(self.terms) or self.target_term not in keys:
            raise ValueError("invalid_term_window")
        if (max(map(term_index, keys)) - min(map(term_index, keys)) > 24
                or not (set(self.preferred_terms.values()) | set(self.fixed_terms.values())) <= keys
                or any(term_index(term) > term_index(self.target_term) for term in keys)):
            raise ValueError("invalid_term_window")
        if (self.earliest_start is not None and self.latest_end is not None
                and self.earliest_start >= self.latest_end):
            raise ValueError("invalid_class_time_window")
        if any(not min(map(term_index, keys)) <= term_index(term) <= term_index(self.target_term)
               for term in self.seasonal_overrides):
            raise ValueError("seasonal_override_outside_term_window")
        self.required = self.required | frozenset(self.fixed_terms)
        if len(self.required) > 24:
            raise ValueError("too_many_required_courses")
        return self


class RoadmapSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[Annotated[str, Field(pattern=r"^[A-Z]{3}[0-9]{4}/20[0-9]{2}-[1-4](?:/[0-9]+)?$")]] = Field(max_length=2000)
    strategy: Literal["earliest", "balanced", "reliable"]


@dataclass(frozen=True)
class Candidate:
    course: PlannedCourse
    title: str
    evidence: str
    observed_open_terms: int
    observed_seasons: int
    campuses: tuple[str, ...]
    section_ids: tuple[str, ...] = ()
    prerequisite_source: str | None = None
    review_score: dict | None = None
    prerequisite_rules: tuple[tuple[str, str, str, str], ...] = ()
    eligibility: tuple[dict, ...] = ()
    offering_sources: tuple[dict, ...] = ()
    section_schedules: tuple[tuple[str, tuple[tuple[int, int, int], ...], bool], ...] = ()


def digest(value):
    return sha256(dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def request_document(settings):
    data = settings.model_dump(mode="json")
    if not settings.review_priority:
        data.pop("review_priority")
        data.pop("review_weights")
    for field in ("required", "preferred", "excluded", "excluded_weekdays", "interests", "workload"):
        data[field].sort()
    for field in ("fixed_terms", "excluded_weekdays", "earliest_start", "latest_end", "light_final_term",
                  "early_advanced", "interests", "workload", "seasonal_policy", "seasonal_overrides"):
        if not data[field]:
            data.pop(field)
    if settings.minimize_changes:
        data.pop("minimize_changes")
    for term in data["terms"]:
        if term["minimum"] is None:
            term.pop("minimum")
    data["terms"].sort(key=lambda row: term_index(row["term"]))
    if data["recognition"] and data["recognition"]["designated_business_cross"] is not None:
        data["recognition"]["designated_business_cross"].sort()
    return data


def complete_pages(count, fetch, key):
    if count > 10200:
        raise StoreError(503, "catalogue_scope_exceeds_limit")
    rows = []
    for offset in range(0, count, 200):
        rows.extend(fetch(offset))
    if len(rows) != count or len({key(row) for row in rows}) != count:
        raise StoreError(503, "catalogue_snapshot_changed")
    return rows


def catalogue_key(row):
    return tuple(row[field] for field in ("term", "campus", "course_code", "section", "lab"))


CATALOGUE_CACHE = {}
CATALOGUE_LOCK = RLock()


def catalogue_input(store, *, include_supplementary=True):
    if type(store) is not StudentStore:
        return load_catalogue(store, include_supplementary=include_supplementary)

    def epoch():
        return store.request("POST", "/rest/v1/rpc/yonsei_roadmap_catalogue_epoch", data={})

    key = (store.url.geturl().rstrip("/"), include_supplementary)
    with CATALOGUE_LOCK:
        generation = epoch()
        cached = CATALOGUE_CACHE.get(key)
        if cached and cached[0] == generation:
            return cached[1]
        catalogue = load_catalogue(store, include_supplementary=include_supplementary)
        if epoch() != generation:
            raise StoreError(503, "catalogue_snapshot_changed")
        CATALOGUE_CACHE[key] = (generation, catalogue)
        return catalogue


def load_catalogue(store, *, include_supplementary=True):
    def manifest():
        return store.request("POST", "/rest/v1/rpc/yonsei_roadmap_manifest", data={})

    def sources(kind, offset):
        return store.request("POST", "/rest/v1/rpc/yonsei_roadmap_evidence",
                             data={"kind": kind, "page_offset": offset})

    start = manifest()
    first_page = None

    def sections(offset):
        nonlocal first_page
        page = read_catalogue(store, "sections", CatalogueQuery(history=True, limit=200, offset=offset))
        if first_page is None:
            first_page = page
        return page["items"]

    rows = complete_pages(start["sections"], sections, catalogue_key)
    vocabulary = complete_pages(start["courses"], lambda offset: read_catalogue(
        store, "courses", CatalogueQuery(limit=200, offset=offset))["items"], lambda row: row["course_code"])
    archive = complete_pages(start["archive"], partial(sources, "archive"), catalogue_key) if include_supplementary else []
    curriculum = complete_pages(start["curriculum"], partial(sources, "curriculum"),
                                lambda row: (row["year"], row["code"])) if include_supplementary else []
    if start != manifest():
        raise StoreError(503, "catalogue_snapshot_changed")
    observed = [{key: row[key] for key in ("id", "course_code", "name", "term", "campus", "department",
                                          "credits", "category", "status", "evidence", "eligible_for_selection",
                                          "observed_at", "section", "lab")}
                | {key: row.get(key) for key in ("registration_archive", "eligibility", "target_years", "area")}
                | {"registration_rules": row.get("registration_rules", []), "class_schedule": observed_schedule(row)}
                for row in rows]
    occupied = {catalogue_key(row) for row in observed}
    observed.extend(row | {"id": str(uuid5(NAMESPACE_URL, str(catalogue_key(row))))}
                    for row in archive if catalogue_key(row) not in occupied)
    areas = {(str(row["year"]), row["code"]): row for row in curriculum}
    for row in observed:
        classification = areas.get((row["term"][:4], row["course_code"]))
        if (classification and row["category"] in {"대교", "교양", "대학교양", "필교", "필수교양", "학필", "학선"}
                and curriculum_matches(classification, row["term"], row["name"])):
            row["area"] = classification["area"]
            row["category"] = classification["category"]
            row["area_source"] = classification
    courses = {row["course_code"]: {"department": row["department"], "level": row["level"]} for row in vocabulary}
    for row in archive:
        courses.setdefault(row["course_code"], {"department": row["department"], "level": int(row["course_code"][3])})
    return {"latest": (first_page or {}).get("latest_observed_term"),
            "terms": sorted({row["term"] for row in observed}, reverse=True), "sections": observed, "courses": courses,
            "source_version": start["version"]}


def schedule_allowed(row, settings):
    if not settings.excluded_weekdays and settings.earliest_start is None and settings.latest_end is None:
        return True
    blocks, _ = row.get("class_schedule", ((), False))
    if not blocks:
        return True
    return all(day not in settings.excluded_weekdays
               and (settings.earliest_start is None or start >= settings.earliest_start)
               and (settings.latest_end is None or end <= settings.latest_end) for day, start, end in blocks)


def candidate_catalogue(catalogue, settings, terms, completed, blocked, *, check_section=None):
    grouped = defaultdict(list)
    scope_by_department = defaultdict(set)
    for row in catalogue["sections"]:
        if settings.campus_only is None or row["campus"] == settings.campus_only:
            grouped[row["course_code"]].append(row)
            scope_by_department[row["department"]].add(row["term"])
    candidates, coverage = [], {}
    known_codes = (set(catalogue["courses"]) | set(grouped)) | settings.required | settings.preferred | set(settings.preferred_terms)
    for code in sorted(known_codes):
        rows = grouped[code]
        metadata = catalogue["courses"].get(code, {})
        scope = set().union(*(scope_by_department[row["department"]] for row in rows))
        in_scope = bool(rows)
        historical = [row for row in rows if row["eligible_for_selection"]]
        open_terms = {row["term"] for row in historical}
        history = offering_pattern(open_terms, audited_terms=scope)
        evidence_by_term = {}
        for term in terms:
            actual = [row for row in rows if row["term"] == term]
            open_sections = [row for row in actual if row["eligible_for_selection"]]
            allowed_times = [row for row in open_sections if schedule_allowed(row, settings)]
            verdicts = {row["id"]: check_section(row) | {"section_id": row["id"]}
                        for row in open_sections if not row.get("is_archive")} if check_section else {}
            confirmed = [row for row in allowed_times if verdicts.get(row["id"], {}).get("status") != "INELIGIBLE"]
            season_scope = {item for item in scope if item[-1] == term[-1] and term_index(item) < term_index(term)}
            seasonal = [row for row in historical if row["term"] in season_scope]
            compatible = {row["term"] for row in seasonal}
            authoritative = [row for row in confirmed if not row.get("is_archive")]
            if authoritative:
                state, sources = "CONFIRMED", authoritative
            elif confirmed:
                state, sources = "ARCHIVE_OBSERVED", confirmed
            elif open_sections:
                state, sources = "INELIGIBLE", []
            elif actual and all(row["status"] == "cancelled" for row in actual):
                state, sources = "CANCELLED", []
            elif (actual or term in scope or term[-1] not in {"1", "2"} or catalogue["latest"] is None
                  or term_index(term) <= term_index(catalogue["latest"])):
                state, sources = "UNKNOWN", []
            elif not in_scope:
                state, sources = "OUT_OF_SCOPE", []
            elif seasonal:
                state = ("HISTORICALLY_SUPPORTED" if len(compatible) >= 2 and 2 * len(compatible) >= len(season_scope)
                         else "LIMITED_EVIDENCE")
                sources = seasonal
            else:
                state, sources = "UNKNOWN", []
            evidence_by_term[term] = {"state": state, "open_terms": len(compatible), "observed_terms": len(season_scope),
                                      "coverage": "observed" if term in scope else "outside_coverage",
                                      "observed_no_open": in_scope and term in scope and not actual,
                                      "open_sections": len(open_sections),
                                      "timing_excluded_sections": len(open_sections) - len(allowed_times),
                                      "ineligible_sections": len(open_sections) - len(confirmed),
                                      "cancelled_sections": sum(row["status"] == "cancelled" for row in actual)}
            repeatable = bool(sources and all(row["category"] == "채플" for row in sources))
            if (code in settings.excluded or code in completed | blocked and not repeatable or not sources
                    or settings.fixed_terms.get(code, term) != term):
                continue
            latest = max(item["term"] for item in sources)
            adopted = [item for item in sources if item["term"] == latest]
            if len({(Decimal(str(row["credits"])), row["category"], row.get("area")) for row in adopted}) != 1:
                evidence_by_term[term]["state"] = "UNKNOWN"
                continue
            groups = defaultdict(list)
            for row in adopted:
                key = (*section_prerequisites(row), scoped_prerequisites(row)) if authoritative else ((), None, ())
                groups[key].append(row)
            for index, ((required, basis, rules), eligible) in enumerate(groups.items()):
                first = eligible[0]
                key = f"{code}/{term}" if len(groups) == 1 else f"{code}/{term}/{index}"
                candidates.append(Candidate(
                    PlannedCourse(id=key, code=code, term=term, credits=Decimal(str(first["credits"])),
                                  category=first["category"], level=metadata.get("level") or None,
                                  area=first.get("area"), repeatable=repeatable,
                                  prerequisites=required, offered="verified" if authoritative else "projected"),
                    first["name"], state, len(compatible), len(season_scope),
                    tuple(sorted({item["campus"] for item in eligible})),
                    tuple(sorted(item["id"] for item in eligible)) if authoritative else (), basis, prerequisite_rules=rules,
                    eligibility=tuple(verdicts[item["id"]] for item in eligible if item["id"] in verdicts),
                    offering_sources=tuple(item["source"] for item in eligible if item.get("source")),
                    section_schedules=tuple((item["id"], tuple(tuple(block) for block in schedule), known)
                                            for item in eligible
                                            for schedule, known in [item.get("class_schedule", ((), False))])
                    if authoritative else (),
                ))
        counts = defaultdict(Counter)
        for row in rows:
            state = "open" if row["eligible_for_selection"] else "cancelled" if row["status"] == "cancelled" else "unknown"
            counts[row["term"]][state] += 1
        coverage[code] = {"observed": history, "term_counts": dict(counts), "offers": evidence_by_term,
                          "recent_open_term": max(open_terms, default=None),
                          "campuses": sorted({row["campus"] for row in historical})}
    return candidates, coverage
