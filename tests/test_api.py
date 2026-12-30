from __future__ import annotations

from datetime import timedelta

import pytest

from app.timeutil import local_now, to_iso


def test_static_site_and_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True

    r = client.get("/")
    assert r.status_code == 200
    html = r.text
    assert "闲鱼行情雷达" in html
    assert "/static/core.js" in html and "/static/pages-main.js" in html
    assert 'href="#/runs"' in html
    # 静态资源版本号按文件内容自动生成，升级后浏览器不会继续用旧 JS
    import re as _re

    assert _re.search(r"/static/components\.js\?v=[0-9a-f]{10}", html)
    assert "?v=1.0.13" not in html

    for path, expected in [
        ("/manifest.webmanifest", "闲鱼行情雷达"),
        ("/static/charts.js", "RadarCharts"),
        ("/static/core.js", "Radar"),
        ("/static/components.js", "monitorCard"),
        ("/static/pages-main.js", "Radar.pages.dashboard"),
        ("/static/pages-extra.js", "Radar.pages.settings"),
        ("/static/pages-extra.js", "Radar.pages.runs"),
        ("/static/boot.js", "startChrome"),
        ("/static/styles.css", ".app-shell"),
    ]:
        res = client.get(path)
        assert res.status_code == 200, path
        assert expected in res.text, path
        if path.startswith("/static/"):
            assert res.headers.get("cache-control") == "no-cache", path

    assert client.get("/static/icons/icon-192.png").headers["content-type"] == "image/png"
    assert client.get("/static/icons/favicon.svg").status_code == 200
    assert client.get("/api/docs").status_code == 200


def test_system_info_and_overview(client):
    info = client.get("/api/system/info").json()
    assert info["app_name"] == "闲鱼行情雷达"
    assert any(url.startswith("http://127.0.0.1:8000") for url in info["urls"])
    assert info["static_ready"] is True
    assert "不" in info["compliance"] and "验证" in info["compliance"]
    assert {s["id"] for s in info["sources"]} == {"demo", "xianyu"}

    overview = client.get("/api/overview").json()
    summary = overview["summary"]
    assert summary["monitors_total"] == 4
    assert summary["monitors_enabled"] == 4
    assert summary["active_listings"] > 50
    assert summary["favorite_monitors"] == 1
    assert summary["favorite_listings"] == 2
    assert summary["favorites_total"] == 3
    assert summary["total_transactions"] > 100
    assert summary["sold_24h"] >= 0
    assert summary["target_hits"] >= 1
    assert len(overview["target_hits"]) <= 8
    for hit in overview["target_hits"]:
        assert hit["price"] <= hit["target_price"]
        assert hit["gap"] == round(hit["target_price"] - hit["price"], 2)
        assert hit["monitor_source"] == "demo"
    assert len(overview["monitors"]) == 4
    first = overview["monitors"][0]
    assert first["name"] == "DDR5 SO 5600 16G"
    assert first["stats"]["avg_price"] > 0
    # 默认监控项不再带硬性价格区间（避免切到真实闲鱼数据源时把 ¥1000+ 的真实挂牌全部过滤）
    assert first["filters"].get("max_price") is None
    assert first["filters"].get("min_price") is None
    assert first["last_run"] is None
    assert first["last_deal"] is not None and first["last_deal"]["price"] > 0
    assert first["lowest_listing"]["price"] == first["stats"]["min_price"]
    assert len(first["sparkline"]) > 0
    assert overview["crawler"]["running"] is False

    monitors = client.get("/api/monitors").json()["items"]
    assert len(monitors) == 4
    assert monitors[0]["is_favorite"] is True


def test_monitor_detail_series_and_frequency(client):
    detail = client.get("/api/monitors/1").json()
    assert detail["name"] == "DDR5 SO 5600 16G"
    assert detail["source"] == "demo"
    assert detail["stats"]["active_count"] > 0
    assert detail["stats"]["min_price"] <= detail["stats"]["avg_price"] <= detail["stats"]["max_price"]
    assert detail["counts"]["active"] == detail["stats"]["active_count"]
    assert detail["counts"]["favorites"] == 2
    assert detail["frequency"]["active_now"] == detail["stats"]["active_count"]
    assert detail["frequency"]["new_7d"] > 0
    assert detail["frequency"]["avg_days_to_sell"] is not None
    assert detail["recent_runs"] == []

    from datetime import datetime, timedelta

    now = datetime.now().astimezone()
    start_7d = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
    expected_7d = int((now - start_7d).total_seconds() // (6 * 3600)) + 1
    assert 25 <= expected_7d <= 28
    expected_sizes = {"24h": 24, "7d": expected_7d, "30d": 30, "all": 30}
    for range_key, size in expected_sizes.items():
        series = client.get(f"/api/monitors/1/series?range={range_key}").json()
        assert series["range"] == range_key
        points = series["points"]
        assert len(points) == size, range_key
        filled = [p for p in points if p["avg_price"] is not None]
        assert len(filled) >= 1
        assert all(
            p["avg_price"] is None or p["min_price"] is None or p["min_price"] <= p["avg_price"]
            for p in points
        )
        assert series["target_price"] == 349.0
        assert series["frequency"]["active_now"] == detail["stats"]["active_count"]
    assert client.get("/api/monitors/1/series?range=7d").json()["bucket"] == "6h"
    assert client.get("/api/monitors/1/series?range=24h").json()["bucket"] == "hour"
    assert client.get("/api/monitors/1/series?range=30d").json()["bucket"] == "day"

    freq = client.get("/api/monitors/1/frequency").json()
    assert freq["new_per_day_7d"] > 0
    assert freq["tx_avg_7d"] > 0

    assert client.get("/api/monitors/1/series?range=1y").status_code == 422
    assert client.get("/api/monitors/99999").status_code == 404
    assert client.get("/api/monitors/99999").json()["detail"]["code"] == "monitor_not_found"


def test_listings_pagination_sort_search_and_status(client):
    first = client.get("/api/monitors/1/listings?status=active&sort=price_asc&limit=5&offset=0").json()
    assert len(first["items"]) == 5
    assert first["total"] == first["counts"]["active"]
    prices = [item["price"] for item in first["items"]]
    assert prices == sorted(prices)
    assert all(item["status"] == "active" for item in first["items"])
    assert all(item["monitor_name"] == "DDR5 SO 5600 16G" for item in first["items"])
    assert all(item["monitor_source"] == "demo" for item in first["items"])
    assert len(first["items"][0]["history"]) > 0

    second = client.get("/api/monitors/1/listings?status=active&sort=price_asc&limit=5&offset=5").json()
    assert {i["id"] for i in first["items"]}.isdisjoint({i["id"] for i in second["items"]})

    desc = client.get("/api/monitors/1/listings?status=active&sort=price_desc&limit=3").json()["items"]
    assert desc[0]["price"] >= desc[-1]["price"]

    sold = client.get("/api/monitors/1/listings?status=sold&limit=50").json()
    assert sold["total"] > 0
    assert all(item["status"] != "active" for item in sold["items"])
    assert all(item["ended_at"] and item["ended_price"] is not None for item in sold["items"])

    search = client.get("/api/monitors/1/listings?status=all&q=镁光&limit=50").json()
    assert search["total"] > 0
    assert all("镁光" in item["title"] for item in search["items"])

    favs = client.get("/api/monitors/1/listings?status=active&favorite=1&limit=50").json()
    assert favs["total"] == 2
    assert all(item["is_favorite"] for item in favs["items"])

    assert client.get("/api/monitors/1/listings?status=bad").status_code == 422
    assert client.get("/api/monitors/1/listings?sort=bad").status_code == 422


def test_transactions_activity_and_favorites_endpoints(client):
    txs = client.get("/api/monitors/1/transactions?limit=12").json()["items"]
    assert len(txs) == 12
    times = [tx["occurred_at"] for tx in txs]
    assert times == sorted(times, reverse=True)
    assert all(tx["estimated"] is False and tx["kind"] == "sold" for tx in txs)

    activity = client.get("/api/activity?limit=6&monitor_id=1").json()["items"]
    assert len(activity) == 6
    assert all(tx["monitor_id"] == 1 for tx in activity)
    assert client.get("/api/activity?limit=500").status_code == 422

    favorites = client.get("/api/favorites").json()
    assert len(favorites["monitors"]) == 1
    assert favorites["monitors"][0]["name"] == "DDR5 SO 5600 16G"
    assert len(favorites["listings"]) == 2
    for listing in favorites["listings"]:
        assert listing["is_favorite"] is True
        assert listing["favorite_price"] is not None
        assert listing["favorite_at"] is not None
        assert listing["delta_since_favorite"] == round(listing["display_price"] - listing["favorite_price"], 2)
        assert len(listing["history"]) > 0


def test_delisted_listing_is_not_counted_as_sold(client, db):
    now = local_now()
    iso = to_iso(now)
    before = client.get("/api/overview").json()["summary"]
    with db.session() as conn:
        cur = conn.execute(
            """
            INSERT INTO listings(
                monitor_id, platform_item_id, title, price, status, first_seen_at, last_seen_at,
                ended_at, ended_price, estimated
            ) VALUES (1, ?, ?, ?, 'delisted', ?, ?, ?, ?, 0)
            """,
            ("test-delisted-1", "测试已下架商品", 321.0, iso, iso, iso, 321.0),
        )
        listing_id = int(cur.lastrowid)
        conn.execute(
            "INSERT INTO transactions(monitor_id, listing_id, title, price, kind, estimated, occurred_at) "
            "VALUES (1, ?, ?, ?, 'delisted', 0, ?)",
            (listing_id, "测试已下架商品", 321.0, iso),
        )

    after = client.get("/api/overview").json()["summary"]
    assert after["sold_24h"] == before["sold_24h"]
    assert after["delisted_24h"] == before["delisted_24h"] + 1
    assert after["tx_avg_24h"] == before["tx_avg_24h"]

    detail = client.get("/api/monitors/1").json()
    assert detail["counts"]["delisted"] == 1
    delisted = client.get("/api/monitors/1/listings?status=delisted&limit=10").json()
    assert delisted["total"] == 1
    assert delisted["items"][0]["status"] == "delisted"
    assert client.get("/api/monitors/1/listings?status=ended&limit=10").json()["total"] >= 1

    activity = client.get("/api/activity?limit=200").json()["items"]
    item = next(tx for tx in activity if tx["title"] == "测试已下架商品")
    assert item["kind"] == "delisted"


def test_exclude_listing_removes_from_active_and_stays_excluded(client):
    listings = client.get("/api/monitors/1/listings?status=active&limit=5").json()
    target = listings["items"][0]
    before = listings["counts"]

    r = client.post(f"/api/listings/{target['id']}/exclude", json={})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "excluded"

    active = client.get("/api/monitors/1/listings?status=active&limit=200").json()
    assert all(item["id"] != target["id"] for item in active["items"])
    assert active["counts"]["active"] == before["active"] - 1
    assert active["counts"]["sold"] == before["sold"]
    assert active["counts"]["excluded"] == before["excluded"] + 1
    excluded = client.get("/api/monitors/1/listings?status=excluded").json()
    assert [item["id"] for item in excluded["items"]] == [target["id"]]

    # 再次巡检仍会搜到该商品，但不会把它恢复在售
    assert client.post("/api/monitors/1/run").status_code == 200
    assert client.get(f"/api/listings/{target['id']}").json()["status"] == "excluded"

    r = client.post(f"/api/listings/{target['id']}/exclude", json={"excluded": False})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "active"
    assert client.get("/api/monitors/1/listings?status=active&limit=200").json()["counts"]["active"] == before["active"]
    assert client.post("/api/listings/999999/exclude", json={}).status_code == 404


def test_monitor_crud_favorites_run_and_delete(client):
    payload = {
        "name": "测试 DDR5 品类",
        "keyword": "DDR5 5600 16G 笔记本内存",
        "category": "内存",
        "target_price": 350,
        "source": "demo",
        "interval_minutes": 30,
        "max_pages": 2,
        "enabled": True,
        "is_favorite": False,
        "filters": {
            "required_keywords": [],
            "exclude_keywords": ["求购", "坏"],
            "min_price": 150,
            "max_price": 800,
            "xianyu_sort": "price_asc",
            "xianyu_quick_filters": ["filterNew", "filterPersonal", "bogus"],
        },
        "notes": "测试备注",
        "run_now": True,
    }
    r = client.post("/api/monitors", json=payload)
    assert r.status_code == 201, r.text
    created = r.json()
    monitor_id = created["id"]
    assert created["name"] == "测试 DDR5 品类"
    assert created["filters"]["exclude_keywords"] == ["求购", "坏"]
    assert created["filters"]["min_price"] == 150.0
    assert created["filters"]["xianyu_sort"] == "price_asc"
    assert created["filters"]["xianyu_quick_filters"] == ["filterPersonal", "filterNew"]
    assert created["initial_run"]["status"] == "success"
    assert created["initial_run"]["monitor_id"] == monitor_id
    assert created["last_run"]["id"] == created["initial_run"]["id"]
    assert created["last_run"]["status"] == "success"
    assert created["has_data"] is True
    assert created["stats"]["active_count"] > 0
    assert created["lowest_listing"] is not None
    assert len(created["recent_runs"]) == 1

    r = client.patch(
        f"/api/monitors/{monitor_id}",
        json={
            "target_price": 300,
            "interval_minutes": 45,
            "filters": {
                "exclude_keywords": "求购，坏，8G",
                "min_price": 100,
                "max_price": 700,
                "xianyu_sort": "publish_7",
                "xianyu_quick_filters": ["filterNew", "filterAppraise", "filterNew"],
            },
            "notes": "更新后的备注",
        },
    )
    assert r.status_code == 200, r.text
    updated = r.json()
    assert updated["target_price"] == 300.0
    assert updated["interval_minutes"] == 45
    assert updated["filters"]["exclude_keywords"] == ["求购", "坏", "8G"]
    assert updated["filters"]["max_price"] == 700.0
    assert updated["filters"]["xianyu_sort"] == "publish_7"
    assert updated["filters"]["xianyu_quick_filters"] == ["filterAppraise", "filterNew"]
    assert updated["notes"] == "更新后的备注"
    assert updated["data_reset"] is False
    assert updated["stats"]["active_count"] > 0

    # 停用后再启用：应立即进入待巡检状态
    r = client.patch(f"/api/monitors/{monitor_id}", json={"enabled": False})
    assert r.json()["enabled"] is False
    r = client.patch(f"/api/monitors/{monitor_id}", json={"enabled": True})
    assert r.json()["enabled"] is True
    assert r.json()["next_crawl_at"] is not None

    # 收藏品类切换
    r = client.post(f"/api/monitors/{monitor_id}/favorite", json={})
    assert r.json()["is_favorite"] is True
    r = client.post(f"/api/monitors/{monitor_id}/favorite", json={"favorite": False})
    assert r.json()["is_favorite"] is False

    # 收藏商品
    listing = client.get(f"/api/monitors/{monitor_id}/listings?status=active&limit=1").json()["items"][0]
    lid = listing["id"]
    r = client.post(f"/api/listings/{lid}/favorite", json={})
    body = r.json()
    assert body["is_favorite"] is True
    assert body["favorite_price"] == listing["price"]
    assert body["favorite_at"] is not None
    fav_ids = {item["id"] for item in client.get("/api/favorites").json()["listings"]}
    assert lid in fav_ids
    r = client.post(f"/api/listings/{lid}/favorite", json={})
    assert r.json()["is_favorite"] is False
    assert r.json()["favorite_price"] is None
    assert client.post("/api/listings/999999/favorite", json={}).status_code == 404

    # 再次手动巡检
    r = client.post(f"/api/monitors/{monitor_id}/run")
    assert r.status_code == 200
    run_body = r.json()
    assert run_body["run"]["status"] == "success"
    assert run_body["run"]["trigger"] == "manual"
    assert run_body["crawler"]["last_run"]["id"] == run_body["run"]["id"]
    run_id = run_body["run"]["id"]

    runs = client.get(f"/api/runs?monitor_id={monitor_id}").json()["items"]
    assert len(runs) == 2
    logs = client.get(f"/api/logs?run_id={run_id}&limit=50").json()["items"]
    assert len(logs) >= 2
    assert all(log["run_id"] == run_id for log in logs)
    logs_after = client.get(f"/api/logs?after_id={logs[-1]['id']}").json()["items"]
    assert all(log["id"] > logs[-1]["id"] for log in logs_after)

    # 删除
    r = client.delete(f"/api/monitors/{monitor_id}")
    assert r.status_code == 200 and r.json()["ok"] is True
    r = client.get(f"/api/monitors/{monitor_id}")
    assert r.status_code == 404
    assert client.delete(f"/api/monitors/{monitor_id}").status_code == 404


def test_filter_update_immediately_prunes_excluded_active_listings(client, db):
    from app import repository
    from app.sources.base import ListingDTO
    from app.timeutil import local_now

    r = client.post(
        "/api/monitors",
        json={
            "name": "闲鱼过滤即时生效",
            "keyword": "DDR5 5600 16G 笔记本内存",
            "source": "xianyu",
            "run_now": False,
            "filters": {"exclude_keywords": ["求购"]},
        },
    )
    assert r.status_code == 201, r.text
    monitor_id = r.json()["id"]
    with db.session() as conn:
        monitor = repository.get_monitor(conn, monitor_id)
        repository.apply_crawl_results(
            conn,
            monitor,
            [
                ListingDTO("B1", "DDR5 16G 笔记本内存 诚心收 一根", 300.0),
                ListingDTO("B2", "DDR5 16G 笔记本内存 单条", 320.0),
            ],
            complete=True,
            now=local_now(),
            estimated=False,
        )

    r = client.patch(
        f"/api/monitors/{monitor_id}",
        json={"filters": {"exclude_keywords": ["求购", "诚心收"]}},
    )
    assert r.status_code == 200, r.text
    detail = r.json()
    assert detail["counts"]["active"] == 1
    assert detail["stats"]["active_count"] == 1
    listing_res = client.get(f"/api/monitors/{monitor_id}/listings?status=active").json()
    assert [item["platform_item_id"] for item in listing_res["items"]] == ["B2"]
    assert client.get(f"/api/monitors/{monitor_id}/transactions").json()["items"] == []


def test_filter_update_marks_listings_reset_pending(client):
    r = client.post(
        "/api/monitors",
        json={
            "name": "规则更新刷新挂牌",
            "keyword": "RTX 5060 8G 显卡",
            "source": "xianyu",
            "run_now": False,
            "filters": {"exclude_keywords": ["求购"]},
        },
    )
    assert r.status_code == 201, r.text
    created = r.json()
    monitor_id = created["id"]
    assert created["reset_listings_pending"] is False

    same = client.patch(f"/api/monitors/{monitor_id}", json={"filters": {"exclude_keywords": ["求购"]}})
    assert same.status_code == 200, same.text
    assert same.json()["reset_listings_pending"] is False

    changed = client.patch(
        f"/api/monitors/{monitor_id}", json={"filters": {"exclude_keywords": ["求购", "进水"]}}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["reset_listings_pending"] is True

    renamed = client.patch(f"/api/monitors/{monitor_id}", json={"name": "改名不改变规则"})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["reset_listings_pending"] is True  # 已待刷新的标记在巡检前保持


def test_block_seller_adds_filter_and_prunes_listings(client, db):
    from app import repository
    from app.sources.base import ListingDTO
    from app.timeutil import local_now

    r = client.post(
        "/api/monitors",
        json={
            "name": "屏蔽卖家测试",
            "keyword": "RTX 5060 8G 显卡",
            "source": "xianyu",
            "run_now": False,
            "filters": {"exclude_sellers": "卖家甲，卖家乙"},
        },
    )
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["filters"]["exclude_sellers"] == ["卖家甲", "卖家乙"]
    monitor_id = created["id"]
    with db.session() as conn:
        monitor = repository.get_monitor(conn, monitor_id)
        repository.apply_crawl_results(
            conn,
            monitor,
            [
                ListingDTO("S1", "RTX 5060 8G 显卡 全新", 2200.0, seller_name="安家顾问_姜姐"),
                ListingDTO("S2", "RTX 5060 8G 显卡 全新", 2200.0, seller_name="安家顾问_姜姐"),
                ListingDTO("S3", "RTX 5060 8G 显卡 全新", 2300.0, seller_name="正常卖家"),
            ],
            complete=True,
            now=local_now(),
            estimated=False,
        )
    active = client.get(f"/api/monitors/{monitor_id}/listings?status=active").json()
    target = next(item for item in active["items"] if item["seller_name"] == "安家顾问_姜姐")

    r = client.post(f"/api/listings/{target['id']}/block-seller")
    assert r.status_code == 200, r.text
    detail = r.json()
    assert detail["blocked_seller"] == "安家顾问_姜姐"
    assert detail["filtered_pruned"] == 2
    assert detail["filters"]["exclude_sellers"] == ["卖家甲", "卖家乙", "安家顾问_姜姐"]
    assert detail["counts"]["active"] == 1
    assert detail["reset_listings_pending"] is False  # 屏蔽卖家只清理该卖家，不触发下次巡检全量刷新
    remaining = client.get(f"/api/monitors/{monitor_id}/listings?status=active").json()
    assert [item["platform_item_id"] for item in remaining["items"]] == ["S3"]
    assert client.post("/api/listings/999999/block-seller").status_code == 404


def test_publish_age_filter_rejects_old_listings(client, db):
    from app import repository
    from app.sources.base import ListingDTO

    r = client.post(
        "/api/monitors",
        json={
            "name": "发布天数过滤",
            "keyword": "RTX 5060 8G 显卡",
            "source": "xianyu",
            "run_now": False,
            "filters": {"max_publish_age_days": 30},
        },
    )
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["filters"]["max_publish_age_days"] == 30.0
    monitor_id = created["id"]
    now = local_now()
    old_published = to_iso(now - timedelta(days=400))
    with db.session() as conn:
        monitor = repository.get_monitor(conn, monitor_id)
        repository.apply_crawl_results(
            conn,
            monitor,
            [
                ListingDTO("P1", "RTX 5060 8G 显卡 新链接", 2200.0, published_at=to_iso(now - timedelta(days=3))),
                ListingDTO("P2", "RTX 5060 8G 显卡 一年前发布", 2100.0, published_at=old_published),
            ],
            complete=True,
            now=now,
            estimated=False,
        )
    items = client.get(f"/api/monitors/{monitor_id}/listings?status=active").json()["items"]
    by_id = {item["platform_item_id"]: item for item in items}
    assert set(by_id) == {"P1", "P2"}
    assert by_id["P2"]["published_at"] == old_published

    r = client.patch(f"/api/monitors/{monitor_id}", json={"filters": {"max_publish_age_days": 30}})
    assert r.status_code == 200, r.text
    assert r.json()["filtered_pruned"] == 1
    items = client.get(f"/api/monitors/{monitor_id}/listings?status=active").json()["items"]
    assert [item["platform_item_id"] for item in items] == ["P1"]


def test_init_schema_adds_published_at_column_to_legacy_listings(tmp_path):
    from app.db import Database

    db = Database(tmp_path / "legacy.db")
    db.init_schema()
    with db.session() as conn:
        conn.execute("ALTER TABLE listings DROP COLUMN published_at")
    db.init_schema()
    with db.session() as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(listings)")}
    assert "published_at" in columns


def test_verify_runs_and_logs_are_separate_from_crawl(client, db):
    from app import repository
    from app.timeutil import local_now

    now = local_now()
    with db.session() as conn:
        run_id = repository.create_verify_run(
            conn, monitor_id=1, monitor_name="DDR5 SO 5600 16G", source="xianyu", now=now
        )
        repository.add_verify_log(conn, run_id, "info", "详情核实商品 X 核实为：成交", now, monitor_id=1)
        repository.finish_verify_run(
            conn,
            run_id,
            status="success",
            started=now,
            now=now,
            message="低频详情核实完成：核实 1 条，成交 1",
            checked=1,
            sold=1,
        )

    verify_runs = client.get("/api/verify-runs").json()["items"]
    assert len(verify_runs) == 1
    assert verify_runs[0]["id"] == run_id
    assert verify_runs[0]["sold"] == 1 and verify_runs[0]["checked"] == 1
    assert client.get("/api/verify-runs?monitor_id=1").json()["items"][0]["id"] == run_id
    assert client.get("/api/verify-runs?monitor_id=999").json()["items"] == []

    verify_logs = client.get(f"/api/verify-logs?run_id={run_id}").json()["items"]
    assert any("核实为：成交" in log["message"] for log in verify_logs)

    crawl_logs = client.get("/api/logs?limit=300").json()["items"]
    assert all("核实为" not in log["message"] for log in crawl_logs)
    crawl_runs = client.get("/api/runs?limit=100").json()["items"]
    assert all(r["trigger"] != "verify" for r in crawl_runs)


def test_create_monitor_without_run_and_xianyu_without_cookie(client):
    r = client.post(
        "/api/monitors",
        json={"name": "仅保存不巡检", "keyword": "测试关键词", "source": "demo", "run_now": False},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["initial_run"] is None
    assert body["has_data"] is False
    assert body["stats"]["active_count"] == 0
    assert body["recent_runs"] == []
    assert client.delete(f"/api/monitors/{body['id']}").status_code == 200

    r = client.post(
        "/api/monitors",
        json={"name": "闲鱼未配置 Cookie", "keyword": "DDR5 5600 16G", "source": "xianyu", "run_now": True},
    )
    assert r.status_code == 201
    xm = r.json()
    assert xm["initial_run"]["status"] == "skipped"
    assert xm["initial_run"]["details"]["code"] == "no_cookie"
    assert xm["source"] == "xianyu"
    assert xm["has_data"] is False
    assert client.delete(f"/api/monitors/{xm['id']}").status_code == 200


@pytest.mark.parametrize(
    "payload,expected_fragment",
    [
        ({"name": "", "keyword": "x"}, "name"),
        ({"name": "x", "keyword": ""}, "keyword"),
        ({"name": "x", "keyword": "k", "source": "taobao"}, "source"),
        ({"name": "x", "keyword": "k", "interval_minutes": 1}, "interval_minutes"),
        ({"name": "x", "keyword": "k", "max_pages": 9}, "max_pages"),
        ({"name": "x", "keyword": "k", "target_price": -3}, "target_price"),
        ({"name": "x", "keyword": "k", "filters": {"min_price": 500, "max_price": 100}}, "筛选最低价"),
    ],
)
def test_monitor_validation_errors(client, payload, expected_fragment):
    r = client.post("/api/monitors", json=payload)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "validation_error"
    assert expected_fragment in detail["message"]


def test_settings_and_cookie_management(client):
    r = client.get("/api/settings")
    assert r.status_code == 200
    data = r.json()
    assert data["app"]["version"] == "1.0.13"
    assert "xianyu_cookie" not in data["crawler"]
    assert data["crawler"]["cookie_set"] is False
    assert data["crawler"]["cookie_source"] == "none"
    assert "xianyu_cookie" not in data["defaults"]
    assert data["defaults"]["min_delay_seconds"] == 3.0
    assert data["defaults"]["user_agent"] == ""
    assert len(data["user_agent_presets"]) >= 2
    assert all("label" in preset and "value" in preset for preset in data["user_agent_presets"])
    assert data["effective_user_agent"]["source"] == "auto"
    assert data["effective_user_agent"]["value"] == data["auto_user_agent"]["value"]

    custom_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CustomTest/1.0"
    cookie_value = "t=secret-cookie-value; _m_h5_tk=abc123_999"
    r = client.put(
        "/api/settings/crawler",
        json={
            "xianyu_cookie": cookie_value,
            "min_delay_seconds": 4,
            "max_delay_seconds": 9,
            "jitter_pct": 15,
            "user_agent": custom_ua,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["crawler"]["cookie_set"] is True
    assert body["crawler"]["cookie_source"] == "settings"
    assert body["crawler"]["cookie_length"] == len(cookie_value)
    assert body["crawler"]["min_delay_seconds"] == 4
    assert body["crawler"]["jitter_pct"] == 15
    assert body["crawler"]["user_agent"] == custom_ua
    effective = client.get("/api/settings").json()["effective_user_agent"]
    assert effective["source"] == "custom"
    assert effective["value"] == custom_ua
    assert effective["label"] == "自定义 UA"
    assert client.put("/api/settings/crawler", json={"user_agent": "bad\nua"}).status_code == 422
    assert client.put("/api/settings/crawler", json={"user_agent": ""}).json()["crawler"]["user_agent"] == ""
    effective = client.get("/api/settings").json()["effective_user_agent"]
    assert effective["source"] == "auto"
    assert "secret-cookie-value" not in r.text
    status = client.get("/api/crawler/status").json()
    assert status["source_session"]["cookie_configured"] is True

    # 设置接口不会回传 Cookie 明文
    assert "secret-cookie-value" not in client.get("/api/settings").text
    assert "secret-cookie-value" not in client.get("/api/system/info").text

    r = client.put("/api/settings/crawler", json={"clear_cookie": True})
    assert r.status_code == 200
    assert r.json()["crawler"]["cookie_set"] is False

    assert client.put("/api/settings/crawler", json={"xianyu_cookie": "not-a-cookie"}).status_code == 422
    bad = client.put("/api/settings/crawler", json={"min_delay_seconds": 30, "max_delay_seconds": 5})
    assert bad.status_code == 422 and "最小请求间隔" in bad.json()["detail"]["message"]
    bad = client.put("/api/settings/crawler", json={"page_delay_min_seconds": 30, "page_delay_max_seconds": 5})
    assert bad.status_code == 422 and "最小翻页间隔" in bad.json()["detail"]["message"]
    assert client.put("/api/settings/crawler", json={"active_start": "7:30"}).status_code == 422
    assert client.put("/api/settings/crawler", json={"block_cooldown_minutes": 2}).status_code == 422

    # 暂停 / 恢复
    r = client.put("/api/settings/crawler", json={"paused": True})
    assert r.json()["status"]["paused"] is True
    assert client.get("/api/crawler/status").json()["paused"] is True
    r = client.post("/api/crawler/pause", json={"paused": False})
    assert r.status_code == 200 and r.json()["paused"] is False
    assert client.get("/api/crawler/status").json()["paused"] is False

    # 本地数据源探测不访问网络
    r = client.post("/api/settings/test-source", json={"source": "demo"})
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["stage"] == "local"

    # 推荐参数恢复后能通过后端校验
    r = client.put(
        "/api/settings/crawler",
        json={
            "min_delay_seconds": 3, "max_delay_seconds": 8,
            "page_delay_min_seconds": 5, "page_delay_max_seconds": 12,
            "active_start": "07:30", "active_end": "23:30",
            "long_break_every": 5, "long_break_minutes": 12,
            "session_rotate_after": 40, "block_cooldown_minutes": 45,
            "jitter_pct": 20, "daily_request_limit": 240, "max_pages_cap": 3,
        },
    )
    assert r.status_code == 200, r.text


def test_crawler_endpoints_and_demo_reset(client):
    tick = client.post("/api/crawler/tick").json()
    assert tick["run"] is None
    assert "crawler" in tick

    run_body = client.post("/api/monitors/1/run").json()
    run_id = run_body["run"]["id"]
    status = client.get("/api/crawler/status").json()
    assert status["last_run"]["id"] == run_id
    assert status["daily_budget"]["limit"] == 240
    assert status["next_crawl_at"] is not None

    runs = client.get("/api/runs?limit=5").json()["items"]
    assert runs[0]["id"] == run_id
    logs = client.get("/api/logs?limit=30").json()["items"]
    assert any("巡检" in log["message"] for log in logs)

    extra = client.post(
        "/api/monitors", json={"name": "临时监控", "keyword": "临时", "source": "demo", "run_now": False}
    ).json()
    assert extra["id"] > 4
    reset = client.post("/api/demo/reset")
    assert reset.status_code == 200
    body = reset.json()
    assert body["summary"]["monitors_total"] == 4
    assert len(body["monitors"]) == 4
    assert client.get(f"/api/monitors/{extra['id']}").status_code == 404


def test_clear_cooldown_endpoint(client, db):
    db.set_runtime_state("cooldown_until", "2099-01-01T00:00:00+08:00")
    status = client.get("/api/crawler/status").json()
    assert status["cooldown_until"] is not None
    assert status["cooldown_remaining_seconds"] > 0

    r = client.post("/api/crawler/clear-cooldown")
    assert r.status_code == 200
    body = r.json()
    assert body["cooldown_until"] is None
    assert body["cooldown_remaining_seconds"] == 0
    assert client.get("/api/crawler/status").json()["cooldown_until"] is None
    logs = client.get("/api/logs?limit=20").json()["items"]
    assert any("解除风控冷却" in log["message"] for log in logs)


def test_import_cookie_from_extension_and_curl(client):
    secret_cookie = "t=secret-token-value; _m_h5_tk=mock_tk_12345; cookie2=secret-cookie2"
    curl_text = (
        "curl 'https://h5api.m.goofish.com/h5/mtop.taobao.idlemtopsearch.pc.search/1.0/?jsv=2.7.2&appKey=34839810' \\\n"
        "  -H 'accept: application/json' \\\n"
        f"  -H 'cookie: {secret_cookie}' \\\n"
        "  -H 'referer: https://www.goofish.com/' --compressed"
    )
    r = client.post("/api/settings/import-cookie", json={"text": curl_text, "source": "extension"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["count"] == 3
    assert body["length"] == len(secret_cookie)
    assert body["parsed_from"] == "curl"
    assert body["changed"] is True
    assert body["crawler"]["cookie_set"] is True
    assert body["crawler"]["cookie_source"] == "settings"
    assert secret_cookie not in r.text
    assert "secret-token-value" not in r.text

    # Cookie 不会出现在设置、系统信息、状态与日志接口中
    assert "secret-token-value" not in client.get("/api/settings").text
    assert "secret-token-value" not in client.get("/api/system/info").text
    status = client.get("/api/crawler/status").json()
    assert status["source_session"]["cookie_configured"] is True
    logs = client.get("/api/logs?limit=30").json()["items"]
    log_text = " ".join(log["message"] for log in logs)
    assert "已导入闲鱼 Cookie" in log_text
    assert "secret-token-value" not in log_text

    # 再次导入相同内容 -> changed=false；导入普通 Cookie 头同样可用
    r = client.post("/api/settings/import-cookie", json={"text": secret_cookie})
    assert r.status_code == 200 and r.json()["changed"] is False and r.json()["parsed_from"] == "header"

    # 浏览器扩展一键导入时携带当前浏览器 User-Agent，自动固定为闲鱼会话 UA
    browser_ua = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36 Edg/159.0.0.0"
    )
    r = client.post(
        "/api/settings/import-cookie",
        json={"text": secret_cookie, "source": "extension", "user_agent": browser_ua},
    )
    assert r.status_code == 200
    assert r.json()["crawler"]["user_agent"] == browser_ua
    bad_ua = client.post(
        "/api/settings/import-cookie",
        json={"text": secret_cookie, "source": "extension", "user_agent": "bad\nua"},
    )
    assert bad_ua.status_code == 422
    r = client.post("/api/settings/import-cookie", json={"text": "Cookie: a=1; b=2; a=3\n", "source": "extension"})
    assert r.status_code == 200
    assert r.json()["count"] == 2
    assert r.json()["length"] == len("a=3; b=2")

    # 非法输入返回 422 且带中文说明
    r = client.post("/api/settings/import-cookie", json={"text": "curl 'https://www.goofish.com/' -H 'accept: */*'"})
    assert r.status_code == 422
    assert "cookie" in r.json()["detail"]["message"].lower()
    assert client.post("/api/settings/import-cookie", json={"text": "no-equals"}).status_code == 422
    assert client.post("/api/settings/import-cookie", json={"text": ""}).status_code == 422

    # PUT 设置同样支持整段 cURL 粘贴
    r = client.put("/api/settings/crawler", json={"xianyu_cookie": curl_text})
    assert r.status_code == 200, r.text
    assert r.json()["crawler"]["cookie_length"] == len(secret_cookie)
    bad = client.put("/api/settings/crawler", json={"xianyu_cookie": "just-text"})
    assert bad.status_code == 422
    assert "Cookie" in bad.json()["detail"]["message"]


def test_import_cookie_rejects_non_loopback_client(app, client):
    from fastapi.testclient import TestClient

    with TestClient(app, client=("192.168.1.50", 51234)) as remote:
        r = remote.post("/api/settings/import-cookie", json={"text": "a=1; b=2"})
        assert r.status_code == 403
        assert r.json()["detail"]["code"] == "local_only"


def test_browser_extension_zip_download(client):
    import io
    import json
    import zipfile

    info = client.get("/api/system/info").json()
    assert info["browser_extension_ready"] is True

    r = client.get("/api/browser-extension.zip")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert "xianyu-radar-cookie-helper.zip" in r.headers["content-disposition"]
    archive = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(archive.namelist())
    prefix = "xianyu-radar-cookie-helper/"
    for expected in ("manifest.json", "background.js", "content.js", "popup.html", "popup.js", "icons/icon128.png"):
        assert prefix + expected in names
    manifest = json.loads(archive.read(prefix + "manifest.json").decode("utf-8"))
    assert manifest["manifest_version"] == 3
    assert "cookies" in manifest["permissions"]
    assert any("goofish.com" in h for h in manifest["host_permissions"])
    assert any("127.0.0.1" in m for m in manifest["content_scripts"][0]["matches"])
    background = archive.read(prefix + "background.js").decode("utf-8")
    assert "chrome.cookies.getAll" in background
    assert "goofish.com" in background
    content = archive.read(prefix + "content.js").decode("utf-8")
    assert "window.location.origin + '/api/settings/import-cookie'" in content
    assert "navigator.userAgent" in content
    assert "https://" not in content  # 只向当前页面同源 (localhost/127.0.0.1) 发送，不硬编码任何外部地址
