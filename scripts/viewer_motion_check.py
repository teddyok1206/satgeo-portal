"""Verify scientific viewport motion in a disposable, loopback-only demo."""

import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import yaml
from playwright.sync_api import Locator, Page, expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import api, settings  # noqa: E402
from scripts import browser_check, rc2_browser  # noqa: E402


def _pair(root: Path) -> None:
    """Use two distinct demo images and a third synchronized, separate panel."""
    view = root / "projects/demo/series/DEMO/view.yaml"
    record = yaml.safe_load(view.read_text())
    record["tabs"][0]["panels"].insert(
        0,
        {
            "id": "pair",
            "module": "image-comparison",
            "inputs": {"left": "artifact://curve", "right": "artifact://reference.svg"},
            "sync_group": "curve",
        },
    )
    view.write_text(yaml.safe_dump(record))


def _fit(button: Locator, selector: str) -> list[int]:
    """Pause halfway through the actual transitions without relying on short sleeps."""
    return button.evaluate(
        """async (button, selector) => {
          button.click();
          await new Promise(requestAnimationFrame);
          return [...document.querySelectorAll(selector)].map(img => {
            const animations = img.getAnimations();
            if (!animations.length) return 0;
            if (animations.length !== 1) throw Error('Unexpected image motion');
            const a = animations[0];
            const frames = a.effect.getKeyframes();
            if (!frames.every(f => 'transform' in f && !('opacity' in f || 'filter' in f)))
              throw Error('Only viewport geometry may interpolate');
            const duration = a.effect.getTiming().duration;
            a.pause();
            a.currentTime = duration / 2;
            return duration;
          });
        }""",
        selector,
    )


def _camera(page: Page) -> tuple[float, float]:
    """Read all three surfaces in the same frame, including the rendered scale."""
    views = page.locator(".image-surface").evaluate_all(
        """surfaces => surfaces.map(surface => {
            const img = surface.querySelector('img');
            const style = getComputedStyle(img);
            const matrix = new DOMMatrixReadOnly(style.transform);
            if (style.opacity !== '1' || img.getAnimations().length)
              throw Error('Direct manipulation must be instant');
            if (Math.abs(matrix.a - Number(surface.dataset.zoom)) > 0.0001)
              throw Error('Rendered image does not match the camera');
            return [Number(surface.dataset.zoom), Number(surface.dataset.panX)];
        })"""
    )
    assert len(views) == 3 and views[0] == views[1] == views[2], views
    return tuple(views[0])


def _divider(page: Page, divider: Locator) -> None:
    box = divider.bounding_box()
    assert box
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 54, y)
    assert float(divider.get_attribute("aria-valuenow") or 0) > 50
    page.mouse.up()
    divider.press("Home")
    expect(divider).to_have_attribute("aria-valuenow", "20")
    divider.press("Enter")
    expect(divider).to_have_attribute("aria-valuenow", "50")


def _viewports(page: Page) -> None:
    page.goto(api.URL + "/" + rc2_browser.DETAIL)
    pair = page.locator("[data-module=image-comparison]")
    zoom = pair.locator("[data-action=zoom-in]")
    reset = pair.locator("[data-action=reset]")
    images = ".image-surface img"
    expect(page.locator(images)).to_have_count(3)
    page.wait_for_function(
        "() => [...document.querySelectorAll('.image-surface img')].every(i => i.naturalWidth)"
    )
    zoom.click()
    assert _camera(page) == (1.5, 0)
    box = pair.locator(".image-surface").first.bounding_box()
    assert box
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 28, y)
    assert _camera(page)[1] > 0
    page.mouse.up()
    before = _camera(page)
    _divider(page, pair.get_by_role("separator"))
    assert _camera(page) == before
    pair.locator("[data-action=expand]").click()
    expect(page.locator("dialog.expanded-panel:modal")).to_be_visible()
    assert _camera(page) == before
    pair.locator("[data-action=collapse]").click()
    expect(page.locator("dialog.expanded-panel:modal")).to_have_count(0)
    assert _camera(page) == before
    box = pair.locator(".image-surface").first.bounding_box()
    assert box
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    assert _fit(reset, images) == [200] * 3
    page.mouse.move(x, y)
    page.mouse.down()
    assert 1 < _camera(page)[0] < 1.5
    page.mouse.up()
    page.mouse.wheel(0, -150)
    page.wait_for_function(
        "() => Number(document.querySelector('.image-surface').dataset.zoom) > 1.3"
    )
    assert _camera(page)[0] > 1.3
    assert _fit(reset, images) == [200] * 3
    page.evaluate("""() => {
        Object.defineProperty(document, 'hidden', {value:true, configurable:true});
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    expect(page.locator("html")).to_have_attribute("data-hidden", "true")
    assert _camera(page) == (1, 0)
    page.evaluate("""() => {
        delete document.hidden;
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    expect(page.locator("html")).to_have_attribute("data-hidden", "false")
    for mode in ("reduced", "off"):
        page.evaluate(
            """mode => {
            localStorage.setItem('satgeo.motion.v1', mode);
            dispatchEvent(new StorageEvent('storage', {key:'satgeo.motion.v1'}));
        }""",
            mode,
        )
        expect(page.locator("html")).to_have_attribute("data-motion", mode)
        zoom.click()
        assert _fit(reset, images) == [0] * 3
        assert _camera(page) == (1, 0)
    print(
        "PASS linked drag and wheel, divider, expanded view, fit, interruption, simulated hidden, reduced, off"
    )


def _lightbox(page: Page) -> None:
    page.evaluate("localStorage.removeItem('satgeo.motion.v1')")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-motion", "subtle")
    page.goto(api.URL + "/#/compare?a=demo/DEMO-001&b=demo/DEMO-002&rb=r02")
    page.locator(".pictures button.figure").first.click()
    selector = ".lightbox .zoom img"
    page.wait_for_function("() => document.querySelector('.lightbox .zoom img')?.naturalWidth")
    zoom = page.locator('.lightbox button[aria-label="확대"]')
    zoom.click()
    fit = page.locator('.lightbox button[aria-label="화면에 맞추기"]')
    assert _fit(fit, selector) == [200]
    zoom.click()
    assert page.locator(selector).evaluate("el => !el.getAnimations().length")
    print("PASS lightbox fit and direct interruption")


def main() -> None:
    if settings.PRIVATE or settings.ADAPTER or settings.SERVICES:
        raise SystemExit("Use an isolated demo checkout")
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = shutil.copytree(settings.DEMO, Path(tmp).resolve() / "root")
        _pair(root)
        browser = pw.chromium.launch(channel="chrome", headless=True)
        with (
            rc2_browser.viewer(browser, root) as page,
            patch.object(browser_check, "BASE", api.URL + "/"),
        ):
            page.route("**/*", browser_check.portal_only)
            _viewports(page)
            _lightbox(page)
        browser.close()


if __name__ == "__main__":
    main()
