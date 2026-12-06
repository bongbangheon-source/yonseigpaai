"""Versioned annotations, permission checks and leakage-safe partitions."""

from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from pathlib import Path
from typing import Annotated, Literal
from unicodedata import normalize

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apps.api.review_evidence import academic_ordinal

SCHEMA_VERSION = "multilabel-v1"
PRIVATE = Path(__file__).resolve().parents[1] / "artifacts/private"
TOPICS = {
    "content": ("understanding", "concepts", "depth", "practicality", "difficulty", "prerequisites"),
    "workload": ("overall", "teamwork", "assignment", "presentation", "hours", "attendance"),
    "teaching": ("ability", "explanation", "pace", "structure", "communication", "feedback", "materials", "delivery"),
    "exam": ("presence", "type", "difficulty", "burden", "count", "scope", "predictability", "alignment"),
    "grade": ("generosity", "difficulty", "fairness", "criteria", "grading_scheme", "distribution", "own_grade"),
    "other": ("registration", "classroom", "unclear"),
}
LEAVES = {f"{parent}.{child}": parent for parent, children in TOPICS.items() for child in children}
PRESENCE = ("PRESENT", "ABSENT", "CONDITIONAL")
BURDEN = ("LOW", "MEDIUM", "HIGH")
DIFFICULTY = ("EASY", "MEDIUM", "HARD")
DIRECTIONS = ("POSITIVE", "NEGATIVE", "NEUTRAL", "MIXED")
ATTRIBUTES = {
    "teamwork_presence": ("workload.teamwork", PRESENCE),
    "teamwork_burden": ("workload.teamwork", BURDEN),
    "assignment_presence": ("workload.assignment", PRESENCE),
    "assignment_volume": ("workload.assignment", BURDEN),
    "assignment_difficulty": ("workload.assignment", DIFFICULTY),
    "assignment_burden": ("workload.assignment", BURDEN),
    "exam_presence": ("exam.presence", PRESENCE),
    "exam_type": ("exam.type", ("MULTIPLE_CHOICE", "WRITTEN", "ORAL", "PROJECT", "OPEN_BOOK")),
    "exam_difficulty": ("exam.difficulty", DIFFICULTY),
    "exam_burden": ("exam.burden", BURDEN),
    "grade_generosity": ("grade.generosity", ("GENEROUS", "NORMAL", "STRICT", "MIXED")),
    "grading_scheme": ("grade.grading_scheme", ("ABSOLUTE", "RELATIVE", "PASS_FAIL")),
}
HEADS = {**{key: ("NO", "YES") for key in LEAVES},
         **{f"direction:{key}": DIRECTIONS for key in LEAVES},
         **{key: values for key, (_, values) in ATTRIBUTES.items()}}
STATE = Literal["legacy_unverified", "candidate", "weak_label", "model_suggested", "needs_review",
                "human_verified", "rejected", "conflict", "approved_for_training", "synthetic_gold"]
Key = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_.:-]+$")]
Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Span(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("empty_evidence")
        return self


class ReviewExample(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    dataset_version: Key
    review_id: Key
    sentence_id: Key
    course: Annotated[str, Field(pattern=r"^[A-Z]{3}[0-9]{4}$")]
    term: Annotated[str, Field(pattern=r"^(?:19|20)[0-9]{2}-[1-4]$")] | None = None
    duplicate_groups: list[Key] = Field(default_factory=list, max_length=4)
    text: str = Field(min_length=1, max_length=5000)
    origin: Span
    topics: set[str] = Field(default_factory=set, max_length=len(LEAVES))
    negative_topics: set[str] = Field(default_factory=set, max_length=len(LEAVES))
    directions: dict[str, str] = Field(default_factory=dict, max_length=len(LEAVES))
    attributes: dict[str, str] = Field(default_factory=dict, max_length=len(ATTRIBUTES))
    evidence: dict[str, list[Span]] = Field(default_factory=dict, max_length=len(LEAVES))
    legacy_topic: str | None = Field(default=None, max_length=80)
    legacy_link: Literal["unique", "ambiguous", "unresolved"] | None = None
    review_state: STATE = "candidate"
    annotation_ref: Key | None = None

    @model_validator(mode="after")
    def coherent(self):
        if self.origin.end - self.origin.start != len(self.text):
            raise ValueError("invalid_sentence_span")
        if (self.topics | self.negative_topics) - LEAVES.keys() or self.topics & self.negative_topics:
            raise ValueError("invalid_topics")
        if any(key not in self.topics or value not in (*DIRECTIONS, "UNKNOWN")
               for key, value in self.directions.items()):
            raise ValueError("invalid_direction")
        if any(key not in ATTRIBUTES or ATTRIBUTES[key][0] not in self.topics
               or value not in (*ATTRIBUTES[key][1], "UNKNOWN") for key, value in self.attributes.items()):
            raise ValueError("invalid_attribute")
        for noun, bounds in (("teamwork", ("burden",)), ("assignment", ("volume", "difficulty", "burden"))):
            if self.attributes.get(f"{noun}_presence") == "ABSENT" and any(
                self.attributes.get(f"{noun}_{name}") not in {None, "UNKNOWN"} for name in bounds
            ):
                raise ValueError("absent_with_burden")
        if set(self.evidence) - self.topics or any(
            not spans or len(spans) > 10
            or any(span.start < self.origin.start or span.end > self.origin.end for span in spans)
            for spans in self.evidence.values()
        ):
            raise ValueError("evidence_outside_sentence")
        if self.review_state in {"human_verified", "approved_for_training", "synthetic_gold"} and (
            not self.annotation_ref or self.topics - self.evidence.keys()
        ):
            raise ValueError("verified_annotation_requires_evidence")
        return self

    def targets(self):
        # Missing topics and unknown attributes never become negatives.
        values = {**dict.fromkeys(self.topics, 1), **dict.fromkeys(self.negative_topics, 0)}
        values.update({f"direction:{topic}": DIRECTIONS.index(value)
                       for topic, value in self.directions.items() if value != "UNKNOWN"})
        values.update({attr: HEADS[attr].index(value) for attr, value in self.attributes.items() if value != "UNKNOWN"})
        return values


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_sha256: Hash
    evidence_ref: Key
    scope: set[Literal["label_review", "training", "evaluation", "inference", "aggregation", "publication"]]


def private_path(path):
    resolved = Path(path).resolve()
    if not resolved.is_relative_to(PRIVATE.resolve()):
        raise ValueError("private_artifact_required")
    return resolved


def sha_file(path):
    with Path(path).open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def load_examples(path, *, source, operations, grant_path=None):
    path = private_path(path)
    if source != "synthetic":
        if source != "authorized" or not grant_path:
            raise ValueError("review_use_not_approved")
        grant = Grant.model_validate_json(private_path(grant_path).read_bytes())
        if not set(operations) <= grant.scope or sha_file(path) != grant.dataset_sha256:
            raise ValueError("review_use_not_approved")
    expected = "synthetic_gold" if source == "synthetic" else "approved_for_training"
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = ReviewExample.model_validate_json(line)
            if source == "synthetic" and not row.review_id.startswith("syn-"):
                raise ValueError("expected_synthetic_identity")
            if "training" not in operations or (row.review_state == expected and row.targets()):
                yield row


def fingerprint(text):
    return sha256(" ".join(normalize("NFKC", text).casefold().split()).encode()).hexdigest()


def components(rows):
    roots = list(range(len(rows)))

    def root(index):
        while roots[index] != index:
            roots[index] = roots[roots[index]]
            index = roots[index]
        return index

    first = {}
    for i, row in enumerate(rows):
        for key in (("review", row.review_id), ("sentence", fingerprint(row.text)),
                    *(("duplicate", group) for group in row.duplicate_groups)):
            j = first.setdefault(key, i)
            roots[root(i)] = root(j)
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[root(i)].append(row)
    return list(groups.values())


def make_split(rows, *, mode="group", seed=42, validation_from=None, test_from=None,
               validation_courses=(), test_courses=()):
    rows = sorted(rows, key=lambda row: (row.review_id, row.sentence_id))
    if len({row.sentence_id for row in rows}) != len(rows) or len({row.dataset_version for row in rows}) != 1:
        raise ValueError("duplicate_or_mixed_dataset")
    groups = components(rows)
    order = ("train", "validation", "test")
    split = {key: [] for key in (*order, "excluded")}
    if mode == "group":
        goals = dict(zip(order, (0.70, 0.15, 0.15), strict=True))
        totals = Counter((head, value) for row in rows for head, value in row.targets().items())
        filled = {key: Counter() for key in order}
        groups.sort(key=lambda group: (-len(group), fingerprint(f"{seed}:{group[0].sentence_id}")))
        for group in groups:
            counts = Counter((head, value) for row in group for head, value in row.targets().items())

            group_size = len(group)

            def demand(key, group_size=group_size, counts=counts):
                size = (len(split[key]) + group_size / 2) / (goals[key] * len(rows))
                labels = sum((filled[key][label] + count / 2) / (goals[key] * totals[label])
                             for label, count in counts.items()) / max(1, len(counts))
                return size + labels

            bucket = min(order, key=demand)
            split[bucket].extend(group)
            filled[bucket].update(counts)
        return split
    if mode == "time":
        if not validation_from or not test_from or academic_ordinal(validation_from) >= academic_ordinal(test_from):
            raise ValueError("invalid_holdout")
        low, high = academic_ordinal(validation_from), academic_ordinal(test_from)
        for group in groups:
            periods = [academic_ordinal(row.term) if row.term else None for row in group]
            keys = {"excluded" if period is None else "test" if period >= high else
                    "validation" if period >= low else "train" for period in periods}
            split[next(iter(keys)) if len(keys) == 1 else "excluded"].extend(group)
    elif mode == "course":
        valid, test = set(validation_courses), set(test_courses)
        if not valid or not test or valid.intersection(test):
            raise ValueError("invalid_holdout")
        for group in groups:
            keys = {"test" if row.course in test else "validation" if row.course in valid else "train" for row in group}
            split[next(iter(keys)) if len(keys) == 1 else "excluded"].extend(group)
    else:
        raise ValueError("invalid_split_mode")
    return split


def split_manifest(partitions):
    return {name: {"sentences": len(rows), "reviews": len({row.review_id for row in rows}),
                   "sha256": sha256("\n".join(sorted(row.sentence_id for row in rows)).encode()).hexdigest()}
            for name, rows in partitions.items()}
