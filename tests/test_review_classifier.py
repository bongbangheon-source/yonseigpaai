"""Protect review grouping, model masks and the private recommendation adapter."""

from collections import defaultdict

import pytest
from pydantic import ValidationError

from ml.review_inference import (
    classify,
    preview_estimated_score,
    rag_reference,
    resume_batch,
    review_estimates,
)
from ml.review_synthetic import fixture
from ml.review_training_data import (
    ReviewExample,
    load_examples,
    make_split,
    split_manifest,
)


def renamed(row, **fields):
    return ReviewExample.model_validate(row.model_dump() | fields)


def test_annotation_spans_unknown_and_multiple_topics():
    rows = fixture(20)
    assert len({row.sentence_id for row in rows}) == len(rows)
    assert {row.review_id for row in rows} == {f"syn-{i}" for i in range(20)}
    assert any(len(row.topics) == 2 for row in rows)
    raw = " ".join(row.text for row in rows)
    for token in ("A+", "A-", "2–4", "12.5%", "10분", "없었다"):
        assert token in raw
    personal = next(row for row in rows if "grade.own_grade" in row.topics)
    assert "grade_generosity" not in personal.targets()
    difficult = next(row for row in rows if row.attributes.get("assignment_volume") == "HIGH")
    assert difficult.attributes["assignment_burden"] == "LOW"
    assert difficult.attributes["assignment_difficulty"] == "EASY"
    with pytest.raises(ValidationError, match="evidence_outside_sentence"):
        renamed(difficult, evidence={"workload.assignment": [{"start": 0, "end": 30000}]})
    with pytest.raises(ValidationError, match="absent_with_burden"):
        renamed(difficult, attributes=difficult.attributes | {"assignment_presence": "ABSENT"})


def test_legacy_states_preserve_link_status_and_are_not_training_targets(tmp_path, monkeypatch):
    monkeypatch.setattr("ml.review_training_data.PRIVATE", tmp_path)
    first = fixture(1)[0]
    old = [renamed(first, review_state="legacy_unverified", sentence_id=f"legacy-{kind}",
                   legacy_topic="workload", legacy_link=kind) for kind in ("unique", "ambiguous", "unresolved")]
    source = tmp_path / "rows.jsonl"
    source.write_text("\n".join(row.model_dump_json() for row in [first, *old]), encoding="utf-8")
    observed = list(load_examples(source, source="synthetic", operations=("label_review",)))
    assert [row.legacy_link for row in observed[1:]] == ["unique", "ambiguous", "unresolved"]
    assert len(list(load_examples(source, source="synthetic", operations=("training",)))) == 1
    with pytest.raises(ValueError, match="review_use_not_approved"):
        list(load_examples(source, source="authorized", operations=("training",)))


def test_transitive_review_duplicates_stay_together_and_exclude_holdout_conflicts():
    rows = fixture(36)
    rows[0] = renamed(rows[0], duplicate_groups=["within"])
    rows[4] = renamed(rows[4], duplicate_groups=["within", "cross"])
    rows[8] = renamed(rows[8], duplicate_groups=["cross"])
    first = make_split(rows)
    location = {row.review_id: slot for slot, items in first.items() for row in items}
    assert len({location[f"syn-{i}"] for i in range(3)}) == 1
    assert split_manifest(first) == split_manifest(make_split(list(reversed(rows))))
    times = make_split(rows, mode="time", validation_from="2024-1", test_from="2025-1")
    assert {"syn-0", "syn-1", "syn-2"} <= {row.review_id for row in times["excluded"]}
    assert all(row.term.startswith("2025") for row in times["test"])
    courses = make_split(rows, mode="course", validation_courses=["ECO1004"], test_courses=["ECO1005"])
    assert {row.course for row in courses["test"]} == {"ECO1005"}
    assert {row.course for row in courses["validation"]} == {"ECO1004"}
    assert not {row.course for row in courses["test"]} & {row.course for row in courses["train"]}


def test_candidate_queue_uses_review_groups_and_local_context():
    pytest.importorskip("sklearn")
    from ml.review_candidates import review_queue

    rows = fixture(16)
    queue = review_queue(rows, limit=10)
    origin = defaultdict(set)
    for row in rows:
        origin[row.review_id].add(row.text)
    assert len(queue) == len({item["annotation"]["review_id"] for item in queue}) == 10
    assert all(item["review_state"] == "candidate" for item in queue)
    assert all(set(item["context"]) <= origin[item["annotation"]["review_id"]] for item in queue)


def test_linear_fit_metrics_and_checked_reload(tmp_path, monkeypatch):
    pytest.importorskip("sklearn")
    from scripts.review_classifier import TrainingConfig, model_run, open_model

    monkeypatch.setattr("ml.review_training_data.PRIVATE", tmp_path)
    split = make_split(fixture(40))
    bundle = tmp_path / "linear"
    meta, summary = model_run(split, bundle, "linear", TrainingConfig(), data_hash="a" * 64, source="synthetic")
    assert meta["model_status"] == "local_unreleased"
    assert summary["reload_max_error"] <= 1e-6
    assert summary["metrics"]["heads"]["teamwork_presence"]["classes"]["PRESENT"]["support"] > 0
    assert summary["metrics"]["topic_micro_f1"] > 0.7
    (bundle / "linear.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="model_integrity_failed"):
        open_model(bundle)


@pytest.mark.parametrize("family", ["kobert", "klue-roberta"])
def test_tiny_transformer_heads_and_masked_reload(tmp_path, monkeypatch, family):
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    from ml.review_transformer import masked_loss
    from scripts.review_classifier import TrainingConfig, model_run

    assert masked_loss({"workload.teamwork": torch.zeros(1, 1)}, [{}], {}) is None
    monkeypatch.setattr("ml.review_training_data.PRIVATE", tmp_path)
    meta, stats = model_run(make_split(fixture(22)), tmp_path / family, family,
                            TrainingConfig(epochs=1, max_length=32), data_hash="b" * 64, source="synthetic")
    assert meta["encoder"] is None and meta["model"] == family
    assert (tmp_path / family / "review.safetensors").is_file()
    assert stats["training_history"][0]["training_loss"] > 0
    assert stats["reload_max_error"] <= 1e-6


def test_resume_inference_exact_input_and_explicit_unknown(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    import numpy as np

    class Mock:
        def scores(self, texts):
            return {"workload.teamwork": np.asarray([[.01, .99]] * len(texts)),
                    "teamwork_presence": np.asarray([[.97, .02, .01]] * len(texts))}

    monkeypatch.setattr("ml.review_training_data.PRIVATE", tmp_path)
    rows = fixture(2)
    model = Mock()
    gate = {"workload.teamwork": [.9, .9], "teamwork_presence": [.9, .9, .9]}
    db = tmp_path / "batch.sqlite"
    assert resume_batch(db, model, gate, rows[:4], "model", source="synthetic") == {"created": 4, "replayed": 0}
    assert resume_batch(db, model, gate, rows, "model", source="synthetic") == {"created": 4, "replayed": 4}
    changed = renamed(rows[0], text=rows[0].text[:-1] + "!")
    with pytest.raises(ValueError, match="inference_input_revision_changed"):
        resume_batch(db, model, gate, [changed], "model", source="synthetic")
    output = classify(model, gate, rows, "model", source="synthetic", with_context=True)
    assert all("assignment_presence" in row["attributes_unknown"] for row in output)
    assert all(row["topic_details"]["teamwork_presence"]["span"][1] == example.origin.end
               for row, example in zip(output, rows, strict=True))
    assert classify(None, {}, rows[:1], "none", source="synthetic") == [{"state": "model_unavailable"}]
    assert rag_reference(output[0])["publication"] == "restricted"


def test_review_and_duplicate_group_count_once_conflicts_remain_visible():
    source = {"dataset_version": "d", "model_version": "v", "course": "ECO1001", "term": "2025-2",
              "review_id": "one", "duplicates": ["dup"], "topic_details": {"teamwork_presence": {"value": "ABSENT"}}}
    estimates = list(review_estimates([source, source, source | {"review_id": "another"}]))
    (row,) = estimates
    assert row["score"] == 100 and row["state"] == "MODEL_ESTIMATED"
    preview = preview_estimated_score(estimates, "2026-2")
    assert not preview["service_available"]
    assert preview["calculation"]["coverage"] == .2
    varied = source | {"review_id": "another", "topic_details": {"teamwork_presence": {"value": "PRESENT"},
                                                                "teamwork_burden": {"value": "LOW"}}}
    (conflicted,) = list(review_estimates([source, varied]))
    assert conflicted["score"] is None and conflicted["state"] == "conflict"

    (single_conflict,) = list(review_estimates([source | {"conflicts": ["teamwork_burden"]}]))
    assert single_conflict["score"] is None and single_conflict["state"] == "conflict"



def test_encoder_pools_tokenizer_cls_position():
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    from types import SimpleNamespace

    from ml.review_transformer import EncoderClassifier

    class Encoder(torch.nn.Module):
        config = SimpleNamespace(hidden_size=1)

        def forward(self, input_ids):
            return SimpleNamespace(last_hidden_state=input_ids.unsqueeze(-1).float())

    classifier = EncoderClassifier(Encoder(), ["workload.teamwork"], cls_token_id=2)
    with torch.no_grad():
        classifier.layers[0].weight.fill_(1)
        classifier.layers[0].bias.zero_()
    logits = classifier(input_ids=torch.tensor([[2, 45, 35], [30, 44, 2]]),
                        special_tokens_mask=torch.tensor([[1, 0, 0], [0, 0, 1]]))
    assert logits["workload.teamwork"].tolist() == [[2.0], [2.0]]
