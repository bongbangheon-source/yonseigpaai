import builtins
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from time import sleep

from apps.api import academic_knowledge


def test_optional_runtime_absence_uses_lexical_search_without_reading_checkpoint(monkeypatch, tmp_path):
    (tmp_path / "model.safetensors").write_bytes(b"synthetic placeholder")
    import_module = builtins.__import__

    def without_torch(name, *args, **kwargs):
        if name == "torch":
            raise ModuleNotFoundError(name)
        return import_module(name, *args, **kwargs)

    class LexicalStore:
        def request(self, method, path, *, data, bearer):
            assert method == "POST" and path.endswith("/search_academic_knowledge")
            assert data["method"] == "lexical"
            assert data["query_vector"] is None and data["input_model"] is None
            assert bearer == "synthetic" and data["cohort"] == 2025
            return ["cited official rule"]

    def unexpected_file_read(*args, **kwargs):
        raise AssertionError("The checkpoint was read without the optional runtime")

    monkeypatch.setattr(builtins, "__import__", without_torch)
    monkeypatch.setenv("ACADEMIC_EMBEDDING_DIR", str(tmp_path))
    (tmp_path / "config.json").write_bytes(b"synthetic placeholder")
    monkeypatch.setattr(academic_knowledge, "file_digest", unexpected_file_read)
    rows, mode = academic_knowledge.lookup(LexicalStore(), "synthetic", "부전공 졸업요건", cohort=2025)
    assert rows == ["cited official rule"] and mode == "lexical"


def test_concurrent_official_queries_load_one_model_and_keep_their_own_vectors(monkeypatch, tmp_path):
    class TestEncoder:
        def __init__(self, path):
            assert path == tmp_path
            constructors.append(path)
            sleep(0.03)

        def encode(self, texts, *, query):
            assert query
            with activity_lock:
                active.add(texts[0])
                concurrency.append(len(active))
            inference_pair.wait(timeout=5)
            with activity_lock:
                active.remove(texts[0])
            return [[float(texts[0])]]

    class TestStore:
        def request(self, method, path, *, data, bearer):
            assert method == "POST" and path.endswith("/search_academic_knowledge")
            return data["query_vector"], bearer, data["cohort"]

    constructors, concurrency = [], []
    active = set()
    activity_lock = Lock()
    ready = Barrier(6)
    inference_pair = Barrier(2)
    monkeypatch.setattr(academic_knowledge, "LocalEmbedding", TestEncoder)
    monkeypatch.setenv("ACADEMIC_EMBEDDING_DIR", str(tmp_path))
    academic_knowledge.load_embedding.cache_clear()

    def search(number):
        ready.wait(timeout=5)
        return academic_knowledge.lookup(TestStore(), f"synthetic-{number}", str(number), cohort=2025)

    try:
        with ThreadPoolExecutor(max_workers=6) as workers:
            results = list(workers.map(search, range(6)))
    finally:
        academic_knowledge.load_embedding.cache_clear()

    assert constructors == [tmp_path]
    assert max(concurrency) == 2
    assert results == [(([float(number)], f"synthetic-{number}", 2025), "hybrid") for number in range(6)]
