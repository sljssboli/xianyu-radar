from __future__ import annotations

from datetime import datetime, timedelta

from app.analytics import aggregate_series, compute_frequency_summary, nice_ceiling, percentile, price_change, summarize_prices


def test_summarize_prices_handles_empty_and_values():
    empty = summarize_prices([])
    assert empty["count"] == 0
    assert empty["avg_price"] is None
    assert empty["min_price"] is None

    summary = summarize_prices([300, 380, 360, 420, 340])
    assert summary["count"] == 5
    assert summary["avg_price"] == 360.0
    assert summary["median_price"] == 360.0
    assert summary["min_price"] == 300.0
    assert summary["max_price"] == 420.0
    assert summary["p25_price"] == 340.0
    assert summary["p75_price"] == 380.0


def test_percentile_and_price_change():
    values = [10, 20, 30, 40]
    assert percentile(values, 0.5) == 25.0
    assert percentile(values, 0.25) == 17.5
    assert percentile([], 0.5) is None

    assert price_change(110, 100) == (10.0, 10.0)
    assert price_change(90, 100) == (-10.0, -10.0)
    assert price_change(None, 100) == (None, None)
    assert price_change(100, 0) == (None, None)


def test_aggregate_series_buckets_by_range():
    now = datetime(2026, 12, 18, 15, 30).astimezone().replace(microsecond=0)
    snapshots = []
    for hours_ago, avg, low in [(30, 400, 350), (26, 410, 355), (10, 390, 340), (2, 380, 330), (1, 385, 335)]:
        snapshots.append(
            {
                "captured_at": (now - timedelta(hours=hours_ago)).isoformat(timespec="seconds"),
                "avg_price": avg,
                "min_price": low,
                "median_price": avg - 5,
                "sold_avg_price": 395,
                "active_count": 20,
                "new_count": 2,
                "sold_count": 1,
            }
        )
    result_24h = aggregate_series(snapshots, "24h", now)
    assert result_24h["bucket"] == "hour"
    assert len(result_24h["points"]) == 24
    assert sum(p["samples"] for p in result_24h["points"]) == 3
    assert sum(p["new_count"] for p in result_24h["points"]) == 6
    # 30h 前的采样点落在 24h 窗口之外
    assert all(p["avg_price"] is not None for p in result_24h["points"] if p["samples"] > 0)

    result_7d = aggregate_series(snapshots, "7d", now)
    assert result_7d["bucket"] == "6h"
    non_empty = [p for p in result_7d["points"] if p["samples"] > 0]
    assert sum(p["samples"] for p in non_empty) == 5
    # 同一 6 小时桶内有两个采样点（2h/1h 前）：均价取均值，最低价取区间最低
    busiest = max(non_empty, key=lambda p: p["samples"])
    assert busiest["samples"] == 2
    assert busiest["avg_price"] == 382.5
    assert busiest["min_price"] == 330.0

    result_30d = aggregate_series(snapshots, "30d", now)
    assert result_30d["bucket"] == "day"
    assert len(result_30d["points"]) == 30
    assert sum(p["samples"] for p in result_30d["points"]) == 5

    result_all = aggregate_series(snapshots, "all", now)
    assert result_all["bucket"] == "day"
    assert sum(p["samples"] for p in result_all["points"]) == 5

    empty = aggregate_series([], "7d", now)
    assert len(empty["points"]) >= 27
    assert all(p["avg_price"] is None for p in empty["points"])


def test_frequency_summary_and_nice_ceiling():
    summary = compute_frequency_summary(
        active_now=20,
        new_24h=4,
        ended_24h=6,
        new_7d=28,
        ended_7d=42,
        avg_days_to_sell=0.62,
        tx_avg_24h=380.123,
        tx_avg_7d=377.5,
    )
    assert summary["new_per_day_7d"] == 4.0
    assert summary["ended_per_day_7d"] == 6.0
    assert summary["sold_to_new_ratio"] == 1.5
    assert summary["turnover_per_day_pct"] == 30.0
    assert summary["avg_days_to_sell"] == 0.6
    assert summary["tx_avg_24h"] == 380.12

    zero = compute_frequency_summary(
        active_now=0, new_24h=0, ended_24h=0, new_7d=0, ended_7d=0,
        avg_days_to_sell=None, tx_avg_24h=None, tx_avg_7d=None,
    )
    assert zero["sold_to_new_ratio"] == 0.0
    assert zero["turnover_per_day_pct"] is None

    assert nice_ceiling(0.3) == 0.5
    assert nice_ceiling(18) == 20.0
    assert nice_ceiling(300) == 500.0
