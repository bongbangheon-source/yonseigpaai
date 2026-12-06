"""Competition evidence and explicitly conditional integer bid bounds."""

from collections import Counter
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from itertools import pairwise
from math import exp, sqrt
from random import Random
from statistics import fmean

from apps.api.mileage_history import aggregate_terms, analyze_section

SCENARIOS = ("lower", "reference", "higher")
STRATEGIES = ("balanced", "required", "competition", "credits", "preference", "robust")
COMPETITION_VERSION = "continuous-relative-bids-v1"
RECENCY_HALF_LIFE = 2
RECENCY_VERSION = f"regular-term-half-life-{RECENCY_HALF_LIFE}"
ANCHORS = ((0, .10), (.50, .20), (.75, .30), (.90, .40), (1, .50), (1.10, .60),
           (1.25, .70), (1.50, .80), (2, .90), (3, .98), (5, 1))
LEVELS = ("very_low", "low", "below_quota", "near_quota", "slightly_over", "moderate",
          "elevated", "high", "very_high", "extreme")


def competition_level(ratio):
    if ratio is None:
        return "unknown"
    return LEVELS[sum(ratio >= threshold for threshold, _ in ANCHORS[1:-1])]


def continuous_target(ratio, relative=None, tail_fraction=None):
    """Monotonic policy target as a fraction of the official cap."""
    base = .5
    if ratio is not None:
        base = next((low + (high - low) * (ratio - start) / (end - start)
                     for (start, low), (end, high) in pairwise(ANCHORS)
                     if start <= ratio < end), 1.0 if ratio >= 5 else .1)
    if relative is not None:
        # Tail constrains the same bid evidence, so blend within its share.
        pressure = relative if tail_fraction is None else .85 * relative + .15 * tail_fraction
        base = .7 * base + .3 * pressure
    return min(1., max(.0, base))


def regular_index(term):
    year, semester = term.split("-")
    return int(year) * 2 + int(semester) - 1 if semester in {"1", "2"} else None


@dataclass(frozen=True)
class BidSummary:
    count: int
    minimum: int
    maximum: int
    total_bounds: tuple[int, int]
    cap: int

    @classmethod
    def from_observation(cls, row):
        if not row or row.get("aggregate_suppressed"):
            return None
        n, a, b, mean, cap = (row.get(key) for key in
                              ("applicants", "application_min", "application_max", "application_mean", "per_course_cap"))
        if not all(type(v) is int for v in (n, a, b, cap)) or n < 5 or not 1 <= a <= b <= cap <= 36 or mean is None:
            return None
        mean = Decimal(str(mean))
        low = int(((mean - Decimal(".005")) * n).to_integral_value(rounding=ROUND_CEILING))
        high = int(((mean + Decimal(".005")) * n).to_integral_value(rounding=ROUND_CEILING)) - 1
        low, high = max(low, (n - 1) * a + b), min(high, a + (n - 1) * b)
        return cls(n, a, b, (low, high), cap) if low <= high else None

    def valid(self, histogram):
        return (bool(histogram) and all(type(k) is int and type(v) is int and v > 0 for k, v in histogram.items())
                and min(histogram) == self.minimum and max(histogram) == self.maximum
                and sum(histogram.values()) == self.count
                and self.total_bounds[0] <= sum(k * v for k, v in histogram.items()) <= self.total_bounds[1])

    def count_bounds(self, lo, hi):
        """Exact count extrema for a point or interval, with both observed endpoints fixed."""
        if self.minimum == self.maximum:
            n = self.count if lo <= self.minimum <= hi else 0
            return n, n
        a, b = self.minimum, self.maximum
        lower, upper = max(a, lo), min(b, hi)
        if lower > upper:
            return 0, 0
        if (lower, upper) == (a, b):
            return self.count, self.count
        fixed = int(lo <= a <= hi) + int(lo <= b <= hi)
        remaining = self.count - 2
        low, high = (value - a - b for value in self.total_bounds)
        possible = []
        for inside in range(remaining + 1):
            outside = remaining - inside
            starts = range(outside + 1) if lower > a and upper < b else (outside,) if lower > a else (0,)
            for before in starts:
                after = outside - before
                minimum = before * a + inside * lower + after * (upper + 1)
                maximum = before * (lower - 1) + inside * upper + after * b
                if minimum <= high and maximum >= low:
                    possible.append(inside + fixed)
                    break
        return min(possible), max(possible)

    def sample(self, rng: Random, shape="mixed"):
        """A feasible synthetic histogram. The sampler is deliberately non-uniform."""
        a, b = self.minimum, self.maximum
        if a == b:
            return {a: self.count}
        total = rng.randint(*self.total_bounds) - a - b
        result = Counter((a, b))
        mean = (total + a + b) / self.count
        for remaining in range(self.count - 3, -1, -1):
            values = range(max(a, total - remaining * b), min(b, total - remaining * a) + 1)
            center = {"middle": mean, "high": b, "low": a}.get(shape)
            weights = ([exp(-abs(x - center)) for x in values] if center is not None else
                       [1 + min(x - a, b - x) ** -1 if a < x < b else 4 for x in values]
                       if shape == "polar" else None)
            point = rng.choices(values, weights=weights)[0] if weights else rng.choice(values)
            result[point] += 1
            total -= point
        histogram = dict(result)
        if not self.valid(histogram):
            raise RuntimeError("invalid_synthetic_histogram")
        return histogram


def weighted_history(rows, target, *, half_life=RECENCY_HALF_LIFE, strategy="weighted"):
    index = regular_index(target["term"])
    pool = []
    for row in rows:
        previous = regular_index(row["term"])
        obs = row.get("observation") or {}
        n, quota = obs.get("applicants"), obs.get("quota")
        if (index is None or previous is None or previous >= index or row["status"] != "open"
                or obs.get("aggregate_suppressed") or n is None or 0 < n < 5 or not quota):
            continue
        similarity = 1. if row["campus"] == target["campus"] else .4
        if row["campus"] == target["campus"] and row["section_key"] == target["section_key"]:
            similarity *= 2
        cap = obs.get("per_course_cap")
        if cap and target.get("target_cap"):
            similarity *= .5 + .5 * min(cap, target["target_cap"]) / max(cap, target["target_cap"])
        pool.append((row, obs, index - previous, similarity))
    if not pool:
        return {"recent_weighted_competition": None, "normalized_mean_mileage": None,
                "historical_observation_count": 0, "latest_observation_term": None,
                "competition_trend": None, "competition_volatility": None, "possible_upper_tail": None}
    if strategy == "season" and any(distance % 2 == 0 for _, _, distance, _ in pool):
        pool = [item for item in pool if item[2] % 2 == 0]
    if strategy in {"latest", "latest_two"}:
        distances = sorted({item[2] for item in pool})[:1 if strategy == "latest" else 2]
        pool = [item for item in pool if item[2] in distances]
    terms = {}
    ratios, means, tails = [], [], []
    for row, obs, distance, similar in pool:
        ratio = obs["applicants"] / obs["quota"]
        terms.setdefault(distance, []).append((ratio, similar))
        weight = similar * (2 ** (-distance / half_life) if half_life else 1.)
        ratios.append((ratio, weight))
        cap, mean = obs.get("per_course_cap"), obs.get("application_mean")
        if cap and mean is not None:
            means.append((mean / cap, weight))
        summary = BidSummary.from_observation(obs)
        if summary and summary.maximum == summary.cap:
            bound = possible_bid_tail(summary.count, summary.minimum, summary.maximum, mean, summary.cap)
            tails.append((bound[0] / summary.count, weight))

    def average(values):
        return sum(value * weight for value, weight in values) / sum(weight for _, weight in values) if values else None

    per_term = [average(terms[distance]) for distance in sorted(terms, reverse=True)]
    value = average(ratios)
    volatility = sqrt(fmean((item - fmean(per_term)) ** 2 for item in per_term)) if len(terms) > 1 else None
    trend = None
    if len(terms) >= 3:
        changes = [b - a for a, b in pairwise(per_term)]
        trend = ("increasing" if all(delta > .05 for delta in changes) else
                 "decreasing" if all(delta < -.05 for delta in changes) else
                 "recent_spike" if changes[-1] > max(.25, 2 * (volatility or 0) / 3) else
                 "recent_drop" if changes[-1] < -max(.25, 2 * (volatility or 0) / 3) else
                 "volatile" if volatility > .20 else "stable")
    return {"recent_weighted_competition": value, "normalized_mean_mileage": average(means),
            "historical_observation_count": len(pool), "latest_observation_term": max(item[0]["term"] for item in pool),
            "competition_trend": trend, "competition_volatility": volatility, "possible_upper_tail": average(tails)}


def joint_competition(rows, target, cap):
    reference = competition_reference(rows, target, cap)
    weighted = weighted_history(rows, {**target, "target_cap": cap})
    ratio = weighted["recent_weighted_competition"]
    center = continuous_target(ratio, weighted["normalized_mean_mileage"], weighted["possible_upper_tail"])
    volatility = weighted["competition_volatility"]
    width = min(.25, .10 + (volatility or 0) * .15) if ratio is not None else .25
    targets = tuple(max(1, min(cap, round(cap * value))) for value in (center - width, center, center + width))
    return {**reference, **weighted, "competition_level": competition_level(ratio),
            "competition_ratio": ratio, "feasible_distribution_bounds": reference["possible_tail"],
            "policy_targets": targets, "recency_policy": RECENCY_VERSION, "competition_policy": COMPETITION_VERSION}


def possible_bid_tail(count, minimum, maximum, displayed_mean, threshold):
    """Feasible tail count under integer bids and a mean rounded to two places."""
    mean = Decimal(str(displayed_mean))
    if count <= 0 or not 1 <= minimum <= maximum <= 36 or not minimum <= mean <= maximum:
        return None
    low = int(((mean - Decimal("0.005")) * count).to_integral_value(rounding=ROUND_CEILING))
    high = int(((mean + Decimal("0.005")) * count).to_integral_value(rounding=ROUND_CEILING)) - 1
    if minimum == maximum:
        if not low <= count * minimum <= high:
            return None
        fixed = count if threshold <= minimum else 0
        return fixed, fixed
    if count < 2 or high < (count - 1) * minimum + maximum or low > minimum + (count - 1) * maximum:
        return None
    if threshold <= minimum or threshold > maximum:
        fixed = count if threshold <= minimum else 0
        return fixed, fixed
    # Fix one observation at each observed endpoint. For any tail count, the
    # remaining bins can attain every integer sum between the two extrema.
    remaining = count - 2
    endpoints = minimum + maximum
    upper = min(remaining, (high - endpoints - remaining * minimum) // (threshold - minimum))
    lower = max(0, -((endpoints + remaining * (threshold - 1) - low) // (maximum - threshold + 1)))
    return (lower + 1, upper + 1) if lower <= upper else None


def competition_reference(rows, target, cap):
    historical = [analyze_section(row) for row in rows if row["term"] < target["term"] and row["status"] == "open"]
    campus = [row for row in historical if row["campus"] == target["campus"]]
    comparable = [row for row in campus if row["level"] == 1]
    latest = max((row["term"] for row in comparable), default=None)
    # An equal section key is a teaching-slot reference. Instructor identity
    # and continuity of the operating conditions remain unverified.
    same_key = max((row for row in comparable if row["section_key"] == target["section_key"]),
                   key=lambda row: row["term"], default=None)
    population = campus if latest else historical
    course = next((row for row in aggregate_terms(population) if row["comparable_sections"]), None)
    all_campuses = not latest and course is not None
    if all_campuses:
        at_term = [row for row in population if row["level"] == 1 and row["term"] == course["term"]]
        quota = sum(row["observation"]["quota"] for row in at_term)
        applicants = sum(row["observation"]["applicants"] for row in at_term)
        course = {"term": course["term"], "campus": None, "quota": quota, "applicants": applicants,
                  "comparable_sections": len(at_term), "application_ratio": applicants / quota}
    ratio = same_key["metrics"]["application_ratio"] if same_key else course["application_ratio"] if course else None
    observed = same_key["observation"] if same_key else None
    relative = (observed["application_mean"] / observed["per_course_cap"]
                if observed and observed["per_course_cap"] and observed["application_mean"] is not None else None)
    bounds = None
    if observed and all(observed.get(key) is not None for key in ("application_min", "application_max", "application_mean")):
        threshold = observed["application_max"]
        pair = possible_bid_tail(observed["applicants"], observed["application_min"], threshold,
                                 observed["application_mean"], threshold)
        if pair:
            bounds = {"minimum_count": pair[0], "maximum_count": pair[1], "threshold": threshold,
                      "assumption": "integer_half_up_two_places", "observed_distribution": False}
    return {"basis": "same_section_key" if same_key else "course_all_campuses" if all_campuses else
                     "course_same_campus" if course else "unknown", "ratio": ratio, "section": same_key,
            "course": course, "relative_mean": relative, "target_cap": cap, "possible_tail": bounds,
            "historical_terms": sorted({row["term"] for row in population if row["level"] == 1}),
            "professor_identity": "unverified", "cutoff": None}


def policy_targets(cap, ratio):
    """Illustrative coverage targets from fractions of the target section's cap."""
    numerator = 2 if ratio is None else 3 if ratio > 1 else 1
    return tuple(max(1, (cap * weight + 3) // 4) for weight in (numerator - 1, numerator, numerator + 1))
