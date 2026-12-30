from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS monitors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    keyword TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    target_price REAL,
    source TEXT NOT NULL DEFAULT 'demo',
    interval_minutes INTEGER NOT NULL DEFAULT 30,
    max_pages INTEGER NOT NULL DEFAULT 2,
    enabled INTEGER NOT NULL DEFAULT 1,
    is_favorite INTEGER NOT NULL DEFAULT 0,
    filters_json TEXT NOT NULL DEFAULT '{}',
    notes TEXT NOT NULL DEFAULT '',
    reset_listings_pending INTEGER NOT NULL DEFAULT 0,
    last_crawled_at TEXT,
    next_crawl_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    monitor_id INTEGER NOT NULL REFERENCES monitors(id) ON DELETE CASCADE,
    platform_item_id TEXT NOT NULL,
    title TEXT NOT NULL,
    price REAL NOT NULL,
    original_price REAL,
    image_url TEXT NOT NULL DEFAULT '',
    item_url TEXT NOT NULL DEFAULT '',
    seller_name TEXT NOT NULL DEFAULT '',
    seller_id TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    condition TEXT NOT NULL DEFAULT '',
    want_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',
    is_favorite INTEGER NOT NULL DEFAULT 0,
    favorite_at TEXT,
    favorite_price REAL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    published_at TEXT,
    price_changed_at TEXT,
    ended_at TEXT,
    ended_price REAL,
    estimated INTEGER NOT NULL DEFAULT 1,
    UNIQUE(monitor_id, platform_item_id)
);
CREATE INDEX IF NOT EXISTS idx_listings_monitor_status ON listings(monitor_id, status);
CREATE INDEX IF NOT EXISTS idx_listings_favorite ON listings(is_favorite);
CREATE INDEX IF NOT EXISTS idx_listings_first_seen ON listings(first_seen_at);

CREATE TABLE IF NOT EXISTS listing_price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    price REAL NOT NULL,
    observed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_price_history_listing ON listing_price_history(listing_id, observed_at);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    monitor_id INTEGER NOT NULL REFERENCES monitors(id) ON DELETE CASCADE,
    listing_id INTEGER REFERENCES listings(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    price REAL NOT NULL,
    kind TEXT NOT NULL DEFAULT 'sold',
    estimated INTEGER NOT NULL DEFAULT 1,
    occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_transactions_monitor_time ON transactions(monitor_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_transactions_time ON transactions(occurred_at);

CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    monitor_id INTEGER NOT NULL REFERENCES monitors(id) ON DELETE CASCADE,
    captured_at TEXT NOT NULL,
    active_count INTEGER NOT NULL DEFAULT 0,
    new_count INTEGER NOT NULL DEFAULT 0,
    sold_count INTEGER NOT NULL DEFAULT 0,
    avg_price REAL,
    median_price REAL,
    min_price REAL,
    max_price REAL,
    p25_price REAL,
    p75_price REAL,
    sold_avg_price REAL,
    avg_want REAL NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'demo',
    run_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_snapshots_monitor_time ON snapshots(monitor_id, captured_at);

CREATE TABLE IF NOT EXISTS crawl_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    monitor_id INTEGER REFERENCES monitors(id) ON DELETE SET NULL,
    monitor_name TEXT NOT NULL DEFAULT '',
    trigger TEXT NOT NULL DEFAULT 'manual',
    source TEXT NOT NULL DEFAULT 'demo',
    status TEXT NOT NULL DEFAULT 'running',
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER,
    pages INTEGER NOT NULL DEFAULT 0,
    items_found INTEGER NOT NULL DEFAULT 0,
    new_items INTEGER NOT NULL DEFAULT 0,
    price_changes INTEGER NOT NULL DEFAULT 0,
    ended_items INTEGER NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_runs_started ON crawl_runs(started_at);

CREATE TABLE IF NOT EXISTS crawl_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER,
    monitor_id INTEGER,
    level TEXT NOT NULL DEFAULT 'info',
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_created ON crawl_logs(created_at);

CREATE TABLE IF NOT EXISTS verify_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    monitor_id INTEGER REFERENCES monitors(id) ON DELETE SET NULL,
    monitor_name TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'xianyu',
    status TEXT NOT NULL DEFAULT 'running',
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER,
    checked INTEGER NOT NULL DEFAULT 0,
    sold INTEGER NOT NULL DEFAULT 0,
    delisted INTEGER NOT NULL DEFAULT 0,
    online INTEGER NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_verify_runs_started ON verify_runs(started_at);
CREATE INDEX IF NOT EXISTS idx_verify_runs_monitor ON verify_runs(monitor_id, id);

CREATE TABLE IF NOT EXISTS verify_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    verify_run_id INTEGER,
    monitor_id INTEGER,
    level TEXT NOT NULL DEFAULT 'info',
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_verify_logs_created ON verify_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_verify_logs_run ON verify_logs(verify_run_id);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runtime_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.session() as conn:
            conn.executescript(SCHEMA_SQL)
            self._ensure_monitor_columns(conn)
            self._ensure_listing_columns(conn)
            self._migrate_legacy_xianyu_ends(conn)

    @staticmethod
    def _ensure_monitor_columns(conn: sqlite3.Connection) -> None:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(monitors)")}
        if "reset_listings_pending" not in columns:
            conn.execute(
                "ALTER TABLE monitors ADD COLUMN reset_listings_pending INTEGER NOT NULL DEFAULT 0"
            )

    @staticmethod
    def _ensure_listing_columns(conn: sqlite3.Connection) -> None:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(listings)")}
        if "published_at" not in columns:
            conn.execute("ALTER TABLE listings ADD COLUMN published_at TEXT")

    @staticmethod
    def _migrate_legacy_xianyu_ends(conn: sqlite3.Connection) -> None:
        """旧版把闲鱼搜索中消失的挂牌直接当成交；迁移为待核实，由详情状态确认后再分类。"""
        marker = "end_status_classification_v1"
        if conn.execute("SELECT 1 FROM runtime_state WHERE key = ?", (marker,)).fetchone():
            return
        conn.execute(
            """
            UPDATE listings SET status = 'unverified', estimated = 1
            WHERE status = 'sold' AND monitor_id IN (SELECT id FROM monitors WHERE source = 'xianyu')
            """
        )
        conn.execute(
            """
            UPDATE transactions SET kind = 'unverified', estimated = 1
            WHERE kind = 'sold' AND monitor_id IN (SELECT id FROM monitors WHERE source = 'xianyu')
            """
        )
        conn.execute(
            "INSERT OR REPLACE INTO runtime_state(key, value) VALUES(?, ?)",
            (marker, json.dumps(True)),
        )

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.session() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return default

    def set_setting(self, key: str, value: Any) -> None:
        payload = json.dumps(value, ensure_ascii=False)
        with self.session() as conn:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, payload),
            )

    def get_runtime_state(self, key: str, default: Any = None) -> Any:
        with self.session() as conn:
            row = conn.execute("SELECT value FROM runtime_state WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return default

    def set_runtime_state(self, key: str, value: Any) -> None:
        payload = json.dumps(value, ensure_ascii=False)
        with self.session() as conn:
            conn.execute(
                "INSERT INTO runtime_state(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, payload),
            )
