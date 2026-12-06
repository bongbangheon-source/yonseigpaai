import asyncio
import os
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

from collectors.yonsei.catalogue_ui import (
    choose,
    control,
    displayed_value,
    public_response,
    wait_value,
)
from collectors.yonsei.live_pilot import HOST, UNIT_PATH

WIDGETS = """
<style>
  #line { display: flex; gap: 10px; align-items: start; color: black; }
  #line div { min-width: 60px; }
  .cl-output { width: 100px; }
  input { width: 55px; }
</style>
<div class="cl-combobox" id="uuid-decoy"><input role="combobox" value="다른 목록"></div>
<div id="line">
  <div class="cl-output label_search">학년도/학기</div>
  <div class="cl-numbereditor" id="uuid-year"><input role="spinbutton" value="2027"></div>
  <div class="cl-combobox" id="uuid-semester">
    <input role="combobox" aria-expanded="false" value="1학기">
  </div>
  <div class="cl-combobox" id="uuid-unrelated"><input role="combobox" value="전체"></div>
</div>
<div id="other-list" role="listbox"><div role="option">2학기</div></div>
<div id="owned-list" role="listbox" hidden>
  <div role="option" id="first-option">1학기</div>
</div>
<template id="next-options"><div role="option" id="target">2학기</div></template>
<script>
  const box = document.querySelector('#uuid-semester');
  const input = box.querySelector('input');
  const menu = document.querySelector('#owned-list');
  input.addEventListener('keydown', event => {
    if (event.altKey && event.key === 'ArrowDown') {
      input.setAttribute('aria-expanded', 'true');
      input.setAttribute('aria-controls', menu.id);
      input.setAttribute('aria-activedescendant', 'first-option');
      menu.hidden = false;
    }
    if (event.key === 'PageDown' && input.getAttribute('aria-expanded') === 'true') {
      event.preventDefault();
      menu.replaceChildren(document.querySelector('#next-options').content.cloneNode(true));
      input.setAttribute('aria-activedescendant', 'target');
    }
  });
  menu.addEventListener('click', event => {
    if (event.target.id !== 'target') return;
    input.value = '2학기';
    input.setAttribute('aria-expanded', 'false');
    menu.hidden = true;
    box.id = 'uuid-redrawn';
  });
</script>
"""


def test_labelled_widget_uses_its_own_keyboard_popup_and_resolves_after_redraw():
    channel = os.environ.get("SYLLABUS_TEST_BROWSER")
    if not channel:
        pytest.skip("Set SYLLABUS_TEST_BROWSER to run the local browser fixture.")
    playwright = pytest.importorskip("playwright.async_api")

    async def run():
        async with playwright.async_playwright() as driver:
            browser = await driver.chromium.launch(channel=channel)
            try:
                page = await browser.new_page()
                await page.set_content(WIDGETS)
                year = await control(page.main_frame, "year")
                assert await displayed_value(year) == "2027"
                semester = await control(page.main_frame, "semester")
                assert await displayed_value(semester) == "1학기"
                details = {}
                await choose(page.main_frame, semester, "2학기", details)
                redrawn = await control(page.main_frame, "semester")
                await wait_value(redrawn, "2학기")
                assert details["option_pages_viewed"] == 2
                assert await semester.count() == 0
                assert await redrawn.get_attribute("id") == "uuid-redrawn"
            finally:
                await browser.close()

    asyncio.run(run())


def test_classification_response_matches_the_requested_public_dataset():
    fields = {"@d1#dsNm": "dsUnivCd", "@d#": "@d1#", "@d1#": "dmCond", "@d1#tp": "dm"}
    request = SimpleNamespace(method="POST", post_data_buffer=urlencode(fields).encode(),
                              headers={"content-type": "application/x-www-form-urlencoded"})
    response = SimpleNamespace(url=f"https://{HOST}{UNIT_PATH}", request=request)
    assert public_response(response, UNIT_PATH, "dsUnivCd")
    assert not public_response(response, UNIT_PATH, "dsFaclyCd")
    assert not public_response(response, UNIT_PATH, "dsCampsBusnsCd")
