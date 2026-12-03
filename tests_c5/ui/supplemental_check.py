"""Supplemental Chapter 5.2 checks on the real Waitress demo UI.

The cashier is a Playwright actor, and the handset is a browser emulation.
Results describe those environments and do not replace human UAT or a handset run.
"""
from __future__ import annotations

import argparse
import csv
import json
import platform
import sqlite3
import tempfile
import time
from datetime import datetime
from pathlib import Path
from statistics import mean

from playwright.sync_api import expect, sync_playwright

from ui_check import STATE_TEXT, expect_state, first_show, login, seat, start_server, stop_server


def cashier_controls(customer, cashier, base, out):
    show = customer.request.get(f"{base}/api/lookup/showtimes").json()["showtimes"][0]
    show_id = show["show_id"]
    seats = customer.request.get(f"{base}/api/shows/{show_id}/seats").json()["seats"]
    by_label = {row["seat_label"]: row["seat_id"] for row in seats}
    for label in ("A1", "A2"):
        held = customer.request.post(f"{base}/api/orders/hold", data={
            "show_id": show_id, "seat_ids": [by_label[label]], "channel": "ONLINE",
        })
        assert held.status == 201, held.text()
        if label == "A2":
            paid = customer.request.post(f"{base}/api/orders/{held.json()['order_code']}/pay", data={
                "transaction_code": "C5-ACCESS-SOLD", "payment_result": "SUCCESS",
            })
            assert paid.json()["outcome"] == "APPROVED", paid.text()

    first_show(cashier)
    for label, state in (("A1", "HELD"), ("A2", "SOLD"), ("A3", "AVAILABLE")):
        expect_state(cashier, label, state)
    for label in STATE_TEXT.values():
        expect(cashier.locator(".seat-legend")).to_contain_text(label)
    expect(cashier.locator("#selected-show")).to_contain_text(show["film_title"])
    seat(cashier, "A3").click()
    seat(cashier, "A4").click()
    expect(cashier.locator("#selected-count")).to_have_text("Ghế đã chọn: A3, A4")
    expect(cashier.locator("#seat-actions")).to_contain_text("Hạn giữ chung 5 phút")
    cashier.screenshot(path=str(out / "TC47_quay_ba_trang_thai.png"))
    seat(cashier, "A3").click()
    seat(cashier, "A4").click()
    return {"status": "PASS", "held": "A1", "sold": "A2", "available": "A3",
            "counter_selected": ["A3", "A4"], "window_minutes": 5}


def cashier_sales(page, out):
    sales = []
    seat_codes = set()
    rows = page.locator("#shows li")
    expect(rows.nth(1)).to_be_visible()
    for i in range(20):
        # Alternate between two shows so selecting always reloads the seat map.
        show_row = rows.nth(1 - i % 2)
        available = page.locator('#seats [data-state="AVAILABLE"]:not([disabled])')
        start = time.perf_counter()
        show_row.get_by_role("button", name="Chọn suất").click()
        available.first.click()
        page.locator("#hold").click()
        expect(page.locator("#order-state")).to_have_text("Đang giữ")
        expect(page.locator("#approve")).to_be_enabled()
        page.locator("#approve").click()
        expect(page.locator("#print-status")).to_have_text("Đã xuất lệnh in mô phỏng.")
        duration = time.perf_counter() - start
        expect(page.locator("#order-state")).to_have_text("Đã phát vé")
        expect(page.locator("#issued-tickets li")).to_have_count(1)
        code = page.locator("#issued-tickets li strong").inner_text()
        assert code not in seat_codes
        seat_codes.add(code)
        sales.append({"turn": i + 1, "seconds": round(duration, 4), "ticket_code": code})
        if i == 19:
            page.screenshot(path=str(out / "TC43_quay_lenh_in.png"))
        page.locator("#new-order").click()
    with (out / "tc43_counter_sales.csv").open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=sales[0].keys())
        writer.writeheader()
        writer.writerows(sales)
    samples = [sale["seconds"] for sale in sales]
    elapsed = mean(samples)
    return {"simulation": "PASS" if elapsed < 45 else "FAIL", "trials": len(samples),
            "mean_s": round(elapsed, 4), "min_s": min(samples), "max_s": max(samples),
            "criterion_s": 45, "human_uat": "NOT_RUN"}


def handset(pw, browser, base, out):
    device = "Pixel 7"
    profile = pw.devices[device]
    with browser.new_context(**profile, locale="vi-VN", timezone_id="Asia/Ho_Chi_Minh") as ctx:
        page = login(ctx, base, "demo_customer")
        first = page.request.get(f"{base}/api/lookup/showtimes").json()["showtimes"][0]
        page.locator('input[name="show_id"]').fill(str(first["show_id"]))
        page.get_by_role("button", name="Tìm suất").tap()
        expect(page.locator("#shows li")).to_have_count(1)
        expect(page.locator("#shows li")).to_contain_text(first["film_title"])
        page.get_by_role("button", name="Chọn suất").tap()
        seats = page.locator('#seats [data-state="AVAILABLE"]:not([disabled])')
        seats.first.tap()
        expect(page.locator("#seat-actions")).to_contain_text("Hạn giữ chung 10 phút")
        page.locator("#hold").tap()
        expect(page.locator("#order-seats")).to_contain_text("Ghế trong đơn")
        page.locator("#approve").tap()
        expect(page.locator("#order-state")).to_have_text("Đã phát vé")
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        expect(page.locator("#issued-tickets li")).to_have_count(1)
        code = page.locator("#issued-tickets li strong").inner_text()
        page.locator("#order").screenshot(path=str(out / "TC54_pixel7_phat_ve.png"))
        return {"simulation": "PASS", "physical_device": "NOT_RUN", "profile": device,
                "viewport": profile["viewport"], "touch": profile["has_touch"],
                "show_id": first["show_id"], "ticket_code": code}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="c5supplement-") as tmp:
        server, base = start_server(Path(tmp))
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome", headless=True)
                with browser.new_context(viewport={"width": 1366, "height": 768}) as customer_ctx:
                    with browser.new_context(viewport={"width": 1366, "height": 768}) as cashier_ctx:
                        customer = login(customer_ctx, base, "demo_customer")
                        cashier = login(cashier_ctx, base, "demo_cashier")
                        controls = cashier_controls(customer, cashier, base, args.out)
                        sales = cashier_sales(cashier, args.out)
                mobile = handset(pw, browser, base, args.out)
                version = browser.version
                browser.close()
        finally:
            stop_server(server)
    result = {"measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
              "os": platform.platform(), "python": platform.python_version(),
              "sqlite": sqlite3.sqlite_version, "chrome": version,
              "server": "run.py / Waitress / loopback", "TC43": sales, "TC47_counter": controls,
              "TC54": mobile}
    result_json = json.dumps(result, ensure_ascii=False, indent=2)
    (args.out / "supplemental_ui.json").write_text(result_json + "\n", encoding="utf-8")
    print(result_json)
    if sales["simulation"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
