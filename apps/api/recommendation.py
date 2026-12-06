"""Versioned course scoring with one weighted observation per review."""

import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

VERSION = "review-score-v1"
WEIGHTS = {"rating": 0.4, "grade": 0.3, "teamwork": 0.2, "assignment": 0.1}
PRIORS = {"rating": 80.0, "grade": 50.0, "teamwork": 50.0, "assignment": 50.0}
TERM = r"^(?:19|20)[0-9]{2}-[1-2]$"


class ReviewSignal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=80)
    term: str | None = Field(default=None, max_length=16)
    rating: float | None = Field(default=None, ge=1, le=5, allow_inf_nan=False)
    grade: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    teamwork: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    assignment: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)


class Signals(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    grade: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    teamwork: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    assignment: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)


class CourseSignals(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=120)
    mapping_approved: bool
    status: Literal["open", "cancelled"] = "open"
    reviews: list[ReviewSignal] = Field(default_factory=list, max_length=1000)
    aggregate: Signals | None = None
    aggregate_as_of: str | None = Field(default=None, max_length=48)
    syllabus_teamwork: bool | None = None


def ordinal(term):
    if not term or not re.fullmatch(TERM, term):
        return None
    year, semester = term.split("-")
    return 2 * int(year) + int(semester) - 1


def normalized_weights(weights=None):
    values = WEIGHTS if weights is None else weights
    if (set(values) != set(WEIGHTS)
            or any(not math.isfinite(value) or not 0 <= value <= 1_000 for value in values.values())
            or not any(values.values())):
        raise ValueError("invalid_recommendation_weights")
    total = math.fsum(values.values())
    return {name: values[name] / total for name in WEIGHTS}


def individual_rows(reviews, reference):
    unique = {}
    for review in reviews:
        if unique.setdefault(review.id, review) != review:
            raise ValueError("conflicting_review_id")
    active = []
    for review in sorted(unique.values(), key=lambda row: row.id):
        term = ordinal(review.term)
        if term is not None and term <= reference:
            active.append((reference - term, review))
    return active, len(unique)


def score_course(course, reference_term, *, weights=None, forbid_teamwork=False):
    reference = ordinal(reference_term)
    if reference is None:
        raise ValueError("invalid_reference_term")
    weights = normalized_weights(weights)
    if course.status == "cancelled":
        return {"key": course.key, "state": "section_cancelled", "score": None, "algorithm_version": VERSION}
    if not course.mapping_approved:
        return {"key": course.key, "state": "mapping_unresolved", "score": None, "algorithm_version": VERSION}
    if forbid_teamwork and course.syllabus_teamwork is not False:
        return {"key": course.key, "state": "teamwork_required" if course.syllabus_teamwork
                else "teamwork_unknown", "score": None, "algorithm_version": VERSION}
    active, supplied = individual_rows(course.reviews, reference)
    metrics = {}
    for name, prior in PRIORS.items():
        observations = [(age, getattr(row, name)) for age, row in active if getattr(row, name) is not None]
        weighted_count = math.fsum(2 ** (-age / 4) for age, value in observations)
        if observations:
            ratio = 20 if name == "rating" else 1
            weighted_sum = math.fsum(2 ** (-age / 4) * value * ratio for age, value in observations)
            adjusted = (weighted_sum + 10 * prior) / (weighted_count + 10)
            mode = "individual"
        elif course.aggregate is not None and getattr(course.aggregate, name) is not None:
            adjusted = getattr(course.aggregate, name)
            mode = "aggregate_undated_reviews"
        else:
            adjusted, mode = prior, "prior_only"
        metrics[name] = {
            "score": adjusted, "observed": mode != "prior_only", "observed_count": len(observations),
            "weighted_count": weighted_count, "latest_age": min((age for age, value in observations), default=None),
            "coverage": len(observations) / supplied if supplied else 0,
            "source_mode": mode, "observed_at": course.aggregate_as_of if mode == "aggregate_undated_reviews" else None,
        }
    available = any(metric["observed"] and weights[name] > 0 for name, metric in metrics.items())
    score = math.fsum(weights[name] * metric["score"] for name, metric in metrics.items()) if available else None
    return {"key": course.key, "state": "ranked" if available else "unobserved", "score": score,
            "metrics": metrics, "algorithm_version": VERSION, "reference_term": reference_term,
            "syllabus_teamwork": course.syllabus_teamwork}


def rank_courses(courses, reference_term, *, weights=None, forbid_teamwork=False):
    results = [score_course(course, reference_term, weights=weights, forbid_teamwork=forbid_teamwork)
               for course in courses if course.status == "open"]
    return sorted(results, key=lambda row: (row["score"] is None, -(row["score"] or 0), row["key"]))
