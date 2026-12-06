"""Deterministic analysis of scoped historical registration evidence."""

from collections import defaultdict
from math import fsum

PORTAL = "https://underwood1.yonsei.ac.kr/com/lgin/SsoCtr/initExtPageWork.do?link=handbList&locale=ko"


def historical_metrics(*, quota=None, applicants=None, admitted=None, registered=None):
    """All given counts must describe one term, round and quota group."""
    comparable = bool(quota) and applicants is not None
    return {
        "application_ratio": applicants / quota if comparable else None,
        "excess_applicants": max(0, applicants - quota) if comparable else None,
        "historical_selection_rate": admitted / applicants if applicants and admitted is not None else None,
        "enrollment_utilization": registered / quota if quota and registered is not None else None,
    }


def allocation_evidence(*, applicants=None, admitted=None, official_cutoff=None, bins=(), group="total",
                        complete_distribution=False, cutoff_interval=None):
    """Analyze one verified group's aggregate or exact point bins, preserving incomplete coverage."""
    points = set()
    if cutoff_interval is not None and not 1 <= cutoff_interval[0] <= cutoff_interval[1] <= 36:
        raise ValueError("invalid_cutoff_interval")
    if admitted is not None and (admitted < 0 or applicants is not None and admitted > applicants):
        raise ValueError("invalid_allocation_total")
    for bid, count, selected in bins:
        if bid in points or not 0 <= selected <= count or not 1 <= bid <= 36:
            raise ValueError("invalid_allocation_bin")
        points.add(bid)
    winners = [bid for bid, _, selected in bins if selected]
    if complete_distribution and (applicants is not None and sum(count for _, count, _ in bins) != applicants
                                  or admitted is not None and sum(selected for _, _, selected in bins) != admitted):
        raise ValueError("conflicting_allocation_totals")
    cutoff = official_cutoff if official_cutoff is not None else min(winners, default=None) if complete_distribution else None
    if cutoff is not None and (not 1 <= cutoff <= 36 or winners and min(winners) < cutoff
                               or complete_distribution and winners and cutoff != min(winners)):
        raise ValueError("conflicting_cutoff")
    cutoff_type = "UNKNOWN"
    if cutoff_interval is not None and cutoff is None:
        cutoff_type = "INTERVAL_ONLY"
    if cutoff is not None:
        if cutoff_interval is not None and not cutoff_interval[0] <= cutoff <= cutoff_interval[1]:
            raise ValueError("conflicting_cutoff_interval")
        if any(bid == cutoff and 0 < selected < count for bid, count, selected in bins):
            cutoff_type = "TIE_DEPENDENT"
        elif group != "total":
            cutoff_type = "GROUP_SPECIFIC_CUTOFF"
        else:
            cutoff_type = "OFFICIAL_CUTOFF" if official_cutoff is not None else "DERIVED_FROM_VERIFIED_ALLOCATION"
    rates = [{"mileage": bid, "applicants": count, "admitted": selected, "historical_rate": selected / count}
             for bid, count, selected in sorted(bins)
             if count >= 5 and not (1 <= selected <= 4 or 1 <= count - selected <= 4)]
    return {"cutoff": cutoff, "cutoff_type": cutoff_type, "group": group, "rates": rates,
            "distribution_complete": complete_distribution, "cutoff_interval": cutoff_interval,
            "level": 3 if rates else 2 if cutoff is not None or admitted is not None or cutoff_interval is not None else 0}


def analyze_section(section):
    observation = section["observation"]
    counts = observation or {}
    metrics = historical_metrics(quota=counts.get("quota"), applicants=counts.get("applicants"))
    level = int(section["status"] == "open" and metrics["application_ratio"] is not None)
    return {**section, "metrics": metrics, "level": level,
            "source_url": PORTAL if observation else None,
            "cutoff": None, "cutoff_type": "UNKNOWN", "distribution": None,
            "admitted": None, "rejected": None, "registered": None, "waitlisted": None,
            "prediction": {"available": False, "probability": None, "reason": "verified_allocation_missing"}}


def aggregate_terms(items):
    grouped = defaultdict(list)
    for item in items:
        if item["status"] == "open":
            grouped[item["term"], item["campus"]].append(item)
    result = []
    for (term, campus), sections in sorted(grouped.items(), reverse=True):
        observed = [item["observation"] for item in sections if item["level"] == 1]
        quota = sum(row["quota"] for row in observed) if observed else None
        applicants = sum(row["applicants"] for row in observed) if observed else None
        means = [(row["application_mean"], row["applicants"]) for row in observed
                 if row["application_mean"] is not None and row["applicants"] > 0]
        weight = sum(count for _, count in means)
        result.append({"term": term, "campus": campus, "open_sections": len(sections),
                       "comparable_sections": len(observed), "quota": quota, "applicants": applicants,
                       "application_ratio": applicants / quota if observed else None,
                       "mean_application_mileage": fsum(mean * count for mean, count in means) / weight
                       if weight else None, "mean_weight_applicants": weight})
    return result
