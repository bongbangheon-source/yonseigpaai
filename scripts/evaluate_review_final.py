"""Reopen matched bundles and compare calibration, hybrids, and synthetic boundaries."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from ml.review_comparison import compare, evaluate_pair
from ml.review_synthetic import boundary_fixture
from ml.review_training_data import private_path, split_manifest
from scripts.benchmark_review_final import experiment_split, select_size
from scripts.review_classifier import open_model, score_batches, write_json

BUNDLES = {"linear": "linear-128", "kobert": "kobert-frozen-128", "klue-roberta": "klue-roberta-frozen-128"}


def execute(folder):
    partitions, data_hash = experiment_split()
    parts = select_size(partitions, 128)
    test, validation = parts["test"], parts["validation"]
    boundaries = boundary_fixture()
    boundary_payload = "\n".join(json.dumps([row.text, row.targets()], sort_keys=True) for row in boundaries).encode()
    valid_scores, test_scores, boundary_scores, benchmark = {}, {}, {}, {}
    for family, name in BUNDLES.items():
        model, manifest = open_model(folder / name)
        if (manifest["split"] != split_manifest(parts) or manifest["dataset_sha256"] != data_hash
                or manifest["model"] != family or manifest["source"] != "synthetic"):
            raise ValueError("comparison_inputs_differ")
        started = perf_counter()
        valid_scores[family] = score_batches(model, validation)
        test_scores[family] = score_batches(model, test)
        boundary_scores[family] = score_batches(model, boundaries)
        benchmark[family] = {"validation_test_and_boundary_seconds": perf_counter() - started,
                             "trained_bundle": manifest["model_version"]}
        del model
    hybrids = compare(validation, valid_scores, test, test_scores)
    edge = {family: evaluate_pair(validation, valid_scores[family], boundaries, boundary_scores[family])
            for family in BUNDLES}
    return {"source": "synthetic", "split": split_manifest(parts), "dataset_sha256": data_hash,
            "boundary_sha256": sha256(boundary_payload).hexdigest(), "boundary_rows": len(boundaries),
            "boundary": edge, "comparison": hybrids, "benchmark": benchmark}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = execute(private_path(args.models))
    write_json(private_path(args.output), result)
    print(json.dumps({"source": result["source"], "boundary_rows": result["boundary_rows"], "models": {
        name: row["calibrated"]["topic_macro_f1"] for name, row in result["comparison"].items()
    }}))


if __name__ == "__main__":
    main()
