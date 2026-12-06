"""Compile scoped prerequisite evidence and replay it outside CP-SAT."""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from functools import partial
from json import loads

from apps.api.credit_engine import POINTS, grade_key
from apps.api.roadmap_inputs import term_index
from apps.api.section_eligibility import evaluate


@dataclass(frozen=True)
class PrerequisiteContext:
    # code -> (term, recorded grade, confirmed completion)
    completed: dict = field(default_factory=dict)
    in_progress: dict = field(default_factory=dict)
    section_facts: dict = field(default_factory=dict)
    records_incomplete: bool = False

    @classmethod
    def from_history(cls, completed, basis, history, cohort, records_incomplete, *, equivalences=()):
        from apps.api.credit_engine import PENDING, calculate_credits

        by_id = {row.id: row for row in history}
        passing = {}
        for row, result in zip(sorted(basis, key=lambda row: (row.term, row.course_code, row.id)),
                               calculate_credits(basis, cohort, equivalences=equivalences)["entries"], strict=True):
            if row.course_code not in completed or not (
                    Decimal(result["earned"]) > 0 or result["decision"] == "completed"
                    and result["raw_grade"] in {"P", "S"}):
                continue
            confirmed = by_id[row.id].status not in PENDING
            if (row.course_code not in passing
                    or term_index(row.term) > term_index(passing[row.course_code][0])):
                passing[row.course_code] = (
                    row.term, row.grade if confirmed and row.status != "recognized" else None, confirmed,
                )
        active = {}
        for row in history:
            if row.status in PENDING:
                active.setdefault(row.term, set()).add(row.course_code)
        return cls(passing, active, records_incomplete=bool(records_incomplete))


def inspect_ast(condition, resolve, combine, negate, constant, unknown):
    if type(condition) is bool:
        return constant(condition)
    if not isinstance(condition, dict):
        return unknown
    for operator in ("all", "any"):
        if operator in condition:
            parts = condition[operator]
            if not isinstance(parts, list) or not parts:
                return unknown
            return combine(operator, [inspect_ast(part, resolve, combine, negate, constant, unknown) for part in parts])
    if "not" in condition:
        return negate(inspect_ast(condition["not"], resolve, combine, negate, constant, unknown))
    return resolve(condition)


def completion_operand(condition):
    fact = condition.get("fact")
    if fact in ("completed", "in_progress") and isinstance(condition.get("has"), str):
        return fact, condition["has"], None
    if isinstance(fact, str) and fact.startswith("grade:") and "gte" in condition:
        try:
            threshold = Decimal(str(condition["gte"]))
            if threshold.is_finite() and 0 <= threshold <= Decimal("4.3"):
                return "grade", fact.removeprefix("grade:"), threshold
        except InvalidOperation:
            pass
    return None


def existing_value(operand, option, context):
    kind, code, minimum = operand
    term = option.course.term
    recorded, grade, confirmed = context.completed.get(code, (None, None, False))
    if kind == "in_progress":
        return code in context.in_progress.get(term, ())
    if code in context.completed and (recorded is None or term_index(recorded) < term_index(term)):
        if kind == "completed":
            return True
        points = POINTS.get(grade_key(grade))
        return points >= minimum if confirmed and points is not None else None
    return None if context.records_incomplete else False


def planned_before(option, prior, kind):
    if prior.course.id == option.course.id:
        return False
    earlier = term_index(prior.course.term) < term_index(option.course.term)
    return prior.course.term == option.course.term if kind == "in_progress" else earlier


def scoped_value(option, condition, context):
    # Section facts come from trusted callers, keyed by exact offering ID.
    # Absence of an approval or waiver remains unknown.
    if not option.section_ids:
        return None
    values = {evaluate(condition, context.section_facts.get(section, {}))[0] for section in option.section_ids}
    return values.pop() if len(values) == 1 else None


def add_section_constraints(model, variables, by_code, option, context):
    def combine(operator, literals):
        if len(literals) == 1:
            return literals[0]
        value = model.new_bool_var("section_prerequisite")
        if operator == "all":
            model.add_bool_and(literals).only_enforce_if(value)
            model.add_bool_or([~part for part in literals]).only_enforce_if(~value)
        else:
            model.add_bool_or(literals).only_enforce_if(value)
            model.add_bool_and([~part for part in literals]).only_enforce_if(~value)
        return value

    def constant(value):
        literal = model.new_constant(int(value))
        return literal, literal

    unknown = (constant(False)[0], constant(True)[0])

    def resolve(condition):
        operand = completion_operand(condition)
        if operand is None:
            value = scoped_value(option, condition, context)
            return unknown if value is None else constant(value)
        kind, code, _ = operand
        value = existing_value(operand, option, context)
        if value is True:
            return constant(True)
        choices = [variables[prior.course.id] for prior in by_code.get(code, ()) if planned_before(option, prior, kind)]
        witnessed = combine("any", choices) if choices else constant(False)[0]
        minimum = constant(False)[0] if kind == "grade" else witnessed
        # An incomplete history can leave an earlier completion unknown.
        maximum = constant(True)[0] if value is None else witnessed
        return minimum, maximum

    cautions = []
    selection = variables[option.course.id]
    for _, strength, encoded, _ in option.prerequisite_rules:
        lower, upper = inspect_ast(
            loads(encoded), resolve,
            lambda operator, parts: tuple(combine(operator, list(literals)) for literals in zip(*parts, strict=True)),
            lambda value: (~value[1], ~value[0]), constant, unknown,
        )
        if strength == "required":
            model.add_implication(selection, upper)
        caution = model.new_bool_var("conditional_section_prerequisite")
        model.add_bool_or([~selection, lower, caution])
        cautions.append((strength, caution))
    return cautions


def replay_section_constraints(options, context):
    """Recompute each selected condition from the chronological schedule."""
    def combine(operator, values):
        decisive = operator == "any"
        if decisive in values:
            return decisive
        return None if None in values else not decisive

    schedule = {option.course.code: option for option in options}
    issues = []
    for option in options:
        def resolve(condition, *, forecast, option):
            operand = completion_operand(condition)
            if operand is None:
                return scoped_value(option, condition, context)
            kind, code, _ = operand
            existing = existing_value(operand, option, context)
            if existing is True:
                _, _, confirmed = context.completed.get(code, (None, None, False))
                return True if forecast or confirmed and kind != "in_progress" else None
            before = schedule.get(code)
            if before and planned_before(option, before, kind):
                return True if forecast and kind != "grade" else None
            return existing

        for key, strength, encoded, source in option.prerequisite_rules:
            values = [inspect_ast(loads(encoded), partial(resolve, forecast=forecast, option=option), combine,
                                  lambda result: None if result is None else not result, bool, None)
                      for forecast in (True, False)]
            if values[0] is False and strength == "required":
                issue = "required_section_prerequisite_missing"
            elif values != [True, True]:
                issue = "conditional_section_prerequisite" if strength == "required" else "recommended_prerequisite_missing"
            else:
                continue
            issues.append({"code": issue, "course": option.course.code, "term": option.course.term,
                           "rule": key, "source": source})
    return issues


def planning_context(completed):
    return PrerequisiteContext(dict.fromkeys(completed, (None, None, True)))
