from datetime import datetime
from hmac import compare_digest
from secrets import token_urlsafe

from flask import Blueprint, abort, current_app, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from .database import get_db_connection
from .demo_films import SHOWCASE_FILMS, VIETNAM_TIME


demo_bp = Blueprint("demo", __name__)
FILM_REFERENCES = {(film.title, film.duration_min): film for film in SHOWCASE_FILMS}


def show_date(timestamp):
    return datetime.fromtimestamp(timestamp / 1000, VIETNAM_TIME).strftime("%d/%m/%Y")


def form_token():
    token = session.get("form_token")
    if not token:
        token = token_urlsafe(32)
        session["form_token"] = token
    return token


def verify_form():
    expected = session.get("form_token")
    supplied = request.form.get("form_token", "")
    if not expected or not compare_digest(expected.encode(), supplied.encode()):
        abort(400)


@demo_bp.get("/")
def home():
    actor = current_app.config["CURRENT_ACTOR_PROVIDER"]()
    if actor and not actor["is_active"]:
        actor = None
    role = actor["role"] if actor else ""
    database = get_db_connection()
    films = []
    for row in database.execute(
        """SELECT f.id, f.title, f.duration_min, MIN(s.start_at) AS first_show,
                  MAX(s.start_at) AS last_show
           FROM films f
           LEFT JOIN showtimes s ON s.film_id = f.id AND s.state = 'PUBLISHED'
           WHERE f.is_listed = 1
           GROUP BY f.id
           ORDER BY first_show IS NULL, first_show, f.title"""
    ):
        film = dict(row)
        reference = FILM_REFERENCES.get((film["title"], film["duration_min"]))
        if reference:
            film["premiere"] = reference.premiere.strftime("%d/%m/%Y")
            film["source"] = reference.source
        if film["first_show"] is not None:
            film["first_date"] = show_date(film["first_show"])
            film["last_date"] = show_date(film["last_show"])
        films.append(film)
    rooms = []
    managed = []
    if role == "SCHEDULER":
        rooms = database.execute(
            "SELECT id, name FROM rooms WHERE is_active = 1 ORDER BY name"
        ).fetchall()
    if role in ("SCHEDULER", "MANAGER"):
        states = ("DRAFT", "PUBLISHED") if role == "SCHEDULER" else ("PUBLISHED", "PUBLISHED")
        managed = [
            dict(row)
            for row in database.execute(
                """SELECT id AS show_id, film_id, room_id, film_title, room_name,
                          start_at, price_vnd, state, revision
                   FROM showtimes WHERE state IN (?, ?) ORDER BY start_at, id""",
                states,
            )
        ]
    return render_template(
        "demo.html", actor=actor, role=role, films=films, rooms=rooms,
        managed=managed, form_token=form_token() if actor else "",
    )


@demo_bp.get("/catalog", defaults={"page": "catalog"})
@demo_bp.get("/changes", defaults={"page": "changes"})
@demo_bp.get("/reports", defaults={"page": "reports"})
def operations(page):
    permissions = {
        "catalog": ("ADMIN",),
        "changes": ("CUSTOMER", "MANAGER"),
        "reports": ("MANAGER",),
    }
    actor = current_app.config["CURRENT_ACTOR_PROVIDER"]()
    if not actor:
        return redirect(url_for("demo.login"))
    if not actor["is_active"] or actor["role"] not in permissions[page]:
        abort(403)
    return render_template(f"{page}.html", actor=actor, form_token=form_token())


@demo_bp.route("/login", methods=("GET", "POST"))
def login():
    if request.method == "POST":
        verify_form()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        row = get_db_connection().execute(
            "SELECT id, password_hash FROM accounts WHERE username = ? AND is_active = 1",
            (username,),
        ).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            session.clear()
            session["actor_id"] = row["id"]
            return redirect(url_for("demo.home"))
        return render_template(
            "login.html", form_token=form_token(), error="Tên tài khoản hoặc mật khẩu không đúng."
        ), 401
    return render_template("login.html", form_token=form_token(), error=None)


@demo_bp.post("/logout")
def logout():
    verify_form()
    session.clear()
    return redirect(url_for("demo.home"))
