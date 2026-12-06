"""Validation-only calibration and hybrid comparison for offline experiments."""

from collections import defaultdict

import numpy as np

from ml.review_metrics import decisions, evaluate, learn_thresholds
from ml.review_training_data import HEADS

TEMPERATURES = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0)
CASCADE_CONFIDENCE = 0.90
KEY_LABELS = {
    "grade_generosity": ("GENEROUS", "STRICT"),
    "teamwork_presence": ("PRESENT", "ABSENT"),
    "assignment_presence": ("PRESENT", "ABSENT"),
}


def rescale(scores, temperature):
    calibrated = {}
    for head, values in scores.items():
        logp = np.log(np.clip(values, 1e-12, 1.0)) / temperature
        shifted = np.exp(logp - logp.max(axis=1, keepdims=True))
        calibrated[head] = shifted / shifted.sum(axis=1, keepdims=True)
    return calibrated


def evidence(rows, scores):
    targets = [row.targets() for row in rows]
    return {
        head: [(i, target[head], values[i]) for i, target in enumerate(targets) if head in target]
        for head, values in scores.items()
    }


def nll(observations):
    return float(-np.log([max(values[expected], 1e-12) for _, expected, values in observations]).mean())


def fit_temperature(rows, scores):
    def loss(temperature):
        data = evidence(rows, rescale(scores, temperature))
        observations = [item for scope in data.values() for item in scope]
        return nll(observations) if observations else float("inf")

    return min(TEMPERATURES, key=lambda value: (loss(value), abs(value - 1.0)))


def risk_and_reliability(rows, scores):
    values = [(float(prob.max()), int(prob.argmax()) == expected)
              for samples in evidence(rows, scores).values() for _, expected, prob in samples]
    reliability = []
    for index in range(10):
        group = [(confidence, hit) for confidence, hit in values if min(9, int(confidence * 10)) == index]
        if group:
            reliability.append({"confidence": sum(conf for conf, _ in group) / len(group),
                                "observed_accuracy": sum(hit for _, hit in group) / len(group), "count": len(group)})
    curve = []
    for bound in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99):
        kept = [hit for confidence, hit in values if confidence >= bound]
        curve.append({"threshold": bound, "coverage": len(kept) / len(values) if values else 0,
                      "risk": 1 - sum(kept) / len(kept) if kept else None})
    return {"reliability": reliability, "coverage_risk": curve}


def bootstrap_key_labels(rows, targets, selected, trials=500):
    rng = np.random.default_rng(42)
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[row.review_id].append(i)
    blocks = list(groups.values())
    draw = rng.integers(0, len(blocks), size=(trials, len(blocks)))
    output = {}
    for head, labels in KEY_LABELS.items():
        for label in labels:
            category = HEADS[head].index(label)
            counts = np.zeros((len(blocks), 3), dtype=np.int32)
            for group, indices in enumerate(blocks):
                for index in indices:
                    if head not in targets[index]:
                        continue
                    wanted = targets[index][head] == category
                    actual = selected[index].get(head, (-1, 0))[0] == category
                    counts[group] += (wanted and actual, actual and not wanted, wanted and not actual)
            sampled = counts[draw].sum(axis=1)
            divisor = sampled[:, 0] * 2 + sampled[:, 1] + sampled[:, 2]
            relevant = divisor > 0
            interval = (np.quantile(2 * sampled[relevant, 0] / divisor[relevant], [0.025, 0.975]).tolist()
                        if np.any(relevant) else None)
            output[f"{head}:{label}"] = {"n_reviews": len(blocks), "valid_trials": int(relevant.sum()),
                                         "f1_interval_95": interval}
    return output


def evaluate_pair(validation, valid_scores, test, test_scores):
    temperature = fit_temperature(validation, valid_scores)
    corrected = rescale(test_scores, temperature)
    baseline = evaluate(test, test_scores, learn_thresholds(validation, valid_scores))
    limits = learn_thresholds(validation, rescale(valid_scores, temperature))
    calibrated = evaluate(test, corrected, limits)
    annotated = [row.targets() for row in test]
    selected = decisions(corrected, limits, len(test))
    covered = [(target[head] == guessed[0]) for target, row in zip(annotated, selected, strict=True)
               for head, guessed in row.items() if head in target]
    count = sum(map(len, annotated))
    return {
        "temperature": temperature, "baseline": baseline, "calibrated": calibrated,
        "coverage": len(covered) / count if count else None,
        "covered_precision": sum(covered) / len(covered) if covered else None,
        "rows_with_prediction": sum(bool(row) for row in selected),
        "bootstrap": bootstrap_key_labels(test, annotated, selected),
        "raw": risk_and_reliability(test, test_scores),
        "adjusted": risk_and_reliability(test, corrected),
    }


def hybrid(probs, method, validation_fit):
    """Combine row-aligned probabilities. Candidate weights were fitted on validation only."""
    heads = sorted(set().union(*(scores.keys() for scores in probs.values())))
    output = {}
    for head in heads:
        present = {name: values[head] for name, values in probs.items() if head in values}
        losses = {name: validation_fit[name].get(head, float("inf")) for name in present}
        if method == "specialist" and min(losses.values()) < float("inf"):
            output[head] = present[min(losses, key=losses.get)]
            continue
        if method == "weighted":
            weights = [np.exp(-losses[name]) for name in present]
        else:
            weights = [1.0] * len(present)
        combined = np.average(list(present.values()), axis=0, weights=weights if sum(weights) else None)
        if method == "cascade" and "linear" in present:
            cheap = present["linear"]
            confident = cheap.max(axis=1) >= CASCADE_CONFIDENCE
            combined = np.where(confident[:, None], cheap, combined)
        output[head] = combined
    return output


def compare(validation, valid, test, scores):
    adjusted_valid, adjusted_test, results, validation_fit = {}, {}, {}, {}
    for model in valid:
        results[model] = evaluate_pair(validation, valid[model], test, scores[model])
        temperature = results[model]["temperature"]
        adjusted_valid[model] = rescale(valid[model], temperature)
        adjusted_test[model] = rescale(scores[model], temperature)
        validation_fit[model] = {head: nll(rows) for head, rows in evidence(validation, adjusted_valid[model]).items()
                                 if len(rows) >= 4 and len({label for _, label, _ in rows}) >= 2}
    for method in ("average", "weighted", "cascade", "specialist"):
        results[method] = evaluate_pair(validation, hybrid(adjusted_valid, method, validation_fit),
                                        test, hybrid(adjusted_test, method, validation_fit))
    return results
