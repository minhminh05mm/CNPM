import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from app import create_app, write_queue
from scripts.seed_shared_demo import seed_demo_data
from ticket_transaction.ticket_service import TicketService


@pytest.fixture
def demo(tmp_path, monkeypatch):
    database = tmp_path / "demo.db"
    monkeypatch.setenv("CINEMA_DEMO_PASSWORD", "fixture-password")
    seed_demo_data(database)
    app = create_app({"TESTING": True, "DATABASE": str(database)})
    return app, database


def login(client, name, password="fixture-password"):
    assert client.get("/login").status_code == 200
    with client.session_transaction() as session:
        token = session["form_token"]
    return client.post("/login", data={
        "form_token": token, "username": name, "password": password,
    })


def test_fresh_demo_has_published_shows_and_working_home(demo):
    app, _ = demo
    with app.test_client() as client:
        home = client.get("/")
        assert home.status_code == 200
        assert 'id="search"' in home.text
        showtimes = client.get("/api/lookup/showtimes").json["showtimes"]
        assert len(showtimes) == 2
        assert all(show["state"] == "PUBLISHED" for show in showtimes)
        seats = client.get(f"/api/shows/{showtimes[0]['show_id']}/seats").json["seats"]
        assert len(seats) == 10 and all(seat["state"] == "AVAILABLE" for seat in seats)


def test_form_login_verifies_credentials_and_reuses_session_for_booking(demo):
    app, _ = demo
    with app.test_client() as client:
        assert client.post("/login", data={"username": "demo_customer"}).status_code == 400
        assert login(client, "demo_customer", "incorrect").status_code == 401
        hold = {"show_id": 1, "seat_ids": [1], "channel": "ONLINE"}
        assert client.post("/api/orders/hold", json=hold).status_code == 401
        assert login(client, "demo_customer").status_code == 302
        assert 'data-channel="ONLINE"' in client.get("/").text
        assert client.post("/api/orders/hold", json={**hold, "channel": "COUNTER"}).status_code == 403
        assert client.post("/api/orders/hold", json=hold).status_code == 201
        with client.session_transaction() as session:
            token = session["form_token"]
        assert client.post("/logout", data={"form_token": token}).status_code == 302
        assert client.post("/api/orders/hold", json=hold).status_code == 401


def test_payment_received_at_599_precedes_expiry_request_at_600(demo, monkeypatch):
    app, database = demo
    buyer, reader = app.test_client(), app.test_client()
    assert login(buyer, "demo_customer").status_code == 302
    base = write_queue.now_ms()
    clock = [base]
    expiry_received, payment_entered, continue_payment = Event(), Event(), Event()

    def mock_clock():
        value = clock[0]
        if value == base + 600_000:
            expiry_received.set()
        return value

    monkeypatch.setattr(write_queue, "now_ms", mock_clock)
    hold = buyer.post("/api/orders/hold", json={"show_id": 1, "seat_ids": [1], "channel": "ONLINE"})
    assert hold.status_code == 201
    assert hold.json["expires_at"] == base + 600_000
    original_pay = TicketService.pay_order

    def paused_pay(self, order_code, transaction_code, payment_result, current=None):
        assert current == base + 599_000
        payment_entered.set()
        assert continue_payment.wait(8)
        return original_pay(self, order_code, transaction_code, payment_result, current)

    monkeypatch.setattr(TicketService, "pay_order", paused_pay)
    with ThreadPoolExecutor(max_workers=2) as workers:
        clock[0] = base + 599_000
        pay = workers.submit(
            buyer.post, f"/api/orders/{hold.json['order_code']}/pay",
            json={"transaction_code": "TEST-599", "payment_result": "SUCCESS"},
        )
        try:
            assert payment_entered.wait(5)
            clock[0] = base + 600_000
            seats = workers.submit(reader.get, "/api/shows/1/seats")
            assert expiry_received.wait(5)
        finally:
            continue_payment.set()
        assert pay.result(timeout=8).json["outcome"] == "APPROVED"
        result = seats.result(timeout=8)
    assert next(seat for seat in result.json["seats"] if seat["seat_id"] == 1)["state"] == "SOLD"
    db = sqlite3.connect(database)
    try:
        assert db.execute("SELECT received_at FROM payment_events").fetchone() == (base + 599_000,)
        assert db.execute("SELECT COUNT(*) FROM tickets").fetchone() == (1,)
    finally:
        db.close()
