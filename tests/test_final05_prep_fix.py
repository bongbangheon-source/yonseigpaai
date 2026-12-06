from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier, BoundedSemaphore, Event

import pytest

from apps.api import personal_roadmap_routes as routes
from apps.api.personal_roadmap import personal_roadmap, saved_choices
from apps.api.roadmap_inputs import candidate_catalogue
from apps.api.roadmap_search import search_roadmaps
from apps.api.roadmap_solver import optimize
from apps.api.roadmap_timing import independent_schedule
from apps.api.student_store import StoreError
from tests.test_personal_roadmap import catalogue, observed, profile, request, term


def stub_job(*selected, status="FEASIBLE"):
    return {"selected": frozenset(selected), "status": status, "time_limited": status == "UNKNOWN"}


def stub_plan(chosen, strategy, job):
    return {"status": "PARTIAL_PLAN" if "partial" in chosen else "CONDITIONAL_PLAN", "unassigned": [],
            "terms": [{"term": "2027-1", "courses": [{"code": key} for key in sorted(chosen)]}]}


def test_valid_incumbent_survives_timeout_invalid_candidate_and_exception():
    calls = []
    replies = iter((stub_job("good"), stub_job(status="UNKNOWN"), stub_job("invalid"), ValueError("optional"),
                    stub_job(status="UNKNOWN")))

    def solve(strategy, seconds, **options):
        calls.append(options)
        reply = next(replies)
        if isinstance(reply, ValueError):
            raise reply
        return reply

    def review(chosen, strategy, job):
        return stub_plan(chosen, strategy, job) if "invalid" not in chosen else None

    plans, attempts, rejected, first, complete = search_roadmaps(
        solve, review, can_complete=True, warm_choices=(), deadline=9, clock=lambda: 0)
    assert calls[0]["full"] and calls[0]["feasibility_only"]
    assert [row["status"] for row in attempts] == ["FEASIBLE", "UNKNOWN", "FEASIBLE", "ERROR", "UNKNOWN"]
    assert all(row["full"] for row in calls)
    assert calls[1]["prior_schedules"] == (frozenset({("good", "2027-1")}),)
    assert len(plans) == 1 and plans[0]["status"] == "CONDITIONAL_PLAN"
    assert rejected == 1 and first == complete == 0


def test_repair_with_partial_hint_prefers_complete_and_expands_unpruned():
    calls = []
    replies = iter((stub_job(status="UNKNOWN"), stub_job(status="INFEASIBLE"), stub_job("partial"),
                    stub_job("repair"), stub_job(status="UNKNOWN"), stub_job("repair"), stub_job("extra")))

    def solve(strategy, seconds, **options):
        calls.append(options)
        return next(replies)

    plans, _, _, _, _ = search_roadmaps(solve, stub_plan, can_complete=True, warm_choices=(),
                                       deadline=9, clock=lambda: 0)
    assert not calls[1]["reduce"] and calls[1]["full"]
    assert calls[3]["hint"] == {"partial"} and calls[3]["full"]
    assert [row["status"] for row in plans] == ["CONDITIONAL_PLAN", "CONDITIONAL_PLAN", "PARTIAL_PLAN"]
    assert plans[0]["search_stage"] == "repair"


def test_saved_plan_is_rechecked_before_it_can_become_an_incumbent():
    seen = []
    warm = ((frozenset({"stale"}), "earliest"), (frozenset({"valid"}), "balanced"))

    def review(chosen, strategy, result):
        seen.append(chosen)
        return stub_plan(chosen, strategy, result) if chosen == {"valid"} else None

    def solve(*args, **kwargs):
        return stub_job(status="UNKNOWN")

    plans, attempts, rejected, _, _ = search_roadmaps(solve, review, can_complete=True, warm_choices=warm,
                                                     deadline=9, clock=lambda: 0)
    assert seen == [old[0] for old in warm]
    assert plans[0]["search_stage"] == "revalidated" and rejected == 1
    assert all(row["stage"].startswith("alternative") for row in attempts)
    source = catalogue(observed("ECO2102", "2026-2", state="cancelled"))
    settings = request(term("2026-2"))
    options, _ = candidate_catalogue(source, settings, ["2026-2"], set(), set())
    saved = {"status": "CONDITIONAL_PLAN", "strategy": "earliest", "terms": [
        {"term": "2026-2", "courses": [{"code": "ECO2102", "section_ids": ["ECO2102:2026-2:01:sinchon"]}]}]}
    assert saved_choices([saved], options) == []


def test_solver_and_independent_check_require_compatible_observed_sections():
    day = (0, 540, 600)
    a = observed("ECO2102", "2026-2") | {"class_schedule": ((day,), True)}
    b = observed("ECO2103", "2026-2") | {"class_schedule": (((0, 570, 630),), True)}
    c = observed("ECO2103", "2026-2", section="02") | {"class_schedule": (((0, 600, 630),), True)}
    settings = request(term("2026-2"), required={"ECO2102", "ECO2103"})
    limits = {"2026-2": {"effective": Decimal(18), "desired": None}}
    options, _ = candidate_catalogue(catalogue(a, b), settings, limits, set(), set())
    no_fit = optimize(options, limits, [], settings, (), set(), {}, "earliest", full=True, feasibility_only=True)
    assert no_fit["status"] == "INFEASIBLE"
    assert independent_schedule(options)[1]["status"] == "CONFLICT"
    options, _ = candidate_catalogue(catalogue(a, b, c), settings, limits, set(), set())
    fit = optimize(options, limits, [], settings, (), set(), {}, "earliest", full=True, feasibility_only=True)
    assert fit["status"] == "FEASIBLE"
    valid, witness = independent_schedule(options)
    assert valid and witness["status"] == "VERIFIED"
    assert witness["sections"]["ECO2103/2026-2"]["section_id"] == c["id"]


def test_api_contract_keeps_current_audit_and_distinguishes_error_and_evidence():
    source = catalogue(observed("ECO2102", "2026-2"))
    conflict = personal_roadmap(profile(), source, request(term("2026-2"), required={"ECO2102"},
                                                 excluded={"ECO2102"}))
    assert conflict["status"] == "INFEASIBLE" and conflict["plan_status"] == "INVALID_INPUT"
    assert conflict["current_graduation_audit"] == conflict["current"]
    assert conflict["conflicting_constraints"] == [{"kind": "required_and_excluded", "id": "ECO2102"}]
    missing = personal_roadmap(profile(), source, request(term("2026-2"), required={"ECO3999"}))
    assert missing["plan_status"] == "DATA_INSUFFICIENT" and not missing["alternatives"]
    assert {"kind": "course_or_eligibility", "id": "ECO3999"} in missing["missing_sources"]


def test_cancel_stops_new_search_stages_and_preserves_completed_work():
    cancelled = Event()
    calls = []

    def solve(strategy, seconds, **options):
        calls.append(options)
        cancelled.set()
        return stub_job("good")

    plans, attempts, _, _, _ = search_roadmaps(
        solve, stub_plan, can_complete=True, warm_choices=(), deadline=9, clock=lambda: 0,
        cancelled=cancelled.is_set)
    assert len(calls) == len(attempts) == 1
    assert plans[0]["status"] == "CONDITIONAL_PLAN"


def test_owner_preview_limit_is_process_local_and_does_not_mix_requests(monkeypatch):
    running = Barrier(3)
    release = Event()

    class SavedStore:
        def request(self, method, path, *, bearer):
            assert f"profile_id=eq.{bearer}&" in path
            return [{"plan": {"owner": bearer}}]

    def preview(profile, catalogue, settings, *, warm_plans, **kwargs):
        running.wait(timeout=5)
        assert release.wait(timeout=5)
        assert warm_plans == ({"owner": profile},)
        return profile

    monkeypatch.setattr(routes, "roadmap_sources", lambda profile, bearer, store: (profile, ()))
    monkeypatch.setattr(routes, "preview_plan", preview)
    monkeypatch.setattr(routes, "PREVIEW_ADMISSIONS", BoundedSemaphore(2))
    store = SavedStore()
    with ThreadPoolExecutor(max_workers=2) as executor:
        jobs = [executor.submit(routes.preview_for_owner, name, None, name, store, lambda: False)
                for name in ("owner_a", "owner_b")]
        try:
            running.wait(timeout=5)
            with pytest.raises(StoreError) as rejected:
                routes.preview_for_owner("owner_c", None, "owner_c", store, lambda: False)
            assert rejected.value.status == 503 and rejected.value.code == "roadmap_search_busy"
        finally:
            release.set()
        assert [job.result(timeout=5) for job in jobs] == ["owner_a", "owner_b"]


@pytest.mark.parametrize("cancel", (False, True))
def test_queued_roadmap_request_waits_or_releases_on_cancellation(cancel):
    from apps.api import personal_roadmap_routes as routes
    from apps.api.student_store import StoreError

    waiting, cancelled = Event(), Event()

    def check_cancelled():
        waiting.set()
        return cancelled.is_set()

    def queued_job():
        with routes.preview_slot(check_cancelled):
            return "ran"

    with ThreadPoolExecutor(max_workers=1) as executor:
        with routes.preview_slot(None), routes.preview_slot(None):
            job = executor.submit(queued_job)
            assert waiting.wait(2)
            if cancel:
                cancelled.set()
                with pytest.raises(StoreError) as rejection:
                    job.result(timeout=2)
                assert rejection.value.code == "roadmap_search_cancelled"
            else:
                assert not job.done()
        if not cancel:
            assert job.result(timeout=2) == "ran"
