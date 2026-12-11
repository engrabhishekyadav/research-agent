"""
runs.py - A tiny table of past runs (id, topic, status) in its own SQLite file.
The checkpoint database stores the full graph state; this just lets you list runs.
"""
import sqlite3
import time


def connect(path: str = "runs.db") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS runs ("
        "thread_id TEXT PRIMARY KEY, topic TEXT, status TEXT, created TEXT, updated TEXT)"
    )
    conn.commit()
    return conn


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def add_run(conn: sqlite3.Connection, thread_id: str, topic: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO runs VALUES (?, ?, 'unfinished', ?, ?)",
        (thread_id, topic, _now(), _now()),
    )
    conn.commit()


def set_status(conn: sqlite3.Connection, thread_id: str, status: str) -> None:
    conn.execute(
        "UPDATE runs SET status = ?, updated = ? WHERE thread_id = ?",
        (status, _now(), thread_id),
    )
    conn.commit()


def list_runs(conn: sqlite3.Connection, limit: int = 20) -> list[tuple]:
    return conn.execute(
        "SELECT thread_id, topic, status, created FROM runs ORDER BY created DESC, rowid DESC LIMIT ?",
        (limit,),
    ).fetchall()