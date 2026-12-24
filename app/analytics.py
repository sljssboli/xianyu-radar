from __future__ import annotations

import math
import statistics
from datetime import datetime, timedelta
from typing import Any, Iterable

from .timeutil import parse_dt, start_of_day


def _round(value: float | None, digits: int = 2) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return round(float(value), digits)


def percentile(sorted_values: list[float], q: float) -> float | None:
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = (len(sorted_values) - 1) * q
    lower = int(math.floor(pos))
    upper = int(math.ceil(pos))
    if lower == upper:
        return sorted_values[lower]
    weight = pos - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def summarize_prices(prices: Iterable[float]) -> dict[str, Any]:
    values = sorted(float(p) for p in prices if p is not None and math.isfinite(float(p)) and float(p) > 0)
    if not values:
        return {
            "count": 0,
            "avg_price": None,
            "median_price": None,
            "min_price": None,
            "max_price": None,
            "p25_price": None,
            "p75_price": None,
        }
    return {
        "count": len(values),
        "avg_price": _round(statistics.fmean(values)),
        "median_price": _round(statistics.median(values)),
        "min_price": _round(values[0]),
        "max_price": _round(values[-1]),
        "p25_price": _round(percentile(values, 0.25)),
        "p75_price": _round(percentile(values, 0.75)),
    }


def price_change(current: float | None, previous: float | None) -> tuple[float | None, float | None]:
    if current is None or previous in (None, 0):
        return None, None
    delta = float(current) - float(previous)
    return _round(delta), _round(delta / float(previous) * 100.0)


RANGE_CONFIG: dict[str, dict[str, Any]] = {
    "24h": {"label": "24 小时", "bucket": "hour", "bucket_seconds": 3600, "hours": 24},
    "7d": {"label": "7 天", "bucket": "6h", "bucket_seconds": 6 * 3600, "hours": 7 * 24},
    "30d": {"label": "30 天", "bucket": "day", "bucket_seconds": 24 * 3600, "hours": 30 * 24},
    "all": {"label": "全部", "bucket": "day", "bucket_seconds": 24 * 3600, "hours": None},
}


def _bucket_starts(range_key: str, now: datetime, earliest: datetime | None) -> tuple[list[datetime], int]:
    cfg = RANGE_CONFIG.get(range_key, RANGE_CONFIG["7d"])
    seconds = int(cfg["bucket_seconds"])
    if range_key == "24h":
        current_hour = now.replace(minute=0, second=0, microsecond=0)
        start = current_hour - timedelta(hours=23)
    elif range_key in {"7d", "30d"}:
        days = 7 if range_key == "7d" else 30
        start = start_of_day(now) - timedelta(days=days - 1)
    else:
        base = start_of_day(earliest or now)
        today = start_of_day(now)
        if (today - base).days > 180:
            base = today - timedelta(days=180)
        start = base
    bucket_seconds = 24 * 3600 if range_key == "all" else seconds
    starts: list[datetime] = []
    cursor = start
    guard = 0
    while cursor <= now and guard < 400:
        starts.append(cursor)
        cursor = cursor + timedelta(seconds=bucket_seconds)
        guard += 1
    if not starts:
        starts = [now.replace(minute=0, second=0, microsecond=0)]
    return starts, bucket_seconds


def aggregate_series(
    snapshots: list[dict[str, Any]],
    range_key: str,
    now: datetime,
) -> dict[str, Any]:
    range_key = range_key if range_key in RANGE_CONFIG else "7d"
    cfg = RANGE_CONFIG[range_key]
    parsed: list[tuple[datetime, dict[str, Any]]] = []
    for snap in snapshots:
        try:
            dt = parse_dt(snap["captured_at"])
        except Exception:
            continue
        parsed.append((dt, snap))
    parsed.sort(key=lambda pair: pair[0])

    earliest = parsed[0][0] if parsed else None
    starts, bucket_seconds = _bucket_starts(range_key, now, earliest)
    buckets: list[dict[str, Any]] = []
    for start in starts:
        buckets.append(
            {
                "start": start,
                "avg": [],
                "min": [],
                "median": [],
                "sold_avg": [],
                "active": [],
                "new_count": 0,
                "sold_count": 0,
                "samples": 0,
            }
        )

    for dt, snap in parsed:
        if dt < starts[0]:
            continue
        offset = (dt - starts[0]).total_seconds()
        idx = int(offset // bucket_seconds)
        if idx < 0 or idx >= len(buckets):
            continue
        bucket = buckets[idx]
        bucket["samples"] += 1
        if snap.get("avg_price") is not None:
            bucket["avg"].append(float(snap["avg_price"]))
        if snap.get("min_price") is not None:
            bucket["min"].append(float(snap["min_price"]))
        if snap.get("median_price") is not None:
            bucket["median"].append(float(snap["median_price"]))
        if snap.get("sold_avg_price") is not None:
            bucket["sold_avg"].append(float(snap["sold_avg_price"]))
        if snap.get("active_count") is not None:
            bucket["active"].append(float(snap["active_count"]))
        bucket["new_count"] += int(snap.get("new_count") or 0)
        bucket["sold_count"] += int(snap.get("sold_count") or 0)

    points: list[dict[str, Any]] = []
    for bucket in buckets:
        end = bucket["start"] + timedelta(seconds=bucket_seconds)
        points.append(
            {
                "t": bucket["start"].isoformat(timespec="seconds"),
                "t_end": end.isoformat(timespec="seconds"),
                "avg_price": _round(statistics.fmean(bucket["avg"])) if bucket["avg"] else None,
                "min_price": _round(min(bucket["min"])) if bucket["min"] else None,
                "median_price": _round(statistics.fmean(bucket["median"])) if bucket["median"] else None,
                "sold_avg_price": _round(statistics.fmean(bucket["sold_avg"])) if bucket["sold_avg"] else None,
                "active_count": int(round(statistics.fmean(bucket["active"]))) if bucket["active"] else 0,
                "new_count": bucket["new_count"],
                "sold_count": bucket["sold_count"],
                "samples": bucket["samples"],
            }
        )
    return {"range": range_key, "bucket": cfg["bucket"], "bucket_seconds": bucket_seconds, "points": points}


def compute_frequency_summary(
    *,
    active_now: int,
    new_24h: int,
    ended_24h: int,
    new_7d: int,
    ended_7d: int,
    avg_days_to_sell: float | None,
    tx_avg_24h: float | None,
    tx_avg_7d: float | None,
    delisted_24h: int = 0,
    delisted_7d: int = 0,
) -> dict[str, Any]:
    ratio = round(ended_7d / new_7d, 2) if new_7d > 0 else (round(float(ended_7d), 2) if ended_7d else 0.0)
    turnover = None
    if active_now > 0:
        turnover = round((ended_7d / 7.0) / max(active_now, 1) * 100.0, 2)
    return {
        "active_now": active_now,
        "new_24h": new_24h,
        "ended_24h": ended_24h,
        "delisted_24h": delisted_24h,
        "new_7d": new_7d,
        "ended_7d": ended_7d,
        "delisted_7d": delisted_7d,
        "new_per_day_7d": round(new_7d / 7.0, 2),
        "ended_per_day_7d": round(ended_7d / 7.0, 2),
        "delisted_per_day_7d": round(delisted_7d / 7.0, 2),
        "sold_to_new_ratio": ratio,
        "turnover_per_day_pct": turnover,
        "avg_days_to_sell": _round(avg_days_to_sell, 1),
        "tx_avg_24h": _round(tx_avg_24h),
        "tx_avg_7d": _round(tx_avg_7d),
    }


def nice_ceiling(value: float) -> float:
    if value <= 0:
        return 1.0
    exponent = math.floor(math.log10(value))
    fraction = value / (10 ** exponent)
    if fraction <= 1:
        nice = 1
    elif fraction <= 2:
        nice = 2
    elif fraction <= 5:
        nice = 5
    else:
        nice = 10
    return float(nice * (10 ** exponent))
