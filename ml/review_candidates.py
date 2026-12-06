"""Local candidate selection. Similarity supplies a review reason, never a label."""

from collections import defaultdict

from sklearn.feature_extraction.text import TfidfVectorizer

from ml.review_labels import candidate_pool
from ml.review_synthetic import FLAGS
from ml.review_training_data import components


def review_queue(rows, limit=32, seed=42):
    if not rows:
        return []
    keys = sorted(FLAGS)
    anchors = [" ".join(FLAGS[key]) for key in keys]
    encoder = TfidfVectorizer(analyzer="char", ngram_range=(2, 4))
    reference = encoder.fit_transform(anchors)
    groups = components(rows)
    selected, relatives, vectors, strengths = {}, defaultdict(list), {}, {}
    for row in rows:
        relatives[row.review_id].append(row)
    for group in groups:
        vectors_in_group = (encoder.transform([row.text for row in group]) @ reference.T).toarray()
        index = int(vectors_in_group.max(axis=1).argmax())
        row = group[index]
        selected[row.sentence_id] = row
        vector = vectors_in_group[index].tolist()
        strengths[row.sentence_id] = {key: score for key, score in zip(keys, vector, strict=True)}
        vectors[row.sentence_id] = [value + 1e-9 for value in vector]
    directions = {key: [int(i == j) for i in range(len(keys))] for j, key in enumerate(keys)}
    items = candidate_pool(vectors, directions, limit=limit, seed=seed)
    queue = []
    for item in items:
        row = selected[item["review_id"]]
        context = sorted(relatives[row.review_id], key=lambda part: part.origin.start)
        index = next(i for i, part in enumerate(context) if part.sentence_id == row.sentence_id)
        queue.append({"annotation": row.model_dump(mode="json"), "review_state": "candidate",
                      "suggested_topic": item["candidate_topic"], "selection": item["selection"],
                      "similarity": strengths[row.sentence_id][item["candidate_topic"]],
                      "context": [part.text for part in context[max(0, index - 1):index + 2]
                                  if part.sentence_id != row.sentence_id]})
    return queue
