"""Bounded first-year strategies over independently validated timetable candidates."""

from dataclasses import dataclass
from functools import lru_cache

VERSION = "freshman-dynamic-v1"
DYNAMIC = {"F9", "F11"}


@dataclass(frozen=True)
class Action:
    key: str
    course: str
    credits: float
    required: int
    academic: int
    preference: int
    pressure: float | None


@dataclass(frozen=True)
class Policy:
    initial: tuple
    candidates: tuple
    dynamic: bool = False
    robust: bool = False


def ordered(rows, candidate, replacements, *, robust=False):
    def score(key):
        row = rows[key]
        depth = replacements.get(row.course, 1)
        loss = (1 + row.academic + row.credits / 3) / depth
        exposure = row.pressure if row.pressure is not None else .75
        return -row.required, -loss * (1 + exposure if robust else 1), -row.preference, key
    return tuple(sorted(candidate, key=score))


def next_actions(rows, candidates, won, unavailable, *, robust=False, target=None):
    """Only selected/observed state is visible; no simulated deadlines enter here."""
    best = ()
    best_score = None
    compatible = [plan for plan in candidates if won.issubset(plan)]
    depths = {}
    for key in {key for plan in compatible for key in plan} - won - unavailable:
        row = rows[key]
        depths[row.course] = depths.get(row.course, 0) + 1
    for plan in compatible:
        pending = set(plan) - won - unavailable
        items = tuple(rows[key] for key in sorted(pending))
        attainable = sum(row.credits for row in items) + sum(rows[key].credits for key in sorted(won))
        value = (sum(row.required for row in items),
                 -abs(target - attainable) if target is not None else attainable,
                 sum(row.academic for row in items),
                 -sum(row.pressure if row.pressure is not None else .75 for row in items) if robust else 0,
                 sum(row.preference for row in items), len(items))
        if best_score is None or value > best_score:
            best_score = value
            best = ordered(rows, pending, depths, robust=robust)
    return best


def execute(rows, policy, held, deadlines, durations, delay, *, blocked=frozenset(), selector=None):
    won, rejected = frozenset(held), frozenset(blocked)
    pending = tuple(key for key in policy.initial if key not in won and key not in rejected)
    steps, elapsed = [], delay
    if selector is None:
        def selector(fixed, excluded):
            return next_actions(rows, policy.candidates, fixed, excluded, robust=policy.robust)
    for duration in durations:
        if not pending:
            break
        key, *pending = pending
        elapsed += duration
        success = elapsed < deadlines[key]
        steps.append((key, success))
        if success:
            won = won | {key}
        else:
            rejected = rejected | {key}
        if policy.dynamic:
            pending = selector(won, rejected)
    return won, tuple(steps)


def cached_selector(rows, policy, target):
    @lru_cache(maxsize=4096)
    def choose(won, rejected):
        return next_actions(rows, policy.candidates, won, rejected, robust=policy.robust, target=target)
    return choose


def actions_for(candidates, priorities):
    rows = {}
    for plan in candidates:
        for section in plan["sections"]:
            key = section["id"]
            if key in rows:
                continue
            values = priorities[key]
            ratio = values["history"]
            rows[key] = Action(key, section["course_code"], float(section["credits"]), values["required"],
                               values["academic"], values["preference"], ratio / (1 + ratio) if ratio is not None else None)
    return rows


def candidate_policies(rows, plans, held, target, baselines):
    base = plans[0]
    f8 = next_actions(rows, (base,), held, frozenset(), target=target)
    f10 = next_actions(rows, plans, held, frozenset(), target=target)
    f11 = next_actions(rows, plans, held, frozenset(), robust=True, target=target)
    return {**{name: Policy(tuple(order), (base,)) for name, order in baselines.items()},
            "F8": Policy(f8, (base,)), "F9": Policy(f8, plans, dynamic=True),
            "F10": Policy(f10, plans), "F11": Policy(f11, plans, dynamic=True, robust=True),
            "D": Policy(f10, plans, dynamic=True)}
