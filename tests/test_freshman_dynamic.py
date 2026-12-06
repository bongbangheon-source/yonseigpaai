from apps.api.freshman_dynamic import Action, Policy, execute


def action(key, required=False):
    return Action(key, key[0], 3, int(required), 2, 0, 0.5)


def test_dynamic_recovery_keeps_success_and_cannot_see_unattempted_deadlines():
    rows = {key: action(key, key.startswith("B")) for key in ("A", "B1", "B2", "C")}
    plans = (("A", "B1"), ("A", "B2"), ("B2", "C"))
    policy = Policy(("B1",), plans, dynamic=True)
    won, steps = execute(rows, policy, {"A"}, {"B1": 0, "B2": 9, "C": 9}, (1, 1, 1), 0)
    assert won == {"A", "B2"}
    assert [step[0] for step in steps] == ["B1", "B2"]
    _, other = execute(rows, policy, {"A"}, {"B1": 0, "B2": 0, "C": 9}, (1, 1, 1), 0)
    assert [step[0] for step in other][:2] == ["B1", "B2"]


def test_fixed_sequence_does_not_add_an_unrequested_replacement():
    rows = {key: action(key) for key in ("A", "B", "C")}
    policy = Policy(("B",), (("A", "B"), ("A", "C")))
    won, steps = execute(rows, policy, {"A"}, {"B": 0, "C": 9}, (1, 1), 0)
    assert won == {"A"}
    assert steps == (("B", False),)
