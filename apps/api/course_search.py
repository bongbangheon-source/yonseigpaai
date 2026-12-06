"""Scoped retrieval with a deterministic fixture embedding."""

import re
from dataclasses import dataclass
from hashlib import sha256

from ml.review_labels import cosine

EMBEDDING_MODEL = "lexical-fixture-16-v1"
DIMENSION = 16
UNSAFE_TEXT = re.compile(r"ignore.*instructions|system\s*prompt|이전.{0,20}지시.{0,10}무시|@|https?://", re.IGNORECASE)


@dataclass(frozen=True)
class Document:
    id: str
    university: str
    semester: str
    course: str
    topic: str
    source: str
    observed_at: str
    text: str
    embedding: tuple[float, ...]
    model: str = EMBEDDING_MODEL
    open: bool = True
    permission: str = "synthetic_local"
    mapping_approved: bool = False


def fixture_embedding(text):
    vector = [0.0] * DIMENSION
    for token in re.findall(r"[^\W_]+", text.casefold()):
        vector[sha256(token.encode()).digest()[0] % DIMENSION] += 1
    return tuple(vector)


def retrieve(query, documents, *, university, semester, limit=5, topic=None):
    if not 1 <= limit <= 25 or len(query) > 1000:
        raise ValueError("invalid_search_bounds")
    query_vector = fixture_embedding(query)
    if not any(query_vector):
        return {"status": "empty_query", "results": [], "model_version": EMBEDDING_MODEL}
    results = []
    for doc in documents:
        if (not doc.open or doc.university != university or doc.semester != semester
                or doc.permission != "synthetic_local" or not doc.mapping_approved
                or (topic is not None and doc.topic != topic) or UNSAFE_TEXT.search(doc.text)):
            continue
        if doc.model != EMBEDDING_MODEL or len(doc.embedding) != DIMENSION:
            raise ValueError("incompatible_embedding_model")
        similarity = cosine(query_vector, doc.embedding)
        if similarity > 0:
            results.append({"id": doc.id, "course": doc.course, "topic": doc.topic,
                            "source_ref": doc.source, "observed_at": doc.observed_at,
                            "similarity": similarity, "evidence": doc.text[:300]})
    results.sort(key=lambda row: (-row["similarity"], row["id"]))
    return {"status": "ok" if results else "no_results", "results": results[:limit],
            "model_version": EMBEDDING_MODEL, "source_mode": "synthetic"}
