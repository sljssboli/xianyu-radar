from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from .analytics import aggregate_series, compute_frequency_summary, price_change, summarize_prices
from .sources.base import ListingDTO
from .timeutil import parse_dt, to_iso

MONITOR_FIELDS = (
    "name",
    "keyword",
    "category",
    "target_price",
    "source",
    "interval_minutes",
    "max_pages",
    "enabled",
    "is_favorite",
    "notes",
    "filters",
)

SORT_SQL = {
    "price_asc": "COALESCE(CASE WHEN status = 'active' THEN price ELSE ended_price END, price) ASC, id ASC",
    "price_desc": "COALESCE(CASE WHEN status = 'active' THEN price ELSE ended_price END, price) DESC, id DESC",
    "newest": "COALESCE(last_seen_at, first_seen_at) DESC, id DESC",
    "want": "want_count DESC, id DESC",
    "first_seen": "first_seen_at DESC, id DESC",
}


def _snapshot_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    result = dict(row)
    for key in ("avg_price", "median_price", "min_price", "max_price", "p25_price", "p75_price", "sold_avg_price", "avg_want"):
        if result.get(key) is not None:
            result[key] = float(result[key])
    return result


def _monitor_row(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    try:
        filters = json.loads(result.pop("filters_json", "{}") or "{}")
    except json.JSONDecodeError:
        filters = {}
    result["filters"] = filters if isinstance(filters, dict) else {}
    result["enabled"] = bool(result.get("enabled"))
    result["is_favorite"] = bool(result.get("is_favorite"))
    result["reset_listings_pending"] = bool(result.get("reset_listings_pending"))
    if result.get("target_price") is not None:
        result["target_price"] = float(result["target_price"])
    return result


def get_monitor(conn: sqlite3.Connection, monitor_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM monitors WHERE id = ?", (monitor_id,)).fetchone()
    return _monitor_row(row) if row else None


def list_monitors(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM monitors ORDER BY is_favorite DESC, id ASC").fetchall()
    return [_monitor_row(row) for row in rows]


def create_monitor(conn: sqlite3.Connection, data: dict[str, Any], now: datetime) -> dict[str, Any]:
    iso = to_iso(now)
    filters = data.get("filters") or {}
    next_crawl = iso if data.get("enabled", True) else None
    cur = conn.execute(
        """
        INSERT INTO monitors(
            name, keyword, category, target_price, source, interval_minutes, max_pages,
            enabled, is_favorite, filters_json, notes, last_crawled_at, next_crawl_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)
        """,
        (
            data["name"].strip(),
            data["keyword"].strip(),
            (data.get("category") or "").strip(),
            data.get("target_price"),
            data.get("source") or "demo",
            int(data.get("interval_minutes") or 30),
            int(data.get("max_pages") or 2),
            1 if data.get("enabled", True) else 0,
            1 if data.get("is_favorite", False) else 0,
            json.dumps(filters, ensure_ascii=False),
            (data.get("notes") or "").strip(),
            next_crawl,
            iso,
            iso,
        ),
    )
    monitor_id = int(cur.lastrowid)
    created = get_monitor(conn, monitor_id)
    assert created is not None
    return created


def _filters_equal(left: Any, right: Any) -> bool:
    return json.dumps(left or {}, sort_keys=True, ensure_ascii=False) == json.dumps(
        right or {}, sort_keys=True, ensure_ascii=False
    )


def update_monitor(
    conn: sqlite3.Connection,
    monitor_id: int,
    patch: dict[str, Any],
    now: datetime,
    *,
    mark_listings_reset: bool = True,
) -> dict[str, Any] | None:
    existing = get_monitor(conn, monitor_id)
    if existing is None:
        return None
    sets: list[str] = []
    params: list[Any] = []
    for field in MONITOR_FIELDS:
        if field not in patch:
            continue
        column = "filters_json" if field == "filters" else field
        value = patch[field]
        if field == "filters":
            new_filters = value or {}
            if mark_listings_reset and not _filters_equal(new_filters, existing.get("filters")):
                sets.append("reset_listings_pending = 1")
            value = json.dumps(new_filters, ensure_ascii=False)
        elif field in ("enabled", "is_favorite"):
            value = 1 if value else 0
        elif field == "target_price":
            value = float(value) if value is not None else None
        elif field in ("interval_minutes", "max_pages"):
            value = int(value)
        elif isinstance(value, str):
            value = value.strip()
        sets.append(f"{column} = ?")
        params.append(value)
    if patch.get("enabled") is True and not existing["enabled"]:
        sets.append("next_crawl_at = ?")
        params.append(to_iso(now))
    sets.append("updated_at = ?")
    params.append(to_iso(now))
    params.append(monitor_id)
    conn.execute(f"UPDATE monitors SET {', '.join(sets)} WHERE id = ?", params)
    return get_monitor(conn, monitor_id)


def delete_monitor(conn: sqlite3.Connection, monitor_id: int) -> bool:
    cur = conn.execute("DELETE FROM monitors WHERE id = ?", (monitor_id,))
    return cur.rowcount > 0


def _history_map(conn: sqlite3.Connection, listing_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    if not listing_ids:
        return {}
    placeholders = ",".join("?" for _ in listing_ids)
    rows = conn.execute(
        f"SELECT listing_id, price, observed_at FROM listing_price_history "
        f"WHERE listing_id IN ({placeholders}) ORDER BY listing_id ASC, observed_at ASC, id ASC",
        listing_ids,
    ).fetchall()
    result: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        result.setdefault(int(row["listing_id"]), []).append(
            {"price": float(row["price"]), "observed_at": row["observed_at"]}
        )
    for key, history in result.items():
        if len(history) > 40:
            result[key] = history[-40:]
    return result


def _listing_row(row: sqlite3.Row, history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    result = dict(row)
    result["price"] = float(result["price"])
    if result.get("ended_price") is not None:
        result["ended_price"] = float(result["ended_price"])
    if result.get("favorite_price") is not None:
        result["favorite_price"] = float(result["favorite_price"])
    if result.get("original_price") is not None:
        result["original_price"] = float(result["original_price"])
    result["is_favorite"] = bool(result.get("is_favorite"))
    result["estimated"] = bool(result.get("estimated"))
    status = result.get("status") or "active"
    display_price = result["price"]
    if status != "active" and result.get("ended_price") is not None:
        display_price = float(result["ended_price"])
    result["display_price"] = float(display_price)
    result["history"] = history or []
    return result


def list_listings(
    conn: sqlite3.Connection,
    monitor_id: int,
    *,
    status: str = "active",
    sort: str = "price_asc",
    favorite_only: bool = False,
    q: str = "",
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    where = ["l.monitor_id = ?"]
    params: list[Any] = [monitor_id]
    if status == "active":
        where.append("l.status = 'active'")
    elif status == "sold":
        where.append("l.status = 'sold'")
    elif status == "delisted":
        where.append("l.status = 'delisted'")
    elif status == "unverified":
        where.append("l.status = 'unverified'")
    elif status == "ended":
        where.append("l.status IN ('sold', 'delisted', 'unverified')")
    elif status == "excluded":
        where.append("l.status = 'excluded'")
    if favorite_only:
        where.append("l.is_favorite = 1")
    q = (q or "").strip()
    if q:
        where.append("(l.title LIKE ? OR l.seller_name LIKE ? OR l.location LIKE ?)")
        like = f"%{q}%"
        params.extend([like, like, like])
    where_sql = " AND ".join(where)
    order_sql = SORT_SQL.get(sort, SORT_SQL["price_asc"])
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    total = int(conn.execute(f"SELECT COUNT(*) AS c FROM listings l WHERE {where_sql}", params).fetchone()["c"])
    rows = conn.execute(
        f"""
        SELECT l.*, m.name AS monitor_name, m.keyword AS monitor_keyword, m.target_price AS monitor_target_price,
               m.source AS monitor_source, m.category AS monitor_category
        FROM listings l JOIN monitors m ON m.id = l.monitor_id
        WHERE {where_sql}
        ORDER BY {order_sql}
        LIMIT ? OFFSET ?
        """,
        [*params, limit, offset],
    ).fetchall()
    histories = _history_map(conn, [int(row["id"]) for row in rows])
    items = [_listing_row(row, histories.get(int(row["id"]), [])) for row in rows]
    counts_row = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END), 0) AS active,
            COALESCE(SUM(CASE WHEN status = 'sold' THEN 1 ELSE 0 END), 0) AS sold,
            COALESCE(SUM(CASE WHEN status = 'delisted' THEN 1 ELSE 0 END), 0) AS delisted,
            COALESCE(SUM(CASE WHEN status = 'unverified' THEN 1 ELSE 0 END), 0) AS unverified,
            COALESCE(SUM(CASE WHEN status = 'excluded' THEN 1 ELSE 0 END), 0) AS excluded,
            COALESCE(SUM(CASE WHEN is_favorite = 1 THEN 1 ELSE 0 END), 0) AS favorites
        FROM listings WHERE monitor_id = ?
        """,
        (monitor_id,),
    ).fetchone()
    return {
        "items": items,
        "total": total,
        "counts": {
            "active": int(counts_row["active"]),
            "sold": int(counts_row["sold"]),
            "delisted": int(counts_row["delisted"]),
            "unverified": int(counts_row["unverified"]),
            "excluded": int(counts_row["excluded"]),
            "favorites": int(counts_row["favorites"]),
        },
    }


def get_listing(conn: sqlite3.Connection, listing_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT l.*, m.name AS monitor_name, m.keyword AS monitor_keyword, m.target_price AS monitor_target_price,
               m.source AS monitor_source, m.category AS monitor_category
        FROM listings l JOIN monitors m ON m.id = l.monitor_id WHERE l.id = ?
        """,
        (listing_id,),
    ).fetchone()
    if row is None:
        return None
    history_rows = conn.execute(
        "SELECT price, observed_at FROM listing_price_history WHERE listing_id = ? ORDER BY observed_at ASC, id ASC",
        (listing_id,),
    ).fetchall()
    history = [{"price": float(item["price"]), "observed_at": item["observed_at"]} for item in history_rows]
    result = _listing_row(row, history[-60:])
    tx = conn.execute(
        "SELECT id, price, kind, estimated, occurred_at FROM transactions WHERE listing_id = ? ORDER BY occurred_at DESC LIMIT 1",
        (listing_id,),
    ).fetchone()
    result["transaction"] = dict(tx) if tx else None
    if result["transaction"] is not None:
        result["transaction"]["price"] = float(result["transaction"]["price"])
        result["transaction"]["estimated"] = bool(result["transaction"]["estimated"])
    if history:
        first_price = history[0]["price"]
        delta, pct = price_change(result["display_price"], first_price)
        result["delta_since_first"] = delta
        result["delta_since_first_pct"] = pct
    else:
        result["delta_since_first"] = None
        result["delta_since_first_pct"] = None
    return result


def toggle_listing_favorite(
    conn: sqlite3.Connection,
    listing_id: int,
    favorite: bool | None,
    now: datetime,
) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if row is None:
        return None
    current = bool(row["is_favorite"])
    target = (not current) if favorite is None else bool(favorite)
    if target and not current:
        display = float(row["ended_price"]) if row["status"] != "active" and row["ended_price"] is not None else float(row["price"])
        conn.execute(
            "UPDATE listings SET is_favorite = 1, favorite_at = ?, favorite_price = ? WHERE id = ?",
            (to_iso(now), display, listing_id),
        )
    elif not target and current:
        conn.execute(
            "UPDATE listings SET is_favorite = 0, favorite_at = NULL, favorite_price = NULL WHERE id = ?",
            (listing_id,),
        )
    updated = conn.execute(
        "SELECT id, is_favorite, favorite_at, favorite_price FROM listings WHERE id = ?", (listing_id,)
    ).fetchone()
    return {
        "id": int(updated["id"]),
        "is_favorite": bool(updated["is_favorite"]),
        "favorite_at": updated["favorite_at"],
        "favorite_price": float(updated["favorite_price"]) if updated["favorite_price"] is not None else None,
    }


def set_listing_excluded(conn: sqlite3.Connection, listing_id: int, excluded: bool) -> bool:
    """手动排除 / 恢复挂牌：排除后不再计入在售，后续巡检也不会把它加回来。"""
    row = conn.execute("SELECT id, status FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if row is None:
        return False
    if excluded:
        conn.execute(
            "UPDATE listings SET status = 'excluded', is_favorite = 0, favorite_at = NULL, favorite_price = NULL, "
            "ended_at = NULL, ended_price = NULL, estimated = 0 WHERE id = ?",
            (listing_id,),
        )
    elif row["status"] == "excluded":
        conn.execute("UPDATE listings SET status = 'active' WHERE id = ?", (listing_id,))
    return True


def list_unverified_listings(conn: sqlite3.Connection, monitor_id: int, limit: int = 20) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, monitor_id, platform_item_id, title, ended_at, ended_price FROM listings "
        "WHERE monitor_id = ? AND status = 'unverified' ORDER BY ended_at DESC, id DESC LIMIT ?",
        (monitor_id, max(1, min(int(limit), 200))),
    ).fetchall()
    return [dict(row) for row in rows]


def apply_verified_listing_status(
    conn: sqlite3.Connection,
    listing_id: int,
    status: str,
    now: datetime,
) -> bool:
    if status not in ("sold", "delisted", "online"):
        return False
    row = conn.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if row is None:
        return False
    iso = to_iso(now)
    if status == "online":
        conn.execute(
            "UPDATE listings SET status = 'active', ended_at = NULL, ended_price = NULL, estimated = 0 WHERE id = ?",
            (listing_id,),
        )
        conn.execute("DELETE FROM transactions WHERE listing_id = ? AND kind = 'unverified'", (listing_id,))
        return True
    conn.execute("UPDATE listings SET status = ?, estimated = 0 WHERE id = ?", (status, listing_id))
    cur = conn.execute(
        "UPDATE transactions SET kind = ?, estimated = 0 WHERE listing_id = ? AND kind = 'unverified'",
        (status, listing_id),
    )
    if cur.rowcount == 0:
        price = row["ended_price"] if row["ended_price"] is not None else row["price"]
        occurred = row["ended_at"] or iso
        conn.execute(
            "INSERT INTO transactions(monitor_id, listing_id, title, price, kind, estimated, occurred_at) "
            "VALUES (?, ?, ?, ?, ?, 0, ?)",
            (int(row["monitor_id"]), listing_id, row["title"], float(price), status, occurred),
        )
    return True


def apply_detail_verification(
    conn: sqlite3.Connection,
    listing_id: int,
    status: str,
    now: datetime,
) -> bool:
    """低频详情核实结果落到在售挂牌：sold/delisted 结束挂牌并记一笔成交/下架，online 保持不动。"""
    if status not in ("sold", "delisted", "online"):
        return False
    row = conn.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if row is None:
        return False
    if status == "online":
        return True
    if row["status"] != "active":
        return False
    iso = to_iso(now)
    price = float(row["price"])
    conn.execute(
        "UPDATE listings SET status = ?, ended_at = ?, ended_price = ?, estimated = 0 WHERE id = ?",
        (status, iso, price, listing_id),
    )
    conn.execute(
        "INSERT INTO transactions(monitor_id, listing_id, title, price, kind, estimated, occurred_at) "
        "VALUES (?, ?, ?, ?, ?, 0, ?)",
        (int(row["monitor_id"]), listing_id, row["title"], price, status, iso),
    )
    if status == "sold":
        conn.execute(
            "UPDATE snapshots SET sold_count = sold_count + 1 "
            "WHERE id = (SELECT id FROM snapshots WHERE monitor_id = ? ORDER BY captured_at DESC, id DESC LIMIT 1)",
            (int(row["monitor_id"]),),
        )
    return True


def toggle_monitor_favorite(
    conn: sqlite3.Connection,
    monitor_id: int,
    favorite: bool | None,
    now: datetime,
) -> dict[str, Any] | None:
    row = conn.execute("SELECT id, is_favorite FROM monitors WHERE id = ?", (monitor_id,)).fetchone()
    if row is None:
        return None
    target = (not bool(row["is_favorite"])) if favorite is None else bool(favorite)
    conn.execute(
        "UPDATE monitors SET is_favorite = ?, updated_at = ? WHERE id = ?",
        (1 if target else 0, to_iso(now), monitor_id),
    )
    return {"id": monitor_id, "is_favorite": target}


def _latest_snapshot(conn: sqlite3.Connection, monitor_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM snapshots WHERE monitor_id = ? ORDER BY captured_at DESC, id DESC LIMIT 1",
        (monitor_id,),
    ).fetchone()
    return _snapshot_dict(row)


def _previous_snapshot(conn: sqlite3.Connection, monitor_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM snapshots WHERE monitor_id = ? ORDER BY captured_at DESC, id DESC LIMIT 1 OFFSET 1",
        (monitor_id,),
    ).fetchone()
    return _snapshot_dict(row)


def _latest_deal(conn: sqlite3.Connection, monitor_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT t.id, t.listing_id, t.monitor_id, t.title, t.price, t.kind, t.estimated, t.occurred_at,
               m.name AS monitor_name, l.platform_item_id, l.item_url
        FROM transactions t
        JOIN monitors m ON m.id = t.monitor_id
        LEFT JOIN listings l ON l.id = t.listing_id
        WHERE t.monitor_id = ? AND t.kind = 'sold'
        ORDER BY t.occurred_at DESC, t.id DESC LIMIT 1
        """,
        (monitor_id,),
    ).fetchone()
    if row is None:
        return None
    deal = dict(row)
    deal["price"] = float(deal["price"])
    deal["estimated"] = bool(deal["estimated"])
    return deal


def _count_since(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...]) -> int:
    row = conn.execute(sql, params).fetchone()
    return int(row[0] or 0) if row else 0


def monitor_with_stats(conn: sqlite3.Connection, monitor: dict[str, Any], now: datetime) -> dict[str, Any]:
    monitor_id = int(monitor["id"])
    latest = _latest_snapshot(conn, monitor_id)
    previous = _previous_snapshot(conn, monitor_id)
    active_rows = conn.execute(
        "SELECT id, title, price, seller_name, location, item_url, image_url, want_count, condition, first_seen_at "
        "FROM listings WHERE monitor_id = ? AND status = 'active' ORDER BY price ASC, id ASC",
        (monitor_id,),
    ).fetchall()
    active_prices = [float(r["price"]) for r in active_rows]
    live_summary = summarize_prices(active_prices)
    lowest_listing = None
    if active_rows:
        lowest = active_rows[0]
        lowest_listing = {
            "id": int(lowest["id"]),
            "title": lowest["title"],
            "price": float(lowest["price"]),
            "seller_name": lowest["seller_name"],
            "location": lowest["location"],
            "item_url": lowest["item_url"],
            "image_url": lowest["image_url"],
            "want_count": int(lowest["want_count"] or 0),
            "condition": lowest["condition"],
            "first_seen_at": lowest["first_seen_at"],
        }
    stats: dict[str, Any] = {
        "active_count": len(active_rows),
        "avg_price": latest["avg_price"] if latest and latest["avg_price"] is not None else live_summary["avg_price"],
        "median_price": latest["median_price"] if latest and latest["median_price"] is not None else live_summary["median_price"],
        "min_price": live_summary["min_price"] if live_summary["min_price"] is not None else (latest["min_price"] if latest else None),
        "max_price": latest["max_price"] if latest and latest["max_price"] is not None else live_summary["max_price"],
        "p25_price": latest["p25_price"] if latest and latest["p25_price"] is not None else live_summary["p25_price"],
        "p75_price": latest["p75_price"] if latest and latest["p75_price"] is not None else live_summary["p75_price"],
        "sold_avg_price": latest["sold_avg_price"] if latest else None,
        "avg_want": latest["avg_want"] if latest else None,
        "captured_at": latest["captured_at"] if latest else None,
        "samples": latest is not None,
    }
    delta_amount, delta_pct = price_change(
        stats["avg_price"], previous["avg_price"] if previous else None
    )
    stats["delta_amount"] = delta_amount
    stats["delta_pct"] = delta_pct

    since_24h = to_iso(now - timedelta(hours=24))
    new_24h = _count_since(
        conn,
        "SELECT COUNT(*) FROM listings WHERE monitor_id = ? AND first_seen_at >= ?",
        (monitor_id, since_24h),
    )
    sold_24h = _count_since(
        conn,
        "SELECT COUNT(*) FROM transactions WHERE monitor_id = ? AND kind = 'sold' AND occurred_at >= ?",
        (monitor_id, since_24h),
    )
    delisted_24h = _count_since(
        conn,
        "SELECT COUNT(*) FROM transactions WHERE monitor_id = ? AND kind = 'delisted' AND occurred_at >= ?",
        (monitor_id, since_24h),
    )
    unverified_count = _count_since(
        conn,
        "SELECT COUNT(*) FROM listings WHERE monitor_id = ? AND status = 'unverified'",
        (monitor_id,),
    )
    below_target = 0
    if monitor.get("target_price") is not None:
        below_target = sum(1 for price in active_prices if price <= float(monitor["target_price"]))
    spark_rows = conn.execute(
        "SELECT avg_price FROM snapshots WHERE monitor_id = ? AND avg_price IS NOT NULL "
        "ORDER BY captured_at DESC, id DESC LIMIT 14",
        (monitor_id,),
    ).fetchall()
    sparkline = [float(r["avg_price"]) for r in reversed(spark_rows)]
    last_run_row = conn.execute(
        "SELECT id, status, source, trigger, started_at, finished_at, pages, items_found, new_items, price_changes, ended_items, message "
        "FROM crawl_runs WHERE monitor_id = ? ORDER BY id DESC LIMIT 1",
        (monitor_id,),
    ).fetchone()
    result = dict(monitor)
    result.update(
        {
            "stats": stats,
            "lowest_listing": lowest_listing,
            "last_deal": _latest_deal(conn, monitor_id),
            "last_run": dict(last_run_row) if last_run_row else None,
            "new_24h": new_24h,
            "sold_24h": sold_24h,
            "delisted_24h": delisted_24h,
            "unverified_count": unverified_count,
            "below_target": below_target,
            "sparkline": sparkline,
            "has_data": latest is not None,
        }
    )
    return result


def list_monitors_with_stats(conn: sqlite3.Connection, now: datetime) -> list[dict[str, Any]]:
    return [monitor_with_stats(conn, monitor, now) for monitor in list_monitors(conn)]


def get_snapshots(conn: sqlite3.Connection, monitor_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM snapshots WHERE monitor_id = ? ORDER BY captured_at ASC, id ASC LIMIT 2000",
        (monitor_id,),
    ).fetchall()
    return [_snapshot_dict(row) or {} for row in rows]


def get_transactions(
    conn: sqlite3.Connection,
    *,
    monitor_id: int | None = None,
    since: str | None = None,
    limit: int | None = 50,
    ascending: bool = False,
) -> list[dict[str, Any]]:
    where: list[str] = []
    params: list[Any] = []
    if monitor_id is not None:
        where.append("t.monitor_id = ?")
        params.append(monitor_id)
    if since is not None:
        where.append("t.occurred_at >= ?")
        params.append(since)
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    order = "ASC" if ascending else "DESC"
    limit_sql = ""
    if limit is not None:
        limit_sql = f" LIMIT {max(1, min(int(limit), 1000))}"
    rows = conn.execute(
        f"""
        SELECT t.id, t.monitor_id, t.listing_id, t.title, t.price, t.kind, t.estimated, t.occurred_at,
               m.name AS monitor_name, m.source AS monitor_source, m.target_price AS monitor_target_price,
               l.platform_item_id, l.item_url, l.image_url, l.location, l.seller_name
        FROM transactions t
        JOIN monitors m ON m.id = t.monitor_id
        LEFT JOIN listings l ON l.id = t.listing_id
        {where_sql}
        ORDER BY t.occurred_at {order}, t.id {order}
        {limit_sql}
        """,
        params,
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["price"] = float(item["price"])
        item["estimated"] = bool(item["estimated"])
        result.append(item)
    return result


def get_frequency(conn: sqlite3.Connection, monitor_id: int, now: datetime) -> dict[str, Any]:
    since_24h = to_iso(now - timedelta(hours=24))
    since_7d = to_iso(now - timedelta(days=7))
    since_30d = to_iso(now - timedelta(days=30))
    active_now = _count_since(
        conn, "SELECT COUNT(*) FROM listings WHERE monitor_id = ? AND status = 'active'", (monitor_id,)
    )
    new_24h = _count_since(
        conn,
        "SELECT COUNT(*) FROM listings WHERE monitor_id = ? AND status != 'excluded' AND first_seen_at >= ?",
        (monitor_id, since_24h),
    )
    new_7d = _count_since(
        conn,
        "SELECT COUNT(*) FROM listings WHERE monitor_id = ? AND status != 'excluded' AND first_seen_at >= ?",
        (monitor_id, since_7d),
    )
    tx_row_24 = conn.execute(
        "SELECT COUNT(*) AS c, AVG(price) AS a FROM transactions WHERE monitor_id = ? AND kind = 'sold' AND occurred_at >= ?",
        (monitor_id, since_24h),
    ).fetchone()
    tx_row_7 = conn.execute(
        "SELECT COUNT(*) AS c, AVG(price) AS a FROM transactions WHERE monitor_id = ? AND kind = 'sold' AND occurred_at >= ?",
        (monitor_id, since_7d),
    ).fetchone()
    delisted_row_24 = conn.execute(
        "SELECT COUNT(*) AS c FROM transactions WHERE monitor_id = ? AND kind = 'delisted' AND occurred_at >= ?",
        (monitor_id, since_24h),
    ).fetchone()
    delisted_row_7 = conn.execute(
        "SELECT COUNT(*) AS c FROM transactions WHERE monitor_id = ? AND kind = 'delisted' AND occurred_at >= ?",
        (monitor_id, since_7d),
    ).fetchone()
    duration_rows = conn.execute(
        "SELECT first_seen_at, ended_at FROM listings "
        "WHERE monitor_id = ? AND status = 'sold' AND ended_at IS NOT NULL AND ended_at >= ?",
        (monitor_id, since_30d),
    ).fetchall()
    durations: list[float] = []
    for row in duration_rows:
        try:
            days = (parse_dt(row["ended_at"]) - parse_dt(row["first_seen_at"])).total_seconds() / 86400.0
        except Exception:
            continue
        if 0 <= days <= 60:
            durations.append(days)
    avg_days = sum(durations) / len(durations) if durations else None
    return compute_frequency_summary(
        active_now=active_now,
        new_24h=new_24h,
        ended_24h=int(tx_row_24["c"] or 0),
        new_7d=new_7d,
        ended_7d=int(tx_row_7["c"] or 0),
        avg_days_to_sell=avg_days,
        tx_avg_24h=float(tx_row_24["a"]) if tx_row_24["a"] is not None else None,
        tx_avg_7d=float(tx_row_7["a"]) if tx_row_7["a"] is not None else None,
        delisted_24h=int(delisted_row_24["c"] or 0),
        delisted_7d=int(delisted_row_7["c"] or 0),
    )


def get_series(conn: sqlite3.Connection, monitor: dict[str, Any], range_key: str, now: datetime) -> dict[str, Any]:
    monitor_id = int(monitor["id"])
    snapshots = get_snapshots(conn, monitor_id)
    result = aggregate_series(snapshots, range_key, now)
    result["frequency"] = get_frequency(conn, monitor_id, now)
    result["target_price"] = monitor.get("target_price")
    result["monitor_id"] = monitor_id
    return result


def get_overview(conn: sqlite3.Connection, now: datetime) -> dict[str, Any]:
    since_24h = to_iso(now - timedelta(hours=24))
    monitors_total = _count_since(conn, "SELECT COUNT(*) FROM monitors", ())
    monitors_enabled = _count_since(conn, "SELECT COUNT(*) FROM monitors WHERE enabled = 1", ())
    favorite_monitors = _count_since(conn, "SELECT COUNT(*) FROM monitors WHERE is_favorite = 1", ())
    active_listings = _count_since(conn, "SELECT COUNT(*) FROM listings WHERE status = 'active'", ())
    tracked_listings = _count_since(conn, "SELECT COUNT(*) FROM listings WHERE status != 'excluded'", ())
    favorite_listings = _count_since(conn, "SELECT COUNT(*) FROM listings WHERE is_favorite = 1", ())
    new_24h = _count_since(conn, "SELECT COUNT(*) FROM listings WHERE status != 'excluded' AND first_seen_at >= ?", (since_24h,))
    tx_24 = conn.execute(
        "SELECT COUNT(*) AS c, AVG(price) AS a FROM transactions WHERE kind = 'sold' AND occurred_at >= ?",
        (since_24h,),
    ).fetchone()
    delisted_24 = _count_since(
        conn,
        "SELECT COUNT(*) FROM transactions WHERE kind = 'delisted' AND occurred_at >= ?",
        (since_24h,),
    )
    total_tx = _count_since(conn, "SELECT COUNT(*) FROM transactions WHERE kind = 'sold'", ())
    total_delisted = _count_since(conn, "SELECT COUNT(*) FROM transactions WHERE kind = 'delisted'", ())
    avg_all_row = conn.execute("SELECT AVG(price) AS a FROM listings WHERE status = 'active'").fetchone()
    target_hits_row = conn.execute(
        """
        SELECT COUNT(*) AS c FROM listings l JOIN monitors m ON m.id = l.monitor_id
        WHERE l.status = 'active' AND m.target_price IS NOT NULL AND l.price <= m.target_price
        """
    ).fetchone()
    latest_run = conn.execute(
        "SELECT id, monitor_id, monitor_name, status, finished_at, message FROM crawl_runs WHERE status != 'running' "
        "ORDER BY id DESC LIMIT 1"
    ).fetchone()
    latest_snapshot_row = conn.execute("SELECT MAX(captured_at) AS t FROM snapshots").fetchone()
    hit_rows = conn.execute(
        """
        SELECT l.id AS listing_id, l.monitor_id, l.title, l.price, l.item_url, l.seller_name, l.location,
               m.name AS monitor_name, m.source AS monitor_source, m.target_price
        FROM listings l JOIN monitors m ON m.id = l.monitor_id
        WHERE l.status = 'active' AND m.target_price IS NOT NULL AND l.price <= m.target_price
        ORDER BY (m.target_price - l.price) DESC, l.price ASC LIMIT 8
        """
    ).fetchall()
    target_hits = []
    for row in hit_rows:
        item = dict(row)
        item["price"] = float(item["price"])
        item["target_price"] = float(item["target_price"])
        item["gap"] = round(item["target_price"] - item["price"], 2)
        target_hits.append(item)
    summary = {
        "monitors_total": monitors_total,
        "monitors_enabled": monitors_enabled,
        "favorite_monitors": favorite_monitors,
        "favorite_listings": favorite_listings,
        "favorites_total": favorite_monitors + favorite_listings,
        "active_listings": active_listings,
        "tracked_listings": tracked_listings,
        "new_24h": new_24h,
        "sold_24h": int(tx_24["c"] or 0),
        "delisted_24h": delisted_24,
        "tx_avg_24h": float(tx_24["a"]) if tx_24["a"] is not None else None,
        "total_transactions": total_tx,
        "total_delisted": total_delisted,
        "avg_active_price": float(avg_all_row["a"]) if avg_all_row and avg_all_row["a"] is not None else None,
        "target_hits": int(target_hits_row["c"] or 0),
        "latest_snapshot_at": latest_snapshot_row["t"] if latest_snapshot_row else None,
        "latest_run": dict(latest_run) if latest_run else None,
    }
    return {"summary": summary, "target_hits": target_hits}


def get_favorites(conn: sqlite3.Connection, now: datetime) -> dict[str, Any]:
    monitor_rows = conn.execute(
        "SELECT * FROM monitors WHERE is_favorite = 1 ORDER BY updated_at DESC, id ASC"
    ).fetchall()
    monitors = [monitor_with_stats(conn, _monitor_row(row), now) for row in monitor_rows]
    listing_rows = conn.execute(
        """
        SELECT l.*, m.name AS monitor_name, m.keyword AS monitor_keyword, m.target_price AS monitor_target_price,
               m.source AS monitor_source, m.category AS monitor_category
        FROM listings l JOIN monitors m ON m.id = l.monitor_id
        WHERE l.is_favorite = 1 AND l.status != 'excluded' ORDER BY l.favorite_at DESC, l.id DESC
        """
    ).fetchall()
    histories = _history_map(conn, [int(row["id"]) for row in listing_rows])
    listings: list[dict[str, Any]] = []
    for row in listing_rows:
        item = _listing_row(row, histories.get(int(row["id"]), []))
        fav_price = item.get("favorite_price")
        delta, pct = price_change(item["display_price"], fav_price)
        item["delta_since_favorite"] = delta
        item["delta_since_favorite_pct"] = pct
        item["below_target"] = bool(
            item["status"] == "active"
            and item.get("monitor_target_price") is not None
            and item["price"] <= float(item["monitor_target_price"])
        )
        listings.append(item)
    return {"monitors": monitors, "listings": listings}


def _in_finished_price_window(price: float, price_window: tuple[str, float] | None) -> bool:
    """价格排序下，翻页上限截断的结果窗口之外是否仍可判定该挂牌本应出现。

    价格升序时扫描窗口覆盖最低价的连续区间：价格严格低于窗口最高价却未出现 → 纳入详情核实候选；
    价格降序时同理。边界价可能与窗口末端同价商品互换位置，因此用严格不等号排除。
    """
    if price_window is None:
        return False
    direction, boundary = price_window
    if direction == "asc":
        return price < boundary
    if direction == "desc":
        return price > boundary
    return False


def list_end_candidates(
    conn: sqlite3.Connection,
    monitor_id: int,
    seen_item_ids: set[str],
    *,
    complete: bool,
    price_window: tuple[str, float] | None = None,
) -> list[dict[str, Any]]:
    if not complete and price_window is None:
        return []
    rows = conn.execute(
        "SELECT id, platform_item_id, title, price, last_seen_at FROM listings WHERE monitor_id = ? AND status = 'active'",
        (monitor_id,),
    ).fetchall()
    candidates: list[dict[str, Any]] = []
    for row in rows:
        item_id = str(row["platform_item_id"])
        if item_id in seen_item_ids:
            continue
        price = float(row["price"])
        if not complete and not _in_finished_price_window(price, price_window):
            continue
        candidates.append(dict(row))
    return candidates


def apply_crawl_results(
    conn: sqlite3.Connection,
    monitor: dict[str, Any],
    items: list[ListingDTO],
    *,
    complete: bool,
    now: datetime,
    estimated: bool,
    price_window: tuple[str, float] | None = None,
    end_statuses: dict[str, str] | None = None,
    expired_delist_ids: set[str] | None = None,
) -> dict[str, int]:
    monitor_id = int(monitor["id"])
    iso = to_iso(now)
    rows = conn.execute("SELECT * FROM listings WHERE monitor_id = ?", (monitor_id,)).fetchall()
    existing = {str(row["platform_item_id"]): row for row in rows}
    seen: set[str] = set()
    new_items = 0
    price_changes = 0
    updated_meta = 0
    for dto in items:
        item_id = str(dto.platform_item_id)
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)
        price = round(float(dto.price), 2)
        row = existing.get(item_id)
        if row is not None and row["status"] == "excluded":
            # 已被手动排除：保持排除状态，既不恢复在售，也不重复计入新挂牌
            continue
        if row is None:
            cur = conn.execute(
                """
                INSERT INTO listings(
                    monitor_id, platform_item_id, title, price, original_price, image_url, item_url,
                    seller_name, seller_id, location, condition, want_count, status,
                    first_seen_at, last_seen_at, published_at, price_changed_at, estimated
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)
                """,
                (
                    monitor_id,
                    item_id,
                    dto.title or item_id,
                    price,
                    dto.original_price,
                    dto.image_url or "",
                    dto.item_url or "",
                    dto.seller_name or "",
                    dto.seller_id or "",
                    dto.location or "",
                    dto.condition or "",
                    int(dto.want_count or 0),
                    iso,
                    iso,
                    dto.published_at or "",
                    iso,
                    1 if estimated else 0,
                ),
            )
            listing_id = int(cur.lastrowid)
            conn.execute(
                "INSERT INTO listing_price_history(listing_id, price, observed_at) VALUES (?, ?, ?)",
                (listing_id, price, iso),
            )
            new_items += 1
            continue

        listing_id = int(row["id"])
        old_price = float(row["price"])
        if row["status"] != "active":
            conn.execute(
                """
                UPDATE listings SET status = 'active', ended_at = NULL, ended_price = NULL, estimated = ?,
                    title = ?, price = ?, original_price = ?, image_url = ?, item_url = ?, seller_name = ?,
                    seller_id = ?, location = ?, condition = ?, want_count = ?, first_seen_at = ?,
                    last_seen_at = ?, published_at = ?, price_changed_at = ?
                WHERE id = ?
                """,
                (
                    1 if estimated else 0,
                    dto.title or row["title"],
                    price,
                    dto.original_price,
                    dto.image_url or "",
                    dto.item_url or "",
                    dto.seller_name or "",
                    dto.seller_id or "",
                    dto.location or "",
                    dto.condition or "",
                    int(dto.want_count or 0),
                    iso,
                    iso,
                    dto.published_at or row["published_at"] or "",
                    iso,
                    listing_id,
                ),
            )
            conn.execute(
                "INSERT INTO listing_price_history(listing_id, price, observed_at) VALUES (?, ?, ?)",
                (listing_id, price, iso),
            )
            new_items += 1
            continue

        changed = abs(price - old_price) >= 0.01
        if changed:
            conn.execute(
                """
                UPDATE listings SET title = ?, price = ?, original_price = ?, image_url = ?, item_url = ?,
                    seller_name = ?, seller_id = ?, location = ?, condition = ?, want_count = ?,
                    last_seen_at = ?, published_at = ?, price_changed_at = ?
                WHERE id = ?
                """,
                (
                    dto.title or row["title"],
                    price,
                    dto.original_price,
                    dto.image_url or "",
                    dto.item_url or "",
                    dto.seller_name or "",
                    dto.seller_id or "",
                    dto.location or "",
                    dto.condition or "",
                    int(dto.want_count or 0),
                    iso,
                    dto.published_at or row["published_at"] or "",
                    iso,
                    listing_id,
                ),
            )
            conn.execute(
                "INSERT INTO listing_price_history(listing_id, price, observed_at) VALUES (?, ?, ?)",
                (listing_id, price, iso),
            )
            price_changes += 1
        else:
            conn.execute(
                """
                UPDATE listings SET title = ?, image_url = ?, item_url = ?, seller_name = ?, seller_id = ?,
                    location = ?, condition = ?, want_count = ?, last_seen_at = ?, published_at = ?
                WHERE id = ?
                """,
                (
                    dto.title or row["title"],
                    dto.image_url or row["image_url"] or "",
                    dto.item_url or row["item_url"] or "",
                    dto.seller_name or row["seller_name"] or "",
                    dto.seller_id or row["seller_id"] or "",
                    dto.location or row["location"] or "",
                    dto.condition or row["condition"] or "",
                    int(dto.want_count or 0),
                    iso,
                    dto.published_at or row["published_at"] or "",
                    listing_id,
                ),
            )
            updated_meta += 1

    ended_items = 0
    sold_items = 0
    delisted_items = 0
    if complete or price_window is not None:
        for item_id, row in existing.items():
            if row["status"] != "active" or item_id in seen:
                continue
            price = float(row["price"])
            if not complete and not _in_finished_price_window(price, price_window):
                continue
            if expired_delist_ids and item_id in expired_delist_ids:
                # 超过核实时限未再出现的旧挂牌：不再请求详情，直接按已下架结束
                end_status = "delisted"
            elif end_statuses is not None:
                end_status = end_statuses.get(item_id)
                if end_status not in ("sold", "delisted"):
                    continue
            else:
                end_status = "sold"
            conn.execute(
                "UPDATE listings SET status = ?, ended_at = ?, ended_price = ?, estimated = ?, last_seen_at = ? "
                "WHERE id = ?",
                (end_status, iso, price, 1 if estimated else 0, iso, int(row["id"])),
            )
            conn.execute(
                "INSERT INTO transactions(monitor_id, listing_id, title, price, kind, estimated, occurred_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (monitor_id, int(row["id"]), row["title"], price, end_status, 1 if estimated else 0, iso),
            )
            ended_items += 1
            if end_status == "sold":
                sold_items += 1
            else:
                delisted_items += 1
    return {
        "items_found": len(seen),
        "new_items": new_items,
        "price_changes": price_changes,
        "updated_meta": updated_meta,
        "ended_items": ended_items,
        "sold_items": sold_items,
        "delisted_items": delisted_items,
    }


def create_snapshot(
    conn: sqlite3.Connection,
    monitor: dict[str, Any],
    *,
    run_id: int | None,
    now: datetime,
    new_count: int,
    sold_count: int,
) -> dict[str, Any]:
    monitor_id = int(monitor["id"])
    iso = to_iso(now)
    rows = conn.execute(
        "SELECT price, want_count FROM listings WHERE monitor_id = ? AND status = 'active'", (monitor_id,)
    ).fetchall()
    summary = summarize_prices(float(row["price"]) for row in rows)
    wants = [float(row["want_count"] or 0) for row in rows]
    avg_want = round(sum(wants) / len(wants), 2) if wants else 0.0
    since_24h = to_iso(now - timedelta(hours=24))
    sold_row = conn.execute(
        "SELECT AVG(price) AS a FROM transactions WHERE monitor_id = ? AND kind = 'sold' AND occurred_at >= ? AND occurred_at <= ?",
        (monitor_id, since_24h, iso),
    ).fetchone()
    sold_avg = float(sold_row["a"]) if sold_row and sold_row["a"] is not None else None
    cur = conn.execute(
        """
        INSERT INTO snapshots(
            monitor_id, captured_at, active_count, new_count, sold_count, avg_price, median_price,
            min_price, max_price, p25_price, p75_price, sold_avg_price, avg_want, source, run_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            monitor_id,
            iso,
            summary["count"],
            int(new_count),
            int(sold_count),
            summary["avg_price"],
            summary["median_price"],
            summary["min_price"],
            summary["max_price"],
            summary["p25_price"],
            summary["p75_price"],
            sold_avg,
            avg_want,
            monitor.get("source") or "demo",
            run_id,
        ),
    )
    row = conn.execute("SELECT * FROM snapshots WHERE id = ?", (int(cur.lastrowid),)).fetchone()
    return _snapshot_dict(row) or {}


def create_run(conn: sqlite3.Connection, monitor: dict[str, Any], trigger: str, now: datetime) -> int:
    cur = conn.execute(
        """
        INSERT INTO crawl_runs(monitor_id, monitor_name, trigger, source, status, started_at)
        VALUES (?, ?, ?, ?, 'running', ?)
        """,
        (int(monitor["id"]), monitor["name"], trigger, monitor.get("source") or "demo", to_iso(now)),
    )
    return int(cur.lastrowid)


def create_verify_run(
    conn: sqlite3.Connection,
    *,
    monitor_id: int | None,
    monitor_name: str,
    source: str,
    now: datetime,
) -> int:
    """详情核实批次记录，独立于巡检的 verify_runs / verify_logs 表。"""
    cur = conn.execute(
        "INSERT INTO verify_runs(monitor_id, monitor_name, source, status, started_at) "
        "VALUES (?, ?, ?, 'running', ?)",
        (monitor_id, monitor_name, source, to_iso(now)),
    )
    return int(cur.lastrowid)


def finish_verify_run(
    conn: sqlite3.Connection,
    run_id: int,
    *,
    status: str,
    started: datetime,
    now: datetime,
    message: str,
    checked: int = 0,
    sold: int = 0,
    delisted: int = 0,
    online: int = 0,
    details: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    duration_ms = max(0, int((now - started).total_seconds() * 1000))
    conn.execute(
        "UPDATE verify_runs SET status = ?, finished_at = ?, duration_ms = ?, checked = ?, sold = ?, "
        "delisted = ?, online = ?, message = ?, details_json = ? WHERE id = ?",
        (
            status,
            to_iso(now),
            duration_ms,
            checked,
            sold,
            delisted,
            online,
            message[:500],
            json.dumps(details or {}, ensure_ascii=False),
            run_id,
        ),
    )
    row = conn.execute("SELECT * FROM verify_runs WHERE id = ?", (run_id,)).fetchone()
    return _verify_run_row(row)


def _verify_run_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    try:
        item["details"] = json.loads(item.pop("details_json", "{}") or "{}")
    except json.JSONDecodeError:
        item["details"] = {}
    return item


def get_verify_runs(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM verify_runs ORDER BY id DESC LIMIT ?", (max(1, min(int(limit), 100)),)
    ).fetchall()
    return [_verify_run_row(row) or {} for row in rows]


def get_verify_runs_for_monitor(
    conn: sqlite3.Connection, monitor_id: int, limit: int = 10
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM verify_runs WHERE monitor_id = ? ORDER BY id DESC LIMIT ?",
        (monitor_id, max(1, min(int(limit), 100))),
    ).fetchall()
    return [_verify_run_row(row) or {} for row in rows]


def add_verify_log(
    conn: sqlite3.Connection,
    verify_run_id: int | None,
    level: str,
    message: str,
    now: datetime,
    *,
    monitor_id: int | None = None,
) -> None:
    conn.execute(
        "INSERT INTO verify_logs(verify_run_id, monitor_id, level, message, created_at) VALUES (?, ?, ?, ?, ?)",
        (verify_run_id, monitor_id, level, message, to_iso(now)),
    )


def get_verify_logs(
    conn: sqlite3.Connection,
    *,
    after_id: int = 0,
    limit: int = 120,
    run_id: int | None = None,
) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 300))
    where = ["l.id > ?"]
    params: list[Any] = [int(after_id)]
    if run_id is not None:
        where.append("l.verify_run_id = ?")
        params.append(int(run_id))
    where_sql = " AND ".join(where)
    if after_id > 0:
        rows = conn.execute(
            f"""
            SELECT l.*, m.name AS monitor_name FROM verify_logs l
            LEFT JOIN monitors m ON m.id = l.monitor_id
            WHERE {where_sql} ORDER BY l.id ASC LIMIT ?
            """,
            [*params, limit],
        ).fetchall()
    else:
        rows = conn.execute(
            f"""
            SELECT * FROM (
                SELECT l.*, m.name AS monitor_name FROM verify_logs l
                LEFT JOIN monitors m ON m.id = l.monitor_id
                WHERE {where_sql} ORDER BY l.id DESC LIMIT ?
            ) ORDER BY id ASC
            """,
            [*params, limit],
        ).fetchall()
    return [dict(row) for row in rows]


def finish_run(
    conn: sqlite3.Connection,
    run_id: int,
    *,
    status: str,
    started: datetime,
    now: datetime,
    message: str,
    pages: int = 0,
    items_found: int = 0,
    new_items: int = 0,
    price_changes: int = 0,
    ended_items: int = 0,
    details: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    duration_ms = max(0, int((now - started).total_seconds() * 1000))
    conn.execute(
        """
        UPDATE crawl_runs SET status = ?, finished_at = ?, duration_ms = ?, pages = ?, items_found = ?,
            new_items = ?, price_changes = ?, ended_items = ?, message = ?, details_json = ?
        WHERE id = ?
        """,
        (
            status,
            to_iso(now),
            duration_ms,
            pages,
            items_found,
            new_items,
            price_changes,
            ended_items,
            message[:500],
            json.dumps(details or {}, ensure_ascii=False),
            run_id,
        ),
    )
    row = conn.execute("SELECT * FROM crawl_runs WHERE id = ?", (run_id,)).fetchone()
    return dict(row) if row else None


def add_log(
    conn: sqlite3.Connection,
    level: str,
    message: str,
    now: datetime,
    *,
    run_id: int | None = None,
    monitor_id: int | None = None,
) -> int:
    cur = conn.execute(
        "INSERT INTO crawl_logs(run_id, monitor_id, level, message, created_at) VALUES (?, ?, ?, ?, ?)",
        (run_id, monitor_id, level, message, to_iso(now)),
    )
    return int(cur.lastrowid)


def get_logs(
    conn: sqlite3.Connection,
    *,
    after_id: int = 0,
    limit: int = 120,
    run_id: int | None = None,
) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 300))
    where = ["l.id > ?"]
    params: list[Any] = [int(after_id)]
    if run_id is not None:
        where.append("l.run_id = ?")
        params.append(int(run_id))
    where_sql = " AND ".join(where)
    if after_id > 0:
        rows = conn.execute(
            f"""
            SELECT l.*, m.name AS monitor_name FROM crawl_logs l
            LEFT JOIN monitors m ON m.id = l.monitor_id
            WHERE {where_sql} ORDER BY l.id ASC LIMIT ?
            """,
            [*params, limit],
        ).fetchall()
    else:
        rows = conn.execute(
            f"""
            SELECT * FROM (
                SELECT l.*, m.name AS monitor_name FROM crawl_logs l
                LEFT JOIN monitors m ON m.id = l.monitor_id
                WHERE {where_sql} ORDER BY l.id DESC LIMIT ?
            ) ORDER BY id ASC
            """,
            [*params, limit],
        ).fetchall()
    return [dict(row) for row in rows]


def _run_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    try:
        item["details"] = json.loads(item.pop("details_json", "{}") or "{}")
    except json.JSONDecodeError:
        item["details"] = {}
    return item


def get_run(conn: sqlite3.Connection, run_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM crawl_runs WHERE id = ?", (run_id,)).fetchone()
    return _run_row(row)


def get_runs(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM crawl_runs ORDER BY id DESC LIMIT ?", (max(1, min(int(limit), 100)),)
    ).fetchall()
    return [_run_row(row) or {} for row in rows]


def get_runs_for_monitor(conn: sqlite3.Connection, monitor_id: int, limit: int = 10) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM crawl_runs WHERE monitor_id = ? ORDER BY id DESC LIMIT ?",
        (monitor_id, max(1, min(int(limit), 100))),
    ).fetchall()
    return [_run_row(row) or {} for row in rows]


def reset_monitor_listings(conn: sqlite3.Connection, monitor_id: int) -> tuple[int, int]:
    """筛选规则更新后的首次巡检：清空此前抓到的全部挂牌，只保留收藏与手动排除的记录。

    返回 (删除条数, 保留的收藏/排除条数)。
    """
    keep = conn.execute(
        "SELECT COUNT(*) AS c FROM listings WHERE monitor_id = ? AND (is_favorite = 1 OR status = 'excluded')",
        (monitor_id,),
    ).fetchone()
    stale = "SELECT id FROM listings WHERE monitor_id = ? AND is_favorite = 0 AND status != 'excluded'"
    conn.execute(f"UPDATE transactions SET listing_id = NULL WHERE listing_id IN ({stale})", (monitor_id,))
    conn.execute(f"DELETE FROM listing_price_history WHERE listing_id IN ({stale})", (monitor_id,))
    cur = conn.execute(
        "DELETE FROM listings WHERE monitor_id = ? AND is_favorite = 0 AND status != 'excluded'",
        (monitor_id,),
    )
    return int(cur.rowcount or 0), int(keep["c"] if keep else 0)


def clear_monitor_data(conn: sqlite3.Connection, monitor_id: int) -> None:
    conn.execute("DELETE FROM transactions WHERE monitor_id = ?", (monitor_id,))
    conn.execute("DELETE FROM listings WHERE monitor_id = ?", (monitor_id,))
    conn.execute("DELETE FROM snapshots WHERE monitor_id = ?", (monitor_id,))


def recover_running_runs(conn: sqlite3.Connection, now: datetime) -> int:
    cur = conn.execute(
        "UPDATE crawl_runs SET status = 'failed', finished_at = ?, message = '服务重启，任务已中断' WHERE status = 'running'",
        (to_iso(now),),
    )
    conn.execute(
        "UPDATE verify_runs SET status = 'failed', finished_at = ?, message = '服务重启，任务已中断' WHERE status = 'running'",
        (to_iso(now),),
    )
    return int(cur.rowcount or 0)


def update_crawl_schedule(
    conn: sqlite3.Connection,
    monitor_id: int,
    *,
    last_crawled_at: str | None,
    next_crawl_at: str | None,
) -> None:
    if last_crawled_at is not None:
        conn.execute(
            "UPDATE monitors SET last_crawled_at = ?, next_crawl_at = ?, updated_at = ? WHERE id = ?",
            (last_crawled_at, next_crawl_at, last_crawled_at, monitor_id),
        )
    else:
        conn.execute(
            "UPDATE monitors SET next_crawl_at = ? WHERE id = ?",
            (next_crawl_at, monitor_id),
        )


def get_due_monitors(conn: sqlite3.Connection, now_iso: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM monitors WHERE enabled = 1 AND (next_crawl_at IS NULL OR next_crawl_at <= ?) "
        "ORDER BY COALESCE(next_crawl_at, '') ASC, id ASC",
        (now_iso,),
    ).fetchall()
    return [_monitor_row(row) for row in rows]
