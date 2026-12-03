"""Administration of the catalog, room layout and active accounts."""

from sqlite3 import IntegrityError

from flask import Blueprint, g, jsonify
from werkzeug.security import generate_password_hash

from app.database import get_db_connection
from app.operations import api_error, audit, flag, json_body, positive_id, required_text, require_actor, write_transaction
from ticket_transaction.ticket_service import TicketError


catalog_bp = Blueprint("catalog", __name__, url_prefix="/api/catalog")
catalog_bp.register_error_handler(TicketError, api_error)

ACCOUNT_ROLES = ("ADMIN", "SCHEDULER", "MANAGER", "CASHIER", "CUSTOMER")


@catalog_bp.errorhandler(IntegrityError)
def catalog_conflict(_error):
    return jsonify(error="CATALOG_CONFLICT", message="Tên phòng, mã ghế hoặc tên tài khoản đã được sử dụng."), 409


@catalog_bp.get("")
def catalog():
    require_actor("ADMIN")
    connection = get_db_connection()
    queries = {
        "films": "SELECT id, title, duration_min, is_listed FROM films ORDER BY title, id",
        "rooms": "SELECT id, name, is_active FROM rooms ORDER BY name, id",
        "seats": "SELECT id, room_id, label, is_enabled FROM seats ORDER BY room_id, label",
        "accounts": "SELECT id, username, role, is_active FROM accounts ORDER BY username",
    }
    return jsonify({key: [dict(row) for row in connection.execute(sql)] for key, sql in queries.items()})


def finish_edit(connection, actor, entity, entity_id, create):
    action = f"{'CREATE' if create else 'UPDATE'}_{entity}"
    audit(connection, g.write_received_at, actor["id"], action, entity, entity_id, "SUCCESS")
    return jsonify(id=entity_id), 201 if create else 200


def updated(cursor):
    if not cursor.rowcount:
        raise TicketError("NOT_FOUND", "Không tìm thấy bản ghi cần sửa.", 404)


@catalog_bp.post("/films")
@catalog_bp.put("/films/<int:film_id>")
def save_film(film_id=None):
    actor = require_actor("ADMIN")
    body = json_body()
    title = required_text(body.get("title"), "Tên phim")
    duration = positive_id(body.get("duration_min"), "Thời lượng")
    if duration > 1440:
        raise TicketError("INVALID_INPUT", "Thời lượng phim tối đa 1.440 phút.")
    listed = flag(body.get("is_listed"), "Trạng thái niêm yết")
    connection = get_db_connection()
    with write_transaction(connection):
        if film_id is None:
            film_id = connection.execute(
                "INSERT INTO films(title, duration_min, is_listed) VALUES (?, ?, ?)",
                (title, duration, listed),
            ).lastrowid
            return finish_edit(connection, actor, "FILM", film_id, True)
        updated(connection.execute(
            "UPDATE films SET title=?, duration_min=?, is_listed=? WHERE id=?",
            (title, duration, listed, positive_id(film_id, "Mã phim")),
        ))
        return finish_edit(connection, actor, "FILM", film_id, False)


@catalog_bp.post("/rooms")
@catalog_bp.put("/rooms/<int:room_id>")
def save_room(room_id=None):
    actor = require_actor("ADMIN")
    body = json_body()
    name = required_text(body.get("name"), "Tên phòng", 100)
    active = flag(body.get("is_active"), "Trạng thái phòng")
    connection = get_db_connection()
    with write_transaction(connection):
        if room_id is None:
            room_id = connection.execute(
                "INSERT INTO rooms(name,is_active) VALUES (?,?)", (name, active)
            ).lastrowid
            return finish_edit(connection, actor, "ROOM", room_id, True)
        updated(connection.execute(
            "UPDATE rooms SET name=?, is_active=? WHERE id=?",
            (name, active, positive_id(room_id, "Mã phòng")),
        ))
        return finish_edit(connection, actor, "ROOM", room_id, False)


@catalog_bp.post("/rooms/<int:room_id>/seats")
@catalog_bp.put("/rooms/<int:room_id>/seats/<int:seat_id>")
def save_seat(room_id, seat_id=None):
    actor = require_actor("ADMIN")
    body = json_body()
    label = required_text(body.get("label"), "Mã ghế", 16)
    enabled = flag(body.get("is_enabled"), "Trạng thái ghế")
    connection = get_db_connection()
    with write_transaction(connection):
        if not connection.execute("SELECT id FROM rooms WHERE id=?", (positive_id(room_id, "Mã phòng"),)).fetchone():
            raise TicketError("NOT_FOUND", "Không tìm thấy phòng chiếu.", 404)
        if seat_id is None:
            seat_id = connection.execute(
                "INSERT INTO seats(room_id,label,is_enabled) VALUES (?,?,?)", (room_id, label, enabled)
            ).lastrowid
            return finish_edit(connection, actor, "SEAT", seat_id, True)
        updated(connection.execute(
            "UPDATE seats SET label=?, is_enabled=? WHERE room_id=? AND id=?",
            (label, enabled, room_id, positive_id(seat_id, "Mã ghế")),
        ))
        return finish_edit(connection, actor, "SEAT", seat_id, False)


@catalog_bp.post("/accounts")
@catalog_bp.put("/accounts/<int:account_id>")
def save_account(account_id=None):
    actor = require_actor("ADMIN")
    body = json_body()
    username = required_text(body.get("username"), "Tên tài khoản", 64)
    role = body.get("role")
    if role not in ACCOUNT_ROLES:
        raise TicketError("INVALID_INPUT", "Vai trò tài khoản không hợp lệ.")
    active = flag(body.get("is_active"), "Trạng thái tài khoản")
    password = body.get("password", "")
    if not isinstance(password, str) or (password or account_id is None) and not 8 <= len(password) <= 128:
        raise TicketError("INVALID_INPUT", "Mật khẩu phải có từ 8 đến 128 ký tự.")
    password_hash = generate_password_hash(password) if password else None
    connection = get_db_connection()
    with write_transaction(connection):
        if account_id is None:
            account_id = connection.execute(
                "INSERT INTO accounts(username, password_hash, role, is_active) VALUES (?,?,?,?)",
                (username, password_hash, role, active),
            ).lastrowid
            return finish_edit(connection, actor, "ACCOUNT", account_id, True)
        positive_id(account_id, "Mã tài khoản")
        if role != "ADMIN" or not active:
            last_admin = connection.execute(
                "SELECT id FROM accounts WHERE role='ADMIN' AND is_active=1 ORDER BY id LIMIT 2"
            ).fetchall()
            if len(last_admin) == 1 and last_admin[0]["id"] == account_id:
                raise TicketError("LAST_ADMIN", "Cần giữ ít nhất một quản trị viên đang hoạt động.", 409)
        updated(connection.execute(
            """UPDATE accounts SET username=?, password_hash=COALESCE(?,password_hash), role=?, is_active=?
               WHERE id=?""",
            (username, password_hash, role, active, account_id),
        ))
        return finish_edit(connection, actor, "ACCOUNT", account_id, False)
