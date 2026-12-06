"""Score reviewed numeric evidence without reading or exposing review text."""

from datetime import date
from math import fsum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apps.api.recommendation import WEIGHTS, normalized_weights, ordinal

VERSION = "review-evidence-v2"
HALF_LIFE = 4
PRIOR_STRENGTH = 10
METRICS = tuple(WEIGHTS)
PRESETS = {
    "balanced": dict(zip(METRICS, (40, 30, 20, 10), strict=True)),
    "rating": dict(zip(METRICS, (70, 10, 10, 10), strict=True)),
    "grade": dict(zip(METRICS, (20, 60, 10, 10), strict=True)),
    "teamwork": dict(zip(METRICS, (20, 10, 60, 10), strict=True)),
    "assignment": dict(zip(METRICS, (20, 10, 10, 60), strict=True)),
}
MetricName = Literal["rating", "grade", "teamwork", "assignment"]
Scope = Literal["course", "instructor", "section"]
Weight = Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)]
Number = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
Count = Annotated[int, Field(ge=1, le=1_000_000)]
Term = Annotated[str, Field(pattern=r"^(?:19|20)[0-9]{2}-[12]$")]
Course = Annotated[str, Field(pattern=r"^[A-Z]{3}[0-9]{4}$")]


class ReviewWeights(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: Weight = 40
    grade: Weight = 30
    teamwork: Weight = 20
    assignment: Weight = 10

    @model_validator(mode="after")
    def nonzero(self):
        normalized_weights(self.model_dump())
        return self


class Bucket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    term: Annotated[str, Field(pattern=r"^(?:19|20)[0-9]{2}-[1-4]$")]
    count: Count
    mean: Number


class MetricEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Raw uses only numeric values. Structured counts may be unknown even when the share is known.
    scale: Literal["stars_1_5", "archive_rate_20_100", "three_percent", "normalized_0_100"]
    raw: Annotated[list[Number], Field(min_length=1, max_length=5)] | None = None
    count: Count | None = None
    original_count: Count | None = None
    aggregate: Number | None = None
    buckets: Annotated[list[Bucket], Field(max_length=120)] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_observation(self):
        if (self.aggregate is None) == (not self.buckets):
            raise ValueError("expected_one_metric_observation_mode")
        if len({row.term for row in self.buckets}) != len(self.buckets):
            raise ValueError("duplicate_review_term_bucket")
        if self.scale == "three_percent" and (
            self.raw is None or self.aggregate is None or abs(distribution(self.raw) - self.aggregate) > 0.00001
        ):
            raise ValueError("invalid_review_distribution")
        if self.scale == "stars_1_5" and (
            self.raw is None or len(self.raw) != 1 or self.aggregate is None
            or abs(rating_score(self.raw[0]) - self.aggregate) > 0.00001
        ):
            raise ValueError("invalid_review_star_rating")
        return self


def rating_score(rating):
    if not 1 <= rating <= 5:
        raise ValueError("invalid_review_star_rating")
    return 20 * rating


def distribution(parts):
    if len(parts) != 3 or any(not 0 <= val <= 100 for val in parts) or not 99 <= fsum(parts) <= 101:
        raise ValueError("invalid_review_distribution")
    return (100 * parts[0] + 50 * parts[1]) / fsum(parts)


def academic_ordinal(term):
    if term[-1:] in {"3", "4"}:
        # Summer follows spring. Winter follows autumn. Both sit midway between regular terms.
        regular = f"{term[:-1]}{'1' if term[-1] == '3' else '2'}"
        return ordinal(regular) + 0.5
    return ordinal(term)


def term_cutoff(term):
    return date(int(term[:4]) + int(term[-1] == "2"), 2 if term[-1] == "2" else 8,
                28 if term[-1] == "2" else 31)


def summarize_metric(evidence, reference, *, prior=None, strength=PRIOR_STRENGTH, half_life=HALF_LIFE):
    rows = [(row, academic_ordinal(row.term)) for row in evidence.buckets]
    eligible = [(row, timing) for row, timing in rows if timing <= reference]
    usable = [(row, timing, 1.0 if half_life is None else 2 ** ((timing - reference) / half_life))
              for row, timing in eligible]
    if not usable and evidence.aggregate is None:
        return None
    count = sum(row.count for row, _, _ in usable) if usable else evidence.count
    weighted = fsum(row.count * weight for row, _, weight in usable) if usable else None
    mean = fsum(row.mean * row.count * weight for row, _, weight in usable) / weighted if usable else evidence.aggregate
    mass = weighted if usable else count
    shrink = strength if prior is not None and mass else 0
    adjusted = (mean * mass + prior * shrink) / (mass + shrink) if shrink else mean
    ess = weighted ** 2 / fsum(row.count * weight ** 2 for row, _, weight in usable) if usable else None
    ordered = sorted(eligible, key=lambda pair: pair[1])
    original = evidence.original_count if len(rows) == len(eligible) else None
    return {"state": "DERIVED" if usable or evidence.scale == "three_percent" else "OBSERVED",
            "raw": evidence.raw if len(rows) == len(eligible) else None, "scale": evidence.scale,
            "mean": mean, "score": adjusted, "sample_count": count, "original_count": original,
            "weighted_count": weighted, "ess": ess, "prior": prior if shrink else None, "prior_strength": shrink,
            "first_term": ordered[0][0].term if ordered else None, "latest_term": ordered[-1][0].term if ordered else None,
            "latest_age": reference - ordered[-1][1] if ordered else None, "term_count": len(ordered),
            "recency_applied": bool(usable and half_life is not None)}


def score_evidence(metrics, term, weights=None, *, scope="course", priors=None, availability="available",
                   strength=PRIOR_STRENGTH, half_life=HALF_LIFE):
    weights = normalized_weights(weights)
    reference = ordinal(term)
    if reference is None:
        raise ValueError("invalid_reference_term")
    priors = priors or {}
    details = {}
    for name, weight in weights.items():
        row = summarize_metric(metrics[name], reference, prior=priors.get(name), strength=strength,
                               half_life=half_life) if name in metrics else None
        unknown = "RESTRICTED" if availability == "restricted" else "PRIOR_ONLY" if name in priors else "UNKNOWN"
        details[name] = {**(row or {"state": unknown, "score": None, "prior": priors.get(name)}), "weight": weight,
                         "contribution": None if row is None else weight * row["score"]}
    active = [row for row in details.values() if row["contribution"] is not None and row["weight"]]
    coverage = min(1.0, fsum(row["weight"] for row in active))
    lower = fsum(row["contribution"] for row in active)
    count = max((row["weighted_count"] or row["sample_count"] or 0 for row in active), default=0)
    recent = min((row["latest_age"] for row in active if row["latest_age"] is not None), default=None)
    trusted = all(row["scale"] != "archive_rate_20_100" for row in active)
    confidence = "UNKNOWN"
    if active:
        confidence = "LOW"
        if trusted and coverage >= 0.6 and count >= 10 and recent is not None and recent <= 8:
            confidence = "MEDIUM"
        if scope == "section" and trusted and coverage >= 0.9 and count >= 25 and recent is not None and recent <= 4:
            confidence = "HIGH"
    reasons = [f"high_{name}" for name, row in details.items() if row["score"] is not None and row["score"] >= 75]
    if count < 10 and active:
        reasons.append("limited_sample")
    if recent is not None and recent >= 4:
        reasons.append("historical_evidence")
    if scope == "course" and active:
        reasons.append("instructor_not_verified")
    return {"algorithm_version": VERSION, "reference_term": term, "scope": scope, "availability": availability,
            "weights": weights, "metrics": details, "score": lower if coverage >= 1 - 1e-9 else None,
            "observed_score": lower / coverage if coverage else None, "rank_score": lower if coverage else None,
            "coverage": coverage, "possible_range": [lower, min(100.0, lower + 100 * (1 - coverage))],
            "confidence": confidence, "sample_strength": count if active else None, "reasons": reasons,
            "unobserved_metrics": [name for name, row in details.items() if row["score"] is None]}


def comparison(rows):
    """Cover plan credits once even when multiple sections share a course score."""
    known = [(float(credits), score) for credits, score in rows if score and score["observed_score"] is not None]
    mass = fsum(credit for credit, _ in known)
    total = fsum(float(credits) for credits, _ in rows)
    return {"observed_credit_weighted_mean": fsum(credit * score["observed_score"] for credit, score in known) / mass
            if mass else None,
            "coverage": fsum(credit * score["coverage"] for credit, score in known) / total if total else 0,
            "scored_courses": len(known), "unscored_courses": len(rows) - len(known)}


def score_bonus(score):
    # Missing evidence cannot establish a positive or negative preference.
    return round(100 * max(0, score["rank_score"] - 50)) if score and score["rank_score"] is not None else 0
