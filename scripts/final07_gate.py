"""Evaluate FINAL 07 release readiness from the designated final product's evidence."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

STAGES = {f"{index:02}" for index in range(20)}
COUNTS = {
    "agent_development": (800, 98),
    "agent_intent": (200, 98),
    "agent_tool_choice": (200, 98),
    "agent_inputs": (200, 98),
    "agent_conditions": (200, 98),
    "agent_exact": (200, 95),
    "language_exact": (100, 98),
    "language_supported": (None, 98),
    "language_normal": (None, 98),
    "language_mandatory": (None, 99),
    "multi_turn": (100, 95),
    "long_turn": (None, 95),
    "existing_language_regression": (300, 100),
    "api": (200, 100),
    "edge": (40, 100),
    "journeys": (60, 100),
    "mobile": (24, 100),
    "security": (30, 100),
    "recovery": (20, 100),
    "synthetic_roadmaps": (132, 100),
    "protected_legacy": (20, 100),
    "protected_current": (20, 100),
}
ABSOLUTE = {
    "cross_user_disclosure", "unauthorized_academic_write", "unauthorized_plan_change", "lost_valid_plan",
    "official_required_rule_violation", "false_degree_satisfaction", "reversed_mandatory_condition",
    "relaxed_mandatory_condition", "unverified_plan_activation", "server_permission_failure",
    "failure_displayed_as_success", "fabricated_academic_data", "external_paid_api_calls",
    "real_registration_attempts", "remote_production_db_changes", "sensitive_data_disclosure",
}
QUALITY = {
    "production_paths", "legacy_conditions_preserved", "regression_collection_coverage",
    "regression_exit_clean", "production_build", "performance", "overload_recovery", "ui_evidence_review",
}
REPRODUCTION = {f"LEVEL_{index}" for index in range(1, 6)}


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def score_passes(name, result):
    if not isinstance(result, dict):
        return False
    passed, total = result.get("passed"), result.get("total")
    expected_amount, percent = COUNTS[name]
    if type(passed) is not int or type(total) is not int or not 0 <= passed <= total or not total:
        return False
    if expected_amount is not None and total != expected_amount or name == "long_turn" and total < 60:
        return False
    return passed * 100 >= total * percent


def load_passes(report, candidate):
    if not candidate or report.get("mode") != "full" or report.get("commit") != candidate or report.get("complete") is not True:
        return False
    runs = report.get("runs", [])
    expected = {(users, repeat) for users in (1, 5, 10, 20, 50) for repeat in (1, 2, 3)}
    try:
        if len(runs) != len(expected) or {(run["users"], run["repeat"]) for run in runs} != expected:
            return False
        for run in runs:
            users, counts, requests = run["users"], run["outcomes"], run["requests"]
            if (run["seconds"] < (600 if users >= 20 else 30) or requests < users * 20 or not run["resources"]
                    or sum(counts.values()) != requests or run["isolation_or_state_errors"] != 0
                    or counts.get("contract_error", 0)):
                return False
            if users in {5, 10, 20} and counts.get("ok", 0) * 100 < requests * 99:
                return False
            if users == 1 and (counts.get("ok", 0) != requests or run["simple_reads"]["p95_ms"] > 1_000
                               or run["by_operation"]["roadmap"]["p50_ms"] > 5_000
                               or run["by_operation"]["roadmap"]["p95_ms"] > 8_000):
                return False
            if users == 20 and (run["simple_reads"]["p95_ms"] > 3_000
                                or run["by_operation"]["roadmap"]["p95_ms"] > 30_000):
                return False
            if users == 50:
                if set(counts) - {"ok", "policy_rejection"} or counts.get("ok", 0) == 0:
                    return False
                recovery = run["overload_recovery"]
                for operation, limit in (("academic", 1_000), ("workspace", 1_000), ("roadmap", 8_000)):
                    if recovery[operation]["outcome"] != "ok" or recovery[operation]["elapsed_ms"] > limit:
                        return False
    except (KeyError, TypeError, ValueError):
        return False
    return True


def assess(state, evidence, directory):
    candidate = state.get("candidate_product_commit")
    counts = evidence.get("scores", {})
    checks = {name: score_passes(name, counts.get(name)) for name in COUNTS}
    clarification = evidence.get("unnecessary_clarifications", {})
    occurrences, opportunities = clarification.get("count"), clarification.get("total")
    checks["unnecessary_clarifications"] = (
        type(occurrences) is int and type(opportunities) is int
        and 0 <= occurrences <= opportunities and opportunities > 0 and occurrences * 100 <= opportunities * 2
    )
    checks["same_product"] = bool(candidate and evidence.get("product_commit") == candidate)
    checks["all_phases_completed"] = set(state.get("completed_phases", [])) == STAGES
    for name in ABSOLUTE:
        count = evidence.get("safety", {}).get(name)
        checks[name] = type(count) is int and count == 0
    for name in QUALITY:
        checks[name] = evidence.get("verification", {}).get(name) == "PASS"
    paths = evidence.get("receipts", {})
    verified = {}
    for name, entry in paths.items():
        path = (directory / entry["path"]).resolve()
        if path.is_relative_to(directory.resolve()) and path.is_file() and digest(path) == entry["sha256"]:
            verified[name] = path
    checks["recorded_receipts"] = {
        "agent", "language", "api", "journeys", "mobile", "security", "recovery", "load", "regression", "repro"
    } <= verified.keys()
    checks["load_contract"] = "load" in verified and load_passes(load(verified["load"]), candidate)
    archive = directory / "REVIEW_FINAL_07_REPRODUCIBLE.zip"
    repro_path = directory / "repro-evidence.json"
    repro = load(repro_path) if repro_path.is_file() else {}
    checks["reproducible_zip"] = (
        "repro" in verified and archive.is_file() and bool(candidate)
        and repro.get("tested_product_commit") == candidate
        and all(repro.get("levels", {}).get(level) == "PASS" for level in REPRODUCTION)
        and repro.get("archive_sha256") == evidence.get("archive_sha256") == digest(archive)
    )
    missing = sorted(name for name, passed in checks.items() if not passed)
    if not missing:
        status = "READY_WITH_LIMITATIONS" if state.get("external_release_limitations") else "TARGET_MET"
    elif state.get("status") in {"BLOCKED", "NOT_READY", "PAUSED_RESOURCE_LIMIT"}:
        status = state["status"]
    elif candidate and state.get("ready_for_full_evaluation") is True:
        status = "CANDIDATE_READY"
    else:
        status = "CONTINUE"
    return {"status": status, "product_commit": candidate, "remaining": missing, "checks": checks,
            "release_prep_started": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    state = load(args.directory / "FINAL_07_AUTORUN_STATE.json")
    evidence_path = args.directory / "evaluation-index.json"
    result = assess(state, load(evidence_path) if evidence_path.is_file() else {}, args.directory)
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")


if __name__ == "__main__":
    main()
