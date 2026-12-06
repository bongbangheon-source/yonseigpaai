"""Local training and verification. Run with python -m scripts.review_classifier."""

import argparse
import json
import sys
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from pydantic import BaseModel, Field

from ml.review_metrics import evaluate, learn_thresholds
from ml.review_synthetic import fixture
from ml.review_training_data import (
    HEADS,
    SCHEMA_VERSION,
    load_examples,
    make_split,
    private_path,
    sha_file,
    split_manifest,
)

MODELS = ("linear", "kobert", "klue-roberta")


class TrainingConfig(BaseModel):
    epochs: int = Field(default=8, ge=1, le=100)
    batch_size: int = Field(default=16, ge=1, le=128)
    max_length: int = Field(default=96, ge=16, le=510)
    learning_rate: float = Field(default=0.003, gt=0, le=0.1)
    weight_decay: float = Field(default=0.01, ge=0, le=1)
    warmup: int = Field(default=2, ge=0, le=1000)
    accumulation: int = Field(default=1, ge=1, le=16)
    patience: int = Field(default=3, ge=1, le=30)
    seed: int = 42
    freeze_encoder: bool = False


def write_json(target, value):
    target.write_text(json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def score_batches(model, rows, count=32):
    import numpy as np

    values = {}
    for start in range(0, len(rows), count):
        chunk = [row.text for row in rows[start:start + count]]
        for key, scores in model.scores(chunk).items():
            values.setdefault(key, []).append(scores)
    return {key: np.concatenate(chunks) for key, chunks in values.items()}


def manifest_files(folder):
    return {path.name: sha_file(path) for path in sorted(folder.iterdir())
            if path.is_file() and path.name != "manifest.json"}


def open_model(folder):
    folder = private_path(folder)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    checksum = sha256(json.dumps({key: value for key, value in manifest.items() if key != "model_version"},
                                 sort_keys=True).encode()).hexdigest()
    if (manifest["schema"] != SCHEMA_VERSION or manifest["files"] != manifest_files(folder)
            or manifest["model"] not in MODELS or manifest["model_version"] != checksum
            or manifest["labels"] != {key: list(value) for key, value in HEADS.items()}):
        raise ValueError("model_integrity_failed")
    if manifest["model"] == "linear":
        from ml.review_linear import LinearReviewModel

        return LinearReviewModel.load(folder), manifest
    from ml.review_transformer import TransformerReviewModel

    return TransformerReviewModel.load(folder), manifest


def model_run(partitions, folder, model_kind, config, *, data_hash, source, encoder=None, device="cpu", resume=None,
              checkpoint=None, resume_epoch=False):
    import numpy as np
    import psutil

    folder = private_path(folder)
    if checkpoint:
        checkpoint = private_path(checkpoint)
        if checkpoint.is_relative_to(folder) or checkpoint.exists() != resume_epoch:
            raise ValueError("invalid_epoch_checkpoint_path")
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
    if resume_epoch and not checkpoint or resume and checkpoint:
        raise ValueError("invalid_resume_options")
    if folder.exists() or any(not partitions[key] for key in ("train", "validation", "test")):
        raise ValueError("output_exists_or_split_empty")
    folder.mkdir(parents=True)
    history = []
    process = psutil.Process()
    start = perf_counter()
    if model_kind == "linear":
        from ml.review_linear import LinearReviewModel

        if resume or checkpoint or config.freeze_encoder:
            raise ValueError("encoder_options_require_transformer")
        model = LinearReviewModel.fit(partitions["train"], config.seed)
    else:
        import torch

        from ml.review_transformer import FAMILIES, TransformerReviewModel, train

        if device == "cuda" and not torch.cuda.is_available():
            raise ValueError("cuda_unavailable")
        if device == "cuda":
            torch.cuda.reset_peak_memory_stats()
        if source != "synthetic" and (not encoder or resume):
            raise ValueError("authorized_pretrained_checkpoint_required")
        encoder_files = ({path.name: sha_file(path) for path in sorted(Path(encoder).iterdir()) if path.is_file()
                          and path.suffix in {".json", ".safetensors", ".model", ".txt"}} if encoder else {})
        torch.set_num_threads(2)
        torch.manual_seed(config.seed)
        model, weights = TransformerReviewModel.create(
            partitions["train"], model_kind, config.max_length, device, encoder)
        if config.freeze_encoder:
            model.network.encoder.requires_grad_(False)
        if resume:
            previous, metadata = open_model(resume)
            if (metadata["model"] != model_kind or metadata["dataset_sha256"] != data_hash
                    or metadata["source"] != source or metadata["split"] != split_manifest(partitions)):
                raise ValueError("checkpoint_input_changed")
            model.network.load_state_dict(previous.network.state_dict(), strict=True)
        signature = {"source": source, "model": model_kind, "dataset_sha256": data_hash, "device": device,
                     "split": split_manifest(partitions), "config": config.model_dump(exclude={"epochs"}),
                     "encoder_files": encoder_files,
                     "tokenizer_sha256": sha256(model.tokenizer.backend_tokenizer.to_str().encode()).hexdigest()
                     if model.tokenizer.is_fast else None}
        history = train(model, weights, partitions, config, checkpoint=checkpoint, resume_epoch=resume_epoch,
                        signature=signature)
    elapsed = perf_counter() - start
    valid = score_batches(model, partitions["validation"])
    thresholds = learn_thresholds(partitions["validation"], valid)
    test = score_batches(model, partitions["test"])
    metrics = evaluate(partitions["test"], test, thresholds)
    model.save(folder)
    manifest = {"schema": SCHEMA_VERSION, "model": model_kind, "source": source, "dataset_sha256": data_hash,
                "split": split_manifest(partitions), "labels": HEADS, "config": config.model_dump(),
                "thresholds": thresholds, "device": device,
                "encoder": FAMILIES[model_kind][1] if encoder and model_kind != "linear" else None,
                "pretrained_sha256": encoder_files.get("model.safetensors") if model_kind != "linear" else None,
                "resumed": bool(resume or resume_epoch), "libraries": {name: version(name) for name in
                    ("numpy", "scikit-learn") if model_kind == "linear"},
                "model_status": "local_unreleased", "evaluation": "held_out",
                "files": manifest_files(folder)}
    if model_kind != "linear":
        manifest["libraries"] = {name: version(name) for name in ("numpy", "torch", "transformers", "safetensors")}
    manifest["model_version"] = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    write_json(folder / "manifest.json", manifest)
    started = perf_counter()
    loaded, _ = open_model(folder)
    load_seconds = perf_counter() - started
    small = [row.text for row in partitions["test"][:32]]
    start = perf_counter()
    loaded.scores(small[:1])
    one = perf_counter() - start
    start = perf_counter()
    after = loaded.scores(small)
    batch = perf_counter() - start
    before = model.scores(small)
    difference = max(float(np.max(np.abs(value - after[key]))) for key, value in before.items())
    if difference > 1e-6:
        raise ValueError("model_reload_mismatch")
    peak_ram = getattr(process.memory_info(), "peak_wset", None)
    summary = {"metrics": metrics, "training_history": history, "training_seconds": elapsed,
               "load_seconds": load_seconds, "single_seconds": one, "batch_per_second": len(small) / batch,
               "bytes": sum(path.stat().st_size for path in folder.iterdir()), "reload_max_error": difference,
               "peak_process_ram": peak_ram,
               "peak_vram": int(torch.cuda.max_memory_allocated()) if model_kind != "linear" and device == "cuda" else 0}
    write_json(folder.parent / f"{folder.name}-evaluation.json", summary)
    return manifest, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("train", "queue", "infer"))
    parser.add_argument("--model", choices=MODELS, default="linear")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--grant", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--encoder", type=Path)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--checkpoint", type=Path, help="Local optimizer and model state saved after each epoch.")
    parser.add_argument("--resume-epoch", action="store_true", help="Resume the experiment from --checkpoint.")
    parser.add_argument("--frozen-split", type=Path, help="Require a previous manifest's dataset hash and split.")
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--split", choices=("group", "time", "course"), default="group")
    parser.add_argument("--validation-from", default="2024-1")
    parser.add_argument("--test-from", default="2025-1")
    parser.add_argument("--validation-courses", nargs="+", default=["ECO1004"])
    parser.add_argument("--test-courses", nargs="+", default=["ECO1005"])
    args = parser.parse_args()
    try:
        output = private_path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        source = "authorized" if args.dataset else "synthetic"
        config = TrainingConfig.model_validate_json(private_path(args.config).read_bytes()) if args.config else TrainingConfig()
        scope = {"train": ("training", "evaluation"), "queue": ("label_review",), "infer": ("inference",)}[args.action]
        rows = load_examples(args.dataset, source=source, operations=scope, grant_path=args.grant) if args.dataset else fixture()
        if args.action == "queue":
            from ml.review_candidates import review_queue

            write_json(output, review_queue(list(rows), seed=config.seed))
            print(json.dumps({"source": source, "candidates": len(json.loads(output.read_text(encoding="utf-8")))}))
        elif args.action == "infer":
            from ml.review_inference import resume_batch

            if not args.bundle:
                raise ValueError("model_unavailable")
            model, meta = open_model(args.bundle)
            if meta["source"] != source:
                raise ValueError("model_scope_mismatch")
            print(json.dumps(resume_batch(output, model, meta["thresholds"], rows, meta["model_version"], source=source)))
        else:
            rows = list(rows)
            data_hash = sha_file(args.dataset) if args.dataset else sha256("".join(
                json.dumps(row.model_dump(mode="json", exclude={"topics", "negative_topics"}), sort_keys=True)
                + json.dumps(row.targets(), sort_keys=True) for row in rows).encode()).hexdigest()
            split = make_split(rows, mode=args.split, seed=config.seed, validation_from=args.validation_from,
                               test_from=args.test_from, validation_courses=args.validation_courses,
                               test_courses=args.test_courses)
            if args.frozen_split:
                frozen = json.loads(private_path(args.frozen_split).read_bytes())
                if frozen["dataset_sha256"] != data_hash or frozen["split"] != split_manifest(split):
                    raise ValueError("frozen_evaluation_split_changed")
            meta, stats = model_run(split, output, args.model, config, data_hash=data_hash, source=source,
                                    encoder=args.encoder, device=args.device, resume=args.resume,
                                    checkpoint=args.checkpoint, resume_epoch=args.resume_epoch)
            print(json.dumps({key: stats[key] for key in ("training_seconds", "bytes", "reload_max_error",
                              "peak_process_ram", "peak_vram", "load_seconds", "single_seconds", "batch_per_second")}
                             | {"model": meta["model"], "source": source, "split": meta["split"],
                                "macro_f1": stats["metrics"]["topic_macro_f1"],
                                "micro_f1": stats["metrics"]["topic_micro_f1"]}))
    except (ValueError, ImportError, KeyError, OSError, RuntimeError) as exc:
        detail = str(exc) if str(exc).isascii() and str(exc).replace("_", "").isalnum() else type(exc).__name__
        print(f"review_classifier: {detail}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
