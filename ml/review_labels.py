"""Local candidate sampling and explicitly authored mock review annotations."""

import math
from collections import Counter
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

LABEL_VERSION = "review-label-v1"
PROMPT_VERSION = "review-prompt-v1"
MOCK_VERSION = "authored-mock-v1"

Topic = Literal["grade", "teamwork", "assignment", "exam", "teaching", "content", "attendance"]


class Label(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topics: list[Topic] = Field(default_factory=list, max_length=7)
    grade_score: int | None = Field(default=None, ge=0, le=100)
    teamwork_presence: bool | None = None
    teamwork_score: int | None = Field(default=None, ge=0, le=100)
    assignment_score: int | None = Field(default=None, ge=0, le=100)
    evidence: list[int] = Field(default_factory=list, max_length=20)
    confidence: float = Field(ge=0, le=1)
    unknown: bool

    @model_validator(mode="after")
    def check_evidence(self):
        if len(set(self.topics)) != len(self.topics) or len(set(self.evidence)) != len(self.evidence):
            raise ValueError("duplicate_annotation")
        fields = {"grade": self.grade_score, "teamwork": self.teamwork_score, "assignment": self.assignment_score}
        if any(value is not None and topic not in self.topics for topic, value in fields.items()):
            raise ValueError("unmentioned_metric")
        if self.teamwork_presence is not None and "teamwork" not in self.topics:
            raise ValueError("unmentioned_metric")
        if (self.topics or self.teamwork_presence is not None) and not self.evidence:
            raise ValueError("missing_evidence")
        return self


def cosine(a, b):
    if not a or len(a) != len(b) or not all(math.isfinite(value) for value in (*a, *b)):
        raise ValueError("invalid_vector")
    size_a, size_b = math.hypot(*a), math.hypot(*b)
    if not size_a or not size_b:
        raise ValueError("zero_vector")
    return max(-1.0, min(1.0, math.fsum((x / size_a) * (y / size_b) for x, y in zip(a, b, strict=True))))


def candidate_pool(vectors, anchors, *, limit=12, seed=42):
    """Keep review groups intact and reserve slots for diverse candidates."""
    if not 1 <= limit <= 100 or not anchors:
        raise ValueError("invalid_candidate_budget")
    scored = []
    for review_id, vector in vectors.items():
        similarities = sorted(((cosine(vector, anchor), topic) for topic, anchor in anchors.items()), reverse=True)
        confidence, topic = similarities[0]
        margin = confidence - similarities[1][0] if len(similarities) > 1 else 1.0
        scored.append((review_id, topic, confidence, margin))
    counts = Counter(topic for _, topic, _, _ in scored)
    nearest = sorted(scored, key=lambda row: (-row[2], row[0]))
    rare = sorted(scored, key=lambda row: (counts[row[1]], -row[2], row[0]))
    boundary = sorted(scored, key=lambda row: (row[3], row[0]))
    random = sorted(scored, key=lambda row: sha256(f"{seed}:{row[0]}".encode()).hexdigest())
    picked = {}
    for group in zip(nearest, rare, boundary, random, strict=True):
        for reason, row in zip(("nearest", "rare", "boundary", "seeded"), group, strict=True):
            picked.setdefault(row[0], {"review_id": row[0], "candidate_topic": row[1], "selection": reason})
            if len(picked) == limit:
                return list(picked.values())
    return list(picked.values())


def run_mock(dataset, ordered_ids, gold, *, max_calls, external=False):
    if external or dataset["permission_scope"] != "synthetic_local":
        raise ValueError("external_annotation_disabled")
    ids = list(dict.fromkeys(ordered_ids))
    if max_calls < 0 or len(ids) > max_calls:
        raise ValueError("annotation_budget_exceeded")
    reviewed = {}
    for row in dataset["sentences"]:
        reviewed.setdefault(row["review_id"], set()).add(row["ordinal"])
    results = []
    for review_id in ids:
        if review_id not in reviewed:
            raise ValueError("missing_review")
        annotation = Label.model_validate(gold.get(review_id, {"confidence": 0, "unknown": True}))
        if not set(annotation.evidence).issubset(reviewed[review_id]):
            raise ValueError("evidence_outside_review")
        results.append({"review_id": review_id, "label": annotation.model_dump(),
                        "review_state": "needs_review", "label_version": LABEL_VERSION,
                        "prompt_version": PROMPT_VERSION, "model_version": MOCK_VERSION})
    return results


def compare_annotations(results, approved):
    """Produce a review queue with field names, without exporting review text."""
    queue = []
    for result in results:
        reference = approved.get(result["review_id"])
        if reference is None:
            queue.append({"review_id": result["review_id"], "state": "reference_missing", "fields": []})
            continue
        corrected = Label.model_validate(reference).model_dump()
        actual = result["label"]
        differences = sorted(key for key in corrected if corrected[key] != actual[key])
        queue.append({"review_id": result["review_id"], "state": "needs_correction" if differences else "agrees",
                      "fields": differences})
    return queue
