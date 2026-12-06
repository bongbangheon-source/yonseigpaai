"""Joint selection and integer mileage allocation for the BASIC strategy."""

from math import ceil, floor
from time import perf_counter

from apps.api.mileage_policy_analysis import SCENARIOS
from apps.api.mileage_robust import ROBUST, robust_objective
from apps.api.planning import hundredths, solver_options
from apps.api.timetable_optimizer import conflict_graph, daily_model, timetable_model

USAGE_POLICY = "maximize_under_user_goals"
VERSION = "joint-mileage-2"


def usage_fields(budget, spent, bounds, *, fixed=None, confirmed=None):
    lo, hi = bounds
    maximum = lo if lo == hi else None
    if spent == budget:
        state = "FULL_BUDGET_USED"
    elif lo > spent:
        state = "SUBOPTIMAL_ALLOCATION"
    elif maximum is not None:
        state = "MAX_FEASIBLE_USED"
    elif fixed == spent:
        state = "SELECTED_PLAN_CAPACITY_ONLY"
    else:
        state = "MAXIMUM_UNKNOWN"
    return {"mileage_usage_policy": USAGE_POLICY, "usage_status": state,
            "global_usage_scope": "academic_goals_and_conditional_eligibility",
            "global_confirmed_maximum": confirmed["maximum"] if confirmed else None,
            "global_confirmed_usage": confirmed, "total_mileage_budget": budget,
            "maximum_feasible_usage": maximum, "maximum_usage_bounds": {"lower": lo, "upper": hi},
            "allocated_mileage": spent, "remaining_mileage": budget - spent, "mileage_used": spent,
            "mileage_remaining": budget - spent, "full_budget_used": spent == budget,
            "unavoidable_remaining_mileage": budget - maximum if maximum is not None else None,
            "avoidable_remaining_mileage": max(0, maximum - spent) if maximum is not None else None}


def selection_usage_bounds(budget, fixed, bounds, goals_proven):
    """Merge a verified allocation witness without overclaiming proof of the goal set."""
    lower, upper = bounds
    if not goals_proven or fixed > upper:
        upper = budget
    return max(fixed, lower), upper


def fixed_selection_maximum(options, policy, locks):
    """Compute a candidate's exact spending capacity without consulting the solver."""
    locked_full = sum(points == policy.full_cap for points in locks.values())
    flexible_full = sum(row.choice.section not in locks and row.choice.cap == policy.full_cap for row in options)
    excess_full = max(0, flexible_full - (policy.maximum_full_cap - locked_full))
    capacity = sum(locks.get(row.choice.section, row.choice.cap) for row in options) - excess_full
    return min(policy.budget, capacity)


def bid_utility(row, amount, index):
    goal = row.targets[index]
    # Fixed-point slope up to target, then a positive but smaller marginal gain.
    return min(amount, goal) * (120 // goal) + 2 * max(0, amount - goal)


def competition_cost(row):
    lower, target, higher = row.targets
    return round(30 * target / row.choice.cap) + higher - lower


def utility_weight(row, strategy):
    academic, _, scarce, preference, credits = row.factors
    weights = {"balanced": (3, 1, 2, 1), "required": (7, 1, 1, 0), "competition": (2, 1, 1, 0),
               "credits": (1, 1, 1, 4), "preference": (1, 1, 7, 0), "robust": (3, 1, 2, 1)}
    return 1 + sum(a * b for a, b in zip((academic, scarce, preference, credits), weights.get(strategy, weights["balanced"]), strict=True))


class JointProblem:
    def __init__(self, ctx, bids, policy, locks, floors, priorities):
        from ortools.sat.python import cp_model

        self.cp_model, self.bids, self.policy = cp_model, bids, policy
        self.settings = ctx.settings
        self.locks = locks
        self.options = sorted((row for key, row in ctx.options.items()
                               if not ctx.excluded[key] and (key in bids or key in ctx.required_sections)),
                              key=lambda row: row.section.id)
        graph = conflict_graph(self.options, ctx.settings)
        self.conflicts = graph
        model, selected, credits = timetable_model(cp_model, self.options, ctx, graph)
        self.model, self.selected, self.credits = model, selected, credits
        self.points = {}
        full = []
        for key, row in bids.items():
            cap = row.choice.cap
            choice = selected[key]
            points = self.points[key] = model.new_int_var(0, cap, f"bid_{key}")
            model.add(points >= max(row.choice.minimum, floors.get(key, 0)) * choice)
            model.add(points <= cap * choice)
            if key in floors:
                model.add(choice == 1)
            if key in locks:
                model.add(points == locks[key])
            if cap == policy.full_cap:
                maxed = model.new_bool_var(f"full_{key}")
                model.add(points == cap).only_enforce_if(maxed)
                model.add(points < cap).only_enforce_if(~maxed)
                full.append(maxed)
        self.bid_count = sum(selected[key] for key in bids)
        self.has_held = bool(ctx.required_sections.difference(bids))
        model.add(self.bid_count <= policy.maximum_courses)
        model.add(sum(full) <= policy.maximum_full_cap)
        self.spend = sum(self.points.values())
        model.add(self.spend <= policy.budget)

        self.preferences = self._preferences(ctx)
        self.upper = self._goals(ctx, priorities)
        self.common_status = None
        self.common_result = None
        self.bounds = (0, policy.budget)

    def _preferences(self, ctx):
        model, selected, settings = self.model, self.selected, self.settings
        attendance, gaps, _, _, free, adjacent, _ = daily_model(
            model, self.options, selected, settings, {frozenset(pair) for pair in self.conflicts})
        hours, instructors, courses, location, lunch = [], [], [], [], []
        for option in self.options:
            section = option.section
            used = selected[section.id]
            weekly = [block for block in section.meetings if block.mode not in {"exam", "video_free"} and not block.date]
            if settings.preferred_hours:
                n = sum(block.start < settings.preferred_hours.start or block.end > settings.preferred_hours.end
                        for block in weekly)
                hours.append(n * used)
            if settings.preferred_campus and option.row["campus"] != settings.preferred_campus:
                location.append(used)
            if settings.preferred_mode and any((block.mode == "campus") != (settings.preferred_mode == "campus")
                                               for block in weekly):
                location.append(used)
            if settings.lunch and not settings.lunch_required:
                lunch.append(used * sum(block.start < settings.lunch.end and settings.lunch.start < block.end
                                        for block in weekly))
            if settings.preferred_instructors.intersection(option.row["instructor_names"]):
                instructors.append(-used)
            if section.course in settings.preferred or section.id in map(str, settings.preferred_sections):
                courses.append(-used)
        consecutive = {"prefer": -adjacent, "avoid": adjacent, "neutral": 0}[settings.consecutive]
        return {"free_days": free, "hours": sum(hours), "attendance": attendance if settings.minimize_attendance_days else 0,
                "instructors": sum(instructors), "courses": sum(courses), "gaps": (gaps if settings.minimize_idle else 0)
                + consecutive, "location": sum(location), "lunch": sum(lunch)}

    def _goals(self, ctx, priorities):
        settings, model = self.settings, self.model
        cap = hundredths(ctx.term_cap["effective"])
        target = hundredths(settings.target) if settings.target is not None else cap
        distance = model.new_int_var(0, max(cap, target), "credit_target_distance")
        model.add_abs_equality(distance, self.credits - target)
        exceeds = model.new_bool_var("above_credit_target")
        model.add(self.credits > target).only_enforce_if(exceeds)
        model.add(self.credits <= target).only_enforce_if(~exceeds)
        stages = {"credit_target": -2 * distance - exceeds}
        for key, desired, value in (
            ("major_target", settings.major_target, lambda option: option.major_units),
            ("advanced_target", settings.advanced_target, lambda option: hundredths(option.section.credits)
             if option.section.course[3] in "34" else 0),
        ):
            if desired:
                amount = hundredths(desired)
                achieved = model.new_int_var(0, amount, key)
                model.add_min_equality(achieved, [amount, sum(value(option) * self.selected[option.section.id]
                                                              for option in self.options)])
                stages[key] = achieved
        stages.update({key: -self.preferences[key] for key in priorities})
        return {key: value for key, value in stages.items() if not isinstance(value, int)}

    def _solution(self, solver):
        ids = [key for key, choice in self.selected.items() if solver.boolean_value(choice)]
        return {"allocations": {key: solver.value(self.points[key]) for key in ids if key in self.points},
                "selected_ids": ids}

    def _hint(self, model, solution):
        model.clear_hints()
        ids = set(solution["selected_ids"])
        for key, choice in self.selected.items():
            model.add_hint(choice, int(key in ids))
        for key, points in self.points.items():
            model.add_hint(points, solution["allocations"].get(key, 0))

    def hard_usage(self, *, allowed=None, allow_held_only=False):
        """Audit the full hard-constraint universe before freezing preferred goals."""
        if self.common_status is not None:
            raise ValueError("hard_usage_requires_unfrozen_problem")
        model = self.model.clone()
        if not (allow_held_only and self.has_held):
            model.add(self.bid_count >= 1)
        if allowed is not None:
            for key in sorted(self.points.keys() - allowed):
                model.add(self.selected[key] == 0)
        model.maximize(self.spend)
        solver, state = solver_options(self.cp_model, model, seconds=.95)
        valid = state in {self.cp_model.OPTIMAL, self.cp_model.FEASIBLE}
        low = solver.value(self.spend) if valid else None
        high = min(self.policy.budget, floor(solver.best_objective_bound + 1e-6)) if valid else None
        return {"status": solver.status_name(state), "lower": low, "upper": high,
                "maximum": low if low is not None and low == high else None,
                "allocations": self._solution(solver)["allocations"] if valid else {}}

    def confirmed_usage(self, access):
        allowed = {key for key in self.points if access.get(key, {}).get("phase_eligibility") == "ELIGIBLE"
                   and access[key].get("phase") == "general_mileage"}
        result = self.hard_usage(allowed=allowed, allow_held_only=True)
        reasons = [] if result["status"] == "OPTIMAL" else [
            "no_confirmed_bid_candidates" if not allowed else "confirmed_candidates_or_constraints"
        ]
        return {**result, "candidate_count": len(allowed), "reasons": reasons}

    def maximize_usage(self):
        if self.common_status is not None:
            return self.common_result
        self.model.add(self.bid_count >= 1)
        self.stages = {}
        self.goals_proven = True
        incumbent = None
        for name, objective in {**self.upper, "mileage_usage": self.spend}.items():
            self.model.maximize(objective)
            if self.common_result:
                self._hint(self.model, self.common_result)
            solver, state = solver_options(self.cp_model, self.model, seconds=.95)
            self.common_status = solver.status_name(state)
            self.stages[name] = self.common_status
            if state in {self.cp_model.OPTIMAL, self.cp_model.FEASIBLE}:
                incumbent = solver
                self.common_result = self._solution(solver)
                score = solver.value(objective)
                if name == "mileage_usage":
                    self.bounds = (score, min(self.policy.budget, floor(solver.best_objective_bound + 1e-6)))
                if name != "mileage_usage":
                    self.goals_proven &= state == self.cp_model.OPTIMAL
                    self.model.add(objective == score)
            else:
                if incumbent is None or name == "mileage_usage":
                    break
                self.goals_proven = False
                self.model.add(objective == incumbent.value(objective))
        if self.common_result:
            points = self.common_result["allocations"]
            used = sum(points.values())
            full = sum(bid == self.policy.full_cap for bid in points.values())
            for key in sorted(points.keys() - self.locks.keys()):
                cap = self.bids[key].choice.cap
                if full >= self.policy.maximum_full_cap and cap == self.policy.full_cap and points[key] < cap:
                    cap -= 1
                increase = min(cap - points[key], self.policy.budget - used)
                if increase > 0:
                    points[key] += increase
                    used += increase
                    full += int(points[key] == self.policy.full_cap)
            self.bounds = (used, self.bounds[1])
        return self.common_result

    def solve(self, strategy):
        common = self.maximize_usage()
        if common is None:
            return None
        started = perf_counter()
        model = self.model.clone()
        model.add(self.spend == sum(common["allocations"].values()))
        self._hint(model, common)
        totals = []
        for index in range(3) if strategy == "robust" else (1,):
            terms = []
            for key, row in self.bids.items():
                target = row.targets[index]
                covered = model.new_int_var(0, target, f"coverage_{key}_{index}")
                # The coefficient is positive. Upper bounds suffice for both
                # a single scenario and the maximin hypograph.
                model.add(covered <= self.points[key])
                model.add_hint(covered, min(target, common["allocations"].get(key, 0)))
                terms.append(utility_weight(row, strategy) * ((120 // target - 2) * covered + 2 * self.points[key]))
            totals.append(sum(terms))
        if len(totals) > 1:
            score = model.new_int_var(0, sum((120 + 72) * utility_weight(row, strategy)
                                             for row in self.bids.values()), "worst_case")
            for total in totals:
                model.add(score <= total)
            model.add_hint(score, min(sum(
                utility_weight(self.bids[key], strategy) * bid_utility(self.bids[key], bid, index)
                for key, bid in common["allocations"].items()) for index in range(3)))
        else:
            score = totals[0]
        academic = sum((row.audit_units * 18 + row.major_units // 25) * self.selected[row.section.id]
                       for row in self.options)
        user_soft = sum(self.preferences.values())
        competition = sum(competition_cost(row) * self.selected[key] for key, row in self.bids.items())
        burden = {"competition": 8, "robust": 3}.get(strategy, 4)
        objective = (score + academic - competition * burden - 25 * user_soft)
        risk_objective = None
        if strategy in ROBUST:
            risk_score, risk_objective = robust_objective(model, self.bids, self.points, strategy, common, utility_weight)
            objective = risk_score + academic - 25 * user_soft
        model.maximize(objective)
        solver, state = solver_options(self.cp_model, model, seconds=1.1 if risk_objective else .55)
        usable = state in {self.cp_model.OPTIMAL, self.cp_model.FEASIBLE}
        solution = self._solution(solver) if usable else common
        allocations = solution["allocations"]
        scores = {name: sum(utility_weight(self.bids[key], strategy) * bid_utility(self.bids[key], bid, i)
                            for key, bid in allocations.items()) for i, name in enumerate(SCENARIOS)}
        status = solver.status_name(state)
        bounds = self.bounds if self.goals_proven else (sum(allocations.values()), self.policy.budget)
        if bounds[0] == self.policy.budget:
            bounds = (self.policy.budget, self.policy.budget)
        components = {"academic": solver.value(academic), "competition_burden": solver.value(competition),
                      "soft_penalty": solver.value(user_soft)} if usable else {}
        payout = min(scores.values()) if strategy == "robust" else scores["reference"]
        value = solver.value(objective) if usable else None
        return {**solution, **usage_fields(self.policy.budget, sum(allocations.values()), bounds),
                "scenario_scores": scores, "policy_score": payout,
                "objective": value, "risk_objective": risk_objective, "objective_bound": ceil(solver.best_objective_bound) if usable else None,
                "objective_components": components,
                "solver_status": status, "solver_stages": {**self.stages, "utility": status},
                "optimality_scope": ("all_eligible_catalogue_candidates"
                                     if all(item == "OPTIMAL" for item in (*self.stages.values(), status))
                                     else "feasible_within_limit"),
                "solve_ms": round((perf_counter() - started) * 1000, 2)}
