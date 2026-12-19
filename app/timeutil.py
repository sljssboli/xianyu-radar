from __future__ import annotations

from datetime import datetime, timedelta


def local_now() -> datetime:
    return datetime.now().astimezone()


def to_iso(dt: datetime | None = None) -> str:
    value = dt or local_now()
    if value.tzinfo is None:
        value = value.astimezone()
    return value.isoformat(timespec="seconds")


def parse_dt(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        dt = value
    else:
        text = (value or "").strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.astimezone()


def day_key(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def start_of_day(dt: datetime) -> datetime:
    return dt.replace(hour=0, minute=0, second=0, microsecond=0)


def parse_hhmm(text: str, fallback: tuple[int, int] = (7, 30)) -> tuple[int, int]:
    try:
        hour_s, minute_s = (text or "").strip().split(":", 1)
        hour, minute = int(hour_s), int(minute_s)
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour, minute
    except (ValueError, AttributeError):
        pass
    return fallback


def in_active_hours(now: datetime, start: str, end: str) -> bool:
    sh, sm = parse_hhmm(start, (7, 30))
    eh, em = parse_hhmm(end, (23, 30))
    cur = now.hour * 60 + now.minute
    start_m = sh * 60 + sm
    end_m = eh * 60 + em
    if start_m == end_m:
        return True
    if start_m < end_m:
        return start_m <= cur < end_m
    return cur >= start_m or cur < end_m


def next_active_start(now: datetime, start: str) -> datetime:
    sh, sm = parse_hhmm(start, (7, 30))
    candidate = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


def add_seconds(now: datetime, seconds: float) -> datetime:
    return now + timedelta(seconds=max(0.0, seconds))
