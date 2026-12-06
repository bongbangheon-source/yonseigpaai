"""Allocate one bounded search budget and preserve independently checked plans."""

from time import perf_counter

STRATEGIES = ("earliest", "balanced", "reliable")
COMPLETE = {"CONDITIONAL_PLAN", "VERIFIED_PLAN"}
BUDGET_SECONDS = 10.0
REVIEW_RESERVE_SECONDS = 0.25


def search_roadmaps(solve, review, *, can_complete, warm_choices, deadline, clock=perf_counter, seed=0, cancelled=None,
                    alternatives=3, refinement=None, hint=None):
    attempts, plans = [], []
    seen = set()
    first_valid = first_complete = None
    rejected = 0
    started = clock()

    def keep(chosen, strategy, job, stage):
        nonlocal first_valid, first_complete, rejected
        if not chosen:
            return False
        try:
            plan = review(chosen, strategy, job)
        except (ValueError, RuntimeError):
            attempts.append({"stage": stage, "status": "REVIEW_ERROR", "time_limited": False})
            plan = None
        if plan is None:
            rejected += 1
            return False
        schedule = frozenset((row["code"], term["term"]) for term in plan["terms"] for row in term["courses"])
        if schedule in seen:
            return False
        seen.add(schedule)
        plan["search_stage"] = stage
        plans.append((plan, frozenset(chosen), schedule))
        if first_valid is None:
            first_valid = clock() - started
        if first_complete is None and plan["status"] in COMPLETE:
            first_complete = clock() - started
        return True

    def complete_exists():
        return any(plan["status"] in COMPLETE for plan, _, _ in plans)

    def run(stage, strategy, seconds, *, full, pure=False, reduce=True, hint=None, distinct=False, offset=0, nonempty=False):
        remaining = deadline - clock() - REVIEW_RESERVE_SECONDS
        if remaining <= 0.05 or cancelled is not None and cancelled():
            return None
        previous = tuple(selected for _, selected, _ in plans) if distinct else ()
        prior = tuple(schedule for _, _, schedule in plans) if distinct else ()
        try:
            job = solve(strategy, min(seconds, remaining), full=full, feasibility_only=pure, reduce=reduce, hint=hint,
                        previous=previous, prior_schedules=prior, seed=seed + offset, nonempty=nonempty)
        except (ValueError, RuntimeError):
            attempts.append({"stage": stage, "status": "ERROR", "time_limited": False})
            return None
        attempts.append({**job, "stage": stage})
        keep(job["selected"], strategy, job, stage)
        return job

    reused = {"status": "REVALIDATED", "stages": [], "optimal": False, "solution_status": "FEASIBLE",
              "time_limited": False}
    for selected, strategy in warm_choices[:3]:
        if cancelled is not None and cancelled():
            break
        keep(selected, strategy, reused, "revalidated")
        if alternatives == 1 and complete_exists():
            break
    if can_complete and not complete_exists():
        run("feasibility", "earliest", 5.35, full=True, pure=True, hint=hint, offset=-seed)
        if not complete_exists():
            run("expanded_feasibility", "balanced", 1.3, full=True, pure=True, reduce=False, offset=17)
    if not complete_exists():
        run("partial", "earliest", 1.9 if can_complete else 3.4, full=False, nonempty=True)
        if not plans:
            run("hard_constraints", "reliable", 1.3, full=False, pure=True, reduce=False, offset=31, nonempty=True)
        if can_complete and plans and not complete_exists():
            run("repair", "balanced", 1.15, full=True, pure=True, hint=plans[0][1], offset=17)

    if refinement is not None and complete_exists():
        incumbent = next(selected for plan, selected, _ in plans if plan["status"] in COMPLETE)
        run("personalization", "balanced", 2.6, full=True, hint=incumbent)

    for strategy in ("balanced", "reliable", "earliest"):
        if alternatives == 1 or len(plans) >= alternatives:
            break
        full = complete_exists()
        # Exclude only existing schedules; retain the original as a verified incumbent.
        run("alternative", strategy, 1.1, full=full, distinct=True, nonempty=True,
            offset=17 * (1 + STRATEGIES.index(strategy)))
    if alternatives > 1 and complete_exists() and len(plans) == 1:
        run("alternative_feasibility", "balanced", 1.8, full=True, pure=True, distinct=True, offset=7)

    def rank(entry):
        plan, _, _ = entry
        known = sum(row.get("registration_eligibility", {}).get("status") == "ELIGIBLE"
                    for term in plan["terms"] for row in term["courses"])
        return (plan["status"] not in COMPLETE, len(plan["unassigned"]), refinement(plan) if refinement else (), -known)

    return [item[0] for item in sorted(plans, key=rank)[:alternatives]], attempts, rejected, first_valid, first_complete
