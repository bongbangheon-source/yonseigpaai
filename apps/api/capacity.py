"""Deterministic capacity analysis over one verified section identity."""

from collections import defaultdict
from datetime import datetime

from collectors.yonsei.room_capacity import room_key


def room_capacity(rows):
    ranges = {(row["lower_seats"], row["upper_seats"]) if row["kind"] == "range"
              else (row["seats"], row["seats"]) for row in rows}
    if not ranges:
        return {"state": "ROOM_CAPACITY_UNKNOWN", "lower": None, "upper": None, "evidence": rows}
    return {"state": "CAPACITY_CONFLICT" if len(ranges) > 1 else "OBSERVED",
            "lower": min(value[0] for value in ranges), "upper": max(value[1] for value in ranges),
            "evidence": rows}


def quota_history(rows):
    comparable = defaultdict(lambda: defaultdict(dict))
    for row in rows:
        if row.get("total") is None:
            continue
        key = (row["definition"], row["stage"])
        at = datetime.fromisoformat(row["observed_at"])
        if at.utcoffset() is None:
            raise ValueError("quota_observation_requires_timezone")
        if row.get("published_on"):
            at = datetime.fromisoformat(row["published_on"]).replace(tzinfo=at.tzinfo)
        signature = (row["total"], row.get("major"), str(row.get("grades")))
        comparable[key][at][signature] = row
    events = []
    reasons = set()
    for (_, stage), times in sorted(comparable.items()):
        previous = None
        for at, choices in sorted(times.items()):
            if len(choices) != 1:
                reasons.add("CONFLICTING_HISTORY")
                previous = None
                continue
            row = next(iter(choices.values()))
            displayed_at = row.get("published_on") or at.isoformat()
            if previous is None:
                events.append({"type": "FIRST_OBSERVATION", "after": row["total"], "stage": stage, "at": displayed_at})
            else:
                delta = row["total"] - previous["total"]
                event = {"before": previous["total"], "after": row["total"], "delta": delta, "stage": stage,
                         "at": displayed_at, "before_at": previous.get("published_on") or previous["observed_at"],
                         "source": row.get("source"), "expansion_rate": None}
                if row.get("correction"):
                    event["type"] = "CORRECTION"
                elif delta:
                    event["type"] = "QUOTA_INCREASE" if delta > 0 else "QUOTA_DECREASE"
                    if delta > 0 and previous["total"] > 0:
                        event["expansion_rate"] = delta / previous["total"]
                    if delta > 0:
                        reasons.add("OBSERVED_QUOTA_INCREASE")
                else:
                    event["type"] = "UNCHANGED"
                    reasons.add("OBSERVED_NO_CHANGE_WITHIN_WINDOW")
                events.append(event)
                for field in ("major", "grades"):
                    if (previous.get(field) is not None and row.get(field) is not None
                            and previous[field] != row[field] and not row.get("correction")):
                        events.append({**event, "type": f"{field.upper()}_QUOTA_CHANGE",
                                       "before": previous[field], "after": row[field], "delta": None,
                                       "expansion_rate": None})
            previous = row
    priority = ("CONFLICTING_HISTORY", "OBSERVED_QUOTA_INCREASE", "OBSERVED_NO_CHANGE_WITHIN_WINDOW")
    return {"state": next((state for state in priority if state in reasons), "INSUFFICIENT_HISTORY"),
            "events": events, "observations": rows}


def room_changes(rows):
    times = defaultdict(set)
    for row in rows:
        if row["at"] and row["rooms"]:
            times[datetime.fromisoformat(row["at"])].add(tuple(sorted(map(room_key, row["rooms"]))))
    changes, previous = [], None
    for at, values in sorted(times.items()):
        if len(values) != 1:
            previous = None
            continue
        rooms = next(iter(values))
        if previous and rooms != previous[1]:
            changes.append({"type": "ROOM_CHANGE", "before": previous[1], "after": rooms,
                            "before_at": previous[0].isoformat(), "at": at.isoformat()})
        previous = (at, rooms)
    return changes


def physical_gap(capacity, quota):
    low, high = capacity["lower"], capacity["upper"]
    if quota is None or low is None:
        return None
    return {"gap": [low - quota, high - quota], "spare_seats": [max(0, low - quota), max(0, high - quota)],
            "utilization": [quota / bound if bound else None for bound in (high, low)],
            "spare_ratio": [1 - quota / bound if bound else None for bound in (low, high)]}


def section_capacity(row):
    rooms = row["rooms"]
    grouped = defaultdict(list)
    for evidence in row["room_evidence"]:
        grouped[evidence["room"]].append(evidence)
    capacity = {key: room_capacity(items) for key, items in sorted(grouped.items())}
    not_eligible = not row["is_current"] or row["availability"] != "open"
    online = not rooms and any(label in (row.get("delivery_mode") or "").lower() for label in ("온라인", "video", "비대면"))
    match = ("CONFLICT" if any(item["state"] == "CAPACITY_CONFLICT" for item in capacity.values()) else
             "ROOM_NOT_ASSIGNED" if not rooms else "UNMATCHED" if not capacity else
             "MULTIPLE_CANDIDATES" if len(set(map(room_key, rooms))) > 1 else "UNIQUE_CANDIDATE")
    history = quota_history(row["quota_evidence"])
    latest = max(row["quota_evidence"], key=lambda item: datetime.fromisoformat(item["observed_at"]), default=None)
    if history["state"] == "CONFLICTING_HISTORY":
        latest = None
    total = latest["total"] if latest else None
    applicants = latest.get("applicants") if latest else None
    registration = max((item for item in row["quota_evidence"] if item.get("registered") is not None),
                       key=lambda item: datetime.fromisoformat(item["observed_at"]), default=None)
    registered = registration["registered"] if registration else None
    demand = {"state": "DEMAND_UNKNOWN", "applicants": applicants, "ratio": None, "excess": None,
              "application_basis": {key: latest.get(key) for key in ("stage", "total", "observed_at")}
              if applicants is not None else None,
              "registered": registered,
              "registration_ratio": registered / registration["total"] if registration and registration["total"] else None,
              "registration_basis": {key: registration.get(key) for key in ("stage", "total", "observed_at")}
              if registration else None}
    if total is not None and applicants is not None:
        demand.update(state="VERIFIED_EXCESS_DEMAND" if applicants > total else "VERIFIED_NO_EXCESS_DEMAND",
                      ratio=applicants / total if total else None, excess=max(0, applicants - total))
    gap = None
    if not not_eligible and not online and len(rooms) == 1 and len(capacity) == 1:
        gap = physical_gap(next(iter(capacity.values())), total)
    if (match == "UNIQUE_CANDIDATE" and row.get("verified_room_assignment") in capacity
            and capacity[row["verified_room_assignment"]]["lower"] == capacity[row["verified_room_assignment"]]["upper"]):
        match = "VERIFIED_MATCH"
    physical_state = ("NOT_APPLICABLE" if online or not_eligible else "CAPACITY_CONFLICT" if match == "CONFLICT" else
                      "QUOTA_UNKNOWN" if total is None else "ROOM_CAPACITY_UNKNOWN" if not capacity else "ROOM_UNVERIFIED")
    if gap and match == "VERIFIED_MATCH":
        physical_state = "VERIFIED_SPARE_CAPACITY" if gap["gap"][0] > 0 else "NO_SPARE_CAPACITY"
    state = ("NOT_ELIGIBLE" if not_eligible else "CONFLICTING_EVIDENCE" if
             history["state"] == "CONFLICTING_HISTORY" or match == "CONFLICT" else
             "OPERATIONAL_CONSTRAINT" if online or match == "MULTIPLE_CANDIDATES" else
             "NO_VERIFIED_PHYSICAL_HEADROOM" if physical_state == "NO_SPARE_CAPACITY" else
             "EXPANSION_REVIEW_CANDIDATE" if physical_state == "VERIFIED_SPARE_CAPACITY"
             and demand["state"] == "VERIFIED_EXCESS_DEMAND" else "INSUFFICIENT_EVIDENCE")
    changes = room_changes(row.get("room_history", []))
    if row["availability"] == "cancelled":
        changes.append({"type": "CANCELLED", "at": row.get("observed_at")})
    return {key: row[key] for key in ("term", "campus", "course_code", "section", "lab", "section_id",
                                      "availability", "observed_at")} | {
        "state": state, "room_match": match, "rooms": rooms, "room_capacity": capacity,
        "official_quota": latest, "quota_history": history, "room_changes": changes, "physical_state": physical_state,
        "conditional_physical_gap": gap, "official_demand": demand, "expansion_probability": None,
    }
