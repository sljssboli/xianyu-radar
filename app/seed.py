from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .analytics import summarize_prices
from .db import Database
from .repository import add_log, create_monitor
from .sources.demo import (
    ACTIVE_BUCKET_SECONDS,
    active_dtos,
    catalog_for,
    demo_price,
    is_active,
    transitions,
)
from .timeutil import local_now, start_of_day, to_iso

DEFAULT_MONITORS: list[dict[str, Any]] = [
    {
        "name": "DDR5 SO 5600 16G",
        "keyword": "DDR5 5600 16G 笔记本内存",
        "category": "笔记本内存",
        "target_price": 349.0,
        "interval_minutes": 30,
        "max_pages": 2,
        "enabled": True,
        "is_favorite": True,
        "notes": "主力监控：单条 16GB 笔记本内存。跟踪品类均价、最低价、买卖频率与成交价格。",
        "filters": {
            "required_keywords": [],
            "exclude_keywords": ["求购", "坏", "尸体", "散热", "马甲", "8G", "32G", "DDR4", "台式"],
        },
    },
    {
        "name": "DDR5 5600 16G 台式机",
        "keyword": "DDR5 5600 16G 台式机内存",
        "category": "台式机内存",
        "target_price": 369.0,
        "interval_minutes": 45,
        "max_pages": 2,
        "enabled": True,
        "is_favorite": False,
        "notes": "台式机 DDR5 16G 单条行情对照。",
        "filters": {
            "required_keywords": [],
            "exclude_keywords": ["求购", "坏", "笔记本", "SO", "8G", "32G", "DDR4"],
        },
    },
    {
        "name": "致态 TiPlus7100 1TB",
        "keyword": "致态 TiPlus7100 1TB 固态硬盘",
        "category": "固态硬盘",
        "target_price": 429.0,
        "interval_minutes": 60,
        "max_pages": 2,
        "enabled": True,
        "is_favorite": False,
        "notes": "PCIe 4.0 1TB 固态硬盘行情参考。",
        "filters": {
            "required_keywords": [],
            "exclude_keywords": ["求购", "坏", "2TB", "500G", "512G"],
        },
    },
    {
        "name": "罗技 MX Master 3S",
        "keyword": "罗技 MX Master 3S 鼠标",
        "category": "外设",
        "target_price": 349.0,
        "interval_minutes": 60,
        "max_pages": 2,
        "enabled": True,
        "is_favorite": False,
        "notes": "办公旗舰鼠标二手行情。",
        "filters": {
            "required_keywords": [],
            "exclude_keywords": ["求购", "坏", "维修", "配件", "2S", "Anywhere"],
        },
    },
]


def _snapshot_times(now: datetime) -> list[datetime]:
    start = start_of_day(now - timedelta(days=29))
    current_hour = now.replace(minute=0, second=0, microsecond=0)
    hourly_start = current_hour - timedelta(hours=23)
    times: set[datetime] = set()
    cursor = start
    while cursor < hourly_start:
        times.add(cursor)
        cursor = cursor + timedelta(hours=6)
    cursor = hourly_start
    while cursor < current_hour:
        times.add(cursor)
        cursor = cursor + timedelta(hours=1)
    times.add(now.replace(microsecond=0))
    return sorted(times)


def _seed_monitor_history(
    conn,
    monitor: dict[str, Any],
    now: datetime,
    *,
    favorite_idxs: dict[int, int] | None = None,
) -> dict[str, Any]:
    monitor_id = int(monitor["id"])
    kind, catalog = catalog_for(monitor)
    total = len(catalog)
    history_start = start_of_day(now - timedelta(days=29))
    ext_start = history_start - timedelta(days=3 * (ACTIVE_BUCKET_SECONDS // 86400 or 1) * 2)
    events = transitions(kind, total, ext_start, now.replace(microsecond=0))
    tx_events = [(ts, kind_event, idx) for ts, kind_event, idx in events if history_start <= ts <= now]

    active_since: dict[int, datetime] = {}
    last_ended: dict[int, tuple[datetime, float]] = {}
    for ts, event_kind, idx in events:
        if event_kind == "new":
            active_since[idx] = ts
        elif event_kind == "sold":
            last_ended[idx] = (ts, demo_price(kind, catalog[idx], ts - timedelta(seconds=1)))
            active_since.pop(idx, None)

    listing_ids: dict[int, int] = {}
    iso_now = to_iso(now)
    favorites = favorite_idxs or {}
    for item in catalog:
        dto_list = []
        active_now = is_active(kind, item.idx, now)
        if active_now:
            from .sources.demo import demo_dto

            dto_list = [demo_dto(monitor, kind, item, now, tick=0)]
        dto = dto_list[0] if dto_list else None

        if active_now:
            first_seen = active_since.get(item.idx, now - timedelta(days=2))
            first_seen_iso = to_iso(first_seen)
            price = dto.price if dto else demo_price(kind, item, now)
            fav_at = None
            fav_price = None
            if item.idx in favorites:
                days = favorites[item.idx]
                fav_at = to_iso(now - timedelta(days=days))
                fav_price = demo_price(kind, item, now - timedelta(days=days))
            cur = conn.execute(
                """
                INSERT INTO listings(
                    monitor_id, platform_item_id, title, price, original_price, image_url, item_url,
                    seller_name, seller_id, location, condition, want_count, status,
                    is_favorite, favorite_at, favorite_price, first_seen_at, last_seen_at,
                    price_changed_at, ended_at, ended_price, estimated
                ) VALUES (?, ?, ?, ?, NULL, '', ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, NULL, NULL, 0)
                """,
                (
                    monitor_id,
                    dto.platform_item_id if dto else f"demo-{kind}-{item.idx:02d}",
                    dto.title if dto else item.title,
                    price,
                    dto.item_url if dto else "",
                    dto.seller_name if dto else item.seller,
                    dto.seller_id if dto else "",
                    dto.location if dto else item.location,
                    dto.condition if dto else item.condition,
                    dto.want_count if dto else item.want_base,
                    1 if item.idx in favorites else 0,
                    fav_at,
                    fav_price,
                    first_seen_iso,
                    iso_now,
                    iso_now,
                ),
            )
            listing_id = int(cur.lastrowid)
            listing_ids[item.idx] = listing_id
            history_offsets = [48, 36, 24, 12, 6, 0]
            for hours_ago in history_offsets:
                point_time = now - timedelta(hours=hours_ago)
                conn.execute(
                    "INSERT INTO listing_price_history(listing_id, price, observed_at) VALUES (?, ?, ?)",
                    (listing_id, demo_price(kind, item, point_time), to_iso(point_time)),
                )
        else:
            ended_ts, ended_price = last_ended.get(item.idx, (now - timedelta(days=1), demo_price(kind, item, now)))
            first_seen = active_since.get(item.idx) or (ended_ts - timedelta(hours=14))
            cur = conn.execute(
                """
                INSERT INTO listings(
                    monitor_id, platform_item_id, title, price, original_price, image_url, item_url,
                    seller_name, seller_id, location, condition, want_count, status,
                    is_favorite, favorite_at, favorite_price, first_seen_at, last_seen_at,
                    price_changed_at, ended_at, ended_price, estimated
                ) VALUES (?, ?, ?, ?, NULL, '', '', ?, '', ?, ?, 0, 'sold', 0, NULL, NULL, ?, ?, ?, ?, ?, 0)
                """,
                (
                    monitor_id,
                    f"demo-{kind}-{item.idx:02d}",
                    item.title,
                    ended_price,
                    item.seller,
                    item.location,
                    item.condition,
                    to_iso(first_seen),
                    to_iso(ended_ts),
                    to_iso(ended_ts),
                    to_iso(ended_ts),
                    ended_price,
                ),
            )
            listing_id = int(cur.lastrowid)
            listing_ids[item.idx] = listing_id
            conn.execute(
                "INSERT INTO listing_price_history(listing_id, price, observed_at) VALUES (?, ?, ?)",
                (listing_id, demo_price(kind, item, first_seen), to_iso(first_seen)),
            )
            conn.execute(
                "INSERT INTO listing_price_history(listing_id, price, observed_at) VALUES (?, ?, ?)",
                (listing_id, ended_price, to_iso(ended_ts)),
            )

    tx_records: list[tuple[datetime, float]] = []
    for ts, event_kind, idx in tx_events:
        item = catalog[idx]
        occurred = ts + timedelta(minutes=(idx * 7 + 3) % 17)
        if occurred > now:
            occurred = ts
        if event_kind == "sold":
            price = demo_price(kind, item, ts - timedelta(seconds=1))
            conn.execute(
                "INSERT INTO transactions(monitor_id, listing_id, title, price, kind, estimated, occurred_at) "
                "VALUES (?, ?, ?, ?, 'sold', 0, ?)",
                (monitor_id, listing_ids.get(idx), item.title, price, to_iso(occurred)),
            )
            tx_records.append((occurred, price))
    tx_records.sort(key=lambda pair: pair[0])

    times = _snapshot_times(now)
    prev_ts = history_start - timedelta(hours=6)
    for ts in times:
        dtos = active_dtos(monitor, ts, tick=0)
        prices = [dto.price for dto in dtos]
        summary = summarize_prices(prices)
        wants = [float(dto.want_count) for dto in dtos]
        avg_want = round(sum(wants) / len(wants), 2) if wants else 0.0
        new_count = sum(1 for ets, ek, _ in tx_events if ek == "new" and prev_ts < ets <= ts)
        sold_count = sum(1 for ets, ek, _ in tx_events if ek == "sold" and prev_ts < ets <= ts)
        window_start = ts - timedelta(hours=24)
        window_prices = [price for ots, price in tx_records if window_start < ots <= ts]
        sold_avg = round(sum(window_prices) / len(window_prices), 2) if window_prices else None
        conn.execute(
            """
            INSERT INTO snapshots(
                monitor_id, captured_at, active_count, new_count, sold_count, avg_price, median_price,
                min_price, max_price, p25_price, p75_price, sold_avg_price, avg_want, source, run_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'demo', NULL)
            """,
            (
                monitor_id,
                to_iso(ts),
                summary["count"],
                new_count,
                sold_count,
                summary["avg_price"],
                summary["median_price"],
                summary["min_price"],
                summary["max_price"],
                summary["p25_price"],
                summary["p75_price"],
                sold_avg,
                avg_want,
            ),
        )
        prev_ts = ts
    return {"kind": kind, "snapshots": len(times), "transactions": len(tx_records)}


def seed_demo(db: Database, now: datetime | None = None) -> bool:
    now = (now or local_now()).replace(microsecond=0)
    with db.session() as conn:
        existing = conn.execute("SELECT COUNT(*) AS c FROM monitors").fetchone()["c"]
        if int(existing) > 0:
            return False
        for spec_index, spec in enumerate(DEFAULT_MONITORS):
            data = dict(spec)
            data["source"] = "demo"
            monitor = create_monitor(conn, data, now)
            favorite_idxs: dict[int, int] = {}
            if spec.get("is_favorite"):
                kind, catalog = catalog_for(monitor)
                active = [item for item in catalog if is_active(kind, item.idx, now)]
                active_sorted = sorted(active, key=lambda item: demo_price(kind, item, now))
                if active_sorted:
                    favorite_idxs[active_sorted[0].idx] = 2
                if len(active_sorted) > 3:
                    favorite_idxs[active_sorted[len(active_sorted) // 2].idx] = 1
            info = _seed_monitor_history(conn, monitor, now, favorite_idxs=favorite_idxs)
            next_run = now + timedelta(minutes=int(spec.get("interval_minutes") or 30))
            conn.execute(
                "UPDATE monitors SET last_crawled_at = ?, next_crawl_at = ?, updated_at = ? WHERE id = ?",
                (to_iso(now), to_iso(next_run), to_iso(now), int(monitor["id"])),
            )
            add_log(
                conn,
                "info",
                f"演示数据初始化：{monitor['name']}，生成 {info['snapshots']} 个行情采样点、{info['transactions']} 条模拟成交",
                now + timedelta(milliseconds=spec_index),
                monitor_id=int(monitor["id"]),
            )
    return True


def reset_demo_data(db: Database, now: datetime | None = None) -> None:
    now = (now or local_now()).replace(microsecond=0)
    with db.session() as conn:
        conn.execute("DELETE FROM monitors")
        conn.execute("DELETE FROM crawl_runs")
        conn.execute("DELETE FROM crawl_logs")
        conn.execute("DELETE FROM runtime_state")
        conn.execute("DELETE FROM snapshots")
        conn.execute("DELETE FROM transactions")
        conn.execute("DELETE FROM listing_price_history")
        conn.execute("DELETE FROM listings")
    seed_demo(db, now)
