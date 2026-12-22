"""Exercise navigation, motion policy, index arrivals and graph evidence in Chrome."""

import re
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import Page, Route, expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import api, index, settings  # noqa: E402
from scripts import rc2_browser  # noqa: E402


def policy(page: Page) -> None:
    """Hold an actual catalog request, then release it without an intro deadline."""
    requests: list[Route] = []
    page.route("**/api/catalog", lambda route: requests.append(route), times=1)
    page.goto(api.URL + "/#/settings")
    expect(page.locator(".opening .orbit")).to_be_visible()
    expect(page.locator(".opening .orbit")).to_have_css("animation-duration", "0.45s")
    requests[0].continue_()
    expect(page.locator(".opening")).to_have_count(0)
    html = page.locator("html")
    expect(html).to_have_attribute("data-motion", "subtle")
    expect(page.locator(".toolbar")).to_have_css("height", "48px")

    def choose(value: str, level: str = "") -> None:
        page.locator(f'input[name="motion"][value="{value}"]').check()
        expect(html).to_have_attribute("data-motion", level or value)

    choose("full")
    assert html.evaluate("e=>getComputedStyle(e).getPropertyValue('--travel-page')") == "9px"
    page.emulate_media(reduced_motion="reduce")
    choose("system", "reduced")
    page.reload()
    expect(page.locator('input[value="system"]')).to_be_checked()
    expect(html).to_have_attribute("data-motion", "reduced")
    page.emulate_media(reduced_motion="no-preference")
    expect(html).to_have_attribute("data-motion", "subtle")
    choose("reduced")
    assert html.evaluate("e=>getComputedStyle(e).getPropertyValue('--motion-feedback')") == "80ms"
    choose("off")
    page.locator('.nav [href="#/experiments"]').click()
    expect(page.locator(".research")).to_be_visible()
    assert not page.evaluate("document.getAnimations().length")
    page.go_back()
    choose("subtle")
    page.wait_for_timeout(320)
    page.evaluate("""() => {
      window.arrivals=0;
      document.addEventListener('animationstart',e=>{if(e.animationName==='enter-page') window.arrivals++});
      Object.defineProperty(document,'hidden',{value:true, configurable:true});
      document.dispatchEvent(new Event('visibilitychange'));
    }""")
    expect(html).to_have_attribute("data-hidden", "true")
    page.evaluate("delete document.hidden; document.dispatchEvent(new Event('visibilitychange'))")
    expect(html).to_have_attribute("data-hidden", "false")
    page.wait_for_timeout(100)
    assert page.evaluate("window.arrivals") == 0
    print("PASS startup, five modes, system preference, persistence and hidden-tab resume")


def add(root: Path, n: int) -> None:
    """Write a metadata record to the synthetic project only."""
    folder = root / "projects/demo/experiments" / f"DEMO-{n:03}"
    folder.mkdir()
    (folder / "experiment.yaml").write_text(
        'schema_version: "1.0"\nproject_id: demo\nseries_id: DEMO\n'
        f"experiment_id: {folder.name}\ntitle: Trial {n}\nstatus: planned\n"
    )
    index.rebuild(root, root / "catalog.json")


def navigation(page: Page, root: Path) -> None:
    """Observe a real index update, retained shell, gestures and concurrent closes."""
    page.evaluate("window.toolbarNode=document.querySelector('.toolbar')")
    page.locator('.nav [href="#/experiments"]').click()
    expect(page.locator(".research tr[data-experiment]")).to_have_count(2)
    assert page.evaluate("window.toolbarNode===document.querySelector('.toolbar')")
    assert page.locator(".nav").evaluate(
        """e=>getComputedStyle(e,'::before').transitionDuration.includes('0.18s')"""
    )
    left = page.locator(".left-pane")
    toggle = page.get_by_role("button", name="탐색기 열기/닫기")
    toggle.click()
    expect(left).to_have_attribute("inert", "")
    expect(left).to_be_hidden()
    assert page.locator(".center").bounding_box()["x"] == 0
    toggle.click()
    expect(left).to_be_visible()
    expect(page.locator(".center")).to_have_css("display", "flex")
    add(root, 3)
    added = page.locator('[data-arrival][data-experiment="demo/DEMO-003"]')
    page.wait_for_selector("[data-arrival]", timeout=9000)
    expect(added).to_have_css("animation-duration", "1s")
    expect(added).to_have_count(0)
    search = page.get_by_placeholder("실험 ID, 제목, 데이터셋 검색")
    search.fill("DEMO-001")
    page.locator(".research .topic").click()
    expect(page.locator(".open-tabs")).to_contain_text("DEMO-001")
    page.go_back()
    expect(search).to_have_value("DEMO-001")
    expect(page.locator(".research [data-recent]")).to_have_count(1)
    expect(page.locator("[data-arrival]")).to_have_count(0)
    page.goto(api.URL + "/" + rc2_browser.DETAIL)
    expect(page.locator("[data-viewport]").first).to_be_visible()
    main = page.locator("main")
    main.evaluate("e=>e.scrollTop=150")
    expect(main).to_have_js_property("scrollTop", 150)
    page.wait_for_timeout(70)
    page.goto(api.URL + "/" + rc2_browser.DETAIL.replace("r02", "r01"))
    expect(main).to_have_js_property("scrollTop", 0)
    page.go_back()
    expect(main).to_have_js_property("scrollTop", 150)
    star = page.locator(".open-tabs > button")
    star.click()
    expect(star).to_have_attribute("aria-pressed", "true")
    tabs = page.locator("[data-tab-id]")
    expect(tabs).to_have_count(2)
    tabs.last.locator("a").press("Alt+ArrowLeft")
    expect(tabs.first).to_have_attribute("data-tab-id", "demo/DEMO-002")
    page.wait_for_timeout(240)
    tabs.first.drag_to(tabs.last)
    expect(tabs.last).to_have_attribute("data-tab-id", "demo/DEMO-002")
    page.goto(api.URL + "/#/experiments/demo/DEMO-003")
    expect(tabs).to_have_count(3)
    page.wait_for_timeout(260)
    tabs.evaluate_all("tabs=>tabs.slice(1).forEach(t=>t.querySelector('button').click())")
    expect(tabs).to_have_count(1)
    expect(tabs.first).to_have_attribute("data-tab-id", "demo/DEMO-001")
    expect(page.locator(".detail-header")).to_contain_text("DEMO-001")
    page.set_viewport_size({"width": 390, "height": 810})
    expect(left).to_be_hidden()
    toggle.click()
    expect(left).to_be_visible()
    page.locator('.nav a[href="#/overview"]').click()
    expect(left).to_be_hidden()
    page.set_viewport_size({"width": 1440, "height": 900})
    page.reload()
    print(
        "PASS navigation, sidebar, search history, run scroll, arrival, favorites, tab keys/drag/close and mobile"
    )


def graph(page: Page, root: Path) -> None:
    """Inspect actual progression, graph camera changes, filtering and node arrival."""
    catalog = page.request.get(api.URL + "/api/catalog").json()
    figure = next(
        s["source_node"]
        for pub in catalog["publications"]
        for s in pub["sources"]
        if s.get("figure") == "Figure 1"
    )
    page.goto(api.URL + "/#/outputs")
    paper = page.locator("[data-publications] details").filter(has_text="Figure 1").first
    paper.locator("summary").click()
    paper.locator("[data-action='trace-source']").first.click()
    expect(page.locator("[data-trace]")).to_be_visible()
    assert figure in unquote(page.url) and "local=1" not in page.url
    chain = page.locator(".trace-stage[data-active=true]")
    expect(chain).to_have_count(6)
    assert chain.last.inner_text().find("실험 기준") >= 0
    page.evaluate("""()=>{
      window.sequence=[];
      new MutationObserver(()=>{
        const n=document.querySelectorAll('.trace-stage[data-active=true]').length;
        if(window.sequence.at(-1)?.[0]!==n)window.sequence.push([n,performance.now()]);
      }).observe(document.querySelector('.trace-chain'),{subtree:true,attributeFilter:['data-active']});
    }""")
    page.locator('[data-action="trace"]').click()
    expect(chain).to_have_count(1, timeout=1000)
    expect(chain).to_have_count(6, timeout=2500)
    counts = page.evaluate("window.sequence")
    assert [x[0] for x in counts] == list(range(1, 7)), counts
    delay = round((counts[-1][1] - counts[0][1]) / 5)
    assert 95 <= delay <= 165, delay
    expect(page.locator(".graph .node[data-traced=true]")).to_have_count(6)
    expect(page.locator(".graph line[data-traced=true]")).to_have_count(5)
    page.locator('[data-action="trace-now"]').click()
    expect(chain).to_have_count(6)
    expect(page.locator(".graph")).to_have_attribute("data-static", "true")
    camera = page.locator("[data-graph-camera]")
    start = camera.get_attribute("transform")
    exp = page.locator('.graph [data-id="experiment:demo/DEMO-002"]')
    before = exp.get_attribute("transform")
    legend = page.locator('.legend a[href*="kind=experiment"]').first
    current = page.url
    legend.focus()
    expect(exp).to_have_attribute("data-match-kind", "true")
    assert page.url == current
    expect(chain).to_have_count(6)
    legend.blur()
    expect(exp).not_to_have_attribute("data-match-kind", "true")
    page.locator('select[aria-label="프로젝트"]').select_option("demo")
    expect(exp).to_have_attribute("transform", before)
    page.wait_for_timeout(520)
    exp.locator("circle").last.dblclick()
    expect(page).to_have_url(re.compile("local=1"))
    page.wait_for_timeout(520)
    assert camera.get_attribute("transform") != start
    page.goto(api.URL + "/#/graph")
    page.wait_for_timeout(550)
    expect(exp).to_have_attribute("transform", before)
    add(root, 4)
    new = page.locator('.graph [data-id="experiment:demo/DEMO-004"]')
    page.wait_for_selector('.graph [data-id="experiment:demo/DEMO-004"]', timeout=9500)
    first = new.get_attribute("transform")
    page.wait_for_timeout(560)
    end = new.get_attribute("transform")
    assert first != end
    page.wait_for_timeout(120)
    expect(new).to_have_attribute("transform", end)
    expect(exp).to_have_attribute("transform", before)
    print(
        f"PASS six evidence nodes ({delay} ms/step), instant trace, local camera, stable filter, finite arrival"
    )


def main() -> None:
    """Run against a clean synthetic checkout without live service providers."""
    if settings.MODE != "demo" or settings.PRIVATE or settings.ADAPTER:
        raise SystemExit("Use a fresh demo checkout")
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = shutil.copytree(settings.DEMO, Path(tmp).resolve() / "root")
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            with rc2_browser.viewer(browser, root) as page:
                page.context.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if urlsplit(route.request.url).netloc == urlsplit(api.URL).netloc
                        else route.abort()
                    ),
                )
                policy(page)
                navigation(page, root)
                graph(page, root)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
