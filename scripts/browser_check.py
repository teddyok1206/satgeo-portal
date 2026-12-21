"""Test the installed portal using isolated Chrome contexts and synthetic records."""

import argparse
from collections.abc import Callable
from urllib.parse import urlsplit

from playwright.sync_api import Browser, Page, Route, expect, sync_playwright

BASE = "http://127.0.0.1:18787/"
DETAIL = "#/experiments/demo/DEMO-002"
EMPTY = {
    "indexed_at": "2026-01-01T00:00:00Z",
    "projects": [],
    "experiments": [],
    "issues": [],
    "graph": {"nodes": [], "edges": []},
    "storage": [],
}


def portal_only(route: Route) -> None:
    """Restrict all requests, including subresources, to the local viewer."""
    request = route.request
    url = urlsplit(request.url)
    if (
        request.method != "GET"
        or not request.url.startswith(BASE)
        or not (
            url.path in {"/", "/api/catalog", "/api/services", "/api/index"}
            or url.path.startswith(("/assets/", "/api/artifacts/"))
        )
    ):
        route.abort()
        return
    response = route.fetch(max_redirects=0)
    if 300 <= response.status < 400:
        route.abort()
    else:
        route.fulfill(response=response)


def navigation(page: Page) -> None:
    """Check search, direct links, navigation history and responsive layout."""
    page.goto(BASE)
    expect(page.locator("[data-overview-area]")).to_have_count(3)
    expect(page.locator('[data-overview-area="experiments"] a')).to_have_count(3)
    page.keyboard.press("Meta+k")
    page.locator('input[aria-label="통합 검색"]').fill("DEMO-002")
    page.keyboard.press("Enter")
    expect(page.locator(".detail-header")).to_contain_text("DEMO-002")
    page.go_back()
    expect(page.locator("[data-overview-area]")).to_have_count(3)
    page.goto(BASE + "#/projects/demo")
    expect(page.locator("main")).to_contain_text("DEMO-001")
    page.goto(BASE + "#/experiments")
    expect(page.locator(".research tbody tr")).to_have_count(2)
    page.get_by_placeholder("실험 ID, 제목, 데이터셋 검색").fill("DEMO-002")
    expect(page.locator(".research tbody tr")).to_have_count(1)
    page.goto(BASE + "#/publications")
    page.get_by_placeholder("결과 파일, 실험 ID 검색").fill("DEMO-002")
    expect(page.locator("main")).to_contain_text("DEMO-002")
    page.goto(BASE + "#/overview")
    for width in (1280, 900, 390):
        page.set_viewport_size({"width": width, "height": 850})
        expect(page.locator("main")).to_be_visible()
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")


def run_views(page: Page) -> None:
    """Exercise a series view, linked metric selections and a run change."""
    page.goto(BASE + DETAIL + "?run=r01&tab=view:curves")
    page.reload()
    run = page.locator('select[aria-label="실행 선택"]').first
    expect(run).to_have_value("r01")
    plot = page.locator('[data-module="interactive-plot"]')
    bar = plot.locator('[data-metric="mae"]')
    expect(bar).to_contain_text("0.1106")
    bar.hover()
    expect(page.locator("[data-plot-info]")).to_contain_text("mae")
    bar.click()
    expect(page.locator('[data-module="metrics-table"] [data-metric="mae"]')).to_have_attribute(
        "aria-pressed", "true"
    )
    plot.locator('[data-action="expand"]').click()
    expect(page.locator('dialog:modal [data-metric="mae"]')).to_have_attribute(
        "aria-pressed", "true"
    )
    page.keyboard.press("Escape")
    run.select_option("r02")
    expect(run).to_have_value("r02")
    expect(bar).to_contain_text("0.07394")
    expect(bar).to_have_attribute("aria-pressed", "false")
    page.locator("[data-effective-view] summary").click()
    expect(page.locator("[data-effective-view] pre")).to_contain_text("image-viewer")
    image = page.locator('[data-module="image-viewer"]')
    viewport = image.locator("[data-viewport]")
    expect(viewport.locator("img")).to_have_js_property("complete", True)
    assert viewport.locator("img").evaluate("img => img.naturalWidth > 0")
    image.locator('[data-action="zoom-in"]').click()
    expect(viewport).to_have_attribute("data-zoom", "1.5")
    viewport.press("ArrowRight")
    expect(viewport).not_to_have_attribute("data-pan-x", "0")
    image.locator('[data-action="reset"]').click()
    expect(viewport).to_have_attribute("data-zoom", "1")


def files(page: Page) -> None:
    """Read a real synthetic CSV and report through the artifact API."""
    page.goto(BASE + DETAIL + "?run=r02&tab=results")
    kind = page.locator('select[aria-label="결과 유형"]')
    kind.select_option("table")
    expect(page.locator(".sheet table")).to_contain_text("estimate")
    page.locator(".sheet th button").first.click()
    page.get_by_placeholder("미리보기 행 검색").fill("0.11088")
    expect(page.locator(".sheet tbody tr")).to_have_count(1)
    kind.select_option("report")
    expect(page.locator("article.markdown")).to_contain_text("합성 자료")
    page.goto(BASE + DETAIL + "?run=r02&tab=metrics")
    expect(page.locator("main")).to_contain_text("0.07394")


def comparison(page: Page) -> None:
    """Check image previews, controlled metric verdicts and parameter diffs."""
    page.goto(BASE + "#/compare?a=demo/DEMO-001&ra=r01&b=demo/DEMO-002&rb=r02")
    expect(page.locator("table.metrics")).to_contain_text("개선")
    expect(page.locator("table.metrics")).to_contain_text("0.2212")
    expect(page.locator("table.metrics")).to_contain_text("0.07394")
    expect(page.locator("main")).to_contain_text("noise")
    expect(page.locator("main")).to_contain_text("amplitude")
    pictures = page.locator(".pictures img")
    expect(pictures).to_have_count(2)
    for image in pictures.all():
        expect(image).to_have_js_property("complete", True)
        assert image.evaluate("img => img.naturalWidth > 0")
    page.locator(".pictures button.figure").first.click()
    page.locator('dialog button[aria-label="확대"]').click()
    page.keyboard.press("Escape")
    page.get_by_text("순서 교환", exact=True).click()
    expect(page.locator("table.metrics")).to_contain_text("악화")


def graph_storage(page: Page) -> None:
    """Verify a known edge and navigate the project tree."""
    page.goto(BASE + "#/graph?node=experiment:demo/DEMO-002&local=1")
    for name in ("DEMO-001", "DEMO-002"):
        expect(page.locator(f'g[data-id="experiment:demo/{name}"]')).to_be_visible()
    page.locator('button[aria-label="확대"]').click()
    page.locator('button[aria-label="화면 맞춤"]').click()
    page.goto(BASE + "#/storage?project=demo")
    expect(page.locator(".tree")).to_contain_text("DEMO-002")
    page.get_by_placeholder("등록 경로 검색").fill("DEMO-001")
    expect(page.locator(".tree")).to_contain_text("DEMO-001")
    expect(page.locator(".tree")).not_to_contain_text("DEMO-002")


def services(page: Page) -> None:
    """The demo has no live service dependencies or app frames."""
    for section in ("systems", "simulations", "services"):
        page.goto(BASE + "#/" + section)
        expect(page.locator("main")).to_contain_text("등록된 항목이 없습니다")
        expect(page.locator("iframe")).to_have_count(0)
    with page.expect_response(BASE + "api/services?refresh=true") as response:
        page.locator('[data-action="retry"]').first.click()
    assert response.value.ok
    expect(page.locator("[data-status-link]")).to_have_count(5)
    page.goto(BASE + "#/settings")
    interval = page.locator("[data-poll-interval]")
    interval.select_option("0")
    page.reload()
    expect(interval).to_have_value("0")


def empty_workspace(page: Page) -> None:
    """An empty catalog and an unavailable monitor must not break the shell."""
    page.route(BASE + "api/catalog", lambda route: route.fulfill(json=EMPTY))
    page.route(BASE + "api/services*", lambda route: route.fulfill(status=503))
    page.goto(BASE + "#/overview")
    expect(page.locator("main")).to_contain_text("등록된 실험 없음")
    page.goto(BASE + "#/services")
    expect(page.locator("main")).to_contain_text("서비스 상태를 읽지 못했습니다")
    page.goto(BASE + "#/experiments")
    expect(page.locator("main")).to_contain_text("일치하는 실험이 없습니다")
    page.goto(BASE + "#/compare")
    expect(page.locator("main")).to_contain_text("비교할 실험이 없습니다")
    page.goto(BASE + "#/storage")
    expect(page.locator("main")).to_contain_text("등록된 저장소가 없습니다")


def check_ui(browser: Browser, check: Callable[[Page], None]) -> bool:
    """Keep browser state ephemeral and print no data, paths or screenshots."""
    context = browser.new_context(
        viewport={"width": 1600, "height": 1000}, locale="ko-KR", service_workers="block"
    )
    context.set_default_timeout(10000)
    context.route("**/*", portal_only)
    context.route_web_socket("**/*", lambda socket: socket.close())
    errors: list[str] = []
    try:
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(type(error).__name__))
        check(page)
        if errors:
            raise RuntimeError
    except Exception as exc:
        frame = exc.__traceback__
        while frame and frame.tb_frame.f_code.co_name != check.__name__:
            frame = frame.tb_next
        line = frame.tb_lineno if frame else 0
        print(f"FAIL {check.__name__} · {type(exc).__name__} · L{line}")
        return False
    finally:
        # Complete any guarded asset reads before disposing their request context.
        context.unroute_all(behavior="wait")
        context.close()
    print(f"PASS {check.__name__}")
    return True


def main() -> int:
    """Select demo checks without activating a private application's preview."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-preview", action="store_true", help="데모에서는 무시합니다.")
    parser.parse_args()
    with sync_playwright() as pw:
        request = pw.request.new_context(base_url=BASE, timeout=10000)
        try:
            health = request.get("api/health", max_redirects=0)
            if not health.ok or health.json().get("service") != "satgeo-portal":
                raise RuntimeError
            response = request.get("api/catalog", max_redirects=0)
            if not response.ok:
                raise RuntimeError
            catalog = response.json()
            demo = [p["id"] for p in catalog["projects"]] == ["demo"]
            if demo and {e["key"] for e in catalog["experiments"]} != {
                "demo/DEMO-001",
                "demo/DEMO-002",
            }:
                print("FAIL · 데모 실험 두 건을 확인할 수 없습니다.")
                return 1
        finally:
            request.dispose()
        checks = [empty_workspace]
        if demo:
            checks.extend([navigation, run_views, files, comparison, graph_storage, services])
        else:
            print("SKIP · 데모 외 환경에서는 격리된 빈 화면만 확인합니다.")
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            results = [check_ui(browser, check) for check in checks]
        finally:
            browser.close()
    return 0 if all(results) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FAIL · 포털 실행과 Chrome 설치 상태를 확인하세요. ({type(exc).__name__})")
        raise SystemExit(1) from None
