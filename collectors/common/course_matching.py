"""Match provider observations against scoped catalog identities."""

from dataclasses import dataclass
from difflib import SequenceMatcher
from unicodedata import normalize


@dataclass(frozen=True)
class Offering:
    id: str
    university: str
    course_code: str
    term: str
    section: str
    lab: str
    campus: str
    title: str
    instructors: tuple[str, ...] = ()
    instructor_names: tuple[str, ...] = ()
    language: str | None = None
    open: bool = True


@dataclass(frozen=True)
class Observation:
    university: str
    kind: str
    course_code: str | None = None
    term: str | None = None
    section: str | None = None
    lab: str | None = None
    campus: str | None = None
    title: str | None = None
    instructor_id: str | None = None
    instructor_name: str | None = None
    language: str | None = None


def normalized(text):
    return "".join(normalize("NFKC", text or "").casefold().split())


def result(state, method, targets=()):
    return {"status": state, "method": method, "targets": sorted(set(targets)),
            "eligible": state == "exact", "version": "matching-v1"}


def match(observation, offerings):
    if observation.kind not in {"section", "review"} or not observation.university:
        raise ValueError("invalid_observation_scope")
    eligible = [row for row in offerings if row.open and row.university == observation.university
                and (not observation.term or row.term == observation.term)
                and (not observation.campus or row.campus == observation.campus)
                and (not observation.language or row.language == observation.language)]
    coded = [row for row in eligible if row.course_code == observation.course_code]
    if observation.kind == "section":
        fields = ("term", "section", "lab", "campus")
        if all(getattr(observation, name) for name in ("course_code", *fields)):
            targets = [row.id for row in coded
                       if all(getattr(row, field) == getattr(observation, field) for field in fields)]
            if len(targets) == 1:
                return result("exact", "exact_section", targets)
            return result("needs_review", "ambiguous_section" if targets else "section_not_found", targets)
    elif observation.instructor_id and observation.course_code:
        targets = [f"{row.course_code}|{observation.instructor_id}" for row in coded
                   if observation.instructor_id in row.instructors]
        if targets:
            return result("exact", "exact_course_instructor", targets)

    candidates = []
    for row in coded or eligible:
        if observation.instructor_name and normalized(observation.instructor_name) not in {
            normalized(name) for name in row.instructor_names
        }:
            continue
        similarity = SequenceMatcher(None, normalized(observation.title), normalized(row.title)).ratio()
        if (coded or observation.title and similarity >= 0.75
                or observation.instructor_name and observation.kind == "review"):
            candidates.append(row.id)
    return result("needs_review", "manual_candidates" if candidates else "no_match", sorted(set(candidates))[:50])
