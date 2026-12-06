from copy import deepcopy
from hashlib import sha256

import pytest

from scripts.validate_final065 import VERSION, compare_product, validate


def pair():
    expected = {
        "primary": "timetable",
        "secondary": [],
        "linked": False,
        "expected_conditions": {"target": 12},
        "expected_changes": {"target": {"before": 15, "after": 12}},
        "unchanged": ["required"],
        "expected_tools": ["catalogue", "solve"],
        "expected_predecessors": {"solve": ["catalogue"]},
        "tool_inputs": {"solve": {"target": 12}},
        "expected_result_fields": {"shape": "structured_preview"},
        "clarification": False,
        "requires_confirmation": False,
        "forbidden_tools": ["save"],
    }
    base = {"target": 15, "required": ["ECO1101"]}
    after = base | {"target": 12}
    calls = [
        {
            "tool": name,
            "status": "RESOLVED",
            "input_valid": True,
            "output_valid": True,
            "input": {"intent": "timetable", "context": after.copy()},
            "output": {"shape": "synthetic"},
        }
        for name in ("catalogue", "solve")
    ]
    observed = {
        "primary": "timetable",
        "secondary": [],
        "linked": False,
        "mode": "contract",
        "after": after,
        "clarification": False,
        "requires_confirmation": False,
        "state_observation": "NOT_APPLICABLE",
        "trace": calls,
        "result": {"shape": "structured_preview"},
    }
    digest = sha256(b"test").hexdigest()
    return (
        [
            {
                "id": "A",
                "split": "independent",
                "previous_state": base,
                "turns": [expected],
            }
        ],
        {
            "contract": VERSION,
            "dataset_sha256": digest,
            "results": [{"id": "A", "initial": base, "turns": [observed]}],
        },
        digest,
    )


@pytest.mark.parametrize(
    "defect",
    (
        "conditions",
        "operations",
        "tool_input",
        "missing",
        "forbidden",
        "order",
        "output_invalid",
        "execution_failed",
        "extra",
        "lost_condition",
    ),
)
def test_contract_rejects_corruption(defect):
    cases, report, digest = pair()
    assert validate(cases, report, digest)["scores"]["independent"]["exact"] == 1
    turn = report["results"][0]["turns"][0]
    trace = turn["trace"]
    if defect == "conditions":
        turn["after"]["target"] = 13
    elif defect == "operations":
        report["results"][0]["initial"] = {"required": ["ECO1101"], "target": 9}
    elif defect == "tool_input":
        trace[-1]["input"]["context"]["target"] = 10
    elif defect == "missing":
        trace.pop()
    elif defect == "forbidden":
        trace[-1]["tool"] = "save"
    elif defect == "order":
        trace.reverse()
    elif defect == "output_invalid":
        trace[-1]["output_valid"] = False
    elif defect == "execution_failed":
        trace[0]["status"] = "TOOL_ERROR"
    elif defect == "extra":
        trace.append(deepcopy(trace[-1]))
    else:
        turn["after"]["required"] = []
    assert validate(cases, report, digest)["failures"]


@pytest.mark.parametrize("defect", ("hash", "duplicate", "missing", "turns"))
def test_contract_rejects_invalid_dataset_trace(defect):
    cases, report, digest = pair()
    if defect == "hash":
        digest = "0" * 64
    elif defect == "duplicate":
        report["results"].append(report["results"][0])
    elif defect == "missing":
        report["results"].clear()
    else:
        report["results"][0]["turns"].clear()
    with pytest.raises(ValueError):
        validate(cases, report, digest)


@pytest.mark.parametrize(
    "defect", ("gpa", "graduate", "double_credit", "timetable", "active")
)
def test_actual_output_contract_rejects_false_product_success(defect):
    expectations = {
        "fields": {"audit.status": "unmet", "timetable.hours.friday": 0},
        "decimal": {"gpa": "4.0", "earned": "3"},
        "successful_tools": ["calculate_credits"],
    }
    snapshot = {"active": "plan-a", "revision": 1}
    row = {
        "http_status": 200,
        "state": {"before": snapshot, "after": snapshot.copy()},
        "trace": [
            {"tool": "calculate_credits", "status": "RESOLVED", "output_valid": True}
        ],
        "result": {
            "gpa": "4",
            "earned": 3,
            "audit": {"status": "unmet"},
            "timetable": {"hours": {"friday": 0}},
        },
    }
    assert all(compare_product(row, expectations).values())
    if defect == "gpa":
        row["result"]["gpa"] = "4.3"
    elif defect == "graduate":
        row["result"]["audit"]["status"] = "met"
    elif defect == "double_credit":
        row["result"]["earned"] = 6
    elif defect == "timetable":
        row["result"]["timetable"]["hours"]["friday"] = 50
    else:
        row["state"]["after"]["active"] = "plan-b"
    assert not all(compare_product(row, expectations).values())
