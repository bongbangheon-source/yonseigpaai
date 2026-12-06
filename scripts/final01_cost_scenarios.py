"""Compute model-only monthly USD scenarios from measured FINAL-01 aggregate charges."""

import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path


def costs(evidence, share, model_first_share=Decimal(1)):
    observed = [Decimal(row["cost_nanos"]) for row in evidence["outcomes"] if row.get("ledger") == "settled"]
    if not observed or any(not Decimal(0) <= rate <= Decimal(1) for rate in (share, model_first_share)):
        raise ValueError("settled_usage_and_valid_share_required")
    mean = sum(observed) / (len(observed) * Decimal(1_000_000_000))
    for users in (100, 500, 1000, 5000, 10000):
        for requests in (10, 30, 50, 100):
            full = mean * users * requests
            yield users, requests, "0.00", format(full * model_first_share, ".6f"), format(full * share, ".6f")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--hybrid-share", required=True, type=Decimal)
    parser.add_argument("--model-first-share", default=Decimal(1), type=Decimal)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("monthly_users", "requests_per_user", "basic_usd", "model_first_usd", "hybrid_usd"))
        evidence = json.loads(args.evidence.read_text(encoding="utf-8-sig"))
        writer.writerows(costs(evidence, args.hybrid_share, args.model_first_share))
