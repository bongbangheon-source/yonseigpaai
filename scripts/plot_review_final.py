"""Render numeric synthetic experiment results as local PNG panels."""

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ml.review_training_data import private_path
from scripts.evaluate_review_final import BUNDLES

NAVY = "#10253f"
BLUE = "#185c9c"
TEAL = "#188067"
ORANGE = "#a44915"
SIZE = (660, 340)


def read(path):
    return json.loads(path.read_bytes())


def panel(image, column, row, title, ylabel):
    x, y = column * SIZE[0], row * SIZE[1]
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((x + 12, y + 12, x + 648, y + 328), 8, fill="#ffffff", outline="#c6d2e2")
    draw.text((x + 30, y + 30), title, fill=NAVY, font=ImageFont.load_default(19))
    draw.text((x + 30, y + 60), ylabel, fill=NAVY, font=ImageFont.load_default(14))
    return draw, (x + 70, y + 91, x + 620, y + 280)


def axes(draw, bounds, upper):
    left, top, right, bottom = bounds
    for index in range(5):
        y = bottom - (bottom - top) * index / 4
        draw.line((left, y, right, y), fill="#d6dfea")
        draw.text((left - 52, y - 6), f"{upper * index / 4:.2f}", fill=NAVY)


def bars(image, column, row, title, ylabel, pairs, *, upper=None):
    draw, bounds = panel(image, column, row, title, ylabel)
    left, top, right, bottom = bounds
    upper = upper or max((score for _, score in pairs if score is not None), default=1) * 1.22 or 1
    axes(draw, bounds, upper)
    step = (right - left) / len(pairs)
    for index, (label, score) in enumerate(pairs):
        x = left + (index + 0.5) * step
        draw.text((x, bottom + 10), label, anchor="mt", fill=NAVY)
        if score is None:
            draw.text((x, bottom - 14), "N/A", anchor="ms", fill=NAVY)
            continue
        y = bottom - score / upper * (bottom - top)
        draw.rectangle((x - step * 0.29, y, x + step * 0.29, bottom), fill=BLUE)
        draw.text((x, y - 4), f"{score:.3g}", anchor="ms", fill=NAVY)


def lines(image, column, row, title, ylabel, series, *, ylabel_max=1):
    draw, bounds = panel(image, column, row, title, ylabel)
    left, top, right, bottom = bounds
    axes(draw, bounds, ylabel_max)
    for index in range(5):
        x = left + (right - left) * index / 4
        draw.text((x, bottom + 9), f"{index / 4:.2f}", anchor="mt", fill=NAVY)
    for index, (label, color, points) in enumerate(series):
        pixels = [(left + x * (right - left), bottom - y / ylabel_max * (bottom - top)) for x, y in points]
        if len(pixels) > 1:
            draw.line(pixels, fill=color, width=2)
        for x, y in pixels:
            draw.ellipse((x - 3, y - 3, x + 3, y + 3), fill=color)
        draw.text((left + index * 105, bottom + 24), label, fill=color)


def generate(root):
    models = root / "models"
    report = read(root / "comparison.json")
    entries = {name: read(models / f"{folder}-benchmark.json") for name, folder in BUNDLES.items()}
    label = {"linear": "TF-IDF", "kobert": "KoBERT", "klue-roberta": "RoBERTa"}
    image = Image.new("RGB", (SIZE[0] * 2, SIZE[1] * 5), "#eef3f9")
    bars(image, 0, 0, "Synthetic learning curve", "TF-IDF macro F1 by training sentences",
         [(str(size), read(models / f"linear-{size}-benchmark.json")["metrics"]["topic_macro_f1"])
          for size in (500, 1000, 3000, 5000)], upper=1.12)
    bars(image, 1, 0, "Matched synthetic model comparison", "Calibrated topic macro F1",
         [(label[name], report["comparison"][name]["calibrated"]["topic_macro_f1"]) for name in entries], upper=1.12)
    keys = (("grade_generosity", "GENEROUS", "Generous"), ("grade_generosity", "STRICT", "Strict"),
            ("teamwork_presence", "PRESENT", "Team yes"), ("teamwork_presence", "ABSENT", "Team no"),
            ("assignment_presence", "PRESENT", "Work yes"), ("assignment_presence", "ABSENT", "Work no"))
    heads = report["comparison"]["linear"]["calibrated"]["heads"]
    bars(image, 0, 1, "Key synthetic labels", "TF-IDF calibrated F1",
         [(title, heads.get(head, {}).get("classes", {}).get(value, {}).get("f1"))
          for head, value, title in keys], upper=1.12)
    bars(image, 1, 1, "Training time", "Seconds, matching 128 synthetic training sentences",
         [(label[name], result["training_seconds"]) for name, result in entries.items()])
    bars(image, 0, 2, "Batch inference", "Median sentences per second",
         [(label[name], result["inference"]["batch_median_per_second"]) for name, result in entries.items()])
    bars(image, 1, 2, "Process peak memory", "MiB",
         [(label[name], result["peak_process_ram"] / 2**20 if result["peak_process_ram"] else None)
          for name, result in entries.items()])
    bars(image, 0, 3, "Synthetic split generalization", "TF-IDF macro F1 with 500 training sentences",
         [(f"{split}", read(models / f"linear-{split}-benchmark.json")["metrics"]["topic_macro_f1"])
          for split in (500, "time", "course")], upper=1.12)
    calibrated = report["comparison"]["linear"]
    lines(image, 1, 3, "Calibration on synthetic test", "Y = accuracy, X = confidence",
          [("Ideal", "#8395a7", [(0, 0), (1, 1)]), *[
              (state, color, [(r["confidence"], r["observed_accuracy"]) for r in calibrated[state]["reliability"]])
              for state, color in (("raw", ORANGE), ("adjusted", TEAL))
          ]])
    lines(image, 0, 4, "Coverage and risk", "Y = accepted error rate, X = coverage",
          [(label[name], color, [(r["coverage"], r["risk"]) for r in result["adjusted"]["coverage_risk"]
                                if r["risk"] is not None])
           for (name, result), color in zip(((k, report["comparison"][k]) for k in entries),
                                            (BLUE, ORANGE, TEAL), strict=True)])
    bars(image, 1, 4, "Offline hybrid comparison", "Calibrated topic macro F1, same synthetic test",
         [(name, report["comparison"][name]["calibrated"]["topic_macro_f1"])
          for name in ("linear", "average", "weighted", "cascade", "specialist")], upper=1.12)
    image.save(root / "synthetic-review-benchmarks.png")
    image.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    generate(private_path(parser.parse_args().output_dir))
