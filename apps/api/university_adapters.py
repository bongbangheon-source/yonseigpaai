"""Resolve only university rule versions that have been configured explicitly."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class UniversityRulePack:
    university: str
    department: str
    version: str
    cohort_from: int
    cohort_to: int
    graduation_credits: Decimal
    maximum_mileage: int | None
    evidence: str
    verified: bool = False

    def __post_init__(self):
        if (self.cohort_from > self.cohort_to or self.graduation_credits <= 0
                or not self.evidence or not self.version):
            raise ValueError("invalid_university_rule_pack")


class UniversityAdapter:
    def __init__(self, packs):
        self.packs = tuple(packs)

    def resolve(self, university, department, cohort):
        matching = [pack for pack in self.packs if pack.university == university and pack.department == department
                    and pack.cohort_from <= cohort <= pack.cohort_to]
        if not matching:
            return "unsupported", None
        if len(matching) > 1:
            return "conflict", None
        pack = matching[0]
        return ("verified" if pack.verified else "candidate"), pack
