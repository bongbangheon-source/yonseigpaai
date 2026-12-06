"""Validate returned review annotations and report agreement without exporting text."""

import argparse
import json
from collections import Counter
from pathlib import Path

from ml.review_training_data import HEADS, ReviewExample, load_examples, private_path

IDENTITY = ("dataset_version", "review_id", "sentence_id", "course", "term", "text", "origin", "duplicate_groups")
REVIEWED = {"human_verified", "approved_for_training", "synthetic_gold", "conflict", "rejected"}


def identity(row):
    return tuple(getattr(row, field) for field in IDENTITY)


def validate_return(candidates, returned):
    accepted = {}
    for row in returned:
        original = candidates.get(row.sentence_id)
        if original is None or identity(row) != identity(original):
            raise ValueError("candidate_identity_changed")
        if row.sentence_id in accepted:
            raise ValueError("duplicate_returned_annotation")
        if row.review_state not in REVIEWED or not row.annotation_ref:
            raise ValueError("explicit_review_state_required")
        accepted[row.sentence_id] = row
    return accepted


def agreement(left, right):
    comparisons = {}
    for head in HEADS:
        left_values, right_values = Counter(), Counter()
        equal = 0
        for key in left.keys() & right.keys():
            a, b = left[key].get(head), right[key].get(head)
            if a is None or b is None:
                continue
            left_values[a] += 1
            right_values[b] += 1
            equal += a == b
        total = sum(left_values.values())
        if not total:
            continue
        observed = equal / total
        chance = sum(count * right_values[label] for label, count in left_values.items()) / total**2
        comparisons[head] = {"paired": total, "agree": equal, "kappa": (observed - chance) / (1 - chance)
                             if chance < 1 else None}
    return comparisons


def summarize(queue, reviewed, *, source_examples=None):
    candidates = {}
    for item in queue:
        row = ReviewExample.model_validate(item["annotation"])
        if row.sentence_id in candidates:
            raise ValueError("duplicate_candidate")
        if source_examples is None:
            if not row.review_id.startswith("syn-"):
                raise ValueError("review_use_not_approved")
        else:
            original = source_examples.get(row.sentence_id)
            if original is None or identity(row) != identity(original):
                raise ValueError("candidate_identity_changed")
        candidates[row.sentence_id] = row
    first = validate_return(candidates, reviewed[0])
    result = {"queue": len(candidates), "returned": len(first), "remaining": len(candidates) - len(first),
              "states": dict(Counter(row.review_state for row in first.values()))}
    if len(reviewed) == 2:
        second = validate_return(candidates, reviewed[1])

        def targets(rows):
            return {key: row.targets() for key, row in rows.items() if row.review_state not in {"conflict", "rejected"}}

        result.update(paired_candidates=len(first.keys() & second.keys()),
                      comparisons=agreement(targets(first), targets(second)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, required=True)
    parser.add_argument("--reviewed", type=Path, nargs="+", required=True)
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--grant", type=Path)
    args = parser.parse_args()
    if len(args.reviewed) not in {1, 2} or bool(args.dataset) != bool(args.grant):
        parser.error("one or two review files and a paired dataset/grant are supported")
    try:
        source = ({row.sentence_id: row for row in load_examples(
            args.dataset, source="authorized", operations=("label_review",), grant_path=args.grant,
        )} if args.dataset else None)
        queue = json.loads(private_path(args.queue).read_bytes())
        reviewed = []
        for path in args.reviewed:
            with private_path(path).open(encoding="utf-8") as handle:
                reviewed.append([ReviewExample.model_validate_json(line) for line in handle if line.strip()])
        print(json.dumps(summarize(queue, reviewed, source_examples=source), sort_keys=True))
    except (KeyError, TypeError, OSError, ValueError) as exc:
        parser.exit(2, f"Review annotations failed ({type(exc).__name__}).\n")


if __name__ == "__main__":
    main()
