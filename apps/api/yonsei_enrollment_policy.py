"""Verified Seoul registration rules by term and registration scope."""

from fractions import Fraction

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apps.api.enrollment import MileagePolicy, compare_ties

TERM = "2026-2"
CATALOG_SOURCE = "https://mba.yonsei.ac.kr/ysb/news/notice.do?articleNo=54494&attachNo=17527&mode=download"
RULE_SOURCES = {"2026-1": "https://www.yonsei.ac.kr/bbs/sc/58/1011710/download.do#page=6", TERM: CATALOG_SOURCE}
NOTICE_SOURCE = ("https://www.yonsei.ac.kr/sc/254/subview.do?"
                 "enc=Zm5jdDF8QEB8JTJGYmJzJTJGc2MlMkY1OCUyRjk0MzYyNCUyRmFydGNsVmlldy5kbyUzRg%3D%3D")
TIE_ORDER = ("mileage", "special_education", "major_priority", "eligible_course_count",
             "graduation_application", "first_attempt", "total_credit_ratio", "previous_credit_ratio")


def freshman_workflow(term, year):
    if term != TERM or year != 1:
        return None
    return {"term": term, "year": year, "stages": {"freshman_window": True},
            "source_ref": NOTICE_SOURCE, "version": "seoul-2026-2-freshman"}


def commerce_policy(*, term, progression_year, college_code, maximum_credits, maximum_courses):
    if (term not in RULE_SOURCES or progression_year not in {2, 3, 4} or college_code != "commerce_economics"):
        return None
    return MileagePolicy(budget=72, maximum_credits=maximum_credits, maximum_courses=maximum_courses,
                         maximum_full_cap=1, full_cap=36)


def public_mileage_rules(term, campus, college, progression_year):
    verified = campus in {"sinchon", "international"} and term in RULE_SOURCES
    policy = commerce_policy(term=term, progression_year=progression_year, college_code=college,
                             maximum_credits=0, maximum_courses=0) if verified else None
    return {"term": term, "campus": campus, "college": college, "progression_year": progression_year,
            "status": "verified" if verified else "unknown", "source_url": RULE_SOURCES.get(term) if verified else None,
            "registration_method": ("first_come" if progression_year == 1 else "mileage" if progression_year else None)
            if verified else None,
            "budget": policy.budget if policy else None, "minimum_allowed": None,
            "general_maximum": 36 if verified else None, "maximum_full_cap_courses": 1 if verified else None,
            "counted_courses_maximum": 6 if verified else None,
            "tie_break_order": [*TIE_ORDER, "official_random_draw"] if verified else [],
            "quota_groups": {"major_priority": "when_designated_by_department", "grade": "section_specific"}
            if verified else None}


class TieApplicant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^syn-[a-z0-9-]{1,60}$")
    mileage: int = Field(ge=0, le=36)
    special_education: bool
    major_priority: bool
    courses: int = Field(ge=0, le=30)
    credit_exempt_courses: int = Field(ge=0, le=30)
    graduation_application: bool
    first_attempt: bool
    total_credits: int = Field(ge=0, le=100_000)
    graduation_credits: int = Field(gt=0, le=100_000)
    previous_credits: int = Field(ge=0, le=10_000)
    previous_limit: int = Field(gt=0, le=10_000)

    @model_validator(mode="after")
    def validate_course_counts(self):
        if self.credit_exempt_courses > self.courses:
            raise ValueError("invalid_exempt_course_count")
        return self


def rank_yonsei_ties(applicants, *, term, seed):
    if term not in RULE_SOURCES:
        return {"status": "policy_unverified", "order": []}
    total = {min(Fraction(row.total_credits, row.graduation_credits), 1) for row in applicants}
    prior = {min(Fraction(row.previous_credits, row.previous_limit), 1) for row in applicants}
    total_rank = {ratio: rank for rank, ratio in enumerate(sorted(total))}
    prior_rank = {ratio: rank for rank, ratio in enumerate(sorted(prior))}
    criteria = [{
        "id": row.id, "mileage": row.mileage, "special_education": int(row.special_education),
        "major_priority": int(row.major_priority), "eligible_course_count": min(6, row.courses - row.credit_exempt_courses),
        "graduation_application": int(row.graduation_application), "first_attempt": int(row.first_attempt),
        "total_credit_ratio": total_rank[min(Fraction(row.total_credits, row.graduation_credits), 1)],
        "previous_credit_ratio": prior_rank[min(Fraction(row.previous_credits, row.previous_limit), 1)],
    } for row in applicants]
    return {**compare_ties(criteria, TIE_ORDER, seed=seed), "source_ref": RULE_SOURCES[term],
            "rule_version": f"seoul-{term}"}
