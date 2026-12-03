from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime

import pytest

from app import create_app, expiry, write_queue
from app.database import connect_database
from app.demo_films import VIETNAM_TIME
from scripts.seed_shared_demo import seed_demo_data


@pytest.fixture
def cinema(tmp_path):
    database = tmp_path / "complete.db"
    seed_demo_data(database)
    app = create_app({"TESTING": True, "DATABASE": str(database)})
    with closing(connect_database(database)) as db:
        actors = dict(db.execute("SELECT role,id FROM accounts"))
        db.execute("INSERT INTO accounts(username,password_hash,role) VALUES ('other','test','CUSTOMER')")
        actors["OTHER"] = db.execute("SELECT id FROM accounts WHERE username='other'").fetchone()[0]
    return app, database, actors


def client_for(cinema, role):
    app, _, actors = cinema
    client = app.test_client()
    if role:
        with client.session_transaction() as session:
            session["actor_id"] = actors[role]
    return client


def sell(client, show_id, seat_ids, transaction, channel="ONLINE", printer_success=True):
    hold = client.post("/api/orders/hold", json={
        "show_id": show_id, "seat_ids": seat_ids, "channel": channel,
    })
    assert hold.status_code == 201, hold.json
    order = hold.json["order_code"]
    payment = {"transaction_code": transaction, "payment_result": "SUCCESS", "printer_success": printer_success}
    result = client.post(f"/api/orders/{order}/pay", json=payment)
    assert result.status_code == 200 and result.json["outcome"] == "APPROVED", result.json
    return order, payment, result.json


def change(client, code, request_code, kind="REFUND", **target):
    return client.post("/api/ticket-actions", json={
        "ticket_code": code, "request_code": request_code, "kind": kind,
        "reason": "Kiểm tra quy tắc nghiệp vụ", **target,
    })


@pytest.mark.parametrize("path", ("/api/catalog", "/api/reports", "/api/ticket-actions/history"))
def test_restricted_operations_and_pages(cinema, path):
    assert client_for(cinema, None).get(path).status_code == 401
    assert client_for(cinema, "CASHIER").get(path).status_code == 403
    assert client_for(cinema, "CUSTOMER").get(path).status_code == 403
    for page in ("/catalog", "/reports", "/changes"):
        assert client_for(cinema, "CASHIER").get(page).status_code == 403


def test_catalog_edits_apply_to_new_show_snapshots(cinema):
    admin = client_for(cinema, "ADMIN")
    scheduler = client_for(cinema, "SCHEDULER")
    visitor = client_for(cinema, None)
    assert admin.get("/catalog").status_code == 200
    assert scheduler.post("/api/catalog/films", json={"title": "Phim mới"}).status_code == 403
    assert admin.put("/api/catalog/rooms/1/seats/1", json={"label": "B7", "is_enabled": False}).status_code == 200
    created_film = admin.post("/api/catalog/films", json={
        "title": "Phim thử nghiệm", "duration_min": 86, "is_listed": True,
    })
    created_room = admin.post("/api/catalog/rooms", json={"name": "Phòng thử nghiệm", "is_active": True})
    assert created_film.status_code == 201 and created_room.status_code == 201
    room_id = created_room.json["id"]
    assert admin.post(f"/api/catalog/rooms/{room_id}/seats", json={"label": "C1", "is_enabled": True}).status_code == 201
    assert admin.post(f"/api/catalog/rooms/{room_id}/seats", json={"label": "c1", "is_enabled": True}).status_code == 409
    first_show = scheduler.get("/api/shows/1/seats").json["seats"]
    assert next(seat for seat in first_show if seat["seat_id"] == 1)["seat_label"] == "A1"
    start_at = write_queue.now_ms() + 30_000_000
    draft = scheduler.post("/api/showtimes", json={
        "film_id": created_film.json["id"], "room_id": 1, "start_at": start_at,
        "price_vnd": 85_000,
    })
    assert draft.status_code == 201, draft.json
    draft_id = draft.json["show_id"]
    film_card = visitor.get("/").text.split("<h3>Phim thử nghiệm</h3>")[1].split("</li>")[0]
    assert "Chưa có suất công bố" in film_card
    publish = scheduler.post(f"/api/showtimes/{draft_id}/publish", json={"revision": draft.json["revision"]})
    assert publish.status_code == 200
    film_card = visitor.get("/").text.split("<h3>Phim thử nghiệm</h3>")[1].split("</li>")[0]
    screening_date = datetime.fromtimestamp(start_at / 1000, VIETNAM_TIME).strftime("%d/%m/%Y")
    assert f"Khởi chiếu tại rạp <span>{screening_date}</span>" in film_card
    assert len(scheduler.get(f"/api/shows/{draft_id}/seats").json["seats"]) == 9
    _, database, _ = cinema
    with closing(connect_database(database)) as db:
        assert db.execute("SELECT COUNT(*) FROM audit_events WHERE action='UPDATE_SEAT'").fetchone()[0] == 1


def test_admin_cannot_disable_last_admin_and_never_returns_hashes(cinema):
    admin = client_for(cinema, "ADMIN")
    created = admin.post("/api/catalog/accounts", json={
        "username": "backup-admin", "role": "ADMIN", "is_active": False, "password": "demo-test-123",
    })
    assert created.status_code == 201
    original = cinema[2]["ADMIN"]
    assert admin.put(f"/api/catalog/accounts/{original}", json={
        "username": "demo_admin", "role": "MANAGER", "is_active": True,
    }).json["error"] == "LAST_ADMIN"
    accounts = admin.get("/api/catalog").json["accounts"]
    assert all("password_hash" not in account for account in accounts)


def test_refund_checks_cutoff_identity_and_print_or_check_in(cinema, monkeypatch):
    customer = client_for(cinema, "CUSTOMER")
    other = client_for(cinema, "OTHER")
    manager = client_for(cinema, "MANAGER")
    _, _, purchase = sell(customer, 1, [1, 2, 3, 4], "REFUND-SALE")
    exact, late, printed, checked = purchase["tickets"]
    with closing(connect_database(cinema[1])) as db:
        start = db.execute("SELECT start_at FROM showtimes WHERE id=1").fetchone()[0]
        db.execute("UPDATE tickets SET printed_at=issued_at WHERE code=?", (printed,))
        db.execute("UPDATE tickets SET checked_in_at=issued_at WHERE code=?", (checked,))
    assert change(other, exact, "NOT-OWNED").status_code == 404
    assert other.get("/api/ticket-actions/tickets", query_string={"code": exact}).status_code == 404
    clock = [start - 45 * 60_000]
    monkeypatch.setattr(write_queue, "now_ms", lambda: clock[0])
    first = change(customer, exact, "REFUND-EXACT")
    assert first.status_code == 200 and first.json["refund_vnd"] == 90_000
    clock[0] += 1000
    assert change(customer, exact, "REFUND-EXACT").json["refund_receipt"] == first.json["refund_receipt"]
    assert change(customer, late, "REFUND-LATE").json["error"] == "TOO_LATE"
    assert change(manager, printed, "REFUND-PRINTED").json["error"] == "INVALID_TICKET"
    assert change(manager, checked, "REFUND-CHECKED").json["error"] == "INVALID_TICKET"
    assert customer.get("/api/shows/1/seats").json["seats"][0]["state"] == "AVAILABLE"
    history = manager.get("/api/ticket-actions/history").json["actions"]
    assert len(history) == 4
    assert {entry["result_code"] for entry in history} == {"COMPLETED", "INVALID_TICKET", "TOO_LATE"}
    assert all(entry["reason"] and entry["username"] and entry["happened_at"] for entry in history)


def test_exchange_retains_old_ticket_until_replacement_and_reports_new_price(cinema):
    customer = client_for(cinema, "CUSTOMER")
    manager = client_for(cinema, "MANAGER")
    cashier = client_for(cinema, "CASHIER")
    _, _, sales = sell(customer, 1, [1], "EXCHANGE-SOURCE")
    original = sales["tickets"][0]
    sell(customer, 2, [1], "EXCHANGE-BLOCKED")
    attempt = change(customer, original, "NO-SEAT", "EXCHANGE", target_show_id=2, target_seat_id=1)
    assert attempt.status_code == 409 and attempt.json["error"] == "SEAT_UNAVAILABLE"
    assert customer.get("/api/ticket-actions/tickets", query_string={"code": original}).json["tickets"][0]["status"] == "VALID"
    exchanged = change(manager, original, "FOUND-SEAT", "EXCHANGE", target_show_id=2, target_seat_id=2)
    assert exchanged.status_code == 200 and exchanged.json["new_price_vnd"] == 110_000
    assert change(manager, original, "FOUND-SEAT", "EXCHANGE", target_show_id=2, target_seat_id=2).json == exchanged.json
    assert change(manager, original, "FOUND-SEAT", "EXCHANGE", target_show_id=2, target_seat_id=3).json["error"] == "REQUEST_CODE_CONFLICT"
    result = cashier.get("/api/lookup/tickets", query_string={"transaction_code": "EXCHANGE-SOURCE"}).json["tickets"]
    assert [(ticket["ticket_code"], ticket["status"]) for ticket in result] == [
        (original, "EXCHANGED"), (exchanged.json["replacement_code"], "VALID"),
    ]
    report = manager.get("/api/reports?group_by=show").json
    assert [(row["key"], row["sold_seats"], row["revenue_vnd"]) for row in report["rows"]] == [
        (1, 0, 0), (2, 2, 220_000),
    ]
    assert report["totals"]["occupancy_percent"] == 10
    assert manager.get("/api/reports?group_by=film&film_id=1").json["rows"][0]["revenue_vnd"] == 220_000


def test_concurrent_exchange_to_same_seat_keeps_one_old_ticket_valid(cinema):
    customer = client_for(cinema, "CUSTOMER")
    _, _, sales = sell(customer, 1, [1, 2], "EXCHANGE-RACE")
    def exchange_pair(pair):
        index, code = pair
        return change(client_for(cinema, "CUSTOMER"), code, f"RACE-{index}", "EXCHANGE",
                      target_show_id=2, target_seat_id=1)
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(exchange_pair, enumerate(sales["tickets"])))
    assert sorted(response.status_code for response in responses) == [200, 409]
    with closing(connect_database(cinema[1])) as db:
        assert db.execute("SELECT COUNT(*) FROM tickets WHERE show_id=1 AND status='VALID'").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM tickets WHERE show_id=2 AND status='VALID'").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM seat_holds").fetchone()[0] == 0


def test_counter_print_failure_preserves_sale_and_allows_reprint(cinema):
    cashier = client_for(cinema, "CASHIER")
    order, payment, result = sell(cashier, 1, [1, 2], "PRINT-SALE", "COUNTER", printer_success=False)
    ticket = result["tickets"][0]
    assert result["print_status"] == "FAILED"
    retry = cashier.post(f"/api/orders/{order}/pay", json={**payment, "printer_success": True})
    assert retry.json == result
    found = cashier.get("/api/lookup/tickets", query_string={"ticket_code": ticket}).json["tickets"][0]
    assert found["status"] == "VALID" and found["printed_at"] is None
    printed = cashier.post("/api/lookup/tickets/reprint", json={
        "ticket_code": ticket, "request_code": "PRINT-RETRY",
    })
    assert printed.json["ticket_code"] == ticket and printed.json["reprint_count"] == 1
    _, _, successful = sell(cashier, 1, [3], "PRINT-SUCCESS", "COUNTER")
    assert successful["print_status"] == "SUCCESS"
    with closing(connect_database(cinema[1])) as db:
        assert db.execute("SELECT SUM(amount_vnd) FROM payment_events").fetchone()[0] == 270_000
        assert db.execute("SELECT COUNT(*) FROM audit_events WHERE action='PRINT_TICKETS'").fetchone()[0] == 2
        assert db.execute("SELECT printed_at FROM tickets WHERE code=?", (successful["tickets"][0],)).fetchone()[0]


def test_report_ac15_fixture_empty_filter_and_excludes_cancelled_show(cinema):
    app, database, actors = cinema
    manager = client_for(cinema, "MANAGER")
    customer = client_for(cinema, "CUSTOMER")
    with closing(connect_database(database)) as db:
        db.execute("UPDATE showtimes SET price_vnd=100000 WHERE id=1")
        db.execute("BEGIN")
        with db:
            for seat_index in range(11, 101):
                code = f"A{seat_index}"
                seat = db.execute("INSERT INTO seats(room_id,label) VALUES (1,?)", (code,)).lastrowid
                db.execute("INSERT INTO showtime_seats VALUES (1,?,1,?)", (seat, code))
    codes = []
    for index in range(0, 60, 6):
        _, _, result = sell(customer, 1, list(range(index + 1, index + 7)), f"REPORT-{index}")
        codes.extend(result["tickets"])
    for index, code in enumerate(codes[:5]):
        assert change(customer, code, f"REPORT-REF-{index}").status_code == 200
    result = manager.get("/api/reports?show_id=1").json["totals"]
    assert result == {"available_seats": 100, "sold_seats": 55, "revenue_vnd": 5_500_000, "occupancy_percent": 55}
    assert manager.get("/api/reports?show_id=99999").json["totals"]["occupancy_percent"] == 0
    assert manager.get("/api/reports?date_from=2000-01-01&date_to=2000-01-01").json["rows"] == []
    assert manager.get("/api/reports?date_from=2000-02-01&date_to=2000-01-01").status_code == 400
    cancelled = manager.post("/api/showtimes/1/cancel", json={"revision": 1, "reason": "Kiểm tra báo cáo"})
    assert cancelled.status_code == 200, cancelled.json
    assert manager.get("/api/reports?show_id=1").json["rows"] == []


def test_periodic_expiry_releases_holds_at_deadline(cinema, monkeypatch):
    customer = client_for(cinema, "CUSTOMER")
    hold = customer.post("/api/orders/hold", json={"show_id": 1, "seat_ids": [1, 2], "channel": "ONLINE"}).json
    clock = [hold["expires_at"] - 1]
    monkeypatch.setattr(expiry, "now_ms", lambda: clock[0])
    monkeypatch.setattr(write_queue, "now_ms", lambda: clock[0])
    queue = cinema[0].extensions["write_queue"]
    with closing(connect_database(cinema[1])) as db:
        expiry.expire_due(db, queue)
        assert db.execute("SELECT COUNT(*) FROM seat_holds").fetchone()[0] == 2
        clock[0] += 1
        expiry.expire_due(db, queue)
        assert db.execute("SELECT COUNT(*) FROM seat_holds").fetchone()[0] == 0
        assert db.execute("SELECT state FROM booking_orders").fetchone()[0] == "EXPIRED"
