"""Test UI chế độ «Đua 3 Miền» (PLAN-204 W9) bằng Chromium thật, trên máy chủ THỬ 8811 (không bao giờ 8810).

Chạy (máy chủ thử đang chạy, chế độ đua):
    venv/bin/python -I xe_tet/e2e/race_scenarios.py <thư mục ảnh>

Chụp từng pha (bến → xuất bến → từng quyền năng → giả lập 10/50/300 → về đích → đếm ngược → chúc mừng), kiểm 0 lỗi JS,
chữ quan trọng không nằm trong vùng TikTok che, đo khung hình/giây (?fps=1) ở chất lượng cao và thấp.
"""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

B = os.getenv("XE_TET_URL", "http://127.0.0.1:8811")
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
POWERS = ("horn", "boost", "toll", "lane", "bao", "lion", "grand")
RACE_IDS = ["race-bar", "race-rules", "race-loxe", "race-toasts", "race-center", "race-names", "race-side"]
notes: list[str] = []
errors: list[str] = []
trace: list[str] = []

# Vùng TikTok che (khung 1080×1920) — cùng số với e2e/ux_scenarios.py
OVERLAP = """(ids) => {
  const zones = [[0,0,1080,150],[0,1240,720,520],[0,1780,1080,140]];
  const stage = document.getElementById('stage').getBoundingClientRect();
  const k = stage.width / 1080;
  const out = [];
  for (const id of ids) {
    const el = document.getElementById(id);
    if (!el || el.classList.contains('hidden') || !el.offsetParent || !el.children.length && !el.textContent.trim()) continue;
    const r = el.getBoundingClientRect();
    const x = (r.left - stage.left) / k, y = (r.top - stage.top) / k, w = r.width / k, h = r.height / k;
    for (const [zx, zy, zw, zh] of zones) {
      const ox = Math.max(0, Math.min(x + w, zx + zw) - Math.max(x, zx));
      const oy = Math.max(0, Math.min(y + h, zy + zh) - Math.max(y, zy));
      if (ox * oy > 0.02 * w * h) out.push(`${id} bị che ${Math.round(100 * ox * oy / (w * h))}% (y ${Math.round(y)}–${Math.round(y + h)})`);
    }
  }
  return out;
}"""

OVERFLOW = """() => {
  const out = [];
  document.querySelectorAll('#race-hud *').forEach((el) => {
    if (el.offsetParent === null) return;
    const cs = getComputedStyle(el);
    if (el.scrollWidth > el.clientWidth + 2 && cs.overflow !== 'visible' && cs.textOverflow !== 'ellipsis')
      out.push(`${el.id || el.className}: tràn ngang ${el.scrollWidth}>${el.clientWidth}`);
  });
  return out;
}"""

TIKTOK_MASK = """() => {
  const stage = document.getElementById('stage');
  for (const [x, y, w, h] of [[0,0,1080,150],[0,1240,720,520],[0,1780,1080,140]]) {
    const d = document.createElement('div');
    d.className = 'tt-mask';
    d.style.cssText = `position:absolute;left:${x}px;top:${y}px;width:${w}px;height:${h}px;background:rgba(0,0,0,.45);z-index:9;pointer-events:none`;
    stage.appendChild(d);
  }
}"""


def post(path, body):
    req = urllib.request.Request(B + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))


def st():
    return json.load(urllib.request.urlopen(B + "/api/state"))


def admin(**body):
    return post("/api/admin", body)


def ev(**e):
    post("/api/event", e)


def check(page, name):
    issues = page.evaluate(OVERLAP, RACE_IDS) + page.evaluate(OVERFLOW)
    page.evaluate(TIKTOK_MASK)
    page.screenshot(path=OUT / f"{name}.png")
    page.evaluate("() => document.querySelectorAll('.tt-mask').forEach(e => e.remove())")
    notes.extend(f"[{name}] {i}" for i in issues)
    s = st()
    trace.append(f"{name}: {s['phase']} vòng {s['round']} còn {s['phase_left']} · " + " ".join(f"{t['key']} {t['progress']:.0f}%" for t in s["teams"]))


# Ghi lại mọi lúc khung giữa màn / đếm ngược / danh sách tên hiện ra (vẽ bằng CPU, chụp ảnh khựng ~15 s: hỏi DOM lúc
# chụp xong thì khoảnh khắc 1 giây đã trôi qua — để trang tự ghi lại, script đọc sau)
WATCH = """() => {
  window.__seen = [];
  const at = {};
  const log = (k) => { const t = performance.now(); if (t - (at[k] ?? -1e9) > 1500) window.__seen.push([k, Math.round(t)]); at[k] = t; };
  const c = document.getElementById('race-center'), n = document.getElementById('race-names');
  new MutationObserver(() => {
    if (!c.classList.contains('hidden') && c.dataset.key) log('center:' + c.dataset.key + (c.querySelector('.r-count') ? ':' + c.textContent.trim() : ''));
    if (!n.classList.contains('hidden')) log('names');
  }).observe(document.getElementById('race-hud'), { subtree: true, childList: true, attributes: true, attributeFilter: ['class', 'data-key'] });
}"""


def seen(page) -> list[str]:
    return [k for k, _ in page.evaluate("() => window.__seen")]


def fps(page) -> str:
    page.wait_for_timeout(3500)
    return page.evaluate("() => [...document.body.children].find(d => d.textContent.includes('khung/s'))?.textContent || '?'")


def _refuse_during_live() -> None:
    try:
        state = st()
    except OSError as exc:
        raise SystemExit(f"Không mở được máy chủ thử {B} ({exc}) — bật máy chủ thử trước.") from exc
    if state.get("tiktok", {}).get("state", "idle") not in ("idle", "error", "ended"):
        raise SystemExit(f"{B} đang nối TikTok thật — không chạy test (sẽ xoá khán giả). Ngắt kết nối trước.")


def ensure_race() -> None:
    """Đưa máy chủ về pha RACE (vẽ trên CPU chậm: một bước chờ của script có thể dài hơn cả vòng đua)."""
    for _ in range(3):
        phase = st()["phase"]
        if phase == "RACE":
            return
        if phase == "FINISH":
            admin(action="race_new")
        admin(action="race_start")
        time.sleep(0.5)
    notes.append("[ensure_race] không vào được pha RACE")


def wait_for(page, js: str, seconds: float) -> float | None:
    """Chờ tới khi `js` đúng trên overlay; trả số giây đã chờ (đồng hồ thật), None nếu hết hạn."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        if page.evaluate(js):
            return round(time.monotonic() - t0, 1)
        time.sleep(0.25)
    return None


_refuse_during_live()
saved = {k: st()["control"][k] for k in ("race_ben_s", "race_base_s", "race_max_s", "quality", "voice_on")}
admin(action="sim", rate=0)
# vòng dài (300 s) để kịp chụp từng quyền năng; áp dụng từ vòng mới
admin(action="settings", changes={"mode": "race", "quality": "medium", "race_ben_s": 120, "race_base_s": 300, "voice_on": False})
admin(action="race_new")

with sync_playwright() as p:
    br = p.chromium.launch(args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
    try:
        o = br.new_page(viewport={"width": 540, "height": 960})
        o.set_default_timeout(120000)
        o.on("pageerror", lambda e: errors.append(f"overlay: {e}"))
        o.on("console", lambda m: m.type == "error" and errors.append(f"overlay console: {m.text}"))
        o.goto(B + "/?res=0.35", wait_until="domcontentloaded")
        o.wait_for_function("!!document.getElementById('race-hud')", timeout=60000)
        o.evaluate(WATCH)
        o.wait_for_timeout(2000)
        check(o, "r01-ben-empty")

        # ---- bến: lên xe 3 miền (tên dài / emoji / mã HTML) ----
        people = [("Nguyễn Thị Phương Thảo Bảo Ngọc Anh", "Hà Nội"), ("🌸Bé Na🌸 ✨", "Huế"), ("<b>hack</b><img src=x>", "Cà Mau"),
                  ("Tuấn", "Nghệ An"), ("Lan", "Đà Nẵng"), ("Hùng", "Cần Thơ"), ("Mai", "Hải Phòng"), ("Vy", "Sài Gòn")]
        for name, place in people:
            ev(type="comment", name=name, text=place)
        o.wait_for_timeout(2000)
        check(o, "r02-ben-teams")
        if o.evaluate("document.querySelectorAll('#hud img:not(.av), #labels img').length"):
            notes.append("[r02] tên chứa HTML bị chèn thành thẻ thật")

        # ---- xuất bến + tim ----
        ensure_race()
        wait_for(o, "window.__seen.some(([k]) => k === 'center:start')", 15)
        check(o, "r03-start")
        for name, _ in people:
            ev(type="like", name=name, count=30)
        o.wait_for_timeout(2000)
        check(o, "r04-racing")

        # ---- từng quyền năng (mốc mặc định 1/5/10/30/100/300/1000 xu): tạm dừng lúc chụp để vòng không về đích ----
        tiers = [t["min"] for t in st()["tiers"]]
        for i, (power, xu) in enumerate(zip(POWERS, tiers)):
            if power == "grand":
                continue
            ensure_race()
            r = admin(action="race_test_gift", team=("bac", "trung", "nam")[i % 3], xu=xu)
            if not r.get("ok"):
                notes.append(f"[power {power}] quà thử bị từ chối: {r}")
            admin(action="pause", paused=True)
            if wait_for(o, "document.querySelectorAll('.r-toast').length > 0", 8) is None:
                notes.append(f"[power {power}] không hiện thẻ quyền năng")
            check(o, f"r05-power-{power}")
            admin(action="pause", paused=False)
        ensure_race()
        admin(action="race_test_gift", team="trung", xu=tiers[-1])
        wait_for(o, "window.__seen.some(([k]) => k === 'center:grand')", 15)
        check(o, "r05-power-grand")

        # ---- giả lập phòng 10 / 50 / 300 người / giây ----
        for rate in (10, 50, 300):
            ensure_race()
            admin(action="sim", rate=rate)
            o.wait_for_timeout(4000)
            check(o, f"r06-sim-{rate}")
        admin(action="sim", rate=0)

        # ---- về đích: 0–4 s xe vào đích, 4–7 s đếm ngược, 7 s chúc mừng + tên ----
        ensure_race()
        admin(action="race_end")
        wait_for(o, "window.__seen.some(([k]) => k === 'center:finish')", 15)
        check(o, "r07-finish")
        took = wait_for(o, "window.__seen.some(([k]) => k === 'names')", 30)
        trace.append(f"danh sách tên hiện sau {took} s (tính từ ảnh r07)")
        check(o, "r09-win-names")
        log = o.evaluate("() => window.__seen")
        t_finish = next((t for k, t in log if k == "center:finish"), None)
        trace.append("mốc về đích (ms sau «VỀ ĐÍCH»): " + ", ".join(f"{k} {t - t_finish}" for k, t in log if t_finish is not None and t >= t_finish))
        keys = seen(o)
        for want in ("center:start", "center:grand", "center:finish", "center:count:3", "center:count:2", "center:count:1",
                     "center:win", "names"):
            if want not in keys:
                notes.append(f"[overlay] không thấy {want}")
        o.close()

        # ---- khung hình / giây: chất lượng cao và thấp (swiftshader = CPU, chỉ để so tương đối) ----
        ensure_race()
        for q in ("high", "low"):
            admin(action="settings", changes={"quality": q})
            f = br.new_page(viewport={"width": 540, "height": 960})
            f.on("pageerror", lambda e: errors.append(f"fps: {e}"))
            f.goto(B + "/?res=0.5&fps=1", wait_until="domcontentloaded")
            f.wait_for_timeout(3000)
            notes.append(f"[fps {q}] {fps(f)}")
            f.close()
    finally:
        br.close()
        admin(action="sim", rate=0)
        admin(action="pause", paused=False)
        admin(action="settings", changes=saved)

print("\n".join(trace))
print("\n".join(notes) or "không có ghi chú")
print("\n".join(errors) or "0 lỗi JS")
bad = [n for n in notes if not n.startswith("[fps")]
sys.exit(1 if errors or bad else 0)
