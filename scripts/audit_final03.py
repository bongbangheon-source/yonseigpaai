"""Independent exhaustive and walk-forward verification for FINAL-03."""

from collections import Counter, defaultdict
from decimal import Decimal
from itertools import combinations, product
from random import Random
from statistics import fmean
from types import SimpleNamespace

from apps.api.enrollment import MileageChoice, MileagePolicy
from apps.api.mileage_allocation import BidOption
from apps.api.mileage_joint import JointProblem
from apps.api.mileage_policy_analysis import BidSummary, regular_index
from apps.api.planning import Meeting, TimetableSection
from apps.api.timetable_inputs import PersonalTimetableRequest
from scripts.verify_joint_mileage import errors, usable


def small_audit():
    rows = []
    rng = Random(57420)
    for case in range(40):
        count = 3 + case % 3
        requested = 1 + case % 3
        cap = 2 + case % 4
        caps = [rng.randrange(1, cap + 1) for _ in range(count)]
        slots = [(i % 3, 780 + 60 * (i // 3)) for i in range(count)]
        if case % 4 == 0:
            slots[1] = slots[0]
        codes = [f"ECO{1100+i}" for i in range(count)]
        keys = codes.copy()
        if case % 5 == 0:
            codes[2] = codes[1]
        required = {codes[0]} if case % 2 else set()
        banned = {keys[-1]} if case % 7 == 0 else set()
        if case % 11 == 5 and requested > 1:
            banned = set(keys[1:])
        floor = {keys[0]: min(2, caps[0])} if case % 5 == 1 else {}
        lock = {keys[0]: 1} if case % 5 == 2 else {}
        budget = rng.randrange(3, 13)
        daily = 1 if case % 6 == 0 else None
        policy = MileagePolicy(budget=budget, maximum_credits=requested * 300,
                               maximum_courses=requested, maximum_full_cap=1, full_cap=cap)
        settings = PersonalTimetableRequest(term="2026-2", target=3 * requested, minimum=3 * requested,
                                           maximum=3 * requested, max_daily_courses=daily)
        options, bids = {}, {}
        for key, code, amount, (day, start) in zip(keys, codes, caps, slots, strict=True):
            section = TimetableSection(id=key, course=code, credits=3,
                                       meetings=[Meeting(day=day, start=start, end=start+50, campus="sinchon",
                                                         mode="campus")])
            options[key] = SimpleNamespace(section=section, row={"campus": "sinchon", "instructor_names": []},
                                           major_units=0, audit_units=0, review_score=None)
            if key not in banned:
                goals = (1, max(1, amount // 2), amount)
                bids[key] = BidOption(MileageChoice(section=key, course=code, cap=amount, minimum=1,
                                                    priority=1, credits=300), goals, (1, 0, 0, 0, 3))
        ctx = SimpleNamespace(options=options, excluded={k: ["excluded"] if k in banned else [] for k in keys},
                              settings=settings, required=required, required_sections=set(), substitutes={},
                              term_cap={"effective": Decimal(requested * 3)})
        best, tied = None, 0
        for chosen in combinations(bids, requested):
            idx = [keys.index(key) for key in chosen]
            courses, times = {codes[i] for i in idx}, {slots[i] for i in idx}
            if (len(courses) != requested or len(times) != requested or not required <= courses
                    or not floor.keys() | lock.keys() <= set(chosen)
                    or daily and len({j[0] for j in times}) != requested):
                continue
            for points in product(*(range(1, bids[k].choice.cap + 1) for k in chosen)):
                allocation = dict(zip(chosen, points, strict=True))
                if (sum(points) > budget or points.count(cap) > 1
                        or any(allocation[k] < floor[k] for k in floor)
                        or any(allocation[k] != lock[k] for k in lock)):
                    continue
                score = 0
                for key, amount in allocation.items():
                    _, center, maximum = bids[key].targets
                    utility = min(amount, center) * (120 // center) + 2 * max(0, amount - center)
                    cost = round(30 * center / maximum) + maximum - 1
                    score += 7 * utility - 4 * cost
                rank = sum(points), score
                if best is None or rank > best:
                    best, tied = rank, 1
                elif rank == best:
                    tied += 1
        model = JointProblem(ctx, bids, policy, lock, floor, ())
        whole = model.hard_usage()
        answer = model.solve("balanced")
        actual = (answer["allocated_mileage"], answer["objective"]) if answer else None
        assert actual == best and whole["maximum"] == (best[0] if best else None), (case, best, actual)
        rows.append({"id": case, "caps": caps, "courses": codes, "slots": slots, "budget": budget,
                     "number_selected": requested, "required": sorted(required), "banned": sorted(banned),
                     "lock": lock, "floor": floor, "independent": best, "solver": actual, "tied_optima": tied})
    return rows


HISTORY = {"H0_equal": ("all", 0), "H1_latest": ("latest", 0), "H2_same_season": ("season", 0),
           **{f"H3_half_{n}": ("all", n) for n in (1, 2, 3, 4, 6, 8)},
           "H4_season_decay": ("season_weight", 2), "H5_shrink": ("shrink", 2)}


def estimate(past, target, scheme, half_life):
    target_index = regular_index(target["term"])
    weighted = [(target_index - regular_index(row["term"]), row) for row in past]
    if scheme == "latest":
        distance = min(item[0] for item in weighted)
        weighted = [item for item in weighted if item[0] == distance]
    if scheme == "season":
        season = [item for item in weighted if item[0] % 2 == 0]
        weighted = season or weighted
    def average(items):
        total = weight_sum = 0.
        for distance, row in items:
            weight = 2 ** (-distance / half_life) if half_life else 1.
            if scheme == "season_weight" and distance % 2 == 0:
                weight *= 1.7
            total += weight * row["observation"]["applicants"] / row["observation"]["quota"]
            weight_sum += weight
        return total / weight_sum
    overall = average(weighted)
    if scheme == "shrink":
        matches = [item for item in weighted if item[1]["section_key"] == target["section_key"]
                   and item[1].get("instructor_names") and item[1]["instructor_names"] == target.get("instructor_names")]
        if matches:
            return (len(matches) * average(matches) + 3 * overall) / (len(matches) + 3)
    return overall


def history_audit(rows):
    course = defaultdict(list)
    observations = [row for row in rows if usable(row)]
    for row in observations:
        course[row["course_code"], row["campus"]].append(row)
    pairs = defaultdict(lambda: defaultdict(list))
    missing = Counter()
    for row in observations:
        term = regular_index(row["term"])
        past = [item for item in course[row["course_code"], row["campus"]] if regular_index(item["term"]) < term]
        if not past:
            missing[row["term"]] += 1
            continue
        assert all(regular_index(item["term"]) < term for item in past)
        actual = row["observation"]["applicants"] / row["observation"]["quota"]
        for name, (scheme, half) in HISTORY.items():
            pairs[name][row["term"]].append((estimate(past, row, scheme, half), actual))
    final = max(row["term"] for row in observations)
    before = {name: [value for term, sample in years.items() if term < final for value in sample]
              for name, years in pairs.items()}
    selection = min(before, key=lambda name: errors(before[name])["mae"])
    return {"final_term": final, "selection": selection, "production_changed": False,
            "missing": dict(missing),
            "schemes": {name: {"development": errors(before[name]),
                               "by_term": {term: errors(samples) for term, samples in sorted(years.items())},
                               "final_top_decile_mae": fmean(abs(a - b) for a,b in
                                   sorted(years[final], key=lambda pair: pair[1], reverse=True)[:max(1,len(years[final])//10)])}
                        for name, years in pairs.items()},
            "compatible_histogram_count": sum(BidSummary.from_observation(row["observation"]) is not None for row in observations)}
