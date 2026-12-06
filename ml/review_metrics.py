"""Threshold selection on validation data and masked held-out diagnostics."""

from collections import Counter

from ml.review_evaluation import calibration_diagnostics
from ml.review_training_data import ATTRIBUTES, HEADS, LEAVES


def learn_thresholds(rows, scores):
    values = [row.targets() for row in rows]
    result = {}
    for head, matrix in scores.items():
        known = [(target[head], predictions) for target, predictions in zip(values, matrix, strict=True) if head in target]
        thresholds = []
        for i in range(len(HEADS[head])):
            gold = [value == i for value, _ in known]
            if sum(gold) < 2 or len(gold) - sum(gold) < 2:
                thresholds.append(1.01)
                continue
            ranked = []
            for bound in (0.50, 0.60, 0.70, 0.80, 0.90, 0.95):
                predicted = [prob[i] >= bound and max(range(len(prob)), key=prob.__getitem__) == i for _, prob in known]
                tp = sum(hat and actual for hat, actual in zip(predicted, gold, strict=True))
                precision = tp / sum(predicted) if any(predicted) else 0
                f1 = 2 * tp / (sum(predicted) + sum(gold))
                # False claims of absence have a higher service cost.
                if (head in {"teamwork_presence", "assignment_presence"} and HEADS[head][i] == "ABSENT"
                        and any(predicted) and precision < 0.9):
                    continue
                ranked.append((f1, precision, bound))
            thresholds.append(max(ranked)[2] if ranked and max(ranked)[0] > 0 else 1.01)
        result[head] = thresholds
    return result


def decisions(scores, thresholds, size):
    results = [{} for _ in range(size)]
    for head, matrix in scores.items():
        for row, values in zip(results, matrix, strict=True):
            position = max(range(len(values)), key=values.__getitem__)
            probability = float(values[position])
            if probability >= thresholds.get(head, [1.01] * len(values))[position]:
                row[head] = (position, probability)
    return results


def precision_recall(matrix, label):
    tp = matrix[label, label]
    actual = sum(count for (gold, _), count in matrix.items() if gold == label)
    predicted = sum(count for (_, inferred), count in matrix.items() if inferred == label)
    return {"precision": tp / predicted if predicted else None, "recall": tp / actual if actual else None,
            "f1": 2 * tp / (actual + predicted) if actual or predicted else None, "support": actual,
            "tp": tp, "fp": predicted - tp, "fn": actual - tp}


def evaluate(rows, scores, thresholds):
    targets = [row.targets() for row in rows]
    predicted = decisions(scores, thresholds, len(rows))
    statistics, totals, topic_labels, calibration, errors = {}, Counter(), [], [], Counter()
    correct = expected = exact = scored_rows = 0
    for head, labels in HEADS.items():
        known = [(i, row[head]) for i, row in enumerate(targets) if head in row]
        if not known:
            continue
        matrix = Counter((gold, predicted[i].get(head, (-1, 0))[0]) for i, gold in known)
        metrics = {label: precision_recall(matrix, index) for index, label in enumerate(labels)}
        supported = [row for row in metrics.values() if row["support"]]
        matrix_view = [[matrix[i, j] for j in (*range(len(labels)), -1)] for i in range(len(labels))]
        brier = None
        if head in scores:
            probabilities = scores[head]
            for i, gold in known:
                values = probabilities[i]
                best = int(values.argmax())
                calibration.append((float(values[best]), best == gold, False, head not in predicted[i]))
            brier = sum(sum((float(p) - (j == gold)) ** 2 for j, p in enumerate(probabilities[i]))
                        for i, gold in known) / (len(known) * len(labels))
        statistics[head] = {
            "classes": metrics, "confusion": matrix_view, "columns": [*labels, "UNKNOWN"],
            "accuracy": sum(matrix[j, j] for j in range(len(labels))) / len(known),
            "balanced_accuracy": sum(row["recall"] for row in supported) / len(supported),
            "macro_f1": sum(row["f1"] for row in supported) / len(supported), "brier": brier,
        }
        if head in LEAVES:
            if metrics["YES"]["support"]:
                topic_labels.append(metrics["YES"])
            totals.update({key: metrics["YES"][key] for key in ("tp", "fp", "fn")})
    for target, inferred in zip(targets, predicted, strict=True):
        topics = target.keys() & LEAVES.keys()
        hits = sum(inferred.get(key, (-1, 0))[0] == target[key] for key in topics)
        correct += hits
        expected += len(topics)
        scored_rows += bool(topics)
        exact += int(bool(topics) and hits == len(topics))
        for key in ATTRIBUTES.keys() & target.keys():
            if inferred.get(key, (-1, 0))[0] != target[key]:
                errors[f"{key}:{'abstained' if key not in inferred else 'wrong_class'}"] += 1
    a, b, c = (totals[key] for key in ("tp", "fp", "fn"))
    return {"heads": statistics, "topic_micro_precision": a / (a + b) if a + b else None,
            "topic_micro_recall": a / (a + c) if a + c else None,
            "topic_micro_f1": 2 * a / (2 * a + b + c) if a + b + c else None,
            "topic_macro_f1": sum(row["f1"] for row in topic_labels) / len(topic_labels) if topic_labels else None,
            "topic_macro_recall": sum(row["recall"] for row in topic_labels) / len(topic_labels) if topic_labels else None,
            "topic_macro_precision": sum(row["precision"] or 0 for row in topic_labels) / len(topic_labels)
            if topic_labels else None,
            "masked_hamming_loss": 1 - correct / expected if expected else None,
            "masked_exact_match": exact / scored_rows if scored_rows else None,
            "calibration": calibration_diagnostics(calibration), "attribute_errors": dict(sorted(errors.items()))}
