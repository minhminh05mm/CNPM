from contextlib import closing
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from app import create_app, write_queue
from app.demo_films import SHOWCASE_FILMS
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


def test_showcase_dates_and_room_layout_use_published_showtimes(tmp_path):
    database = tmp_path / "showcase.db"
    seed_demo_data(database, showcase=True)
    app = create_app({"TESTING": True, "DATABASE": str(database)})
    with app.test_client() as client:
        home = client.get("/").text
        assert home.count('class="film-card"') == 20
        assert "Zootopia 2" in home and "108 phút" in home
        assert home.count("Khởi chiếu tại rạp") == 20
        assert home.count("Suất cuối đã công bố") == 20
        assert "Khởi chiếu tham chiếu" not in home and "26/11/2025" not in home
        showtimes = client.get("/api/lookup/showtimes").json["showtimes"]
        assert len(showtimes) == 40
        large_room = next(show for show in showtimes if show["room_name"] == "Phòng Chiếu 01")
        seats = client.get(f"/api/shows/{large_room['show_id']}/seats").json["seats"]
        assert len(seats) == 120
        assert {"A1", "A12", "J12"} <= {seat["seat_label"] for seat in seats}

    with closing(sqlite3.connect(database)) as conn:
        films = dict(conn.execute("SELECT title, duration_min FROM films"))
        assert films == {film.title: film.duration_min for film in SHOWCASE_FILMS}
        ranges = conn.execute("""
            SELECT MIN(start_at), MAX(start_at), COUNT(*)
            FROM showtimes WHERE state='PUBLISHED' GROUP BY film_id
        """).fetchall()
        assert len(ranges) == 20
        assert all(last - first >= 86_400_000 and count == 2 for first, last, count in ranges)
        assert len({(first // 86_400_000, last // 86_400_000) for first, last, _count in ranges}) > 1
        assert not conn.execute("""
            SELECT a.id FROM showtimes a
            JOIN showtimes b ON a.room_id=b.room_id AND a.start_at < b.start_at
            WHERE b.start_at < a.end_at + 900_000
        """).fetchall()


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
