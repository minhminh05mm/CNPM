"""Shared fixtures for the Chapter 5.2 test suite (PSE.G104).

The suite only calls the public HTTP API of the integrated Flask app at the
commit recorded in Phien_ban_demo.md. Business time for ticket requests comes
from app.write_queue.now_ms, so tests control it through the ``clock`` fixture.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app import create_app, write_queue  # noqa: E402
from app.database import connect_database, init_database  # noqa: E402

FILM_MINUTES = 120
PRICE_VND = 90_000
DAY_MS = 86_400_000
MIN_MS = 60_000

ROLES = {
    "admin": "ADMIN",
    "scheduler": "SCHEDULER",
    "manager": "MANAGER",
    "cashier": "CASHIER",
    "cashier2": "CASHIER",
    "customer": "CUSTOMER",
    "customer2": "CUSTOMER",
}


@dataclass
class Env:
    app: object
    db_path: Path
    accounts: dict
    film_id: int
    room_id: int
    seat_ids: list
    clock: "Clock"
    shows: list = field(default_factory=list)

    def client(self, who: str | None = None):
        client = self.app.test_client()
        if who is not None:
            login_as(client, self.accounts[who])
        return client

    def db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def scalar(self, sql: str, *params):
        conn = self.db()
        try:
            return conn.execute(sql, params).fetchone()[0]
        finally:
            conn.close()

    def snapshot(self) -> dict:
        """Row counts and ticket/order state used to prove 'no data change'."""
        conn = self.db()
        try:
            out = {}
            for table in ("showtimes", "booking_orders", "seat_holds", "tickets",
                          "payment_events", "audit_events", "ticket_actions", "films",
                          "rooms", "seats", "accounts"):
                out[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            out["show_rows"] = [tuple(r) for r in conn.execute(
                "SELECT id,state,revision,start_at FROM showtimes ORDER BY id")]
            out["ticket_rows"] = [tuple(r) for r in conn.execute(
                "SELECT code,status,reprint_count FROM tickets ORDER BY id")]
            out["catalog_rows"] = [tuple(r) for r in conn.execute(
                "SELECT 'F', id, title, duration_min, is_listed FROM films UNION ALL "
                "SELECT 'R', id, name, is_active, NULL FROM rooms UNION ALL "
                "SELECT 'S', id, label, is_enabled, room_id FROM seats UNION ALL "
                "SELECT 'A', id, username, is_active, role FROM accounts ORDER BY 1, 2")]
            return out
        finally:
            conn.close()

    # ---- schedule helpers -------------------------------------------------
    def create_show(self, start_at: int, room_id: int | None = None,
                    film_id: int | None = None, who: str = "scheduler",
                    price_vnd: int = PRICE_VND):
        return self.client(who).post("/api/showtimes", json={
            "film_id": film_id or self.film_id,
            "room_id": room_id or self.room_id,
            "start_at": start_at,
            "price_vnd": price_vnd,
        })

    def publish(self, show_id: int, revision: int, who: str = "scheduler"):
        return self.client(who).post(f"/api/showtimes/{show_id}/publish",
                                     json={"revision": revision})

    def published_show(self, start_at: int | None = None, **kw) -> int:
        start = start_at or self.base_start + len(self.shows) * DAY_MS
        created = self.create_show(start, **kw)
        assert created.status_code == 201, created.get_json()
        body = created.get_json()
        pub = self.publish(body["show_id"], body["revision"])
        assert pub.status_code == 200, pub.get_json()
        self.shows.append(body["show_id"])
        return body["show_id"]

    base_start: int = 0

    # ---- ticket helpers ---------------------------------------------------
    def hold(self, who: str, show_id: int, seats: list, channel: str = "ONLINE"):
        return self.client(who).post("/api/orders/hold", json={
            "show_id": show_id, "seat_ids": seats, "channel": channel})

    def pay(self, who: str, order_code: str, txn: str, result: str = "SUCCESS", **extra):
        return self.client(who).post(f"/api/orders/{order_code}/pay", json={
            "transaction_code": txn, "payment_result": result, **extra})

    def buy(self, who: str, show_id: int, seats: list, txn: str, channel: str = "ONLINE") -> list:
        order = self.hold(who, show_id, seats, channel)
        assert order.status_code == 201, order.get_json()
        body = self.pay(who, order.get_json()["order_code"], txn).get_json()
        assert body["outcome"] == "APPROVED", body
        return body["tickets"]

    def ticket_action(self, who: str, kind: str, ticket_code: str, request_code: str,
                      reason: str = "Khách đổi kế hoạch", **target):
        return self.client(who).post("/api/ticket-actions", json={
            "kind": kind, "ticket_code": ticket_code, "request_code": request_code,
            "reason": reason, **target})

    def seat_states(self, show_id: int, who: str | None = None) -> dict:
        resp = self.client(who).get(f"/api/shows/{show_id}/seats")
        assert resp.status_code == 200
        return {s["seat_id"]: s["state"] for s in resp.get_json()["seats"]}


class Clock:
    """Controls the receive timestamp that write_queue stamps on each request."""

    def __init__(self):
        self.value = None

    def __call__(self):
        return self.value if self.value is not None else time.time_ns() // 1_000_000

    def set(self, ms: int):
        self.value = ms

    def release(self):
        self.value = None


def login_as(client, actor_id: int):
    with client.session_transaction() as session:
        session.clear()
        session["actor_id"] = actor_id


def build_db(db_path: Path, seat_count: int = 10) -> dict:
    init_database(db_path)
    conn = connect_database(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        accounts = {}
        for username, role in ROLES.items():
            cur = conn.execute(
                "INSERT INTO accounts(username,password_hash,role,is_active) VALUES(?,?,?,1)",
                (username, "not-used", role))
            accounts[username] = cur.lastrowid
        for username, role in (("inactive_cashier", "CASHIER"), ("inactive_admin", "ADMIN"),
                               ("inactive_manager", "MANAGER")):
            accounts[username] = conn.execute(
                "INSERT INTO accounts(username,password_hash,role,is_active) VALUES(?,?,?,0)",
                (username, "not-used", role)).lastrowid
        film_id = conn.execute(
            "INSERT INTO films(title,duration_min,is_listed) VALUES(?,?,1)",
            ("Phim kiểm thử C5", FILM_MINUTES)).lastrowid
        room_id = conn.execute(
            "INSERT INTO rooms(name,is_active) VALUES(?,1)", ("Phòng C5",)).lastrowid
        seat_ids = []
        for i in range(1, seat_count + 1):
            row, num = divmod(i - 1, 12)
            label = f"{chr(65 + row)}{num + 1}"
            seat_ids.append(conn.execute(
                "INSERT INTO seats(room_id,label,is_enabled) VALUES(?,?,1)",
                (room_id, label)).lastrowid)
        conn.execute("COMMIT")
    finally:
        conn.close()
    return dict(accounts=accounts, film_id=film_id, room_id=room_id, seat_ids=seat_ids)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(write_queue, "now_ms", c)
    return c


INVARIANT_SQL = {
    # Độ đo 1 (mục 2.3): bản ghi lịch còn hiệu lực vi phạm 15 phút đệm hoặc trùng phòng.
    "schedule_violations": """
        SELECT COUNT(*) FROM showtimes a JOIN showtimes b
          ON a.room_id = b.room_id AND a.id < b.id
         WHERE a.state <> 'CANCELLED' AND b.state <> 'CANCELLED'
           AND a.start_at < b.end_at + 900000 AND b.start_at < a.end_at + 900000""",
    "schedule_records": "SELECT COUNT(*) FROM showtimes",
    # Độ đo 2 (mục 2.3): cặp suất–ghế có hơn một vé hợp lệ.
    "double_sold_pairs": """
        SELECT COUNT(*) FROM (SELECT show_id, seat_id FROM tickets WHERE status = 'VALID'
                              GROUP BY show_id, seat_id HAVING COUNT(*) > 1)""",
    "valid_tickets": "SELECT COUNT(*) FROM tickets WHERE status = 'VALID'",
}


@pytest.fixture
def env(request, tmp_path, clock):
    db_path = tmp_path / "c5.db"
    data = build_db(db_path)
    app = create_app({"TESTING": True, "DATABASE": str(db_path),
                      "SECRET_KEY": "c5-test-secret"})
    e = Env(app=app, db_path=db_path, clock=clock, **data)
    # Start the first show tomorrow (rounded to the minute) to stay in the future.
    now = time.time_ns() // 1_000_000
    e.base_start = (now // MIN_MS) * MIN_MS + DAY_MS
    yield e
    # After every case: record and enforce the two data invariants of section 2.3.
    counts = {name: e.scalar(sql) for name, sql in INVARIANT_SQL.items()}
    log = os.environ.get("C5_INVARIANTS")
    if log:
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"test": request.node.nodeid, **counts}) + "\n")
    assert counts["schedule_violations"] == 0, counts
    assert counts["double_sold_pairs"] == 0, counts
