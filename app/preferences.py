from __future__ import annotations

from typing import Any

from .config import AppSettings
from .db import Database

CRAWLER_KEY = "crawler"

DEFAULT_CRAWLER_SETTINGS: dict[str, Any] = {
    "default_source": "demo",
    "scheduler_enabled": True,
    "paused": False,
    "min_delay_seconds": 3.0,
    "max_delay_seconds": 8.0,
    "page_delay_min_seconds": 5.0,
    "page_delay_max_seconds": 12.0,
    "active_start": "07:30",
    "active_end": "23:30",
    "daily_request_limit": 240,
    "long_break_every": 5,
    "long_break_minutes": 12,
    "session_rotate_after": 40,
    "warmup_enabled": True,
    "block_cooldown_minutes": 45,
    "jitter_pct": 20,
    "max_pages_cap": 3,
    "xianyu_cookie": "",
}


def load_crawler_settings(db: Database) -> dict[str, Any]:
    stored = db.get_setting(CRAWLER_KEY, {})
    merged = dict(DEFAULT_CRAWLER_SETTINGS)
    if isinstance(stored, dict):
        for key, value in stored.items():
            if key in merged:
                merged[key] = value
    return merged


def save_crawler_settings(db: Database, patch: dict[str, Any]) -> dict[str, Any]:
    current = load_crawler_settings(db)
    for key, value in patch.items():
        if key in DEFAULT_CRAWLER_SETTINGS:
            current[key] = value
    db.set_setting(CRAWLER_KEY, current)
    return current


def effective_cookie(crawler_settings: dict[str, Any], app_settings: AppSettings) -> str:
    value = str(crawler_settings.get("xianyu_cookie") or "").strip()
    if value:
        return value
    return (app_settings.xianyu_cookie or "").strip()


def public_crawler_settings(crawler_settings: dict[str, Any], app_settings: AppSettings) -> dict[str, Any]:
    result = {k: v for k, v in crawler_settings.items() if k != "xianyu_cookie"}
    stored_cookie = str(crawler_settings.get("xianyu_cookie") or "").strip()
    cookie = effective_cookie(crawler_settings, app_settings)
    result["cookie_set"] = bool(cookie)
    result["cookie_source"] = "settings" if stored_cookie else ("env" if cookie else "none")
    result["cookie_length"] = len(cookie)
    return result
