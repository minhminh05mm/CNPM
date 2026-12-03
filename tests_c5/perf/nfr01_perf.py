"""NFR-01 measurement script for Chapter 5.2 (PSE.G104).

Starts the integrated app under Waitress in a child process (pinned to 2 logical
CPUs), seeds a 120-seat room, then measures over HTTP on localhost:

  A. schedule lookup latency  (GET /api/lookup/showtimes)        target: >=95% <= 3 s
  B. seat-map latency         (GET /api/shows/{id}/seats)          target: >=95% <= 3 s
  C. seat-state sync delay    20 sessions (5 counter, 15 online) poll the seat map every
                              750 ms like app/static/cinema.js; one session holds or buys
                              a seat; delay = first poll that sees the new state minus the
                              moment the write request was sent.        target: < 2 s
  D. counter API time         seat map -> hold -> pay -> lookup -> print command, API only
                              (supporting data, NOT the 20-transaction UAT of NFR-01).

Usage (repo root):  python tests_c5/perf/nfr01_perf.py --out tests_c5/results
Requires: requests, psutil (test-only dependencies).
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil
import requests

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from app.database import connect_database, init_database  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

PASSWORD = "perf-only-password"
SEATS = 120
POLL_S = 0.75


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def seed(db: Path):
    init_database(db)
    conn = connect_database(db)
    pw = generate_password_hash(PASSWORD)
    users = [("sched", "SCHEDULER")] + [(f"cashier{i}", "CASHIER") for i in range(1, 6)] + \
            [(f"customer{i}", "CUSTOMER") for i in range(1, 16)]
    conn.execute("BEGIN IMMEDIATE")
    for name, role in users:
        conn.execute("INSERT INTO accounts(username,password_hash,role,is_active) VALUES(?,?,?,1)",
                     (name, pw, role))
    film = conn.execute("INSERT INTO films(title,duration_min,is_listed) VALUES('Phim đo tải',120,1)").lastrowid
    room = conn.execute("INSERT INTO rooms(name,is_active) VALUES('Phòng 120 ghế',1)").lastrowid
    for i in range(SEATS):
        row, num = divmod(i, 12)
        conn.execute("INSERT INTO seats(room_id,label,is_enabled) VALUES(?,?,1)",
                     (room, f"{chr(65 + row)}{num + 1}"))
    conn.execute("COMMIT")
    conn.close()
    return film, room, users


def login(base, username):
    s = requests.Session()
    page = s.get(f"{base}/login", timeout=10)
    token = re.search(r'name="form_token" value="([^"]+)"', page.text).group(1)
    r = s.post(f"{base}/login", data={"form_token": token, "username": username,
                                       "password": PASSWORD}, allow_redirects=False, timeout=10)
    assert r.status_code == 302, (username, r.status_code)
    return s


def pct(values, p):
    values = sorted(values)
    k = max(0, min(len(values) - 1, int(round(p / 100 * len(values) + 0.5)) - 1))
    return values[k]


def summarize(samples, limit):
    return {
        "n": len(samples), "min_ms": round(min(samples) * 1000, 1),
        "mean_ms": round(statistics.mean(samples) * 1000, 1),
        "p50_ms": round(pct(samples, 50) * 1000, 1), "p95_ms": round(pct(samples, 95) * 1000, 1),
        "max_ms": round(max(samples) * 1000, 1),
        "within_limit_pct": round(100 * sum(1 for v in samples if v <= limit) / len(samples), 2),
        "limit_s": limit,
    }


def load_test(sessions, url, total):
    lat, errors, lock = [], [], threading.Lock()
    per = total // len(sessions)

    def worker(s):
        for _ in range(per):
            t = time.perf_counter()
            r = s.get(url, timeout=30)
            d = time.perf_counter() - t
            with lock:
                (lat if r.status_code == 200 else errors).append(d)

    with ThreadPoolExecutor(len(sessions)) as pool:
        list(pool.map(worker, sessions))
    return lat, errors


def sync_test(base, show, sessions, channels, trials):
    """sessions: 20 logged-in sessions; each also acts as poller."""
    stop = threading.Event()
    seen = {}  # (seat, state) -> {idx: perf_counter}
    lock = threading.Lock()
    watch = {}

    def poller(idx, s):
        next_t = time.perf_counter()
        while not stop.is_set():
            r = s.get(f"{base}/api/shows/{show}/seats", timeout=30)
            now = time.perf_counter()
            states = {x["seat_id"]: x["state"] for x in r.json()["seats"]}
            with lock:
                for key in list(watch):
                    seat, state = key
                    if states.get(seat) == state and idx not in seen[key]:
                        seen[key][idx] = now
            next_t += POLL_S
            time.sleep(max(0, next_t - time.perf_counter()))

    threads = [threading.Thread(target=poller, args=(i, s), daemon=True)
               for i, s in enumerate(sessions)]
    for t in threads:
        t.start()
    time.sleep(2)
    delays, kinds = [], []
    seat_ids = [x["seat_id"] for x in sessions[0].get(f"{base}/api/shows/{show}/seats").json()["seats"]]
    for trial in range(trials):
        actor = trial % len(sessions)
        s, channel = sessions[actor], channels[actor]
        seat = seat_ids[trial]
        key = (seat, "HELD")
        with lock:
            watch[key], seen[key] = True, {}
        t0 = time.perf_counter()
        hold = s.post(f"{base}/api/orders/hold", json={"show_id": show, "seat_ids": [seat],
                                                         "channel": channel}, timeout=30)
        assert hold.status_code == 201, hold.text
        sold = trial % 2 == 1
        if sold:  # odd trials: wait for HELD, then measure SOLD propagation
            _wait_all(seen, key, actor, len(sessions), lock)
            key2 = (seat, "SOLD")
            with lock:
                watch[key2], seen[key2] = True, {}
            t0 = time.perf_counter()
            pay = s.post(f"{base}/api/orders/{hold.json()['order_code']}/pay",
                         json={"transaction_code": f"PERF-SYNC-{trial}", "payment_result": "SUCCESS"},
                         timeout=30)
            assert pay.json()["outcome"] == "APPROVED"
            key = key2
        _wait_all(seen, key, actor, len(sessions), lock)
        with lock:
            for idx, t in seen[key].items():
                if idx != actor:
                    delays.append(t - t0)
                    kinds.append(dict(trial=trial, op="SOLD" if sold else "HELD", show=show,
                                      seat=seat, session_a=actor, channel_a=channel,
                                      session_b=idx, channel_b=channels[idx],
                                      t_write_sent=round(t0, 4), t_seen_b=round(t, 4)))
            watch.pop(key, None)
            watch.pop((seat, "HELD"), None)
    stop.set()
    for t in threads:
        t.join(timeout=5)
    return delays, kinds


def _wait_all(seen, key, actor, n, lock, timeout=10):
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        with lock:
            if len([i for i in seen[key] if i != actor]) >= n - 1:
                return
        time.sleep(0.02)
    raise AssertionError(f"not all sessions observed {key}")


def counter_flow(base, cashier, show, trials):
    out = []
    seats = [x["seat_id"] for x in cashier.get(f"{base}/api/shows/{show}/seats").json()["seats"]]
    for i in range(trials):
        seat = seats[-(i + 1)]
        t = time.perf_counter()
        cashier.get(f"{base}/api/lookup/showtimes", timeout=30)
        cashier.get(f"{base}/api/shows/{show}/seats", timeout=30)
        h = cashier.post(f"{base}/api/orders/hold", json={"show_id": show, "seat_ids": [seat],
                                                           "channel": "COUNTER"}, timeout=30).json()
        p = cashier.post(f"{base}/api/orders/{h['order_code']}/pay",
                         json={"transaction_code": f"PERF-CTR-{i}", "payment_result": "SUCCESS"},
                         timeout=30).json()
        assert p["outcome"] == "APPROVED"
        cashier.get(f"{base}/api/lookup/tickets", params={"ticket_code": p["tickets"][0]}, timeout=30)
        out.append(time.perf_counter() - t)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "tests_c5" / "results"))
    ap.add_argument("--requests", type=int, default=400)
    ap.add_argument("--sync-trials", type=int, default=20)
    ap.add_argument("--cpus", type=int, default=2)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    tmp = Path(tempfile.mkdtemp(prefix="c5perf-"))
    db = tmp / "perf.db"
    film, room, users = seed(db)
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, CINEMA_DB=str(db), FLASK_SECRET_KEY="perf-secret")
    server = subprocess.Popen(
        [sys.executable, "-c",
         "from app import create_app; from waitress import serve; "
         f"serve(create_app(), host='127.0.0.1', port={port}, threads=24)"],
        cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    proc = psutil.Process(server.pid)
    try:
        for _ in range(100):
            try:
                if requests.get(f"{base}/health", timeout=1).ok:
                    break
            except requests.ConnectionError:
                time.sleep(0.1)
        # A venv python.exe on Windows is a launcher that spawns the real interpreter,
        # so pin and measure the whole process tree.
        tree = [proc] + proc.children(recursive=True)
        for p in tree:
            p.cpu_affinity(list(range(args.cpus)))
        affinity = sorted({c for p in tree for c in p.cpu_affinity()})
        sched = login(base, "sched")
        start = (int(time.time() * 1000) // 60000) * 60000 + 86_400_000
        shows = []
        for k in range(2):
            c = sched.post(f"{base}/api/showtimes", json={"film_id": film, "room_id": room,
                           "start_at": start + k * 86_400_000, "price_vnd": 90000}).json()
            p = sched.post(f"{base}/api/showtimes/{c['show_id']}/publish",
                           json={"revision": c["revision"]}).json()
            assert p["seat_count"] == SEATS
            shows.append(c["show_id"])
        cashiers = [login(base, f"cashier{i}") for i in range(1, 6)]
        customers = [login(base, f"customer{i}") for i in range(1, 16)]
        sessions = cashiers + customers
        channels = ["COUNTER"] * 5 + ["ONLINE"] * 15

        a_lat, a_err = load_test(sessions, f"{base}/api/lookup/showtimes?film_id={film}", args.requests)
        b_lat, b_err = load_test(sessions, f"{base}/api/shows/{shows[0]}/seats", args.requests)
        c_delay, c_kind = sync_test(base, shows[0], sessions, channels, args.sync_trials)
        d_time = counter_flow(base, cashiers[0], shows[1], 20)
        rss = max(p.memory_info().rss for p in tree)
    finally:
        server.terminate()
        server.wait(timeout=10)

    import sqlite3 as _s
    result = {
        "measured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "environment": {
            "os": platform.platform(), "python": platform.python_version(),
            "sqlite": _s.sqlite_version, "cpu": platform.processor(),
            "logical_cpus_host": psutil.cpu_count(), "server_cpu_affinity": affinity,
            "server_processes": len(tree),
            "ram_host_gb": round(psutil.virtual_memory().total / 2**30, 1),
            "server_rss_mb_end": round(rss / 2**20, 1),
            "server": "Waitress 24 threads, 1 process", "seats_per_show": SEATS,
            "sessions": "20 (5 COUNTER + 15 ONLINE), same host as server",
        },
        "A_schedule_lookup": {**summarize(a_lat, 3.0), "errors": len(a_err)},
        "B_seat_map": {**summarize(b_lat, 3.0), "errors": len(b_err)},
        "C_seat_sync": {**summarize(c_delay, 2.0), "poll_interval_ms": POLL_S * 1000,
                        "held_samples": sum(k["op"] == "HELD" for k in c_kind),
                        "sold_samples": sum(k["op"] == "SOLD" for k in c_kind),
                        "by_direction": _by_direction(c_delay, c_kind)},
        "D_counter_api_flow": summarize(d_time, 45.0),
    }
    (out / "nfr01_perf.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    with open(out / "nfr01_samples.csv", "w", encoding="utf-8") as f:
        f.write("measure,index,seconds\n")
        for name, vals in (("A_schedule_lookup", a_lat), ("B_seat_map", b_lat),
                           ("C_seat_sync", c_delay), ("D_counter_api_flow", d_time)):
            for i, v in enumerate(vals):
                f.write(f"{name},{i},{v:.4f}\n")
    with open(out / "nfr01_sync_samples.csv", "w", encoding="utf-8") as f:
        f.write("trial,op,show_id,seat_id,session_a,channel_a,session_b,channel_b,"
                "t_write_sent_s,t_seen_b_s,delay_ms\n")
        for d, k in zip(c_delay, c_kind):
            f.write(f"{k['trial']},{k['op']},{k['show']},{k['seat']},{k['session_a']},"
                    f"{k['channel_a']},{k['session_b']},{k['channel_b']},{k['t_write_sent']},"
                    f"{k['t_seen_b']},{d * 1000:.1f}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _by_direction(delays, kinds):
    groups = {}
    for d, k in zip(delays, kinds):
        groups.setdefault(f"{k['channel_a']}->{k['channel_b']}", []).append(d)
    return {name: {"n": len(v), "p95_ms": round(pct(v, 95) * 1000, 1),
                   "max_ms": round(max(v) * 1000, 1)} for name, v in sorted(groups.items())}


if __name__ == "__main__":
    main()
