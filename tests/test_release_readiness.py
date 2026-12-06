from decimal import Decimal

from apps.api.university_adapters import UniversityAdapter, UniversityRulePack
from scripts.check_release_readiness import release_readiness


def test_release_gate_requires_validated_phase_30_and_external_approval():
    ledger = "| 07 | PARTIAL | yes |\n| 30 | PARTIAL | yes |"
    assert release_readiness(ledger)["status"] == "blocked"
    prepared = release_readiness(ledger.replace("| 30 | PARTIAL", "| 30 | DONE"))
    assert prepared["status"] == "approval_required" and not prepared["deploy_attempted"]


def test_rules_cannot_cross_university_or_apply_without_review():
    config = {"version": "synthetic-v1", "cohort_from": 2025, "cohort_to": 2026,
              "graduation_credits": Decimal(96), "maximum_mileage": 54, "evidence": "synthetic:A"}
    first = UniversityRulePack(university="school-a", department="history", verified=True, **config)
    second = UniversityRulePack(university="school-b", department="history", **config)
    adapter = UniversityAdapter([first, second])
    assert adapter.resolve("school-a", "history", 2026) == ("verified", first)
    assert adapter.resolve("school-b", "history", 2025) == ("candidate", second)
    assert adapter.resolve("school-c", "history", 2025) == ("unsupported", None)
    assert UniversityAdapter([first, first]).resolve("school-a", "history", 2025) == ("conflict", None)
