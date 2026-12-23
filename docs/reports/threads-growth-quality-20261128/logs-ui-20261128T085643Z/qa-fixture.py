"""Isolated browser QA. Fulfill every request locally; never use a live session/server."""
from __future__ import annotations

import hashlib
import json
import re
import sys
import traceback
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from playwright.sync_api import Page, Route, expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ASSETS = ROOT / "app/static/admin"
BASE = "http://logs-fixture.test"
SOURCES = [ROOT / "frontend/src/features/logs" / name for name in (
    "pages/LogsPage.tsx", "hooks/useLogsController.ts", "api/logsApi.ts",
)]
THREADS = "THREADS_ONLY đang tìm bài cho Cashbot."
VIDEO = "VIDEO_HEAVY_ONLY đang xử lý video."
DOMAIN = "DOMAIN_EVENT_ONLY thay đổi hệ thống mẫu."
PROCESSES = {
    "Threads_Growth": "\n".join([
        f"[INFO] threads_growth: {THREADS}",
        "[INFO] threads_growth: THREADS_SEARCH_MARKER đã lấy 10 bài để lọc.",
        "[WARNING] threads_growth: THREADS_WARNING cần kiểm tra giới hạn.",
        "[ERROR] threads_growth: THREADS_ERROR gửi tin nhắn chưa thành công.",
        "[DEBUG] threads_growth: THREADS_TECHNICAL chi tiết dữ liệu mẫu.",
    ]),
    "Studio_Heavy": f"[INFO] studio: {VIDEO}",
    "Studio_Light": "[INFO] studio: VIDEO_LIGHT_ONLY đang tải video.",
    "VieNeu_TTS": "[INFO] tts: VIDEO_TTS_ONLY đang tạo giọng đọc.",
    "Maintenance": "[INFO] maintenance: MAINTENANCE_ONLY đã kiểm tra hàng đợi.",
    "DB_Backup": "[INFO] backup: BACKUP_ONLY bản sao lưu mẫu hoàn tất.",
    "9Router_Gateway": "[INFO] gateway: AI_ONLY đã nhận yêu cầu mẫu.",
    "Web_Dashboard": "[INFO] web: WEB_ONLY đã tải trang mẫu.",
    "shopee-mcp": "[INFO] bridge: SHOPEE_ONLY kết nối mẫu sẵn sàng.",
}


class Fixture:
    def __init__(self, mode: str = "normal"):
        self.mode = mode
        self.requests: list[dict] = []
        self.unexpected: list[str] = []
        self.pending: list[Route] = []
        self.hold_video = False
        self.page_errors: list[str] = []
        self.console_errors: list[str] = []

    def tail(self, route: Route) -> None:
        query = parse_qs(urlparse(route.request.url).query)
        process = query.get("proc", [""])[0]
        kind = query.get("kind", [""])[0]
        if self.mode == "all_failed" or (self.mode == "partial" and process == "Studio_Light" and kind == "out"):
            route.fulfill(status=503, content_type="text/plain", body="Fixture source unavailable")
            return
        if self.mode == "missing":
            text = "Không tìm thấy file PM2 log trên máy này.\n"
        elif self.mode == "empty":
            text = ""
        else:
            text = PROCESSES.get(process, "") if kind == "out" else ""
        route.fulfill(status=200, content_type="text/plain; charset=utf-8", body=text)

    def handle(self, route: Route) -> None:
        request = route.request
        url = urlparse(request.url)
        if url.netloc != "logs-fixture.test" or request.method != "GET":
            self.unexpected.append(request.url)
            route.abort()
            return
        if url.path == "/app/go/logs":
            route.fulfill(path=str(ASSETS / "index.html"), content_type="text/html")
        elif url.path.startswith("/static/admin/"):
            target = (ASSETS / unquote(url.path.removeprefix("/static/admin/"))).resolve()
            if target.is_relative_to(ASSETS.resolve()) and target.is_file():
                route.fulfill(path=str(target))
            else:
                self.unexpected.append(request.url)
                route.fulfill(status=404, body="Unknown fixture asset")
        elif url.path == "/app/logs/tail":
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            self.requests.append({"path": url.path, **query})
            if self.hold_video and query.get("proc") in ("Studio_Heavy", "Studio_Light", "VieNeu_TTS"):
                self.pending.append(route)
            else:
                self.tail(route)
        elif url.path == "/api/admin/logs":
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            self.requests.append({"path": url.path, **query})
            events = [{"timestamp": "2026-11-28T09:00:00Z", "ts_unix": 1795856400,
                       "source": "job_events", "level": "INFO", "job_id": 42,
                       "event_type": "fixture", "message": DOMAIN}]
            if query.get("q") and query["q"].lower() not in DOMAIN.lower():
                events = []
            if query.get("level") and query["level"] != "INFO":
                events = []
            route.fulfill(json={"events": events, "total": len(events), "page": 1,
                                "total_pages": 1, "q": query.get("q", ""),
                                "level": query.get("level", ""), "source": ""})
        elif url.path == "/favicon.ico":
            route.fulfill(status=204, body="")
        else:
            self.unexpected.append(request.url)
            route.abort()

    def release_video(self) -> None:
        self.hold_video = False
        pending, self.pending = self.pending, []
        for route in pending:
            self.tail(route)


def message(page: Page, token: str):
    return page.locator("section[aria-label='Hoạt động theo bộ phận'] li > div > p").filter(has_text=token)


def button(page: Page, name: str):
    return page.get_by_role("button", name=name, exact=True)


def screenshot(page: Page, name: str) -> None:
    page.screenshot(path=str(HERE / name), full_page=True)


def check_overflow(page: Page) -> None:
    size = page.evaluate("({viewport:innerWidth, document:document.documentElement.scrollWidth})")
    assert size["document"] <= size["viewport"] + 1, f"Horizontal overflow: {size}"


def scenario_overview(page: Page, fixture: Fixture) -> None:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    expect(button(page, "Threads kéo khách")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_text("1 cảnh báo · 1 lỗi trong dữ liệu đã tải", exact=True)).to_be_visible()
    assert message(page, "VIDEO_HEAVY_ONLY").count() == 0
    assert message(page, "THREADS_TECHNICAL").count() == 0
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


def scenario_group_memory_and_pending(page: Page, fixture: Fixture) -> None:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    fixture.hold_video = True
    button(page, "Video").click()
    expect(page.get_by_role("heading", name="Video", exact=True)).to_be_visible()
    expect(page.get_by_text("Đang tải nhật ký Video…", exact=True)).to_be_visible()
    assert message(page, "THREADS_ONLY").count() == 0, "Stale Threads rows shown under pending Video"
    fixture.release_video()
    expect(message(page, "VIDEO_HEAVY_ONLY")).to_be_visible()
    assert message(page, "THREADS_ONLY").count() == 0
    page.reload()
    expect(button(page, "Video")).to_have_attribute("aria-pressed", "true")
    expect(message(page, "VIDEO_LIGHT_ONLY")).to_be_visible()
    assert message(page, "THREADS_ONLY").count() == 0
    check_overflow(page)


def scenario_pause_refresh(page: Page, fixture: Fixture) -> None:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    button(page, "Tạm dừng cập nhật").click()
    expect(page.get_by_text("Đã tạm dừng tự cập nhật", exact=True)).to_be_visible()
    count = len(fixture.requests)
    page.wait_for_timeout(11200)
    assert len(fixture.requests) == count, "Tail requests continued while paused"
    button(page, "Làm mới").click()
    page.wait_for_function("!Array.from(document.querySelectorAll('button')).some(b => b.textContent.trim() === 'Đang tải…')")
    assert len(fixture.requests) > count, "Manual refresh did not fetch"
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
    assert message(page, "THREADS_ONLY").count() == 0
    assert page.get_by_text("chưa ghi nhận lỗi", exact=False).count() == 0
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


def scenario_mobile(page: Page, fixture: Fixture) -> None:
    expect(message(page, "THREADS_ONLY")).to_be_visible()
    check_overflow(page)
    for label in ("Threads kéo khách", "Video", "Bảo trì", "Cổng AI", "Tất cả"):
        expect(button(page, label)).to_be_visible()
    screenshot(page, "mobile-overview.png")
    button(page, "Video").click()
    expect(message(page, "VIDEO_HEAVY_ONLY")).to_be_visible()
    check_overflow(page)
    screenshot(page, "mobile-video.png")


def main() -> int:
    index = ASSETS / "index.html"
    assert index.is_file(), "Build assets before running QA"
    assert index.stat().st_mtime >= max(path.stat().st_mtime for path in SOURCES), "Build is older than logs source"
    before = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in SOURCES}
    results = []
    scenarios = [
        ("desktop_overview_attention_technical_search", "normal", scenario_overview, 1440),
        ("group_memory_pending_isolation", "normal", scenario_group_memory_and_pending, 1440),
        ("pause_manual_refresh_memory", "normal", scenario_pause_refresh, 1440),
        ("partial_source_failure", "partial", scenario_partial, 1440),
        ("empty_sources", "empty", scenario_empty, 1440),
        ("missing_sources", "missing", scenario_missing, 1440),
        ("all_source_failure", "all_failed", scenario_all_failed, 1440),
        ("domain_events_preserved", "normal", scenario_domain, 1440),
        ("mobile_layout_and_group_switch", "normal", scenario_mobile, 390),
    ]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox", "--disable-background-networking"])
        try:
            for name, mode, test, width in scenarios:
                fixture = Fixture(mode)
                context = browser.new_context(viewport={"width": width, "height": 1000 if width > 600 else 844}, device_scale_factor=1)
                page = context.new_page()
                page.on("pageerror", lambda error, f=fixture: f.page_errors.append(str(error)))
                page.on("console", lambda event, f=fixture: f.console_errors.append(event.text) if event.type == "error" else None)
                page.route("**/*", fixture.handle)
                result = {"name": name, "fixture": mode, "viewport": width, "status": "PASS"}
                try:
                    page.goto(BASE + "/app/go/logs", wait_until="domcontentloaded")
                    test(page, fixture)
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
    report = {"fixture_only": True, "live_server_used": False, "source_unchanged": unchanged,
              "build_index_sha256": hashlib.sha256(index.read_bytes()).hexdigest(), "scenarios": results}
    (HERE / "qa-results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    passed = sum(item["status"] == "PASS" for item in results)
    print(f"VISUAL_QA={passed}/{len(results)}; SOURCE_UNCHANGED={unchanged}", flush=True)
    return 0 if passed == len(results) and unchanged else 1


if __name__ == "__main__":
    sys.exit(main())
