
import os
from pathlib import Path
from time import time_ns

from werkzeug.security import generate_password_hash

from app.database import connect_database, init_database


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATABASE_PATH = Path(
    os.environ.get(
        "CINEMA_DB",
        str(PROJECT_ROOT / "data" / "cinema.db")
    )
)

# Chỉ cho phép nạp dữ liệu khi database hoàn toàn trống.
TABLES_TO_CHECK = [
    "accounts",
    "films",
    "rooms",
    "seats",
    "showtimes",
    "showtime_seats",
    "booking_orders",
    "order_items",
    "seat_holds",
    "payment_events",
    "tickets",
    "ticket_actions",
    "audit_events",
]


def seed_demo_data(database_path=DATABASE_PATH):
    database_path = Path(database_path)
    init_database(database_path)

    connection = connect_database(database_path)

    try:
        connection.execute("BEGIN IMMEDIATE")

        # Kiểm tra toàn bộ dữ liệu nghiệp vụ trước khi nạp.
        existing_data = {}

        for table in TABLES_TO_CHECK:
            count = connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            if count > 0:
                existing_data[table] = count

        if existing_data:
            raise RuntimeError(
                "Database không trống. "
                "Không thực hiện nạp dữ liệu để tránh ghi đè: "
                f"{existing_data}"
            )

        # 1. Tạo tài khoản demo.
        demo_password = os.environ.get("CINEMA_DEMO_PASSWORD") or "PSE104-demo-local"
        password_hash = generate_password_hash(demo_password)
        accounts = [
            (f"demo_{role.lower()}", password_hash, role, 1)
            for role in ("SCHEDULER", "MANAGER", "CASHIER", "CUSTOMER", "ADMIN")
        ]

        connection.executemany(
            """
            INSERT INTO accounts
                (username, password_hash, role, is_active)
            VALUES (?, ?, ?, ?)
            """,
            accounts
        )

        # 2. Tạo danh mục phim.
        films = [
            ("Phim Demo Tích Hợp", 120, 1),
            ("Phim Demo Ngừng Chiếu", 100, 0)
        ]

        connection.executemany(
            """
            INSERT INTO films
                (title, duration_min, is_listed)
            VALUES (?, ?, ?)
            """,
            films
        )

        # 3. Tạo phòng chiếu.
        connection.execute(
            """
            INSERT INTO rooms (name, is_active)
            VALUES (?, ?)
            """,
            ("Phòng Chiếu 01", 1)
        )

        room_id = connection.execute(
            "SELECT id FROM rooms WHERE name = ?",
            ("Phòng Chiếu 01",)
        ).fetchone()[0]

        # 4. Tạo 10 ghế cho phòng.
        seats = [
            (room_id, f"A{i}", 1)
            for i in range(1, 11)
        ]

        connection.executemany(
            """
            INSERT INTO seats (room_id, label, is_enabled)
            VALUES (?, ?, ?)
            """,
            seats
        )

        # Hai suất mẫu nằm cách nhau hơn khoảng đệm 15 phút.
        film = connection.execute(
            "SELECT id, title, duration_min FROM films WHERE is_listed = 1"
        ).fetchone()
        published_at = time_ns() // 1_000_000
        for hours_until_show, price_vnd in ((1, 90_000), (4, 110_000)):
            start_at = published_at + hours_until_show * 3_600_000
            show = connection.execute(
                """INSERT INTO showtimes
                   (film_id, room_id, start_at, end_at, state, film_title, room_name,
                    price_vnd, published_at)
                   VALUES (?, ?, ?, ?, 'PUBLISHED', ?, ?, ?, ?)""",
                (
                    film["id"], room_id, start_at,
                    start_at + film["duration_min"] * 60_000,
                    film["title"], "Phòng Chiếu 01", price_vnd, published_at,
                ),
            )
            connection.execute(
                """INSERT INTO showtime_seats (show_id, seat_id, room_id, seat_label)
                   SELECT ?, id, room_id, label FROM seats WHERE room_id = ? AND is_enabled = 1""",
                (show.lastrowid, room_id),
            )

        # Hoàn tất toàn bộ dữ liệu trong một transaction.
        connection.execute("COMMIT")

        print("=" * 50)
        print("NAP DU LIEU DEMO THANH CONG")
        print("=" * 50)

        print(f"Database: {database_path.resolve()}")

        print("\nTai khoan:")
        for row in connection.execute(
            "SELECT id, username, role FROM accounts ORDER BY id"
        ):
            print(dict(row))

        print("\nPhim:")
        for row in connection.execute(
            "SELECT id, title, is_listed FROM films ORDER BY id"
        ):
            print(dict(row))

        print("\nPhong chieu:")
        print(
            f"Room ID: {room_id}"
        )

        print(
            "So ghe:",
            connection.execute(
                "SELECT COUNT(*) FROM seats"
            ).fetchone()[0]
        )

        print("\nLuu y:")
        print("- Da tao 2 suat chieu mau da cong bo.")
        print("- Chua tao don dat ve.")
        print("- Chua phat hanh ve.")

        print("=" * 50)

    except Exception:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    seed_demo_data()
