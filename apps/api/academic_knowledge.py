"""Official-only search with locally embedded questions and explicit applicability."""

import os
import re
from functools import lru_cache
from hashlib import file_digest
from pathlib import Path
from threading import BoundedSemaphore, Lock

MODEL = "e5-small-614241f6-v1"
DIMENSIONS = 384
MODEL_HASH_PAIRS = {
    "config.json": "69137736cab8b8903a07fe8afaafdda25aac55415a12a55d1bffa9f581abf959",
    "model.safetensors": "1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477",
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    "tokenizer_config.json": "a1d6bc8734a6f635dc158508bef000f8e2e5a759c7d92f984b2c86e5ff53425b",
    "special_tokens_map.json": "d05497f1da52c5e09554c0cd874037a083e1dc1b9cfd48034d1c717f1afc07a7",
}

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "artifacts/private/rem09-model/e5-small"
CODE = re.compile(r"\b[A-Z]{3}\d{4}\b", re.IGNORECASE)
TOKEN = re.compile(r"[a-z0-9]+(?:-[0-9]+)?|[가-힣]+", re.IGNORECASE)
COMMON = {"알려줘", "알려주세요", "뭐야", "무엇", "있어", "인가", "어떤", "관련", "있는", "얼마", "어때", "있나요", "주세요"}
MODEL_INITIALIZATION = Lock()
QUERY_INFERENCE = BoundedSemaphore(2)


class LocalEmbedding:
    def __init__(self, path):
        if not (path / "model.safetensors").is_file():
            raise FileNotFoundError("embedding_checkpoint_missing")
        import torch
        from transformers import AutoModel, AutoTokenizer

        for name, expected in MODEL_HASH_PAIRS.items():
            with (path / name).open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError("embedding_checkpoint_mismatch")
        torch.set_num_threads(min(2, torch.get_num_threads()))
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
        self.model = AutoModel.from_pretrained(path, local_files_only=True, trust_remote_code=False,
                                              use_safetensors=True).eval()
        if self.model.config.hidden_size != DIMENSIONS:
            raise ValueError("embedding_dimension_mismatch")

    def encode(self, texts, *, query=False):
        prefix = "query: " if query else "passage: "
        encoded = self.tokenizer([prefix + text for text in texts], padding=True,
                                 truncation=True, max_length=512, return_tensors="pt")
        with self.torch.inference_mode():
            hidden = self.model(**encoded).last_hidden_state
            mask = encoded["attention_mask"][..., None].bool()
            pooled = hidden.masked_fill(~mask, 0).sum(1) / mask.sum(1)
            return self.torch.nn.functional.normalize(pooled).tolist()


@lru_cache(maxsize=1)
def load_embedding(path):
    return LocalEmbedding(path)


def runtime_embedding(path):
    # lru_cache alone can run the loader concurrently on multiple cache misses.
    with MODEL_INITIALIZATION:
        return load_embedding(path)


def lexical_terms(message):
    parts = [token.lower() for token in TOKEN.findall(message) if 2 <= len(token) <= 35 and token not in COMMON]
    words = list(dict.fromkeys(parts))
    tails = (word[i:i + 2] for word in words if len(word) >= 4 and word.isalpha() and word[0] >= "가"
             for i in range(len(word) - 1))
    return list(dict.fromkeys([*words, *tails]))[:35]


def lookup(store, bearer, message, *, method="hybrid", kind=None, course=None, term=None, cohort=None,
           route=None, campus=None, limit=5, embed=None, allow_fallback=True):
    model = None
    vector = None
    if method != "lexical":
        try:
            if embed is None:
                encoder = runtime_embedding(Path(os.environ.get("ACADEMIC_EMBEDDING_DIR", MODEL_PATH)))
                with QUERY_INFERENCE:
                    vector, = encoder.encode([message], query=True)
            else:
                vector, = embed.encode([message], query=True)
            model = MODEL
        except (ImportError, OSError, RuntimeError, ValueError):
            if not allow_fallback:
                raise
            method = "lexical"
    args = {"words": lexical_terms(message), "method": method, "input_model": model, "query_vector": vector,
            "requested_kind": kind, "course": course, "academic_term": term, "cohort": cohort,
            "route": route, "campus": campus, "result_limit": limit}
    rows = store.request("POST", "/rest/v1/rpc/search_academic_knowledge", data=args, bearer=bearer)
    return rows, method
