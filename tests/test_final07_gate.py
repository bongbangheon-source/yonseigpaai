from scripts.final07_gate import assess, load_passes, score_passes


def test_gate_checks_exact_sample_sizes():
    assert score_passes("agent_intent", {"passed": 196, "total": 200})
    assert not score_passes("agent_intent", {"passed": 195, "total": 200})
    assert not score_passes("journeys", {"passed": 59, "total": 59})
    assert not score_passes("long_turn", {"passed": 59, "total": 59})
    assert score_passes("long_turn", {"passed": 57, "total": 60})


def test_gate_fails_closed_without_independent_artifacts(tmp_path):
    state = {"candidate_product_commit": "test", "ready_for_full_evaluation": True}
    evidence = {"product_commit": "test", "safety": {"cross_user_disclosure": False}}
    result = assess(state, evidence, tmp_path)
    assert result["status"] == "CANDIDATE_READY"
    assert {"recorded_receipts", "reproducible_zip", "cross_user_disclosure"} <= set(result["remaining"])
    assert result["release_prep_started"] is False


def test_load_gate_requires_sustained_runs_and_a_successful_overload_recovery():
    runs = [{
        "users": users,
        "repeat": repeat,
        "seconds": 600 if users >= 20 else 30,
        "requests": users * 20,
        "outcomes": {"ok": users * 20},
        "isolation_or_state_errors": 0,
        "simple_reads": {"p95_ms": 400},
        "by_operation": {"roadmap": {"p50_ms": 500, "p95_ms": 900}},
        "resources": [{"api_threads": 3}],
        "overload_recovery": {
            operation: {"outcome": "ok", "elapsed_ms": 300}
            for operation in ("academic", "workspace", "roadmap")
        },
    } for users in (1, 5, 10, 20, 50) for repeat in (1, 2, 3)]
    report = {"mode": "full", "commit": "test", "complete": True, "runs": runs}
    assert load_passes(report, "test")
    assert not load_passes(report, "another")

    runs[-1]["overload_recovery"]["roadmap"]["outcome"] = "request_unavailable"
    assert not load_passes(report, "test")
    runs[-1]["overload_recovery"]["roadmap"]["outcome"] = "ok"
    runs[-1]["seconds"] = 599
    assert not load_passes(report, "test")
