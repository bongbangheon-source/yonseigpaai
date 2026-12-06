"""Aggregate frozen evaluation JSON without reading credentials or protected academic data."""

import argparse
import csv
import json
from collections import Counter
from math import comb
from pathlib import Path
from statistics import mean, quantiles


def quantile_summary(values):
    if not values:
        return None
    result = quantiles(values, n=100, method="inclusive") if len(values) > 1 else values * 99
    return {"p50": round(result[49], 3), "p95": round(result[94], 3), "p99": round(result[98], 3)}


def summarize(evaluation):
    rows = evaluation["rows"]
    groups = {}
    paired = Counter()
    modes = {}
    for section in ("basic", "hybrid"):
        items = [row[section] for row in rows if section in row]
        if not items:
            continue
        turns = [turn for item in items for turn in item.get("turns", [item])]
        all_providers = [turn.get("provider") or {} for turn in turns]
        charges = [stat for stat in all_providers if stat.get("external_calls")]
        costs = [call.get("cost_nanos", 0) for call in charges]
        ok = [row for row in rows if row.get(section, {}).get("passed")]
        for group in {row["group"] for row in rows}:
            counts = groups.setdefault(group, {})
            counts[section] = {"passed": sum(row["group"] == group for row in ok),
                               "total": sum(row["group"] == group for row in rows)}
        metrics = {"passed": len(ok), "total": len(items), "turns": len(turns),
                   "routes": Counter(t.get("route") or p.get("route", "NONE")
                                     for t, p in zip(turns, all_providers, strict=True)),
                   "provider_statuses": Counter(p.get("status", "NO_PROVIDER") for p in all_providers),
                   "results": Counter(item.get("status", "CONTRACT") for item in items),
                   "calls": len(charges), "case_calls": sum(any((turn.get("provider") or {}).get("external_calls")
                      for turn in item.get("turns", [item])) for item in items),
                   "settled": sum(c.get("ledger") == "settled" for c in charges),
                   "usd": round(sum(costs)/1e9, 9),
                   "average_call_nusd": mean(costs) if costs else 0,
                   "call_nusd_percentiles": quantile_summary(costs),
                   "input": sum(c.get("input_count", 0) for c in charges),
                   "cached": sum(c.get("cached_count", 0) for c in charges),
                   "output": sum(c.get("output_count", 0) for c in charges),
                   "reasoning": sum(c.get("reasoning_count", 0) for c in charges),
                   "turn_response_ms": quantile_summary([item["ms"] for item in turns]),
                   "provider_ms": quantile_summary([p["duration_ms"] for p in charges if "duration_ms" in p])}
        marks = [item["quality"] for item in items if "quality" in item]
        if marks:
            metrics["quality_rule_based"] = [round(mean(point for point in rubric if point is not None), 3)
                                             for rubric in zip(*marks, strict=True) if any(v is not None for v in rubric)]
        modes[section] = metrics
    for row in rows:
        if "hybrid" in row:
            paired[f"{int(row['basic'].get('passed', False))}{int(row['hybrid'].get('passed', False))}"] += 1
    disagreement = paired["01"] + paired["10"]
    p_value = min(1, 2*sum(comb(disagreement, k) for k in range(min(paired["01"], paired["10"])+1))
                  / 2**disagreement)
    return {"scope": evaluation["scope"], "hash": evaluation["definition"]["hash"], "groups": groups,
            "modes": modes, "paired": dict(paired), "mcnemar_exact": p_value}


def monthly_csv(report, path):
    hybrid = report["modes"]["hybrid"]
    rate = hybrid["case_calls"] / hybrid["total"]
    average = hybrid["average_call_nusd"]
    high = hybrid["call_nusd_percentiles"]["p95"]
    with path.open("x", newline="", encoding="utf-8") as output:
        csvwriter = csv.writer(output)
        csvwriter.writerow(("monthly_users", "requests", "basic_usd", "hybrid_usd", "high_usage_usd"))
        for users in (100, 500, 1000, 5000, 10000):
            for requests in (10, 30, 50, 100):
                volume = users * requests
                csvwriter.writerow((users, requests, "0", f"{volume*rate*average/1e9:.6f}",
                                     f"{volume*high/1e9:.6f}"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="+")
    parser.add_argument("--csv", type=Path)
    arguments = parser.parse_args()
    reports = [summarize(json.loads(path.read_text(encoding="utf-8"))) for path in arguments.input]
    if arguments.csv:
        (counsel,) = [report for report in reports if report["scope"] == "counseling"]
        monthly_csv(counsel, arguments.csv)
    print(json.dumps(reports, ensure_ascii=False))
