"""Browser checks for Chapter 5.2 (PSE.G104) using Playwright with the installed Chrome/Edge.

Runs the integrated app under Waitress on a freshly seeded demo database and drives the
real UI (app/templates/demo.html + app/static/cinema.js). Each check records PASS/FAIL,
observed text and a screenshot.

Usage (repo root):  python tests_c5/ui/ui_check.py --out tests_c5/results/ui
Requires: playwright (Python) and an installed Chrome and/or Edge (channel names "chrome", "msedge").
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

import requests
from playwright.sync_api import expect, sync_playwright

REPO = Path(__file__).resolve().parents[2]
PASSWORD = "ui-check-password"
RESULTS: list[dict] = []


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server():
    tmp = Path(tempfile.mkdtemp(prefix="c5ui-"))
    env = dict(os.environ, CINEMA_DB=str(tmp / "ui.db"), CINEMA_DEMO_PASSWORD=PASSWORD,
               FLASK_SECRET_KEY="ui-secret")
    subprocess.run([sys.executable, "-m", "scripts.seed_shared_demo"], cwd=REPO, env=env,
                   check=True, stdout=subprocess.DEVNULL)
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-c",
                             "from app import create_app; from waitress import serve; "
                             f"serve(create_app(), host='127.0.0.1', port={port}, threads=24)"],
                            cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if requests.get(base + "/health", timeout=1).ok:
                return proc, base
        except requests.ConnectionError:
            time.sleep(0.1)
    raise RuntimeError("server did not start")


def check(name, browser_label, out_dir, page=None):
    def deco(fn):
        started = time.strftime("%H:%M:%S")
        shot = None
        try:
            observed = fn() or ""
            status = "PASS"
        except Exception as exc:  # record, do not stop the run
            observed = f"{type(exc).__name__}: {exc}"
            status = "FAIL"
            traceback.print_exc()
        if page is not None:
            shot = f"{browser_label}_{name}.png"
            try:
                page.screenshot(path=str(out_dir / shot), full_page=True)
            except Exception:
                shot = None
        RESULTS.append(dict(check=name, browser=browser_label, status=status, started=started,
                            observed=observed, screenshot=shot))
        print(f"[{status}] {browser_label} {name}: {observed}")
        return fn
    return deco


def login(context, base, username):
    page = context.new_page()
    page.goto(base + "/login")
    page.fill("input[name=username]", username)
    page.fill("input[name=password]", PASSWORD)
    page.click("button[type=submit]")
    page.wait_for_url(base + "/")
    return page


def first_show(page):
    page.click("#show-all")
    page.locator("#shows li").first.wait_for()
    page.locator("#shows li").first.get_by_role("button", name="Chọn suất").click()
    page.locator("#seats button").first.wait_for()


def seat(page, label):
    # Button text is "<label><state>", e.g. "A1Trống"; anchor so A1 does not match A10.
    return page.locator("#seats button",
                        has_text=re.compile(rf"^\s*{label}\s*(Trống|Đang giữ|Đã bán)\s*$"))


def run_desktop(pw, channel, base, out):
    label = f"{channel}-desktop"
    browser = pw.chromium.launch(channel=channel, headless=True)
    version = browser.version
    ctx_anon = browser.new_context(viewport={"width": 1366, "height": 768}, locale="vi-VN",
                                   timezone_id="Asia/Ho_Chi_Minh")
    anon = ctx_anon.new_page()
    anon.goto(base + "/")

    @check("TC46_tra_lich_thieu_tieu_chi_rong_loi_tai", label, out, anon)
    def _():
        anon.click("#search button[type=submit]")
        expect(anon.locator("#search-status")).to_have_text(
            "Chọn phim, ngày chiếu hoặc nhập mã suất để tìm.")
        anon.fill("input[name=show_id]", "9999")
        anon.click("#search button[type=submit]")
        expect(anon.locator("#search-status")).to_have_text("Không tìm thấy suất chiếu phù hợp.")
        anon.route("**/api/lookup/showtimes*", lambda route: route.abort())
        anon.click("#show-all")
        expect(anon.locator("#search-status")).to_have_text("Không tải được lịch chiếu. Hãy thử lại.")
        anon.unroute("**/api/lookup/showtimes*")
        anon.select_option("select[name=film_id]", index=1)
        anon.click("#search button[type=submit]")
        anon.locator("#shows li").first.wait_for()
        rows = anon.locator("#shows li").count()
        return f"thiếu tiêu chí/rỗng/lỗi tải hiển thị đúng thông báo; lọc theo phim: {rows} suất"

    ctx_c = browser.new_context(viewport={"width": 1366, "height": 768}, locale="vi-VN",
                                timezone_id="Asia/Ho_Chi_Minh")
    ctx_k = browser.new_context(viewport={"width": 1366, "height": 768}, locale="vi-VN",
                                timezone_id="Asia/Ho_Chi_Minh")
    cust = login(ctx_c, base, "demo_customer")
    cash = login(ctx_k, base, "demo_cashier")
    first_show(cust)
    first_show(cash)
    taken = {"desktop-chrome": ("A1", "A2", "A3"), "desktop-msedge": ("A4", "A5", "A6")}
    s1, s2, s3 = taken["desktop-" + channel]

    @check("TC47_so_do_ghe_chu_giai_va_thong_tin_truoc_xac_nhan", label, out, cust)
    def _():
        expect(seat(cust, s1)).to_contain_text("Trống")
        seat(cust, s1).click()
        seat(cust, s2).click()
        expect(cust.locator("#selected-count")).to_have_text(f"Ghế đã chọn: {s1}, {s2}")
        expect(cust.locator("#seat-actions")).to_contain_text("Hạn giữ chung 10 phút")
        show_text = cust.locator("#selected-show").inner_text()
        assert show_text and "Chọn một suất" not in show_text
        return f"ghế hiển thị chữ 'Trống'; suất: {show_text}; ghế chọn: {s1}, {s2}; hạn chung 10 phút"

    sync_ms = {}

    @check("TC48_giu_ca_don_va_dong_bo_sang_phien_quay", label, out, cash)
    def _():
        t0 = time.perf_counter()
        cust.click("#hold")
        expect(seat(cash, s1)).to_contain_text("Đang giữ", timeout=5000)
        expect(seat(cash, s2)).to_contain_text("Đang giữ", timeout=5000)
        sync_ms["held"] = round((time.perf_counter() - t0) * 1000)
        expect(cust.locator("#order-seats")).to_have_text(f"Ghế trong đơn: {s1}, {s2}")
        expect(cust.locator("#order-deadline")).to_contain_text("Hạn giữ còn")
        assert seat(cash, s1).is_disabled()
        return (f"phiên quầy thấy {s1},{s2} 'Đang giữ' sau {sync_ms['held']} ms (gồm vẽ giao diện); "
                f"đơn: {cust.locator('#order-deadline').inner_text()}")

    @check("TC49_tranh_ghe_409_tai_lai_so_do", label, out, cash)
    def _():
        seat(cash, s3).click()
        show_id = cust.evaluate("show.show_id")
        r = cust.request.post(base + "/api/orders/hold", data={
            "show_id": show_id, "seat_ids": [cust.evaluate(
                f"[...seatLabels].find(([k,v]) => v === '{s3}')[0]")], "channel": "ONLINE"})
        assert r.status == 201, r.text()
        cash.click("#hold")
        expect(cash.locator("#seat-status")).to_contain_text("Có ghế đang giữ hoặc đã bán")
        expect(seat(cash, s3)).to_contain_text("Đang giữ")
        assert cash.locator("#order").is_hidden()
        return f"thu ngân giữ {s3} sau khi khách khác vừa giữ: báo lỗi, tải lại sơ đồ, không tạo đơn"

    @check("TC50_mat_phan_hoi_thanh_toan_can_kiem_tra", label, out, cust)
    def _():
        def drop_response(route):
            route.fetch()  # request reaches the server ...
            route.abort()  # ... but the browser never receives the response

        cust.route("**/api/orders/*/pay", drop_response)
        cust.click("#approve")
        expect(cust.locator("#order-state")).to_contain_text("Cần kiểm tra")
        lost_text = cust.locator("#order-state").inner_text()
        cust.unroute("**/api/orders/*/pay")
        cust.click("#check-order")
        expect(cust.locator("#order-state")).to_have_text("Đã phát vé")
        tickets = cust.locator("#issued-tickets li").count()
        assert tickets == 2
        return f"khi mất phản hồi: '{lost_text}'; sau Tra trạng thái đơn: Đã phát vé, {tickets} vé"

    ticket_code = cust.locator("#issued-tickets li strong").first.inner_text()

    @check("TC51_tra_ve_loi_in_va_in_lai", label, out, cash)
    def _():
        cash.fill("input[name=lookup_code]", ticket_code)
        cash.click("#lookup button[type=submit]")
        row = cash.locator("#lookup-results li").first
        row.wait_for()
        assert "Hợp lệ" in row.inner_text()
        cash.check("#printer-failure")
        row.get_by_role("button", name="In lại").click()
        expect(cash.locator("#lookup-status")).to_contain_text("Máy in mô phỏng báo lỗi")
        cash.uncheck("#printer-failure")
        row.get_by_role("button", name="In lại").click()
        expect(cash.locator("#lookup-status")).to_contain_text("Số lần in lại: 1")
        return f"vé {ticket_code}: lỗi in giữ nguyên vé; in lại -> " \
               f"{cash.locator('#lookup-status').inner_text()}"

    @check("TC52_tu_choi_thanh_toan_giu_han", label, out, cust)
    def _():
        cust.click("#new-order")
        free = cust.locator("#seats button:not([disabled])").first
        free.click()
        cust.click("#hold")
        expect(cust.locator("#order-deadline")).to_contain_text("Hạn giữ còn")
        before = cust.evaluate("order.expires_at")
        cust.click("#decline")
        expect(cust.locator("#order-state")).to_have_text("Thanh toán bị từ chối")
        after = cust.evaluate("order.expires_at")
        assert before == after
        expect(cust.locator("#approve")).to_be_enabled()
        return f"bị từ chối; expires_at giữ nguyên ({after}); nút xác nhận vẫn dùng được để thử lại"

    browser.close()
    return version, sync_ms


def run_display_timing(pw, base, out, samples=20):
    """Display-level timing: click -> rows / seat buttons rendered, one browser, no background load."""
    browser = pw.chromium.launch(channel="chrome", headless=True)
    ctx = browser.new_context(viewport={"width": 1366, "height": 768})
    page = login(ctx, base, "demo_customer")
    search, seatmap = [], []
    for i in range(samples):
        page.evaluate("document.getElementById('shows').replaceChildren()")
        t = time.perf_counter()
        page.click("#show-all")
        page.locator("#shows li").first.wait_for()
        search.append(time.perf_counter() - t)
        target = page.locator("#shows li").nth(i % 2).get_by_role("button", name="Chọn suất")
        page.evaluate("show = undefined; document.getElementById('seats').replaceChildren()")
        t = time.perf_counter()
        target.click()
        page.locator("#seats button").first.wait_for()
        seatmap.append(time.perf_counter() - t)
    browser.close()
    return search, seatmap


def run_mobile(pw, base, out):
    label = "chrome-mobile390x844"
    browser = pw.chromium.launch(channel="chrome", headless=True)
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3,
                              is_mobile=True, has_touch=True, locale="vi-VN",
                              timezone_id="Asia/Ho_Chi_Minh")
    page = login(ctx, base, "demo_customer")

    @check("TC53_mua_ve_tren_khung_dien_thoai", label, out, page)
    def _():
        page.click("#show-all")
        page.locator("#shows li").nth(1).get_by_role("button", name="Chọn suất").tap()
        page.locator("#seats button").first.wait_for()
        page.locator("#seats button:not([disabled])").first.tap()
        page.locator("#hold").tap()
        expect(page.locator("#order-deadline")).to_contain_text("Hạn giữ còn")
        page.locator("#approve").tap()
        expect(page.locator("#order-state")).to_have_text("Đã phát vé")
        overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
        assert not overflow, "trang bị tràn ngang"
        return "tra lịch, chọn ghế, giữ và xác nhận đạt; không tràn ngang ở 390 px"

    browser.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "tests_c5" / "results" / "ui"))
    ap.add_argument("--channels", default="chrome,msedge")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    server, base = start_server()
    versions, timing = {}, {}
    try:
        with sync_playwright() as pw:
            for channel in args.channels.split(","):
                versions[channel], sync_ms = run_desktop(pw, channel, base, out)
                timing[f"{channel}_ui_sync_ms"] = sync_ms
            run_mobile(pw, base, out)
            search, seatmap = run_display_timing(pw, base, out)
    finally:
        server.terminate()
        server.wait(timeout=10)

    def stats(v):
        v = sorted(v)
        return dict(n=len(v), mean_ms=round(sum(v) / len(v) * 1000, 1),
                    p95_ms=round(v[int(0.95 * len(v)) - 1] * 1000, 1), max_ms=round(v[-1] * 1000, 1),
                    within_3s_pct=round(100 * sum(x <= 3 for x in v) / len(v), 1))

    report = dict(measured_at=time.strftime("%Y-%m-%d %H:%M:%S"), browsers=versions,
                  playwright="sync_api, headless", results=RESULTS,
                  display_timing=dict(search=stats(search), seat_map=stats(seatmap)), **timing)
    (out / "ui_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False, indent=2))
    sys.exit(1 if any(r["status"] == "FAIL" for r in RESULTS) else 0)


if __name__ == "__main__":
    main()
