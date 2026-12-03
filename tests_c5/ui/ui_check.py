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

import psutil
import requests
from playwright.sync_api import expect, sync_playwright

REPO = Path(__file__).resolve().parents[2]
PASSWORD = "ui-check-password"
RESULTS: list[dict] = []


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def stop_server(proc):
    try:
        children = psutil.Process(proc.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        children = []
    for child in reversed(children):
        try:
            child.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(children, timeout=3)
    for child in alive:
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    proc.terminate()
    proc.wait(timeout=10)


def start_server(tmp):
    env = dict(os.environ, CINEMA_DB=str(tmp / "ui.db"), CINEMA_DEMO_PASSWORD=PASSWORD,
               FLASK_SECRET_KEY="ui-secret", PYTHONIOENCODING="utf-8")
    subprocess.run([sys.executable, "-m", "scripts.seed_shared_demo"], cwd=REPO, env=env,
                   check=True, stdout=subprocess.DEVNULL)
    port = free_port()
    env["CINEMA_PORT"] = str(port)
    # run.py = Waitress 24 threads + the background expiry worker of the release.
    proc = subprocess.Popen([sys.executable, "run.py"], cwd=REPO, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if requests.get(base + "/health", timeout=1).ok:
                return proc, base
        except requests.ConnectionError:
            time.sleep(0.1)
    stop_server(proc)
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


STATE_TEXT = {"AVAILABLE": "Trống", "HELD": "Đang giữ", "SOLD": "Đã bán"}


def seat(page, label):
    # Seat buttons show the label; the state is in data-state and aria-label "A1 · Trống".
    # The trailing " · " keeps A1 from matching A10.
    return page.locator(f'#seats button.seat[aria-label^="{label} · "]')


def expect_state(page, label, state, timeout=5000):
    expect(seat(page, label)).to_have_attribute("data-state", state, timeout=timeout)
    expect(seat(page, label)).to_have_attribute("aria-label", f"{label} · {STATE_TEXT[state]}",
                                                 timeout=timeout)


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
    # Each browser uses its own row so the two runs on one database do not collide.
    row_of = {"chrome": "A", "msedge": "B"}[channel]
    s1, s2, s3, s_decline = (f"{row_of}{n}" for n in (1, 2, 3, 7))

    @check("TC47_so_do_ghe_chu_giai_va_thong_tin_truoc_xac_nhan", label, out, cust)
    def _():
        expect_state(cust, s1, "AVAILABLE")
        legend = cust.locator(".seat-legend").inner_text()
        for word in STATE_TEXT.values():
            assert word in legend, legend
        seat(cust, s1).click()
        seat(cust, s2).click()
        expect(cust.locator("#selected-count")).to_have_text(f"Ghế đã chọn: {s1}, {s2}")
        expect(cust.locator("#seat-actions")).to_contain_text("Hạn giữ chung 10 phút")
        show_text = cust.locator("#selected-show").inner_text()
        assert show_text and "Chọn một suất" not in show_text
        rows = cust.locator("#seats .seat-row").count()
        return (f"chú giải chữ: {' / '.join(STATE_TEXT.values())}; ghế {s1} aria-label '{s1} · Trống'; "
                f"{rows} hàng ghế; suất: {show_text}; ghế chọn: {s1}, {s2}; hạn chung 10 phút")

    sync_ms = {}

    @check("TC48_giu_ca_don_va_dong_bo_sang_phien_quay", label, out, cash)
    def _():
        t0 = time.perf_counter()
        cust.click("#hold")
        expect_state(cash, s1, "HELD")
        expect_state(cash, s2, "HELD")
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
        expect_state(cash, s3, "HELD")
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
        seat(cust, s_decline).click()
        cust.click("#hold")
        expect(cust.locator("#order-deadline")).to_contain_text("Hạn giữ còn")
        before = cust.evaluate("order.expires_at")
        cust.click("#decline")
        expect(cust.locator("#order-state")).to_have_text("Thanh toán bị từ chối")
        after = cust.evaluate("order.expires_at")
        assert before == after
        expect(cust.locator("#approve")).to_be_enabled()
        return f"bị từ chối; expires_at giữ nguyên ({after}); nút xác nhận vẫn dùng được để thử lại"

    run_operations(browser, channel, base, out, label, f"{row_of}8")
    browser.close()
    return version, sync_ms


def run_operations(browser, channel, base, out, label, extra_seat):
    """Pages added in cinema-complete-v1: catalog (ADMIN), changes (CUSTOMER/MANAGER), reports (MANAGER)."""
    def ctx():
        return browser.new_context(viewport={"width": 1366, "height": 768}, locale="vi-VN",
                                   timezone_id="Asia/Ho_Chi_Minh")

    admin = login(ctx(), base, "demo_admin")
    film_title = f"Phim giao diện C5 {channel}"

    @check("TC55_quan_tri_phim_tren_giao_dien", label, out, admin)
    def _():
        admin.goto(base + "/catalog")
        form = admin.locator("#films-form")
        form.locator("select[name=record]").select_option("")
        form.locator("input[name=title]").fill(film_title)
        form.locator("input[name=duration_min]").fill("95")
        form.locator("button[type=submit]").click()
        expect(admin.locator("#catalog-status")).to_contain_text("Đã lưu bản ghi #")
        row = admin.locator("#films-list li", has_text=film_title)
        expect(row).to_contain_text("95 phút · Đang niêm yết")
        saved = admin.locator("#catalog-status").inner_text()
        form.locator("input[name=duration_min]").fill("0")
        form.locator("button[type=submit]").click()
        invalid = admin.evaluate("document.querySelector('#films-form input[name=duration_min]').validity.valid")
        assert invalid is False
        return f"{saved} '{film_title}' 95 phút, Đang niêm yết; thời lượng 0 bị chặn ở biểu mẫu"

    cust = login(ctx(), base, "demo_customer")
    status = {}
    # TC-51 reprinted one of the two TC-50 tickets (printed tickets are not eligible), so buy one
    # more online ticket through the API for the exchange check.
    show = cust.request.get(base + "/api/lookup/showtimes").json()["showtimes"][0]
    seat_id = next(x["seat_id"] for x in cust.request.get(
        f"{base}/api/shows/{show['show_id']}/seats").json()["seats"] if x["seat_label"] == extra_seat)
    held = cust.request.post(base + "/api/orders/hold", data={
        "show_id": show["show_id"], "seat_ids": [seat_id], "channel": "ONLINE"}).json()
    paid = cust.request.post(f"{base}/api/orders/{held['order_code']}/pay", data={
        "transaction_code": f"UI-EXTRA-{channel}", "payment_result": "SUCCESS"}).json()
    assert paid["outcome"] == "APPROVED", paid

    def pick_ticket():
        cust.locator("#change-tickets li").first.wait_for()
        row = cust.locator("#change-tickets li").filter(has=cust.get_by_role("button", name="Chọn vé")).first
        code = row.locator("strong").inner_text()
        row.get_by_role("button", name="Chọn vé").click()
        expect(cust.locator("#change-form input[name=ticket_code]")).to_have_value(code)
        return code

    @check("TC57_hoan_ve_tren_giao_dien", label, out, cust)
    def _():
        cust.goto(base + "/changes")
        code = pick_ticket()
        cust.select_option("#change-form select[name=kind]", "REFUND")
        cust.fill("#change-form input[name=reason]", "Kiểm thử giao diện hoàn vé")
        cust.click("#change-form button[type=submit]")
        expect(cust.locator("#action-status")).to_contain_text("Đã hoàn")
        status["refund"] = code
        row = cust.locator("#change-tickets li", has_text=code)
        expect(row).to_contain_text("Đã hoàn")
        return f"vé {code}: {cust.locator('#action-status').inner_text()}; danh sách vé ghi 'Đã hoàn'"

    @check("TC58_doi_ve_mat_phan_hoi_thu_lai", label, out, cust)
    def _():
        code = pick_ticket()
        cust.select_option("#change-form select[name=kind]", "EXCHANGE")
        target = cust.locator("#change-form select[name=target_show_id]")
        expect(target.locator("option")).not_to_have_count(1)
        target.select_option(index=1)
        seat_sel = cust.locator("#change-form select[name=target_seat_id]")
        expect(seat_sel.locator("option")).not_to_have_count(1)
        seat_sel.select_option(index=1)
        cust.fill("#change-form input[name=reason]", "Kiểm thử giao diện đổi vé")

        def drop_response(route):
            route.fetch()
            route.abort()

        cust.route("**/api/ticket-actions", drop_response)
        cust.click("#change-form button[type=submit]")
        expect(cust.locator("#action-status")).to_contain_text("Chưa nhận được kết quả")
        lost = cust.locator("#action-status").inner_text()
        cust.unroute("**/api/ticket-actions")
        retry = cust.locator("#change-form button[type=submit]")
        expect(retry).to_have_text("Thử lại yêu cầu")
        retry.click()
        expect(cust.locator("#action-status")).to_contain_text("Đã đổi sang vé")
        done = cust.locator("#action-status").inner_text()
        new_code = re.search(r"vé (\S+)", done).group(1)
        expect(cust.locator("#change-tickets li", has_text=code)).to_contain_text("Đã đổi")
        expect(cust.locator("#change-tickets li", has_text=new_code)).to_contain_text("Hợp lệ")
        status["exchange"] = (code, new_code)
        return f"vé {code}: mất phản hồi -> '{lost}'; Thử lại yêu cầu -> '{done}'"

    mgr = login(ctx(), base, "demo_manager")

    @check("TC61_lich_su_hoan_doi_cho_quan_ly", label, out, mgr)
    def _():
        mgr.goto(base + "/changes")
        mgr.locator("#action-history li").first.wait_for()
        text = mgr.locator("#action-history").inner_text()
        assert status.get("refund") and status["refund"] in text, "missing refund row"
        assert status.get("exchange") and status["exchange"][0] in text, "missing exchange row"
        assert "demo_customer" in text and "Hoàn tất" in text
        refund_row = mgr.locator("#action-history li", has_text=status["refund"]).inner_text()
        return f"lịch sử có hoàn và đổi của demo_customer; ví dụ: {' '.join(refund_row.split())}"

    @check("TC59_bao_cao_tren_giao_dien", label, out, mgr)
    def _():
        mgr.goto(base + "/reports")
        expect(mgr.locator("#report-content")).to_be_visible()
        mgr.select_option("#report-filter select[name=group_by]", "film")
        mgr.click("#report-filter button[type=submit]")
        expect(mgr.locator("#report-status")).to_have_text("")
        total = " ".join(mgr.locator("#report-total").inner_text().split())
        rows = mgr.locator("#report-rows tr").count()
        mgr.fill("#report-filter input[name=date_from]", "2099-01-01")
        mgr.click("#report-filter button[type=submit]")
        expect(mgr.locator("#report-status")).to_have_text("Không có suất trong phạm vi đã chọn.")
        empty = " ".join(mgr.locator("#report-total").inner_text().split())
        assert empty.endswith("0%"), empty
        return f"theo phim: {rows} dòng, {total}; phạm vi rỗng: {empty}"

    cashier = login(ctx(), base, "demo_cashier")

    @check("TC62_trang_quan_tri_tu_choi_sai_vai_tro", label, out, cashier)
    def _():
        codes = {}
        for path in ("/catalog", "/reports", "/changes"):
            codes[path] = cashier.goto(base + path).status
        assert set(codes.values()) == {403}, codes
        return "thu ngân mở " + ", ".join(f"{k} -> {v}" for k, v in codes.items())


def run_display_timing(pw, base, out, samples=20):
    """Time the full list and a 120-seat map in one browser without background load."""
    browser = pw.chromium.launch(channel="chrome", headless=True)
    ctx = browser.new_context(viewport={"width": 1366, "height": 768})
    page = login(ctx, base, "demo_customer")
    shows = page.request.get(base + "/api/lookup/showtimes").json()["showtimes"]
    full_room = [index for index, show in enumerate(shows)
                 if show["room_name"] == "Phòng Chiếu 01"][:2]
    assert len(full_room) == 2
    search, seatmap = [], []
    for i in range(samples):
        t = time.perf_counter()
        page.click("#show-all")
        expect(page.locator("#shows li")).to_have_count(len(shows))
        search.append(time.perf_counter() - t)
        target = page.locator("#shows li").nth(full_room[i % 2])
        t = time.perf_counter()
        target.get_by_role("button", name="Chọn suất").click()
        expect(page.locator("#seats button")).to_have_count(120)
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
        code = page.locator("#issued-tickets li strong").first.inner_text()
        page.goto(base + "/changes")
        row = page.locator("#change-tickets li", has_text=code)
        row.get_by_role("button", name="Chọn vé").tap()
        page.select_option("#change-form select[name=kind]", "REFUND")
        page.fill("#change-form input[name=reason]", "Kiểm thử trên khung điện thoại")
        page.locator("#change-form button[type=submit]").tap()
        expect(page.locator("#action-status")).to_contain_text("Đã hoàn")
        overflow2 = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
        assert not overflow2, "trang hoàn/đổi bị tràn ngang"
        return ("tra lịch, chọn ghế, giữ và xác nhận đạt; hoàn vé vừa mua trên trang Hoàn và đổi vé đạt; "
                "không tràn ngang ở 390 px trên cả hai trang")

    browser.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "tests_c5" / "results" / "ui"))
    ap.add_argument("--channels", default="chrome,msedge")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    versions, timing = {}, {}
    with tempfile.TemporaryDirectory(prefix="c5ui-") as tmp:
        server, base = start_server(Path(tmp))
        try:
            with sync_playwright() as pw:
                for channel in args.channels.split(","):
                    versions[channel], sync_ms = run_desktop(pw, channel, base, out)
                    timing[f"{channel}_ui_sync_ms"] = sync_ms
                run_mobile(pw, base, out)
                search, seatmap = run_display_timing(pw, base, out)
        finally:
            stop_server(server)

    def stats(v):
        v = sorted(v)
        return dict(n=len(v), mean_ms=round(sum(v) / len(v) * 1000, 1),
                    p95_ms=round(v[int(0.95 * len(v)) - 1] * 1000, 1), max_ms=round(v[-1] * 1000, 1),
                    within_3s_pct=round(100 * sum(x <= 3 for x in v) / len(v), 1))

    report = dict(measured_at=time.strftime("%Y-%m-%d %H:%M:%S"), browsers=versions,
                  playwright="sync_api, headless", results=RESULTS,
                  display_timing=dict(sessions=1, seats_per_show=120, background_load=False,
                                      search=stats(search), seat_map=stats(seatmap)), **timing)
    (out / "ui_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False, indent=2))
    sys.exit(1 if any(r["status"] == "FAIL" for r in RESULTS) else 0)


if __name__ == "__main__":
    main()
