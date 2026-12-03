import argparse
from collections import Counter
from datetime import datetime, time, timedelta
import os
from pathlib import Path
from time import time_ns

from werkzeug.security import generate_password_hash

from app.database import DEFAULT_DATABASE_PATH, connect_database, init_database
from app.demo_films import SHOWCASE_FILMS, VIETNAM_TIME


DATABASE_PATH = Path(os.environ.get("CINEMA_DB", str(DEFAULT_DATABASE_PATH)))
TABLES_TO_CHECK = (
    "accounts", "films", "rooms", "seats", "showtimes", "showtime_seats", "booking_orders",
    "order_items", "seat_holds", "payment_events", "tickets", "ticket_actions", "audit_events",
)


def insert_room(connection, name, row_labels, seats_per_row):
    room_id = connection.execute("INSERT INTO rooms(name) VALUES (?)", (name,)).lastrowid
    connection.executemany(
        "INSERT INTO seats(room_id, label) VALUES (?, ?)",
        [(room_id, f"{row}{number}") for row in row_labels for number in range(1, seats_per_row + 1)],
    )
    return room_id, name


def insert_showtime(connection, film, room, starts_at, published_at, price):
    film_id, title, duration = film
    room_id, room_name = room
    show = connection.execute(
        """INSERT INTO showtimes
           (film_id, room_id, start_at, end_at, state, film_title, room_name, price_vnd, published_at)
           VALUES (?, ?, ?, ?, 'PUBLISHED', ?, ?, ?, ?)""",
        (film_id, room_id, starts_at, starts_at + duration * 60_000, title, room_name, price, published_at),
    )
    connection.execute(
        """INSERT INTO showtime_seats(show_id, seat_id, room_id, seat_label)
           SELECT ?, id, room_id, label FROM seats WHERE room_id=? AND is_enabled=1""",
        (show.lastrowid, room_id),
    )


def seed_minimal_schedule(connection, published_at):
    connection.executemany(
        "INSERT INTO films(title, duration_min, is_listed) VALUES (?, ?, ?)",
        [("Phim Demo Tích Hợp", 120, 1), ("Phim Demo Ngừng Chiếu", 100, 0)],
    )
    film = connection.execute("SELECT id, title, duration_min FROM films WHERE is_listed=1").fetchone()
    room = insert_room(connection, "Phòng Chiếu 01", "A", 10)
    for hours, price in ((1, 90_000), (4, 110_000)):
        insert_showtime(connection, film, room, published_at + hours * 3_600_000, published_at, price)


def seed_showcase_schedule(connection, published_at):
    rooms = [
        insert_room(connection, "Phòng Chiếu 01", "ABCDEFGHIJ", 12),
        insert_room(connection, "Phòng Chiếu 02", "ABCDEFGH", 10),
        insert_room(connection, "Phòng Chiếu 03", "ABCDEF", 10),
    ]
    tomorrow = datetime.fromtimestamp(published_at / 1000, VIETNAM_TIME).date() + timedelta(days=1)
    daily_slots = Counter()
    for index, record in enumerate(SHOWCASE_FILMS):
        title, minutes = record.title, record.duration_min
        film_id = connection.execute(
            "INSERT INTO films(title, duration_min) VALUES (?, ?)", (title, minutes),
        ).lastrowid
        first_day = max(tomorrow + timedelta(days=index // 5), record.premiere)
        last_day = first_day + timedelta(days=2 + index % 5)
        for day in (first_day, last_day):
            slot = daily_slots[day]
            daily_slots[day] += 1
            time_slot, room_slot = divmod(slot, len(rooms))
            hour = 10 + 4 * time_slot
            starts_at = int(datetime.combine(day, time(hour), VIETNAM_TIME).timestamp() * 1000)
            insert_showtime(connection, (film_id, title, minutes), rooms[room_slot], starts_at,
                            published_at, 90_000 if day == first_day else 110_000)


def seed_demo_data(database_path=DATABASE_PATH, *, showcase=False):
    database_path = Path(database_path)
    init_database(database_path)
    connection = connect_database(database_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in TABLES_TO_CHECK}
        if any(existing.values()):
            raise RuntimeError(f"Database đã có dữ liệu nghiệp vụ. Chọn tệp CINEMA_DB mới: {database_path}")

        password_hash = generate_password_hash(os.environ.get("CINEMA_DEMO_PASSWORD") or "PSE104-demo-local")
        connection.executemany(
            "INSERT INTO accounts(username, password_hash, role) VALUES (?, ?, ?)",
            [(f"demo_{role.lower()}", password_hash, role)
             for role in ("SCHEDULER", "MANAGER", "CASHIER", "CUSTOMER", "ADMIN")],
        )
        published_at = time_ns() // 1_000_000
        if showcase:
            seed_showcase_schedule(connection, published_at)
        else:
            seed_minimal_schedule(connection, published_at)
        connection.commit()

        print(f"Database: {database_path.resolve()}")
        for table in ("accounts", "films", "rooms", "seats", "showtimes"):
            print(table, connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Nạp cơ sở dữ liệu mẫu của rạp chiếu phim.")
    parser.add_argument("--minimal", action="store_true", help="Dùng hai suất cố định cho thử nghiệm nhỏ.")
    seed_demo_data(showcase=not parser.parse_args().minimal)
