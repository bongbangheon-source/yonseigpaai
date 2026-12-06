"""Run matched local model comparisons on repository-authored synthetic reviews."""

import argparse
import json
from hashlib import sha256
from math import prod
from pathlib import Path
from statistics import median
from time import perf_counter

from ml.review_synthetic import fixture
from ml.review_training_data import (
    components,
    fingerprint,
    make_split,
    private_path,
    sha_file,
    split_manifest,
)
from scripts.review_classifier import TrainingConfig, model_run, open_model, write_json

PRETRAINED = {
    "kobert": ("skt/kobert-base-v1", "359874884642d748079d4dd4ff547f2cdbff67d6",
               "34b2bf661d5e9365f1f6b213922d6a97de5cef2fc3ce609abe5e43db8a11353f"),
    "klue-roberta": ("klue/roberta-base", "02f94ba5e3fcb7e2a58a390b8639b0fac974a8da",
                     "0833ea5b78f6d45cc713d097ebd8206d30c892ddbb46ae6c6122aae2efcb7c59"),
}
SIZES = (500, 1000, 3000, 5000)
SEED = 42


def group_prefix(rows, limit):
    ranked = sorted(components(rows), key=lambda group: fingerprint(f"{SEED}:{group[0].sentence_id}"))
    selected = []
    for group in ranked:
        if len(selected) + len(group) > limit:
            break
        selected.extend(group)
    if not selected:
        raise ValueError("empty_group_prefix")
    return selected


def experiment_split(mode="group"):
    rows = fixture(reviews=1800 if mode == "group" else 400)
    split = make_split(rows, mode=mode, seed=SEED, validation_from="2024-1",
                       test_from="2025-1", validation_courses=["ECO1004"], test_courses=["ECO1005"])
    owners = {}
    for name in ("train", "validation", "test", "excluded"):
        for row in split[name]:
            keys = [("review", row.review_id), ("text", fingerprint(row.text)),
                    *(("duplicate", item) for item in row.duplicate_groups)]
            if any(owners.setdefault(key, name) != name for key in keys):
                raise ValueError("evaluation_partition_leakage")
    data_hash = sha256()
    for row in rows:
        payload = row.model_dump(mode="json")
        payload.update(topics=sorted(row.topics), negative_topics=sorted(row.negative_topics))
        data_hash.update((json.dumps(payload, sort_keys=True) + "\n").encode())
    return split, data_hash.hexdigest()


def select_size(split, size):
    return split | {"train": group_prefix(split["train"], size),
                    "validation": group_prefix(split["validation"], 128),
                    "test": group_prefix(split["test"], 128)}


def pretrained_info(kind, directory):
    from safetensors import safe_open
    from transformers import AutoConfig

    from ml.review_transformer import load_review_tokenizer

    model_id, revision, expected = PRETRAINED[kind]
    weights = directory / "model.safetensors"
    digest = sha_file(weights)
    if digest != expected:
        raise ValueError("unexpected_pretrained_weights")
    config = AutoConfig.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
    tokenizer = load_review_tokenizer(directory)
    with safe_open(weights, framework="pt", device="cpu") as handle:
        tensor_names = handle.keys()
        parameters = sum(prod(handle.get_slice(key).get_shape()) for key in tensor_names)
    return {"model_id": model_id, "revision": revision, "weights_sha256": digest, "bytes": weights.stat().st_size,
            "type": config.model_type, "tokenizer": type(tokenizer).__name__, "tokenizer_max_length": tokenizer.model_max_length,
            "positions": config.max_position_embeddings, "weight_elements": parameters,
            "files": {path.name: sha_file(path) for path in sorted(directory.iterdir()) if path.is_file()}}


def measure_bundle(folder, held_out, *, repeats=20):
    model, manifest = open_model(folder)
    test = [row.text for row in held_out[:32]]
    model.scores(test[:1])
    one, batches = [], []
    for index in range(repeats):
        started = perf_counter()
        model.scores(test[index % len(test):index % len(test) + 1])
        one.append((perf_counter() - started) * 1000)
        if index % 4 == 0:
            started = perf_counter()
            model.scores(test)
            batches.append(len(test) / (perf_counter() - started))
    return {"model_version": manifest["model_version"], "single_repetitions": len(one),
            "single_p50_ms": median(one), "single_p95_ms": sorted(one)[(19 * len(one) + 19) // 20 - 1],
            "batch_repetitions": len(batches), "batch_median_per_second": median(batches)}


def run_training(output, run, *, size, encoder=None, mode="group", full=False):
    split, data_hash = experiment_split(mode)
    partitions = select_size(split, size)
    freeze = {"dataset_sha256": data_hash, "split": split_manifest(partitions), "source": "synthetic"}
    if len(partitions["train"]) != size and mode == "group":
        raise ValueError("unexpected_training_size")
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output.parent / f"{output.name}-frozen.json", freeze)
    config = TrainingConfig(seed=SEED, epochs=2 if full else 1, batch_size=8, max_length=96,
                            learning_rate=2e-5 if full else .002, freeze_encoder=encoder is not None and not full)
    info = pretrained_info(run, encoder) if encoder else None
    meta, result = model_run(partitions, output, run, config, source="synthetic", data_hash=data_hash, encoder=encoder)
    result = {key: result[key] for key in ("metrics", "training_seconds", "bytes", "reload_max_error", "peak_process_ram",
                                          "peak_vram", "load_seconds", "training_history")}
    result.update(pretrained=info, split=meta["split"], frozen_encoder=config.freeze_encoder,
                  inference=measure_bundle(output, partitions["test"]))
    write_json(output.parent / f"{output.name}-benchmark.json", result)
    return {"name": output.name, "sentences": len(partitions["train"]), "metrics": {
        key: result["metrics"][key] for key in ("topic_macro_f1", "topic_micro_f1")
    }, "training_seconds": result["training_seconds"], "reload_max_error": result["reload_max_error"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=("linear", *PRETRAINED))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--encoder", type=Path)
    parser.add_argument("--size", type=int, default=128)
    parser.add_argument("--split", choices=("group", "time", "course"), default="group")
    parser.add_argument("--full", action="store_true", help="Two-epoch full fine-tuning pilot for a verified local base.")
    args = parser.parse_args()
    if (args.model == "linear") == bool(args.encoder) or not 32 <= args.size <= 5000 or args.full and not args.encoder:
        parser.error("require a verified encoder for transformer runs and 32–5000 synthetic training sentences")
    print(json.dumps(run_training(private_path(args.output), args.model, size=args.size,
                                  mode=args.split, encoder=private_path(args.encoder) if args.encoder else None,
                                  full=args.full)))


if __name__ == "__main__":
    main()
