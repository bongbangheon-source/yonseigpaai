"""Checkpoint public mileage summaries from the verified catalogue grid."""

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from collectors.yonsei.catalogue_ui import (
    ACTION_TIMEOUT,
    mileage_controls,
    mileage_icon_indices,
    observe_mileage_summary,
)

PRIVATE = Path(__file__).resolve().parents[2] / "artifacts/private"
FINAL = {"collected", "cancelled", "no_official_data"}


def checkpoint_path(path):
    path = path.resolve()
    if not path.is_relative_to(PRIVATE) or path.suffix != ".json":
        raise ValueError("mileage_checkpoint_must_be_private_json")
    return path


def load_checkpoint(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_checkpoint(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    pending.replace(path)


def state(result):
    if result.get("capture"):
        return "collected"
    reason = result.get("reason")
    if reason in {"term_not_offered_for_section", "official_summary_unavailable"}:
        return "no_official_data"
    if reason in {"access_denied", "rate_limit", "challenge", "queue_access_denied", "sensitive_request"}:
        return "access_restricted"
    if reason in {"unverified_read_request", "public_mileage_response_unverified"}:
        return "schema_unverified"
    return "retryable"


async def collect_batch(page, routes, search, path, *, limit=None, course=None, section=None):
    from playwright.async_api import Error, TimeoutError

    entries = load_checkpoint(path)
    captured = json.loads((PRIVATE / search["capture"]["file"]).read_text(encoding="utf-8"))
    counts = Counter()
    pending = {}
    for row in captured["sections"]:
        key = row["section_key"]
        term, campus, section_key = key.split("|")
        if course and not section_key.startswith(course + "-") or section and section != section_key:
            continue
        if (existing := entries.get(key)) and existing["status"] in FINAL:
            counts["already_checked"] += 1
            continue
        if row["normalized"]["status"] == "cancelled":
            entries[key] = {"status": "cancelled"}
            counts["cancelled"] += 1
            continue
        pending[section_key] = {"term": term, "campus": campus, "section": section_key}
    save_checkpoint(path, entries)
    if not pending or routes.stop:
        return dict(counts)
    try:
        previous = set()
        while pending and not routes.stop:
            icons = await mileage_icon_indices(page)
            keys = {key for key, _ in icons}
            for section_key in sorted(keys & pending.keys()):
                if routes.stop or limit is not None and counts["attempted"] >= limit:
                    return dict(counts)
                scope = pending.pop(section_key)
                result = await observe_mileage_summary(page, routes, scope)
                status = state(result)
                key = "|".join(scope.values())
                entries[key] = {"status": status, "attempted_at": datetime.now(UTC).isoformat(), **result}
                save_checkpoint(path, entries)
                counts["attempted"] += 1
                counts[status] += 1
            if not pending or not keys or keys == previous or routes.stop:
                break
            previous = keys
            controls = mileage_controls(page)
            anchor = controls.nth(icons[len(icons) // 2][1])
            grid = anchor.locator(
                'xpath=ancestor::*[contains(concat(" ",normalize-space(@class)," ")," cl-grid ")][1]')
            box = await grid.bounding_box(timeout=ACTION_TIMEOUT)
            if not box:
                break
            await anchor.hover(timeout=ACTION_TIMEOUT)
            await page.mouse.wheel(0, max(60, int(box["height"] * 0.5)))
            try:
                await page.wait_for_function("""keys => [...document.querySelectorAll('.cl-grid-ctrl-inherit')].some(e => {
                    const key = e.closest('.cl-grid-row')?.innerText.match(/[A-Z]{3}[0-9]{4}-[0-9]{2}-[0-9]{2}/)?.[0];
                    return key && !keys.includes(key) && getComputedStyle(e).backgroundImage.includes('ico_sort05.png');
                })""", arg=list(keys), timeout=1500)
            except TimeoutError:
                break
    except Error:
        counts["grid_unavailable"] += 1
    if pending and not routes.stop:
        counts["row_not_reached"] = len(pending)
    return dict(counts)
