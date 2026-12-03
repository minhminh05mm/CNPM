"""Add the initial administrator to an existing or empty cinema database."""

from contextlib import closing
from getpass import getpass
from os import environ
from sqlite3 import IntegrityError

from werkzeug.security import generate_password_hash

from app.database import DEFAULT_DATABASE_PATH, connect_database, init_database
from app.operations import write_transaction


def main():
    username = input("Tên tài khoản quản trị: ").strip()
    password = getpass("Mật khẩu: ")
    if not 1 <= len(username) <= 64 or not 8 <= len(password) <= 128:
        raise SystemExit("Tên tài khoản tối đa 64 ký tự. Mật khẩu phải có từ 8 đến 128 ký tự.")
    if password != getpass("Nhập lại mật khẩu: "):
        raise SystemExit("Hai mật khẩu khác nhau.")
    password_hash = generate_password_hash(password)
    database = environ.get("CINEMA_DB", str(DEFAULT_DATABASE_PATH))
    init_database(database)
    try:
        with closing(connect_database(database)) as connection, write_transaction(connection):
            if connection.execute("SELECT 1 FROM accounts WHERE role='ADMIN' AND is_active=1").fetchone():
                raise SystemExit("Cơ sở dữ liệu đã có quản trị viên. Dùng màn hình Tài khoản để thêm.")
            connection.execute(
                "INSERT INTO accounts(username,password_hash,role) VALUES (?,?,'ADMIN')",
                (username, password_hash),
            )
    except IntegrityError:
        raise SystemExit("Tên tài khoản đã tồn tại.") from None
    print("Đã tạo tài khoản quản trị.")


if __name__ == "__main__":
    main()
