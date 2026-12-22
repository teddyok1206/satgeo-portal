"""Check service and storage motion against a disposable, loopback-only demo."""

import shutil
import socket
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from playwright.sync_api import Page, Route, expect, sync_playwright

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from app import api, registry, settings  # noqa: E402
from scripts.rc2_browser import viewer  # noqa: E402

# Observe real animation starts, including short effects which may finish between assertions.
PROBE = """
localStorage.setItem('satgeo.portal.poll-seconds','0');
window.badgeChanges = [];
const animate = Element.prototype.animate;
Element.prototype.animate = function(...args) {
  if (this.matches('[data-service] .status')) badgeChanges.push(this.dataset.status);
  return animate.apply(this, args);
};
window.changes = [];
document.addEventListener('transitionrun', e => {
  if(e.target.matches('.capacity')) changes.push(e.propertyName);
});
"""


def services(page: Page, roster: dict[str, Any]) -> None:
    """Inject observations without starting or controlling any service."""
    service = roster["services"][0]
    sid = service["id"]
    state = dict(
        status="starting",
        verified=True,
        responding=True,
        pid=123,
        started_at=123,
        checked_at=datetime.now(UTC).isoformat(),
        port=service["port"],
        embed="allowed",
        errors=[],
        history=[],
    )

    def reply(route: Route) -> None:
        assert route.request.method == "GET"
        if route.request.url.endswith("/verify"):
            route.fulfill(json=state)
        else:
            route.fulfill(json={**roster, "states": {sid: state}})

    page.route(api.URL + "/api/services**", reply)
    page.route(
        service["url"],
        lambda route: route.fulfill(content_type="text/html", body="<main>Test frame</main>"),
    )
    page.goto(api.URL + "/#/services")
    badge = page.locator("[data-service] .status")
    dot = badge.locator("i")
    retry = page.locator("[data-action=retry]").first

    def observe(status: str, verified: bool = True, jobs: int = 0) -> None:
        state.update(
            status=status, verified=verified, jobs=jobs, checked_at=datetime.now(UTC).isoformat()
        )
        with page.expect_response(api.URL + "/api/services?refresh=true"):
            retry.click()
        expect(retry).to_be_enabled()
        shown = "unknown" if status == "running" and not verified else status
        expect(badge).to_have_attribute("data-status", shown)

    expect(dot).to_have_css("animation-name", "service-progress")
    expect(dot).to_have_css("animation-duration", "0.96s")
    assert dot.evaluate("""el=>new Promise(done=>{
      el.addEventListener('animationiteration', ()=>done(true), {once:true});
      setTimeout(()=>done(false), 2500);
    })""")
    expect(badge).to_have_attribute("data-status", "starting")
    observe("stopping")
    expect(dot).to_have_css("animation-duration", "1.6s")
    for mode in ["off", "reduced", "full", "subtle"]:
        page.evaluate(
            """mode=>{
          const key='satgeo.motion.v1';
          localStorage.setItem(key, mode);
          dispatchEvent(new StorageEvent('storage',{key}));
        }""",
            mode,
        )
        expect(page.locator("html")).to_have_attribute("data-motion", mode)
        expect(dot).to_have_css(
            "animation-name", "none" if mode in ("off", "reduced") else "service-progress"
        )
    for hidden in (True, False):
        page.evaluate(
            """hidden=>{
          Object.defineProperty(document,'hidden',{configurable:true, value:hidden});
          document.dispatchEvent(new Event('visibilitychange'));
          delete document.hidden;
        }""",
            hidden,
        )
        expect(dot).to_have_css("animation-name", "none" if hidden else "service-progress")
    observe("stopped")
    expect(dot).to_have_css("animation-name", "none")
    observe("running", verified=False, jobs=2)
    expect(badge.locator(".service-work")).to_have_count(0)
    observe("failed")
    observe("failed")
    observe("running", jobs=2)
    expect(badge.locator(".service-work")).to_have_text("작업 2")
    expect(dot).to_have_css("animation-name", "none")
    observe("running")
    expect(badge.locator(".service-work")).to_have_count(0)
    assert page.evaluate("badgeChanges") == ["failed", "running"]
    print(
        "PASS status evidence, active spinners, motion modes, simulated visibility, single error and recovery"
    )

    page.goto(api.URL + "/#/systems/example-system")
    launch = page.locator("[data-action=open-app]")
    frame = page.locator("iframe[data-app-frame]")
    launch.click()
    expect(frame.content_frame.locator("main")).to_have_text("Test frame")
    frame.evaluate("el=>window.originalFrame=el")
    for action in ["maximize", "restore"]:
        page.locator(f"[data-action={action}]").click()
        assert frame.evaluate("el=>el===originalFrame && el.getAnimations().length===0")
        expect(page.locator(".frame-tools [data-action=retry]")).to_be_visible()
        assert page.locator(".shell").evaluate("s => !s.scrollLeft && !s.scrollTop")
    page.locator("[data-action=close-app]").click()
    expect(frame).to_have_count(0)
    expect(launch).to_be_focused()
    launch.click()
    expect(frame).to_be_visible()
    observe("unreachable")
    expect(frame).to_have_count(0)
    expect(launch).to_be_disabled()
    print("PASS inert embedded app, frame identity, close, focus and immediate access revocation")


def storage(page: Page) -> None:
    """Exercise catalog refreshes with synthetic devices and no mount queries."""
    catalog = page.request.get(api.URL + "/api/catalog").json()
    entry = {"path": "demo/path/file", "project_id": "demo", "dataset_id": "synthetic"}
    internal = dict(
        id="internal",
        title="Internal",
        status="connected",
        entries=[entry],
        missing=[],
        total=100,
        available=80,
    )
    external = dict(
        id="external",
        title="External",
        status="disconnected",
        external=True,
        entries=[{**entry, "availability": "offline"}],
        missing=["Synthetic location"],
    )
    catalog["storage"] = [internal, external]
    page.route(api.URL + "/api/catalog", lambda route: route.fulfill(json=catalog))
    page.route(
        api.URL + "/api/index",
        lambda route: route.fulfill(
            json={"indexed_at": catalog["indexed_at"], "state": "ready", "enabled": True}
        ),
    )
    page.goto(api.URL + "/#/storage?project=demo")
    page.reload()
    expect(page.locator(".storage-tabs [data-related]")).to_have_count(2)
    tab = page.locator(".storage-tabs [data-device=external]")
    meter = page.locator("main .capacity meter")
    expect(meter).to_have_attribute("value", "20")
    internal["available"] = 45
    external["status"] = "connected"
    catalog["indexed_at"] = "2030-01-01T00:00:00Z"
    expect(tab).to_have_attribute("data-connection", "connected")
    expect(meter).to_have_attribute("value", "55")
    page.evaluate(
        "()=>Promise.allSettled(document.getAnimations().filter(a=>a.transitionProperty==='transform').map(a=>a.finished))"
    )
    assert "transform" in page.evaluate("changes"), page.evaluate("changes")
    external["status"] = "disconnected"
    catalog["indexed_at"] = "2030-01-01T00:00:01Z"
    expect(tab).to_have_attribute("data-connection", "disconnected")
    tab.click()
    assert "project=demo" in page.url
    expect(page.locator(".tree [data-availability=offline]")).to_be_visible()
    expect(page.locator(".storage-missing")).to_contain_text("Synthetic location")
    summary = page.locator(".tree > details > summary").first
    summary.focus()
    # Chrome's disclosure lives in its UA shadow tree. Measure the rendered height
    # because transitionrun does not cross that boundary.
    interpolates = page.evaluate(
        "CSS.supports('interpolate-size:allow-keywords') && CSS.supports('selector(details::details-content)')"
    )
    for opening in (False, True):
        summary.press("Enter")
        if interpolates:
            heights = summary.evaluate("""async el=>{
              const row = el.parentElement;
              const time = parseFloat(getComputedStyle(row).getPropertyValue('--motion-normal'));
              const start = performance.now();
              const samples = [];
              do {
                samples.push(row.offsetHeight);
                await new Promise(requestAnimationFrame);
              } while (performance.now()-start < time * 1.5);
              return samples;
            }""")
            assert len(set(heights)) >= 3 and (heights[-1] > heights[0]) == opening, heights
        expect(page.locator(".tree .leaf")).to_be_visible(visible=opening)
    # Empty search and project produce the same suffix as the header's device ID.
    page.goto(api.URL + "/#/storage")
    for key in ("external", "internal", "external", "internal"):
        page.locator(f".storage-tabs [data-device={key}]").click()
        heading = page.locator(".device-head")
        expect(heading).to_have_count(1)
        expect(heading).to_contain_text(key.title())
    print(
        "PASS storage update, capacity animation, offline evidence, project filter and native disclosure"
    )


def main() -> None:
    """Reserve an inert frame origin for the real CSP and serve its contents via Playwright."""
    if settings.PRIVATE or settings.ADAPTER or settings.SERVICES:
        raise SystemExit("Use a clean demo checkout")
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as origin, sync_playwright() as pw:
        root = shutil.copytree(settings.DEMO, Path(tmp).resolve() / "demo")
        origin.bind(("127.0.0.1", 0))
        port = origin.getsockname()[1]
        descriptor = yaml.safe_load((BASE / "templates/registry/system.yaml").read_text())
        descriptor["services"][0].update(port=port, url=f"http://127.0.0.1:{port}/")
        reg = root.parent / "services"
        reg.mkdir()
        (reg / "example.yaml").write_text(yaml.safe_dump(descriptor))
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            with viewer(browser, root, reg) as page:
                page.add_init_script(PROBE)
                services(page, registry.load(reg))
                storage(page)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
