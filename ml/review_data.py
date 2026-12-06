"""Create a versioned, grouped dataset from synthetic review text."""

import re
from dataclasses import dataclass
from hashlib import sha256
from unicodedata import normalize

DATASET_VERSION = "synthetic-reviews-v1"
PII = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?<!\d)01[016789][ -]?\d{3,4}[ -]?\d{4}(?!\d)|"
                 r"(?:학번|성명|실명|이름|연락처)\s*[:：]\s*\S+|https?://\S+", flags=re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.!?。！？])\s+")


@dataclass(frozen=True)
class Review:
    id: str
    term: str | None
    text: str


def build_dataset(reviews, *, source):
    if source != "synthetic":
        raise ValueError("review_use_not_approved")
    seen_ids = {}
    duplicates = set()
    sentences = []
    for review in sorted(reviews, key=lambda item: item.id):
        if not re.fullmatch(r"syn-[a-z0-9-]{1,64}", review.id) or len(review.text) > 10_000:
            raise ValueError("invalid_fixture")
        redacted = PII.sub("[redacted]", normalize("NFKC", review.text))
        text = " ".join(redacted.split())
        previous = seen_ids.setdefault(review.id, (review.term, text))
        if previous != (review.term, text):
            raise ValueError("conflicting_review")
        if not text or text in duplicates:
            continue
        duplicates.add(text)
        for index, sentence in enumerate(SENTENCE_END.split(text)):
            if sentence:
                sentences.append({"review_id": review.id, "term": review.term, "ordinal": index,
                                  "text": sentence, "digest": sha256(sentence.encode()).hexdigest()})
    return {"source": source, "permission_scope": "synthetic_local", "version": DATASET_VERSION,
            "sentences": sentences}
