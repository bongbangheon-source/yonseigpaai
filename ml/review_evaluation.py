"""Leakage-safe temporal evaluation for an eventual approved dataset."""

from collections import Counter
from math import isfinite


def temporal_split(rows, *, validation_from, test_from, group_key="review_id"):
    if validation_from >= test_from:
        raise ValueError("invalid_holdout")
    partitions = {"train": [], "validation": [], "test": []}
    groups = {}
    for row in rows:
        date = row["date"]
        if not date or not row[group_key]:
            raise ValueError("unknown_split_identity")
        split = "test" if date >= test_from else "validation" if date >= validation_from else "train"
        if groups.setdefault(row[group_key], split) != split:
            raise ValueError("holdout_leakage")
        partitions[split].append(row)
    return partitions


def topic_metrics(examples, classes):
    counts = {}
    total = Counter()
    examples = list(examples)
    for topic in classes:
        matrix = Counter((topic in expected, topic in predicted) for expected, predicted in examples)
        tp, fp, fn = matrix[True, True], matrix[False, True], matrix[True, False]
        precision = tp / (tp + fp) if tp + fp else 0
        recall = tp / (tp + fn) if tp + fn else 0
        f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0
        total.update({"tp": tp, "fp": fp, "fn": fn})
        counts[topic] = {"precision": precision, "recall": recall, "f1": f1,
                         "tp": tp, "fp": fp, "fn": fn, "tn": matrix[False, False]}
    return {"by_topic": counts,
            "micro_f1": 2 * total["tp"] / (2 * total["tp"] + total["fp"] + total["fn"]) if total["tp"] else 0,
            "macro_f1": sum(item["f1"] for item in counts.values()) / len(counts) if counts else 0}


def calibration_diagnostics(rows, *, buckets=10):
    if not 1 <= buckets <= 100:
        raise ValueError("invalid_calibration_buckets")
    groups = [[] for _ in range(buckets)]
    unknown = Counter()
    for confidence, exact, expected_unknown, predicted_unknown in rows:
        if not isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError("invalid_confidence")
        groups[min(buckets - 1, int(confidence * buckets))].append((confidence, exact))
        unknown[expected_unknown, predicted_unknown] += 1
    count = sum(map(len, groups))
    error = sum(abs(sum(value - exact for value, exact in group)) for group in groups) / count if count else None
    return {"expected_calibration_error": error, "observed_count": count,
            "unknown_true_positive": unknown[True, True], "unknown_false_negative": unknown[True, False]}
