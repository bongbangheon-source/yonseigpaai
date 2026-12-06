"""Exercise the published catalogue's controls without constructing portal requests."""

import asyncio
import json
import re
import sys
from pathlib import Path
from tempfile import mkdtemp
from time import monotonic
from urllib.parse import urlsplit

from collectors.yonsei.live_pilot import COURSE_PATH, HOST, UNIT_PATH
from collectors.yonsei.request_payload import parse_payload

ACTION_TIMEOUT = 7_000
BOOTSTRAP_TIMEOUT = 65_000
RESPONSE_TIMEOUT = 34_000
MAX_OPTION_PAGES = 14
SECTION_KEY = re.compile(r"\b[A-Z]{3}[0-9]{4}-[0-9]{2}-[0-9]{2}\b")
CONTROLS = {
    "year": "학년도/학기",
    "semester": "학년도/학기",
    "programme": "구분",
    "campus": "캠퍼스",
    "college": "대학(원)/분류",
    "department": "개설학과",
    "search": "조회",
}
SELECTIONS = (
    ("semester", "2학기", "SEMESTER_SELECTED", "dsUnivCd"),
    ("programme", "학부(신촌)", None, "dsUnivCd"),
    ("campus", "신촌", "CAMPUS_SELECTED", None),
    ("college", "상경대학", "COLLEGE_SELECTED", "dsFaclyCd"),
    ("department", "경제학부", "DEPARTMENT_SELECTED", None),
)
PUBLIC_DISPLAY = re.compile(
    r"(?:20[0-9]{2}|[1-4]학기|계절제|겨울학기|여름학기|전체|"
    r"학부\((?:신촌|국제|서울|미래)\)|신촌|국제|서울|미래|상경대학|경제학부|경제학전공|조회)"
)
EQUIVALENT_LABELS = {"경제학부": ("경제학전공",)}
DIALOG = "[role=dialog]:visible, .cl-dialog:visible"


class ControlError(Exception):
    """A visible action could not be verified."""


def field_caption(frame, name):
    return frame.locator(".cl-output.label_search:visible").filter(
        has_text=re.compile(r"^\s*" + re.escape(CONTROLS[name]) + r"\s*$")
    )


async def control(frame, name):
    if name == "search":
        return frame.locator(".cl-button.btn_search.cl-even-row:visible").filter(has_text=re.compile(r"^\s*조회\s*$"))
    caption = field_caption(frame, name)
    selector = ".cl-numbereditor" if name == "year" else ".cl-combobox"
    identifiers = await caption.evaluate("""(label, { selector, maxGap }) => {
        const base = label.getBoundingClientRect();
        return [...document.querySelectorAll(selector)].filter(element => {
            const rect = element.getBoundingClientRect();
            const gap = rect.left - base.right;
            return rect.width > 0 && rect.height > 0 && getComputedStyle(element).visibility === 'visible'
                && Math.abs(rect.top - base.top) < 2 && gap >= 0 && gap < maxGap;
        }).map(element => element.id);
    }""", {"selector": selector, "maxGap": 100 if name == "semester" else 24}, timeout=ACTION_TIMEOUT)
    if len(identifiers) != 1 or not re.fullmatch(r"uuid-[a-z0-9]+", identifiers[0]):
        raise ControlError("labelled_widget_unverified")
    return frame.locator(f'[id="{identifiers[0]}"]:visible')


def display_text(value):
    return re.sub(r"\s+", "", value)


def expected_label(expected):
    names = (expected, *EQUIVALENT_LABELS.get(expected, ()))
    return re.compile(r"^\s*(?:" + "|".join(r"\s*".join(map(re.escape, name)) for name in names) + r")\s*$")


async def displayed_value(box):
    return display_text(await box.evaluate("""element => {
        const input = element.matches('input') ? element : element.querySelector('input:not([type=hidden])');
        return input?.value ?? element.querySelector('.cl-text')?.textContent ?? element.innerText;
    }""", timeout=ACTION_TIMEOUT))


async def wait_value(box, expected):
    from playwright.async_api import expect

    pattern = expected_label(expected)
    inputs = box.locator("input:not([type=hidden]):visible")
    if await inputs.count():
        await expect(inputs).to_have_value(pattern, timeout=ACTION_TIMEOUT)
    else:
        await expect(box).to_have_text(pattern, timeout=ACTION_TIMEOUT)


async def choose(frame, box, expected, details):
    from playwright.async_api import expect

    details["action"] = "open_list_with_keyboard"
    trigger = box.get_by_role("combobox").filter(visible=True)
    await expect(trigger).to_be_enabled(timeout=ACTION_TIMEOUT)
    # Alt+Down is the published widget's keyboard binding for opening the list.
    await trigger.press("Alt+ArrowDown", timeout=ACTION_TIMEOUT)
    details["action"] = "wait_for_popup"
    try:
        await expect(trigger).to_have_attribute("aria-expanded", "true", timeout=2_000)
    except AssertionError:
        details["action"] = "click_dropdown_button"
        await box.locator(".cl-combobox-button:visible").click(timeout=ACTION_TIMEOUT)
        details["action"] = "wait_for_popup"
        await expect(trigger).to_have_attribute("aria-expanded", "true", timeout=ACTION_TIMEOUT)
    popup_id = await trigger.get_attribute("aria-controls", timeout=ACTION_TIMEOUT)
    if not popup_id:
        raise ControlError("popup_ownership_unverified")
    popup = frame.locator(f"[id={css_value(popup_id)}]:visible")
    await popup.wait_for(timeout=ACTION_TIMEOUT)
    details["action"] = "select_visible_option"
    options = popup.locator('[role=option]:visible, .cl-combobox-item:visible').filter(has_text=expected_label(expected))
    for page_number in range(1, MAX_OPTION_PAGES + 1):
        details["option_pages_viewed"] = page_number
        if await options.count():
            await options.click(timeout=ACTION_TIMEOUT)
            return
        active = await trigger.get_attribute("aria-activedescendant", timeout=ACTION_TIMEOUT)
        if not active or page_number == MAX_OPTION_PAGES:
            break
        # Only a window of options is rendered by eXBuilder. PageDown uses
        # its native navigation to reveal the next window without committing.
        await trigger.press("PageDown", timeout=ACTION_TIMEOUT)
        try:
            await expect(trigger).not_to_have_attribute("aria-activedescendant", active, timeout=650)
        except AssertionError:
            break
    raise ControlError("target_option_unavailable")


def css_value(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def public_response(response, path, dataset=None, year=None):
    url = urlsplit(response.url)
    request = response.request
    if (url.scheme != "https" or url.netloc != HOST or url.path != path or url.query
            or request.method != "POST"):
        return False
    if dataset is None:
        return True
    kind, fields = parse_payload(request.headers.get("content-type", ""), request.post_data_buffer or b"")
    if kind != "exbuilder-form":
        return False
    rows = fields["dataset"]["rows"]
    return (len(rows) == 1 and rows[0].get("dsNm") == dataset
            and (year is None or rows[0].get("syy") == year))


async def verified_response(page, routes, path, action, details, *, dataset=None, year=None):
    answer = asyncio.get_running_loop().create_future()
    halted = asyncio.create_task(routes.halted.wait())

    def receive(response):
        if not answer.done() and public_response(response, path, dataset, year):
            answer.set_result(response)

    page.on("response", receive)
    try:
        await action()
        details["action"] = "wait_for_response"
        timeout = None if path == COURSE_PATH else RESPONSE_TIMEOUT / 1000
        done, _ = await asyncio.wait({answer, halted}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
        if halted in done:
            raise ControlError(routes.stop)
        if answer not in done:
            raise TimeoutError
        response = answer.result()
    finally:
        page.remove_listener("response", receive)
        answer.cancel()
        halted.cancel()
        await asyncio.gather(halted, return_exceptions=True)
    details["status"] = response.status
    if response.status != 200 or await response.finished() is not None or routes.stop:
        raise ControlError("response_unverified")
    return response


async def set_control(page, frame, routes, name, expected, dependent, details):
    box = await control(frame, name)
    details["action"] = "read_displayed_value"
    before = await displayed_value(box)
    details["actual"] = before if PUBLIC_DISPLAY.fullmatch(before) else "" if not before else "other"
    if not expected_label(expected).fullmatch(before):
        if name == "year":
            if not re.fullmatch(r"202[3-7]", before):
                raise ControlError("initial_year_unverified")
            field = frame.get_by_role("spinbutton").filter(visible=True)
            delta = -1 if int(before) > int(expected) else 1
            key = "ArrowDown" if delta == -1 else "ArrowUp"
            for year in range(int(before) + delta, int(expected) + delta, delta):
                async def select_year(target_year=year):
                    details["action"] = "step_year"
                    await field.press(key, timeout=ACTION_TIMEOUT)
                    await wait_value(await control(frame, name), str(target_year))

                await verified_response(page, routes, UNIT_PATH, select_year, details,
                                        dataset=dependent, year=str(year))
                await asyncio.wait_for(routes.network_idle.wait(), timeout=RESPONSE_TIMEOUT / 1000)
        elif dependent:
            await verified_response(page, routes, UNIT_PATH, lambda: choose(frame, box, expected, details),
                                    details, dataset=dependent)
        else:
            await choose(frame, box, expected, details)
    details["action"] = "verify_displayed_value"
    box = await control(frame, name)
    await wait_value(box, expected)
    details["actual"] = await displayed_value(box)


async def dismiss_notice(frame, details):
    dialogs = frame.locator(DIALOG)
    details["dialog_count"] = await dialogs.count()
    if details["dialog_count"]:
        details["action"] = "dismiss_notice"
        notice = dialogs.filter(has=frame.locator('iframe[src*="/smarteditor2/preview.html"]'))
        await notice.get_by_role("button", name=re.compile(r"^(?:닫기|확인)$")).click(timeout=ACTION_TIMEOUT)
        await notice.wait_for(state="hidden", timeout=ACTION_TIMEOUT)


async def search_economics_2026_2(page, routes, *, campus="sinchon", term="2026-2"):
    from playwright.async_api import Error

    from collectors.yonsei.catalogue_capture import (
        CAMPUS_LABELS,
        REGULAR_TERMS,
        catalogue_rows,
        save_catalogue_capture,
    )

    if term not in REGULAR_TERMS or campus not in CAMPUS_LABELS:
        raise ValueError("unsupported_economics_scope")
    year, semester = term.split("-")
    started = monotonic()
    result = {"states": [], "steps": [], "search_clicked": False, "visible_section_keys": 0,
              "catalogue_response_verified": False, "scope": {"term": term, "campus": campus}}
    routes.catalogue_search = result

    def mark(state):
        result["states"].append({"state": state, "seconds": round(monotonic() - started, 2)})

    def step(name, expected=None):
        details = {"control": name, "expected": expected, "action": "wait"}
        result["steps"].append(details)
        return details

    mark("PAGE_LOADED")
    frame = page.main_frame
    details = step("initial_units")
    try:
        await asyncio.wait_for(routes.units_ready.wait(), timeout=RESPONSE_TIMEOUT / 1000)
        # The first unit reply can precede the notice and language replies
        # required for the labelled form to finish rendering.
        details["action"] = "wait_for_labelled_form"
        await field_caption(frame, "year").wait_for(timeout=BOOTSTRAP_TIMEOUT)
        details["action"] = "wait_for_bootstrap_responses"
        await asyncio.wait_for(routes.network_idle.wait(), timeout=RESPONSE_TIMEOUT / 1000)
        if routes.stop:
            return result
        mark("INITIALIZATION_COMPLETE")
        details = step("notice")
        await dismiss_notice(frame, details)
        mark("NOTICE_HANDLED")
        details = step("controls")
        for name in CONTROLS:
            details["action"] = f"locate_{name}"
            await (await control(frame, name)).wait_for(timeout=ACTION_TIMEOUT)
        mark("CONTROLS_READY")
        details = step("year", year)
        await set_control(page, frame, routes, "year", year, "dsUnivCd", details)
        mark("YEAR_SELECTED")
        for name, expected, state, dependent in SELECTIONS:
            if routes.stop:
                return result
            if name == "campus":
                expected = CAMPUS_LABELS[campus]
            if name == "semester":
                expected = f"{semester}학기"
            details = step(name, expected)
            if name == "department":
                details["action"] = "wait_for_department_list"
                await asyncio.wait_for(routes.department_list(term).wait(), timeout=RESPONSE_TIMEOUT / 1000)
            await set_control(page, frame, routes, name, expected, dependent, details)
            if state:
                mark(state)
        details = step("search", "조회")
        if routes.stop:
            return result
        button = await control(frame, "search")
        details["action"] = "verify_actionable"
        await button.click(trial=True, timeout=ACTION_TIMEOUT)
        mark("SEARCH_READY")

        async def submit():
            details["action"] = "click_search"
            routes.begin_search()
            await button.click(timeout=ACTION_TIMEOUT)
            result["search_clicked"] = True
            mark("SEARCH_SUBMITTED")

        response = await verified_response(page, routes, COURSE_PATH, submit, details)
        result["catalogue_response_verified"] = True
        mark("RESULTS_RECEIVED")
        details["action"] = "verify_queue_completion"
        await asyncio.wait_for(routes.queue_completed.wait(), timeout=RESPONSE_TIMEOUT / 1000)
        details["action"] = "normalize_course_response"
        body = await response.body()
        try:
            rows = catalogue_rows(json.loads(body))
            if rows is None:
                raise ValueError("course_dataset_unverified")
            result["capture"] = save_catalogue_capture(body, rows, campus, term)
            result["row_state"] = "rows_available" if rows else "verified_empty"
        except (ValueError, TypeError) as error:
            reason = str(error) if not isinstance(error, json.JSONDecodeError) else "course_json_unverified"
            details["validation_reason"] = reason
            raise ControlError(reason) from None
        mark("RESULTS_PARSED")
        details["action"] = "normalized_response_verified"
    except (ControlError, Error, AssertionError, TimeoutError) as error:
        details["reason"] = routes.stop or failure_reason(error, details["action"])
        details["seconds"] = round(monotonic() - started, 2)
        result["failure"] = details
        result["last_request"] = routes.visited[-1] if routes.visited else None
        result["pending_requests"] = [dict(pending) for pending in getattr(routes, "pending", {}).values()]
    return result


def failure_reason(error, action):
    if isinstance(error, ControlError):
        return str(error)
    message = str(error)
    if "intercepts pointer events" in message:
        return "pointer_intercepted"
    if "strict mode violation" in message:
        return "control_or_option_ambiguous"
    if "not enabled" in message:
        return "control_disabled"
    if "not visible" in message:
        return "control_not_visible"
    return {
        "wait_for_response": "expected_response_timeout",
        "wait_for_labelled_form": "labelled_form_not_rendered",
        "wait_for_popup": "popup_did_not_open",
        "verify_displayed_value": "displayed_value_did_not_match",
        "select_visible_option": "target_option_unavailable",
    }.get(action, "timeout_or_state_unverified")


async def observe_assisted_search(page, routes, seconds):
    from playwright.async_api import Error

    result = {"response_verified": False, "visible_section_keys": 0}
    try:
        async with page.expect_response(lambda item: public_response(item, COURSE_PATH),
                                        timeout=seconds * 1000) as response_info:
            print(f"Guest catalogue window available for manual input for up to {seconds} seconds.",
                  file=sys.stderr, flush=True)
        response = await response_info.value
        result["response_verified"] = response.status == 200 and await response.finished() is None and not routes.stop
        if result["response_verified"]:
            grid = page.locator(".cl-grid:visible").filter(has_text=SECTION_KEY)
            text = await grid.inner_text(timeout=ACTION_TIMEOUT)
            result["visible_section_keys"] = len(set(SECTION_KEY.findall(text)))
    except Error:
        result["reason"] = routes.stop or "assisted_result_unverified"
    return result


def mileage_controls(page):
    return page.locator(".cl-grid-ctrl-inherit:visible")


async def mileage_icon_indices(page):
    controls = mileage_controls(page)
    await controls.first.wait_for(timeout=ACTION_TIMEOUT)
    return await controls.evaluate_all("""nodes => nodes.flatMap((element, index) => {
        const code = element.closest('.cl-grid-row')?.innerText.match(/[A-Z]{3}[0-9]{4}-[0-9]{2}-[0-9]{2}/)?.[0];
        return code && getComputedStyle(element).backgroundImage.includes('ico_sort05.png') ? [[code, index]] : [];
    })""")


async def observe_mileage_summary(page, routes, scope):
    from playwright.async_api import Error

    dialog = page.locator(DIALOG).filter(has=page.get_by_role("combobox"))
    result = {}
    stage = "locate_mileage_control"
    try:
        indices = [index for key, index in await mileage_icon_indices(page) if key == scope["section"]]
        if len(indices) != 1:
            return {"reason": "public_mileage_control_unavailable"}
        routes.begin_mileage(scope)
        stage = "open_mileage_popup"
        await mileage_controls(page).nth(indices[0]).click(timeout=ACTION_TIMEOUT)
        stage = "read_mileage_terms"
        await asyncio.wait_for(routes.mileage_terms_ready.wait(), timeout=ACTION_TIMEOUT / 1000)
        result["offered_terms"] = routes.mileage_terms
        if routes.mileage_reason:
            return {**result, "reason": routes.mileage_reason}
        if scope["term"] not in routes.mileage_terms:
            return {**result, "reason": "term_not_offered_for_section"}
        button = dialog.get_by_role("button", name="조회", exact=True)
        stage = "read_mileage_summary"
        if not routes.mileage_summary_ready.is_set() and await button.count() == 1:
            await button.click(timeout=ACTION_TIMEOUT)
        await asyncio.wait_for(routes.mileage_summary_ready.wait(), timeout=ACTION_TIMEOUT / 1000)
    except (TimeoutError, Error) as error:
        return {**result, "reason": routes.stop or failure_reason(error, stage), "stage": stage}
    finally:
        routes.mileage_armed = False
        close = dialog.locator(".cl-dialog-close:visible")
        if not routes.stop and await close.count() == 1:
            try:
                await close.click(timeout=ACTION_TIMEOUT)
                await dialog.wait_for(state="hidden", timeout=ACTION_TIMEOUT)
            except Error:
                routes.halt("mileage_popup_close_unverified")
    if routes.mileage_capture:
        return {**result, "capture": routes.mileage_capture}
    return {**result, "reason": routes.mileage_reason or "official_summary_unavailable"}


async def observe_mileage_sample(page, routes):
    from collectors.yonsei.mileage_capture import SAMPLE

    return await observe_mileage_summary(page, routes, SAMPLE)


async def save_failure_diagnostics(page, result, errors):
    from playwright.async_api import Error

    parent = Path(__file__).resolve().parents[2] / "artifacts/private"
    parent.mkdir(exist_ok=True, parents=True)
    folder = Path(mkdtemp(prefix="yonsei-ui-", dir=parent))
    report = {"search": result, "errors": errors, "frames": []}
    try:
        for frame in page.frames:
            url = urlsplit(frame.url)
            record = {"path": url.path if url.hostname == HOST else None}
            report["frames"].append(record)
            record["elements"] = await frame.locator(
                ".cl-numbereditor input, .cl-combobox input, .cl-combobox-button, "
                ".cl-output.label_search, .cl-button.btn_search, [role=option], "
                ".cl-combobox-item, [role=dialog], .cl-dialog, iframe"
            ).evaluate_all("""(elements, pattern) => elements.slice(0, 100).map(element => {
                const rect = element.getBoundingClientRect();
                const visible = rect.width > 0 && rect.height > 0 && getComputedStyle(element).visibility === 'visible';
                const hit = visible && document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2);
                const displayed = (element.value ?? element.innerText ?? '').replace(/\\s+/g, '');
                return {
                    tag: element.tagName,
                    id: /^uuid-[a-z0-9]+$/.test(element.id) ? element.id : null,
                    role: element.getAttribute('role'),
                    expanded: element.getAttribute('aria-expanded'),
                    controls: element.hasAttribute('aria-controls'),
                    disabled: Boolean(element.disabled || element.closest('[aria-disabled=true], .cl-disabled')),
                    readonly: Boolean(element.readOnly),
                    visible,
                    pointer_target: Boolean(hit && (element === hit || element.contains(hit))),
                    displayed: new RegExp('^(?:' + pattern + ')$').test(displayed) ? displayed : null
                };
            })""", PUBLIC_DISPLAY.pattern)
        await page.screenshot(path=folder / "screen.png", timeout=3_000,
                              mask=[page.locator('input[type=password], input[autocomplete=username]')])
    except Error:
        report["capture_incomplete"] = True
    (folder / "state.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    return folder.name
