"""Exercise keyboard, table and synchronized comparison state on a disposable catalog."""

import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import Page, expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import api, settings  # noqa: E402
from scripts import browser_check, rc2_browser  # noqa: E402


def catalog(page: Page) -> None:
    """Verify order, keyboard and filter/column preferences across navigation."""
    page.goto(api.URL + "/#/experiments")
    row = page.locator(".research tbody tr")
    expect(row).to_have_count(2)
    page.get_by_role("button", name="실험 ID", exact=True).click()
    expect(row.first).to_contain_text("DEMO-001")
    grip = page.get_by_role("separator", name="실험 ID 열 너비")
    grip.press("ArrowRight")
    size = grip.get_attribute("aria-valuenow")
    assert size == "156"
    page.get_by_role("button", name="열 설정").click()
    page.locator("#column-options label").last.click()
    expect(page.locator('th[data-column="files"]')).to_have_count(0)
    search = page.get_by_placeholder("실험 ID, 제목, 데이터셋 검색")
    search.fill("DEMO")
    search.evaluate("""e=>e.dispatchEvent(new KeyboardEvent('keydown',{
        bubbles:true,isComposing:true,key:'f'}))""")
    expect(page.locator(".shell")).to_have_attribute("data-focused", "false")
    row.first.locator(".topic").press("ArrowDown")
    expect(row.last.locator(".topic")).to_be_focused()
    page.keyboard.press("Space")
    expect(row.last.locator("input")).to_be_checked()
    page.keyboard.press("Enter")
    expect(page.locator(".detail-header")).to_contain_text("DEMO-002")
    page.locator('.nav a[href="#/experiments"]').click()
    expect(search).to_have_value("DEMO")
    page.reload()
    expect(grip).to_have_attribute("aria-valuenow", size)
    expect(row.first).to_contain_text("DEMO-001")
    expect(row.last.locator("input")).to_be_checked()
    expect(page.locator('th[data-column="files"]')).to_have_count(0)
    print("PASS filter, IME, keyboard movement, sorting, selection, column restoration")


def pictures(page: Page) -> None:
    """Check A/B ordering and links, viewport identity, restoration and split ratio."""
    page.goto(api.URL + "/#/compare?a=demo/DEMO-001&b=demo/DEMO-002&rb=r02")
    expect(page.locator("table.metrics")).to_contain_text("개선")
    page.get_by_text("그림으로 이동", exact=True).click()
    page.get_by_text("개별 확대", exact=True).click()
    views = page.locator(".pictures [data-viewport]")
    zoom = page.locator('.pictures [data-action="zoom-in"]')
    zoom.first.click()
    expect(views.first).to_have_attribute("data-zoom", "1.5")
    expect(views.last).to_have_attribute("data-zoom", "1")
    page.get_by_text("확대·이동 연결", exact=True).click()
    expect(views.last).to_have_attribute("data-zoom", "1.5")
    views.last.press("ArrowLeft")
    grip = page.locator(".comparison-divider")
    grip.press("ArrowLeft")
    assert views.first.evaluate("el=>!!(window.testImage=el.querySelector('img'))")
    page.keyboard.press("f")
    expect(page.locator(".shell")).to_have_attribute("data-focused", "true")
    page.keyboard.press("Escape")
    expect(page.locator(".shell")).to_have_attribute("data-focused", "false")
    assert views.first.evaluate("el=>window.testImage===el.querySelector('img')")
    page.reload()
    expect(views).to_have_count(2)
    for view in views.all():
        expect(view).to_have_attribute("data-zoom", "1.5")
        expect(view).to_have_attribute("data-pan-x", "-0.1")
    expect(grip).to_have_attribute("aria-valuenow", "48")
    page.get_by_text("순서 교환", exact=True).click()
    expect(page.locator("table.metrics")).to_contain_text("악화")
    page.goto(api.URL + "/#/compare?a=demo/DEMO-002&ra=r01&b=demo/DEMO-002&rb=r02")
    expect(page.locator(".pictures img")).to_have_count(2)
    print("PASS independent and linked A/B cameras, focus, reload, exchange, two runs")


def main() -> None:
    if settings.PRIVATE or settings.ADAPTER or settings.SERVICES:
        raise SystemExit("Use an isolated demo checkout")
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = shutil.copytree(settings.DEMO, Path(tmp).resolve() / "project")
        browser = pw.chromium.launch(channel="chrome", headless=True)
        with (
            rc2_browser.viewer(browser, root) as page,
            patch.object(browser_check, "BASE", api.URL + "/"),
        ):
            page.route("**/*", browser_check.portal_only)
            catalog(page)
            pictures(page)
        browser.close()


if __name__ == "__main__":
    main()
