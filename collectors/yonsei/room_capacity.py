"""Separate physical room evidence from official seat quota observations."""

import re
from typing import Literal
from unicodedata import normalize

from pydantic import BaseModel, Field, model_validator


class RoomObservation(BaseModel):
    room: str = Field(min_length=1, max_length=60)
    as_of: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    kind: Literal["physical_seats", "room_capacity", "range"]
    value: int | None = Field(default=None, ge=0, le=100_000)
    lower: int | None = Field(default=None, ge=0, le=100_000)
    upper: int | None = Field(default=None, ge=0, le=100_000)
    source: str = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_evidence(self):
        if self.kind == "range":
            if self.value is not None or self.lower is None or self.upper is None or self.lower > self.upper:
                raise ValueError("invalid_capacity_range")
        elif self.value is None or self.lower is not None or self.upper is not None:
            raise ValueError("invalid_room_observation")
        return self


def room_key(value):
    return "".join(normalize("NFKC", value).upper().split())


def review_room_capacity(observations):
    by_room = {}
    for row in observations:
        key = (room_key(row.room), row.as_of or "", row.kind)
        by_room.setdefault(key, set()).add((row.source, row.value, row.lower, row.upper))
    return [{"room": key[0], "as_of": key[1] or None, "kind": key[2],
             "state": "conflict" if len({row[1:] for row in rows}) > 1 else "observed",
             "evidence": sorted(rows, key=str)}
            for key, rows in sorted(by_room.items())]


def quota_history(rows):
    """Keep overall and overlapping subgroup rows distinct across observations."""
    history = {}
    for term, section, stage, as_of, group in rows:
        key = (term, section, stage, as_of, group.kind, group.key or "")
        if key in history and history[key] != group.capacity:
            raise ValueError("conflicting_quota")
        history[key] = group.capacity
    return [{"term": key[0], "section": key[1], "stage": key[2], "as_of": key[3],
             "kind": key[4], "group": key[5] or None, "official_capacity": value}
            for key, value in sorted(history.items())]


def read_capacity_fixture(file, source):
    from openpyxl import load_workbook

    if not source.startswith("synthetic:"):
        raise ValueError("unsupported_workbook_layout")
    workbook = load_workbook(file, read_only=True, data_only=False, keep_links=False)
    try:
        if len(workbook.worksheets) != 1:
            raise ValueError("unrecognized_room_workbook")
        rows = workbook.worksheets[0].iter_rows(max_col=6)
        fields = ("room", "as_of", "kind", "value", "lower", "upper")
        if tuple(cell.value for cell in next(rows, ())) != fields:
            raise ValueError("unrecognized_room_headers")
        result = []
        for index, row in enumerate(rows):
            if index >= 5000 or any(cell.data_type == "f" for cell in row):
                raise ValueError("invalid_room_row")
            if any(cell.value is not None for cell in row):
                result.append(RoomObservation(source=source, **dict(zip(fields, [cell.value for cell in row], strict=True))))
        return result
    finally:
        workbook.close()


def read_room_workbook(file, source_id, *, as_of=None):
    """Read the observed H01/H02/H03 layouts without using headcounts as capacities."""
    from openpyxl import load_workbook

    layouts = {
        "H01": (5, 19, "강의실정원", "room_capacity"),
        "H02": (2, 32, "강의실수용인원", "physical_seats"),
        "H03": (5, 19, "강의실(강의실수용인원)", "physical_seats"),
    }
    if source_id not in layouts:
        raise ValueError("unrecognized_room_source")
    header, column, expected, kind = layouts[source_id]
    workbook = load_workbook(file, read_only=True, data_only=True, keep_links=False)
    try:
        if len(workbook.worksheets) != 1:
            raise ValueError("unrecognized_room_workbook")
        values = workbook.worksheets[0].iter_rows(max_col=column + 1, values_only=True)
        observations = []
        for index, row in enumerate(values, start=1):
            if index > 5000:
                raise ValueError("too_many_room_rows")
            raw = room_key(str(row[column] or ""))
            if index == header and raw != expected:
                raise ValueError("unrecognized_room_headers")
            if index <= header:
                continue
            match = re.fullmatch(r"([A-Z0-9가-힣-]{2,24})\(([0-9]{1,5})\)", raw)
            if match:
                observations.append(RoomObservation(room=match[1], value=int(match[2]), as_of=as_of,
                                                    kind=kind, source=f"{source_id}:R{index}C{column + 1}"))
            if source_id == "H02":
                label = room_key(str(row[13] or ""))
                interval = re.fullmatch(r"([0-9]{1,5})[-~～]([0-9]{1,5})", room_key(str(row[10] or "")))
                if interval and re.fullmatch(r"[A-Z0-9가-힣-]{2,24}", label):
                    observations.append(RoomObservation(room=label, lower=int(interval[1]), upper=int(interval[2]),
                                                        as_of=as_of, kind="range", source=f"H02:R{index}C11"))
        return observations
    finally:
        workbook.close()
