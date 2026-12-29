from __future__ import annotations

from typing import Any

from .config import AppSettings
from .db import Database

CRAWLER_KEY = "crawler"
AI_KEY = "ai"

DEFAULT_AI_SETTINGS: dict[str, Any] = {
    "enabled": False,
    "provider": "openai",
    "base_url": "https://api.openai.com/v1",
    "model": "gpt-4o-mini",
    "api_key": "",
    "timeout_seconds": 60,
    "max_listings": 80,
}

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
    "long_break_every": 20,
    "long_break_minutes": 2,
    "session_rotate_after": 40,
    "warmup_enabled": True,
    "block_cooldown_minutes": 45,
    "jitter_pct": 20,
    "max_pages_cap": 3,
    "detail_verify_max_age_hours": 24,
    "user_agent": "",
    "xianyu_cookie": "",
}


LEGACY_LONG_BREAK = {"long_break_every": 5, "long_break_minutes": 12}
MIGRATION_STATE_KEY = "crawler_settings_migrations"
LONG_BREAK_MIGRATION = "long_break_pacing_v2"


def _migrate_long_break_defaults(db: Database, merged: dict[str, Any], stored: Any) -> None:
    """旧默认值（5 次 / 12 分钟）的长休息过长，一次性迁移到新默认；用户自定义的值不受影响。"""
    if not isinstance(stored, dict):
        return
    if not all(merged.get(key) == value for key, value in LEGACY_LONG_BREAK.items()):
        return
    applied = db.get_runtime_state(MIGRATION_STATE_KEY, [])
    applied = list(applied) if isinstance(applied, list) else []
    if LONG_BREAK_MIGRATION in applied:
        return
    merged["long_break_every"] = DEFAULT_CRAWLER_SETTINGS["long_break_every"]
    merged["long_break_minutes"] = DEFAULT_CRAWLER_SETTINGS["long_break_minutes"]
    db.set_setting(CRAWLER_KEY, merged)
    applied.append(LONG_BREAK_MIGRATION)
    db.set_runtime_state(MIGRATION_STATE_KEY, applied)


def load_crawler_settings(db: Database) -> dict[str, Any]:
    stored = db.get_setting(CRAWLER_KEY, {})
    merged = dict(DEFAULT_CRAWLER_SETTINGS)
    if isinstance(stored, dict):
        for key, value in stored.items():
            if key in merged:
                merged[key] = value
    _migrate_long_break_defaults(db, merged, stored)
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


def load_ai_settings(db: Database) -> dict[str, Any]:
    stored = db.get_setting(AI_KEY, {})
    merged = dict(DEFAULT_AI_SETTINGS)
    if isinstance(stored, dict):
        for key, value in stored.items():
            if key in merged:
                merged[key] = value
    return merged


def save_ai_settings(db: Database, patch: dict[str, Any]) -> dict[str, Any]:
    current = load_ai_settings(db)
    for key, value in patch.items():
        if key in DEFAULT_AI_SETTINGS:
            current[key] = value
    db.set_setting(AI_KEY, current)
    return current


def effective_ai_config(db: Database, app_settings: AppSettings) -> dict[str, Any]:
    stored_raw = db.get_setting(AI_KEY, {})
    stored = stored_raw if isinstance(stored_raw, dict) else {}
    config = load_ai_settings(db)
    if app_settings.ai_enabled:
        config["enabled"] = True
    for key, env_value in (
        ("api_key", app_settings.ai_api_key),
        ("base_url", app_settings.ai_base_url),
        ("model", app_settings.ai_model),
    ):
        if env_value and not str(stored.get(key) or "").strip():
            config[key] = env_value
    return config


def public_ai_settings(db: Database, app_settings: AppSettings) -> dict[str, Any]:
    stored_raw = db.get_setting(AI_KEY, {})
    stored = stored_raw if isinstance(stored_raw, dict) else {}
    config = effective_ai_config(db, app_settings)
    result = {k: v for k, v in config.items() if k != "api_key"}
    key = str(config.get("api_key") or "").strip()
    result["api_key_set"] = bool(key)
    result["api_key_source"] = "settings" if str(stored.get("api_key") or "").strip() else ("env" if key else "none")
    result["api_key_length"] = len(key)
    result["ready"] = bool(
        config.get("enabled")
        and str(config.get("base_url") or "").strip()
        and str(config.get("model") or "").strip()
    )
    return result


def ai_config_ready(config: dict[str, Any]) -> bool:
    return bool(
        config.get("enabled")
        and str(config.get("base_url") or "").strip()
        and str(config.get("model") or "").strip()
    )
