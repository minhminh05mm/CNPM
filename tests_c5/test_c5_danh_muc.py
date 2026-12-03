"""Nhóm DM – quản trị phim, phòng và sơ đồ ghế (FR-01, FR-02, NFR-08)."""
from __future__ import annotations

from conftest import DAY_MS, MIN_MS


def _audit(env, action):
    conn = env.db()
    try:
        return [tuple(r) for r in conn.execute(
            "SELECT actor_id, entity_code, outcome FROM audit_events WHERE action=? ORDER BY id",
            (action,))]
    finally:
        conn.close()


def test_TC55_admin_creates_updates_and_unlists_film(env):
    admin = env.client("admin")
    before = env.snapshot()
    invalid = [
        {"title": "  ", "duration_min": 100, "is_listed": True},
        {"title": "Phim lỗi", "duration_min": 0, "is_listed": True},
        {"title": "Phim lỗi", "duration_min": 1441, "is_listed": True},
        {"title": "Phim lỗi", "duration_min": 100, "is_listed": 1},
    ]
    for body in invalid:
        resp = admin.post("/api/catalog/films", json=body)
        assert resp.status_code == 400 and resp.get_json()["error"] == "INVALID_INPUT", body
    assert env.snapshot() == before, "rejected film input must not change data"

    created = admin.post("/api/catalog/films",
                         json={"title": "Phim mới C5", "duration_min": 100, "is_listed": True})
    assert created.status_code == 201
    film = created.get_json()["id"]
    show = env.create_show(env.base_start, film_id=film)
    assert show.status_code == 201
    assert show.get_json()["end_at"] - env.base_start == 100 * MIN_MS

    edited = admin.put(f"/api/catalog/films/{film}",
                       json={"title": "Phim mới C5 (bản sửa)", "duration_min": 130, "is_listed": True})
    assert edited.status_code == 200
    films = {f["id"]: f for f in admin.get("/api/catalog").get_json()["films"]}
    assert (films[film]["title"], films[film]["duration_min"]) == ("Phim mới C5 (bản sửa)", 130)
    assert "Phim mới C5 (bản sửa)" in env.client().get("/").get_data(as_text=True)

    unlisted = admin.put(f"/api/catalog/films/{film}",
                         json={"title": "Phim mới C5 (bản sửa)", "duration_min": 130, "is_listed": False})
    assert unlisted.status_code == 200
    blocked = env.create_show(env.base_start + 2 * DAY_MS, film_id=film)
    assert blocked.status_code == 400 and blocked.get_json()["error"] == "INVALID_INPUT"
    assert "Phim mới C5 (bản sửa)" not in env.client().get("/").get_data(as_text=True)
    missing = admin.put("/api/catalog/films/9999",
                        json={"title": "Không có", "duration_min": 90, "is_listed": True})
    assert missing.status_code == 404

    admin_id = env.accounts["admin"]
    assert _audit(env, "CREATE_FILM") == [(admin_id, str(film), "SUCCESS")]
    assert _audit(env, "UPDATE_FILM") == [(admin_id, str(film), "SUCCESS")] * 2


def test_TC56_room_and_seat_layout_snapshot_per_show(env):
    admin = env.client("admin")
    room = admin.post("/api/catalog/rooms", json={"name": "Phòng C5-2", "is_active": True})
    assert room.status_code == 201
    room_id = room.get_json()["id"]
    dup_room = admin.post("/api/catalog/rooms", json={"name": "phòng c5-2", "is_active": True})
    assert dup_room.status_code == 409 and dup_room.get_json()["error"] == "CATALOG_CONFLICT"

    seat = {}
    for label in ("A1", "A2", "A3", "A4"):
        r = admin.post(f"/api/catalog/rooms/{room_id}/seats", json={"label": label, "is_enabled": True})
        assert r.status_code == 201
        seat[label] = r.get_json()["id"]
    dup_seat = admin.post(f"/api/catalog/rooms/{room_id}/seats", json={"label": "a1", "is_enabled": True})
    assert dup_seat.status_code == 409
    no_room = admin.post("/api/catalog/rooms/9999/seats", json={"label": "Z1", "is_enabled": True})
    assert no_room.status_code == 404

    first = env.published_show(env.base_start, room_id=room_id)
    assert env.scalar("SELECT COUNT(*) FROM showtime_seats WHERE show_id=?", first) == 4

    # Layout change after publishing: disable A4, add A5, rename A1.
    assert admin.put(f"/api/catalog/rooms/{room_id}/seats/{seat['A4']}",
                     json={"label": "A4", "is_enabled": False}).status_code == 200
    assert admin.post(f"/api/catalog/rooms/{room_id}/seats",
                      json={"label": "A5", "is_enabled": True}).status_code == 201
    assert admin.put(f"/api/catalog/rooms/{room_id}/seats/{seat['A1']}",
                     json={"label": "A1-VIP", "is_enabled": True}).status_code == 200

    old_map = env.client().get(f"/api/shows/{first}/seats").get_json()["seats"]
    assert sorted(s["seat_label"] for s in old_map) == ["A1", "A2", "A3", "A4"]

    second = env.published_show(env.base_start + DAY_MS, room_id=room_id)
    new_map = env.client().get(f"/api/shows/{second}/seats").get_json()["seats"]
    assert sorted(s["seat_label"] for s in new_map) == ["A1-VIP", "A2", "A3", "A5"]

    assert admin.put(f"/api/catalog/rooms/{room_id}",
                     json={"name": "Phòng C5-2", "is_active": False}).status_code == 200
    inactive = env.create_show(env.base_start + 3 * DAY_MS, room_id=room_id)
    assert inactive.status_code == 400 and inactive.get_json()["error"] == "INVALID_INPUT"

    actions = {a for a, *_ in _audit_actions(env)}
    assert {"CREATE_ROOM", "UPDATE_ROOM", "CREATE_SEAT", "UPDATE_SEAT"} <= actions


def _audit_actions(env):
    conn = env.db()
    try:
        return [tuple(r) for r in conn.execute(
            "SELECT action, actor_id FROM audit_events WHERE entity_type IN ('ROOM','SEAT')")]
    finally:
        conn.close()
