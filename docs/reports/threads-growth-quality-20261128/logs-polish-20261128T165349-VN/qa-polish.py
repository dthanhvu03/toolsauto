"""Independent local-fixture browser QA for the refined logs UI.
Never contacts a live server or uses an authenticated session.
Selectors/scenarios are completed only after the owner build-ready signal.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import traceback
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.dont_write_bytecode = True
from playwright.sync_api import Page, Route, expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ASSETS = HERE / "preview-assets"
BASE = "http://logs-fixture.test"
OLD_QA = HERE.parent / "logs-ui-20261128T085643Z/qa-fixture.py"
spec = importlib.util.spec_from_file_location("prior_logs_fixture", OLD_QA)
old = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(old)
old.ASSETS = ASSETS
THREADS, VIDEO, DOMAIN = old.THREADS, old.VIDEO, old.DOMAIN
SOURCES = old.SOURCES
LONG_MESSAGE = "LONG_MESSAGE_ONLY " + "Khách hỏi lại đơn mua Shopee và cần kiểm tra chi tiết. " * 12 + "https://fixture.test/" + "x" * 280
COPY_STUB = """(() => {
  window.__copyCalls = [];
  window.__copyFail = false;
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: {
    writeText: async (text) => {
      window.__copyCalls.push(text);
      if (window.__copyFail) throw new Error('Fixture clipboard denied');
    }
  }});
})()"""


class Fixture(old.Fixture):
    def tail(self, route: Route) -> None:
        query = parse_qs(urlparse(route.request.url).query)
        process = query.get("proc", [""])[0]
        kind = query.get("kind", [""])[0]
        if self.mode == "timestamp" and process == "Threads_Growth" and kind == "out":
            route.fulfill(status=200, content_type="text/plain; charset=utf-8", body="2026-11-28T09:00:00.123+07:00 [ERROR] threads_growth: TIMESTAMP_ERROR_ONLY lỗi mẫu.\n2026-11-28 09:00:01Z [INFO] threads_growth: TIMESTAMP_INFO_ONLY xong mẫu.")
            return
        if self.mode == "long" and process == "Threads_Growth" and kind == "out":
            route.fulfill(status=200, content_type="text/plain; charset=utf-8", body=f"[INFO] threads_growth: {LONG_MESSAGE}\n[ERROR] threads_growth: STACK_ERROR_ONLY phát sinh lỗi mẫu.\n  fixture_stack_line")
            return
        super().tail(route)


def button(page: Page, name: str):
    return page.get_by_role("button", name=name, exact=True)


def message(page: Page, token: str):
    return page.locator("[data-log-message]").filter(has_text=token)


def row(page: Page, token: str):
    return page.locator("[data-log-row]").filter(has=message(page, token))


def screenshot(page: Page, name: str) -> None:
    page.screenshot(path=str(HERE / name), full_page=True)


def check_overflow(page: Page) -> None:
    size = page.evaluate("({viewport:innerWidth, document:document.documentElement.scrollWidth})")
    assert size["document"] <= size["viewport"] + 1, f"Horizontal overflow: {size}"


def measure_first_row(page: Page, limit: int) -> dict:
    first = page.locator("[data-log-row]").first
    expect(first).to_be_visible()
    box = first.bounding_box()
    assert box and box["y"] <= limit, f"First log y={box}, limit={limit}"
    return {"first_log_top": box["y"], "limit": limit}



def scenario_overview(page: Page, fixture: Fixture) -> dict:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    expect(button(page, "Threads kéo khách")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_text("1 cảnh báo · 1 lỗi", exact=True)).to_be_visible()
    assert message(page, "VIDEO_HEAVY_ONLY").count() == 0
    assert message(page, "THREADS_TECHNICAL").count() == 0
    assert page.get_by_role("alert").count() == 0, "Historical row severity became a current-health alert"
    measurements = measure_first_row(page, 450)
    check_overflow(page)
    screenshot(page, "desktop-overview.png")
    button(page, "Cần chú ý").click()
    expect(message(page, "THREADS_WARNING")).to_be_visible()
    expect(message(page, "THREADS_ERROR")).to_be_visible()
    assert message(page, "THREADS_ONLY").count() == 0
    assert message(page, "THREADS_TECHNICAL").count() == 0
    screenshot(page, "desktop-attention.png")
    button(page, "Cả chi tiết kỹ thuật").click()
    expect(message(page, "THREADS_TECHNICAL")).to_be_visible()
    button(page, "Hoạt động").click()
    search = page.get_by_placeholder("Tìm trong các dòng đã tải…")
    search.fill("NO_MATCH_FIXTURE")
    search.press("Enter")
    expect(page.get_by_text("Chưa có mục khớp bộ lọc đang chọn.", exact=True)).to_be_visible()
    button(page, "Bỏ lọc").click()
    expect(search).to_have_value("")
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    return measurements


def scenario_group_memory_and_pending(page: Page, fixture: Fixture) -> None:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    fixture.hold_video = True
    button(page, "Video").click()
    expect(page.get_by_role("heading", name="Video", exact=True)).to_be_visible()
    expect(page.get_by_text("Đang tải nhật ký Video…", exact=True)).to_be_visible()
    assert message(page, "THREADS_ONLY").count() == 0
    fixture.release_video()
    expect(message(page, "VIDEO_HEAVY_ONLY")).to_be_visible()
    assert message(page, "THREADS_ONLY").count() == 0
    page.reload()
    expect(button(page, "Video")).to_have_attribute("aria-pressed", "true")
    expect(message(page, "VIDEO_LIGHT_ONLY")).to_be_visible()
    assert message(page, "THREADS_ONLY").count() == 0


def scenario_pause_refresh(page: Page, fixture: Fixture) -> None:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    button(page, "Tạm dừng cập nhật").click()
    expect(page.get_by_text("Đã tạm dừng tự cập nhật", exact=True)).to_be_visible()
    count = len(fixture.requests)
    page.wait_for_timeout(11100)
    assert len(fixture.requests) == count, "Tail requests continued while paused"
    button(page, "Làm mới").click()
    expect(button(page, "Làm mới")).to_be_enabled()
    assert len(fixture.requests) > count
    page.reload()
    expect(button(page, "Tiếp tục cập nhật")).to_be_visible()


def scenario_partial(page: Page, fixture: Fixture) -> None:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    button(page, "Video").click()
    expect(page.get_by_text("Một số nguồn chưa đọc được; các nguồn còn lại vẫn hiển thị.", exact=True)).to_be_visible()
    expect(message(page, "VIDEO_HEAVY_ONLY")).to_be_visible()
    expect(message(page, "VIDEO_TTS_ONLY")).to_be_visible()
    assert message(page, "VIDEO_LIGHT_ONLY").count() == 0
    assert message(page, "THREADS_ONLY").count() == 0
    source = page.locator("summary[aria-label='Xem nguồn nhật ký']")
    source.click()
    expect(page.get_by_text("Chưa đọc được", exact=True)).to_be_visible()
    screenshot(page, "partial-source-error.png")


def scenario_empty(page: Page, fixture: Fixture) -> None:
    expect(page.get_by_text("Chưa có nhật ký để hiển thị.", exact=True)).to_be_visible()
    expect(page.get_by_text("Nhật ký trống không đồng nghĩa bot đã dừng.", exact=True)).to_be_visible()
    assert page.get_by_role("alert").count() == 0
    screenshot(page, "empty.png")


def scenario_missing(page: Page, fixture: Fixture) -> None:
    expect(page.get_by_text("Chưa có nhật ký để hiển thị.", exact=True)).to_be_visible()
    expect(page.get_by_text(re.compile("2 nguồn chưa có tệp nhật ký"))).to_be_visible()
    assert page.get_by_role("alert").count() == 0


def scenario_all_failed(page: Page, fixture: Fixture) -> None:
    expect(page.get_by_role("alert")).to_contain_text("Chưa cập nhật được nhật ký.")
    expect(page.get_by_text("Chưa tải được dữ liệu nhật ký.", exact=True)).to_be_visible()
    assert message(page, "THREADS_ONLY").count() == 0
    screenshot(page, "all-sources-failed.png")


def scenario_domain(page: Page, fixture: Fixture) -> None:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    button(page, "Sự kiện hệ thống").click()
    expect(page.locator("td:visible, p:visible").filter(has_text=re.compile("^" + re.escape(DOMAIN) + "$"))).to_be_visible()
    assert any(item["path"] == "/api/admin/logs" for item in fixture.requests)
    search = page.get_by_placeholder("Tìm nội dung sự kiện…")
    search.fill("NO_DOMAIN_MATCH")
    search.press("Enter")
    expect(page.get_by_text("Không có sự kiện", exact=True)).to_be_visible()
    page.reload()
    expect(button(page, "Sự kiện hệ thống")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("td:visible, p:visible").filter(has_text=re.compile("^" + re.escape(DOMAIN) + "$"))).to_be_visible()


def scenario_responsive(page: Page, fixture: Fixture) -> dict:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    width = page.viewport_size["width"]
    measurements = measure_first_row(page, 600 if width < 1024 else 450)
    check_overflow(page)
    screenshot(page, f"overview-{width}.png")
    for label in ("Video", "Bảo trì", "Cổng AI", "Tất cả", "Threads kéo khách"):
        button(page, label).click()
        expect(button(page, label)).to_have_attribute("aria-pressed", "true")
        expect(button(page, "Làm mới")).to_be_enabled()
        check_overflow(page)
    button(page, "Video").click()
    expect(message(page, "VIDEO_HEAVY_ONLY")).to_be_visible()
    screenshot(page, f"video-{width}.png")
    assert message(page, "THREADS_ONLY").count() == 0
    return measurements


def scenario_disclosure_copy(page: Page, fixture: Fixture) -> None:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    target = row(page, "THREADS_ONLY")
    details = target.locator("details")
    summary = target.locator("summary")
    summary.focus()
    summary.press("Enter")
    expect(details).to_have_attribute("open", "")
    expect(target.locator("pre")).to_contain_text("[INFO] threads_growth: " + THREADS)
    expect(target.get_by_text(re.compile("Không có mốc giờ"))).to_be_visible()
    expect(target.locator("time")).to_have_text("—")
    target.get_by_role("button", name="Sao chép dòng gốc", exact=True).click()
    expect(target.get_by_role("button", name="Đã sao chép", exact=True)).to_be_visible()
    assert page.evaluate("window.__copyCalls[0]") == "[INFO] threads_growth: " + THREADS
    page.evaluate("window.__copyFail = true")
    target.get_by_role("button", name="Đã sao chép", exact=True).click()
    expect(target.get_by_role("status")).to_contain_text("Chưa sao chép được.")
    screenshot(page, "raw-details-copy-failure.png")
    summary.press("Enter")
    assert details.get_attribute("open") is None
    source = page.locator("summary[aria-label='Xem nguồn nhật ký']")
    source.focus()
    source.press("Enter")
    expect(source.locator("..").get_by_text("Đã đọc", exact=True)).to_be_visible()


def scenario_stale_refresh(page: Page, fixture: Fixture) -> None:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    fixture.mode = "all_failed"
    button(page, "Làm mới").click()
    expect(page.get_by_role("alert")).to_contain_text("Dữ liệu lần tải trước vẫn được giữ bên dưới.")
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    expect(page.get_by_text("Lần cập nhật mới chưa thành công", exact=False)).to_be_visible()
    screenshot(page, "stale-refresh.png")


def scenario_long(page: Page, fixture: Fixture) -> None:
    expect(message(page, "LONG_MESSAGE_ONLY")).to_be_visible()
    check_overflow(page)
    target = row(page, "STACK_ERROR_ONLY")
    target.locator("summary").click()
    expect(target.locator("pre")).to_contain_text("fixture_stack_line")
    long_target = row(page, "LONG_MESSAGE_ONLY")
    long_target.locator("summary").click()
    expect(long_target.locator("pre")).to_contain_text("https://fixture.test/" + "x" * 280)
    check_overflow(page)
    screenshot(page, f"long-details-{page.viewport_size['width']}.png")


def scenario_timestamp(page: Page, fixture: Fixture) -> None:
    expect(message(page, "TIMESTAMP_ERROR_ONLY")).to_be_visible()
    target = row(page, "TIMESTAMP_ERROR_ONLY")
    geometry = target.locator("summary").evaluate("""summary => {
        const t = summary.querySelector('time');
        const range = document.createRange();
        range.selectNodeContents(t);
        const text = range.getBoundingClientRect();
        const badge = summary.children[1].getBoundingClientRect();
        return { timeTextRight: text.right, badgeLeft: badge.left, timeText: t.textContent, rowWidth:summary.getBoundingClientRect().width };
    }""")
    screenshot(page, "timestamp-columns.png")
    assert geometry["timeTextRight"] <= geometry["badgeLeft"] - 3, f"Timestamp overlaps level column: {geometry}"
    check_overflow(page)


def main() -> int:
    index = ASSETS / "index.html"
    assert index.is_file(), "Build private preview assets before running QA"
    assert index.stat().st_mtime >= max(path.stat().st_mtime for path in SOURCES), "Build is older than logs source"
    before = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in SOURCES}
    asset_before = hashlib.sha256(index.read_bytes()).hexdigest()
    results = []
    scenarios = [
        ("overview_attention_technical_search", "normal", scenario_overview, 1440),
        ("group_memory_pending_isolation", "normal", scenario_group_memory_and_pending, 1440),
        ("pause_manual_refresh_memory", "normal", scenario_pause_refresh, 1440),
        ("partial_source_failure", "partial", scenario_partial, 1440),
        ("empty_sources", "empty", scenario_empty, 1440),
        ("missing_sources", "missing", scenario_missing, 1440),
        ("all_source_failure", "all_failed", scenario_all_failed, 1440),
        ("domain_events_preserved", "normal", scenario_domain, 1440),
        ("responsive_320", "normal", scenario_responsive, 320),
        ("responsive_390", "normal", scenario_responsive, 390),
        ("responsive_768", "normal", scenario_responsive, 768),
        ("responsive_1440", "normal", scenario_responsive, 1440),
        ("keyboard_raw_disclosure_copy_success_failure_source_badges", "normal", scenario_disclosure_copy, 1440),
        ("cached_rows_refresh_failure", "normal", scenario_stale_refresh, 1440),
        ("long_message_wrapping_320", "long", scenario_long, 320),
        ("long_message_wrapping_1440", "long", scenario_long, 1440),
        ("timestamp_columns", "timestamp", scenario_timestamp, 1440),
    ]
    only = next((arg.split("=", 1)[1].split(",") for arg in sys.argv[1:] if arg.startswith("--only=")), [])
    if only:
        scenarios = [item for item in scenarios if item[0] in only]
        assert scenarios, "Unknown focused scenario"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox", "--disable-background-networking"])
        try:
            for name, mode, test, width in scenarios:
                fixture = Fixture(mode)
                context = browser.new_context(viewport={"width": width, "height": 1000 if width >= 768 else 844}, device_scale_factor=1)
                context.add_init_script(COPY_STUB)
                page = context.new_page()
                page.set_default_timeout(8000)
                page.on("pageerror", lambda error, f=fixture: f.page_errors.append(str(error)))
                page.on("console", lambda event, f=fixture: f.console_errors.append(event.text) if event.type == "error" else None)
                page.route("**/*", fixture.handle)
                result = {"name": name, "fixture": mode, "viewport": width, "status": "PASS"}
                try:
                    page.goto(BASE + "/app/go/logs", wait_until="domcontentloaded")
                    measurements = test(page, fixture)
                    if measurements:
                        result["measurements"] = measurements
                    check_overflow(page)
                    assert not fixture.unexpected, fixture.unexpected
                    assert not fixture.page_errors, fixture.page_errors
                    assert all(item.get("category") == "all" for item in fixture.requests if item["path"] == "/app/logs/tail")
                except Exception:
                    result["status"] = "FAIL"
                    result["error"] = traceback.format_exc()
                    try:
                        screenshot(page, "failure-" + name + ".png")
                        (HERE / ("failure-" + name + ".txt")).write_text(page.locator("body").inner_text())
                    except Exception:
                        pass
                finally:
                    result.update({"requests": fixture.requests, "unexpected_requests": fixture.unexpected,
                                   "page_errors": fixture.page_errors, "console_errors": fixture.console_errors})
                    results.append(result)
                    context.close()
                    print(name + "=" + result["status"], flush=True)
        finally:
            browser.close()
    unchanged = all(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest for name, digest in before.items())
    report = {"fixture_only": True, "live_server_used": False, "private_preview_used": True,
              "source_unchanged": unchanged, "build_index_sha256": asset_before,
              "build_unchanged": asset_before == hashlib.sha256(index.read_bytes()).hexdigest(),
              "source_sha256": before, "scenarios": results}
    (HERE / ("qa-polish-focused-results.json" if only else "qa-polish-results.json")).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    passed = sum(item["status"] == "PASS" for item in results)
    print(f"VISUAL_QA={passed}/{len(results)}; SOURCE_UNCHANGED={unchanged}", flush=True)
    return 0 if passed == len(results) and unchanged else 1


if __name__ == "__main__":
    sys.exit(main())
