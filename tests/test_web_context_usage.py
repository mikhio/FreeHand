"""The context meter and the existing provider limits are usable at desktop and touch widths."""
from __future__ import annotations

import browser_ui as ui
import pytest

import test_web_e2e as e2e
import test_web_timeline as timeline

page = timeline.page
chrome_page = e2e.chrome_page


def point(page, selector):
    return page.eval(f"(() => {{const r=document.querySelector('{selector}').getBoundingClientRect(); "
                     "return [r.x+r.width/2, r.y+r.height/2];})()")


def move(page, selector):
    x, y = point(page, selector)
    page.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})


def tap(page, selector):
    x, y = point(page, selector)
    page.call("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    page.call("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})


def seed(page):
    page.eval("setState({title:'Sample', project:null, model:'gpt-5.5', reasoning_effort:'high', "
              "context_tokens:1800000, context_window:2900000, last_request_usage: "
              "{input:1800000,cache_read:1260000,cache_write:20000,output:8400,reasoning:2100}})")
    assert page.eval("$('context-percent').textContent") == "62%"
    assert page.eval("$('context-usage').hidden")


def check_card(page):
    page.wait_for("!$('context-usage').hidden && $('context-meter').getAttribute('aria-expanded') === 'true'")
    assert page.eval("[...$('context-usage-rows').querySelectorAll('div')].map(e => [...e.children]"
                     ".map(n => n.textContent))") == [
        ["Context window", "1.8M / 2.9M"], ["Uncached input", "520K"], ["Cache read", "1.26M"],
        ["Cache write", "20K"], ["Output", "8.4K"], ["of which reasoning", "2.1K"],
    ]
    assert page.eval("(() => {const b=$('context-usage').getBoundingClientRect(); return b.left>=0 && b.top>=0 "
                     "&& b.right<=innerWidth && b.bottom<=$('context-meter').getBoundingClientRect().top;})()")
    assert page.eval("document.documentElement.scrollWidth === document.documentElement.clientWidth")


def test_context_usage_hover_keyboard_and_unknown_data(page):
    assert page.eval("$('context-widget').hidden")
    seed(page)
    move(page, "#context-meter")
    check_card(page)
    move(page, "#head")
    page.wait_for("$('context-usage').hidden")
    page.eval("$('context-meter').focus()")
    ui.key(page, "Enter")
    check_card(page)
    ui.key(page, "Escape")
    assert page.eval("$('context-usage').hidden && document.activeElement === $('context-meter')")
    page.eval("setState({...view.state,context_tokens:900000,context_window:1800000,last_request_usage:null})")
    assert page.eval("$('context-percent').textContent") == "50%"
    ui.key(page, "Enter")
    assert page.eval("$('context-usage-rows').textContent") == "Context window900K / 1.8M"
    page.eval("setState(null)")
    assert page.eval("$('context-widget').hidden && $('context-usage').hidden")


@pytest.mark.parametrize("width", [390, 320])
def test_context_usage_tap_is_not_a_send(page, width):
    page.set_viewport(width, 700)
    page.call("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 1})
    seed(page)
    page.eval("window.mockSends=0; $('composer').addEventListener('submit', () => mockSends++);")
    tap(page, "#context-meter .meter-track")
    check_card(page)
    tap(page, "#context-meter .meter-track")
    page.wait_for("$('context-usage').hidden")
    tap(page, "#context-meter .meter-track")
    tap(page, "#head")
    assert page.eval("$('context-usage').hidden && mockSends===0")


def test_weekly_limit_tooltip_fits_narrow_sidebar(page):
    page.eval("Object.assign(serviceLimits, {name:'ChatGPT Plan',at:Date.now(),item:{state:'ok',plan:'Pro',"
              "windows:[{minutes:10080,used_percent:29}]}}); paintService(); "
              "document.documentElement.style.setProperty('--sidebar-width','210px')")
    for width in (1200, 320):
        page.set_viewport(width, 700)
        if width == 320:
            ui.click(page, "#menu")
        move(page, "#service")
        page.wait_for("$('service-card').checkVisibility()")
        assert "Weekly limit71% left" in page.eval("$('service-card').textContent")
        assert page.eval("(() => {const b=$('service-card').getBoundingClientRect(), side=$('side')"
                         ".getBoundingClientRect();return b.left>=Math.max(side.left,0) && "
                         "b.right<=Math.min(side.right,innerWidth) && b.top>=0 && b.width>0;})()")


def test_context_usage_arrives_after_a_real_turn_and_reload(tmp_path, isolated_home, chrome_page):
    from fakes import FakeResponses, say

    srv = FakeResponses([[say("A scripted reply")]])
    httpd = e2e._serve_page(tmp_path, srv, chrome_page)
    try:
        e2e._type(chrome_page, "Check token usage")
        e2e._press(chrome_page, "Enter", 13)
        chrome_page.wait_for("view.state?.last_request_usage?.output === 50 && !view.state.busy")
        assert chrome_page.eval("view.state.last_request_usage") == {
            "input": 1000, "cache_read": 900, "cache_write": None, "output": 50, "reasoning": 20,
        }
        assert chrome_page.eval("!$('context-widget').hidden")
        chrome_page.eval("window.__oldPage = true; location.reload()")
        chrome_page.wait_for("!window.__oldPage && typeof view !== 'undefined' && view.state?.last_request_usage")
        assert chrome_page.eval("view.state.last_request_usage.cache_read") == 900
        assert chrome_page.eval("$('context-usage-rows').textContent.includes('Uncached input100')")
    finally:
        httpd.shutdown()
        httpd.server_close()
        srv.close()
