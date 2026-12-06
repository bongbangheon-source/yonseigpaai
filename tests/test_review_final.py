"""Exercise offline calibration, annotation verification and epoch resume."""

import pytest

from ml import review_training_data as data
from ml.review_synthetic import fixture
from scripts.review_classifier import TrainingConfig, model_run, open_model
from scripts.review_label_check import summarize


def test_calibration_softens_overconfident_wrong_predictions():
    np = pytest.importorskip("numpy")
    from ml.review_comparison import fit_temperature, hybrid, rescale

    examples = [row for row in fixture() if row.attributes.get("assignment_presence") == "ABSENT"][:6]
    head = "assignment_presence"
    scores = {head: np.tile([0.98, 0.01, 0.01], (len(examples), 1))}
    temperature = fit_temperature(examples, scores)
    assert temperature > 1
    estimated = rescale(scores, temperature)[head]
    np.testing.assert_allclose(estimated.sum(axis=1), 1)
    assert estimated[0, 1] > scores[head][0, 1]
    np.testing.assert_array_equal(hybrid({"linear": scores}, "cascade", {"linear": {}})[head], scores[head])


def test_annotation_return_rejects_identity_changes_and_reports_agreement():
    row = fixture()[0]
    queue = [{"annotation": row.model_dump(mode="json")}]
    checked = summarize(queue, [[row], [row]])
    assert checked["returned"] == checked["paired_candidates"] == 1
    assert checked["comparisons"]["workload.teamwork"] == {"agree": 1, "paired": 1, "kappa": None}
    with pytest.raises(ValueError, match="candidate_identity_changed"):
        summarize(queue, [[row.model_copy(update={"course": "ECO9999"})]])
    with pytest.raises(ValueError, match="duplicate_returned_annotation"):
        summarize(queue, [[row, row]])


def test_epoch_resume_matches_uninterrupted_training(tmp_path, monkeypatch):
    np = pytest.importorskip("numpy")
    pytest.importorskip("torch")
    pytest.importorskip("transformers")
    monkeypatch.setattr(data, "PRIVATE", tmp_path)
    rows = fixture(reviews=24)
    split = data.make_split(rows)
    config = TrainingConfig(epochs=1, batch_size=16, seed=42)
    two_epochs = config.model_copy(update={"epochs": 2})
    init = {"data_hash": "a" * 64, "source": "synthetic"}
    checkpoint = tmp_path / "state.pt"
    model_run(split, tmp_path / "first", "kobert", config, checkpoint=checkpoint, **init)
    _, resumed = model_run(split, tmp_path / "resumed", "kobert", two_epochs,
                           checkpoint=checkpoint, resume_epoch=True, **init)
    _, continuous = model_run(split, tmp_path / "continuous", "kobert", two_epochs, **init)
    assert resumed["training_history"] == continuous["training_history"]
    a, _ = open_model(tmp_path / "resumed")
    b, _ = open_model(tmp_path / "continuous")
    examples = [row.text for row in split["test"][:3]]
    for key, scores in a.scores(examples).items():
        np.testing.assert_array_equal(scores, b.scores(examples)[key])
    with pytest.raises(ValueError, match="checkpoint_input_changed"):
        model_run(split, tmp_path / "mismatch", "kobert", two_epochs, checkpoint=checkpoint,
                  resume_epoch=True, data_hash="b" * 64, source="synthetic")
