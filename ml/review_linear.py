"""Masked character TF-IDF and one-versus-rest logistic heads."""

import json
from pathlib import Path

import numpy as np
from scipy.special import expit
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from ml.review_training_data import HEADS


class LinearReviewModel:
    def __init__(self, vectorizer, heads):
        self.vectorizer = vectorizer
        self.heads = heads

    @classmethod
    def fit(cls, rows, seed):
        vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(2, 5), max_features=12000, sublinear_tf=True)
        vectors = vectorizer.fit_transform([row.text for row in rows])
        labels = [row.targets() for row in rows]
        heads = {}
        for head, classes in HEADS.items():
            idx = [i for i, row in enumerate(labels) if head in row]
            targets = [labels[i][head] for i in idx]
            if len(set(targets)) < 2:
                continue
            weights, biases = [], []
            for category in range(len(classes)):
                flags = [label == category for label in targets]
                if not any(flags):
                    weights.append(np.zeros(vectors.shape[1]))
                    biases.append(-40.0)
                    continue
                model = LogisticRegression(class_weight="balanced", max_iter=300, random_state=seed)
                model.fit(vectors[idx], flags)
                weights.append(model.coef_[0])
                biases.append(model.intercept_[0])
            heads[head] = (np.asarray(weights), np.asarray(biases))
        if not heads:
            raise ValueError("insufficient_training_support")
        return cls(vectorizer, heads)

    def scores(self, texts):
        vectors = self.vectorizer.transform(texts)
        result = {}
        for head, (weights, biases) in self.heads.items():
            values = expit(vectors @ weights.T + biases)
            result[head] = values / values.sum(axis=1, keepdims=True)
        return result

    def save(self, folder):
        folder = Path(folder)
        (folder / "linear.json").write_text(json.dumps({
            "vocab": {token: int(index) for token, index in self.vectorizer.vocabulary_.items()},
            "heads": list(self.heads),
        }), encoding="utf-8")
        arrays = {"idf": self.vectorizer.idf_}
        for i, (weights, biases) in enumerate(self.heads.values()):
            arrays[f"weight{i}"], arrays[f"bias{i}"] = weights, biases
        np.savez_compressed(folder / "linear.npz", **arrays)

    @classmethod
    def load(cls, folder):
        folder = Path(folder)
        meta = json.loads((folder / "linear.json").read_text(encoding="utf-8"))
        if not meta["heads"] or set(meta["heads"]) - HEADS.keys() or len(set(meta["heads"])) != len(meta["heads"]):
            raise ValueError("invalid_model_heads")
        vect = TfidfVectorizer(analyzer="char", ngram_range=(2, 5), sublinear_tf=True, vocabulary=meta["vocab"])
        heads = {}
        with np.load(folder / "linear.npz", allow_pickle=False) as arrays:
            vect.idf_ = arrays["idf"]
            for i, head in enumerate(meta["heads"]):
                weights, biases = arrays[f"weight{i}"], arrays[f"bias{i}"]
                if weights.shape != (len(HEADS[head]), len(meta["vocab"])) or biases.shape != (len(HEADS[head]),):
                    raise ValueError("invalid_model_shape")
                heads[head] = weights, biases
        return cls(vect, heads)
