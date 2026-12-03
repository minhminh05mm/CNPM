
import os
from secrets import token_hex

from flask import Flask, jsonify, session

from .database import (
    DEFAULT_DATABASE_PATH,
    close_db_connection,
    get_db_connection,
    init_database,
)

from .modules.schedule import schedule_bp
from .modules.ticket_lookup import ticket_lookup_bp
from .modules.catalog import catalog_bp
from .modules.ticket_actions import ticket_actions_bp
from .modules.reports import reports_bp
from .demo import demo_bp
from .write_queue import register_write_queue

from ticket_transaction.app import ticket_bp


def get_current_actor():
    """Resolve the logged-in account from the shared database."""
    actor_id = session.get("actor_id")

    if type(actor_id) is not int or actor_id <= 0:
        return None

    connection = get_db_connection()

    row = connection.execute(
        """
        SELECT id, username, role, is_active
        FROM accounts
        WHERE id = ?
        """,
        (actor_id,)
    ).fetchone()

    return dict(row) if row is not None else None


def create_app(test_config=None):
    """Create the main Flask application."""

    app = Flask(__name__)

    app.config.from_mapping(
        SECRET_KEY=os.environ.get("FLASK_SECRET_KEY") or token_hex(32),
        SESSION_COOKIE_SAMESITE="Lax",
        DATABASE=os.environ.get(
            "CINEMA_DB",
            str(DEFAULT_DATABASE_PATH)
        ),
    )

    if test_config:
        app.config.update(test_config)

    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY chưa được cấu hình.")

    # Initialize the common SQLite database.
    init_database(app.config["DATABASE"])

    # Configure shared database providers.
    app.config.setdefault(
        "SCHEDULE_DB_CONN_PROVIDER",
        get_db_connection
    )

    app.config.setdefault(
        "TICKET_LOOKUP_DB_CONN_PROVIDER",
        get_db_connection
    )

    # Use one consistent actor provider for all modules.
    app.config.setdefault(
        "CURRENT_ACTOR_PROVIDER",
        get_current_actor
    )

    register_write_queue(app)

    app.register_blueprint(schedule_bp)
    app.register_blueprint(ticket_bp)
    app.register_blueprint(ticket_lookup_bp)
    app.register_blueprint(catalog_bp)
    app.register_blueprint(ticket_actions_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(demo_bp)

    # Application-level database cleanup.
    app.teardown_appcontext(close_db_connection)

    @app.get("/health")
    def health():
        return jsonify({
            "status": "ok",
            "application": "Cinema Management System"
        })

    return app
