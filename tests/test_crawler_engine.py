from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta

import pytest

from app import repository, seed
from app.crawler import (
    CrawlerBudgetExceeded,
    CrawlerBusy,
    CrawlerCooldown,
    CrawlerEngine,
    MonitorNotFound,
)
from app.preferences import DEFAULT_CRAWLER_SETTINGS, load_crawler_settings, save_crawler_settings
from app.sources.base import (
    BaseSource,
    ChallengeDetected,
    CrawlContext,
    CrawlPage,
    ListingDTO,
    SourceError,
)
from app.sources.demo import DemoSource


class FakeClock:
    def __init__(self, start: datetime | None = None):
        self.now = start or datetime(2026, 12, 18, 10, 0, 0).astimezone().replace(microsecond=0)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now = self.now + timedelta(**kwargs)


class ScriptedSource(BaseSource):
    name = "fake"
    label = "测试数据源"
    requires_network = True

    def __init__(self, pages):
        self.pages = pages
        self.calls: list[int] = []
        self.closed = 0

    async def fetch_page(self, monitor, page, ctx: CrawlContext) -> CrawlPage:
        if self.requires_network:
            await ctx.before_request()
        self.calls.append(page)
        outcome = self.pages[min(page, len(self.pages)) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        if callable(outcome):
            return outcome(monitor, page, ctx)
        return outcome

    async def close(self) -> None:
        self.closed += 1


class SlowSource(BaseSource):
    name = "slow"
    label = "慢速源"
    requires_network = False

    def __init__(self):
        self.closed = 0

    async def fetch_page(self, monitor, page, ctx: CrawlContext) -> CrawlPage:
        await asyncio.sleep(0.05)
        return CrawlPage(items=[ListingDTO("slow-1", "慢速商品", 100.0)], has_more=False)

    async def close(self) -> None:
        self.closed += 1


class StatusSource(ScriptedSource):
    def __init__(self, pages, statuses):
        super().__init__(pages)
        self.statuses = statuses
        self.status_calls: list[str] = []

    async def fetch_item_status(self, item_id: str, ctx: CrawlContext) -> str:
        if self.requires_network:
            await ctx.before_request()
        self.status_calls.append(item_id)
        outcome = self.statuses[item_id]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def dto(item_id: str, price: float, title: str | None = None) -> ListingDTO:
    return ListingDTO(
        platform_item_id=item_id,
        title=title or f"测试商品 {item_id}",
        price=price,
        seller_name="测试卖家",
        location="上海",
    )


def make_engine(db, app_settings, clock, source, **settings_overrides):
    settings = dict(DEFAULT_CRAWLER_SETTINGS)
    settings.update(
        {
            "min_delay_seconds": 0.0,
            "max_delay_seconds": 0.0,
            "page_delay_min_seconds": 0.0,
            "page_delay_max_seconds": 0.0,
            "long_break_every": 0,
            "long_break_minutes": 0,
            "session_rotate_after": 0,
            "daily_request_limit": 0,
            "block_cooldown_minutes": 45,
            "warmup_enabled": False,
        }
    )
    settings.update(settings_overrides)
    save_crawler_settings(db, settings)
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    engine = CrawlerEngine(
        db,
        app_settings,
        now_fn=clock,
        sleep_fn=fake_sleep,
        rng=random.Random(42),
        sources={source.name: source, "demo": DemoSource()},
    )
    return engine, sleeps


def create_fake_monitor(db, clock, source_name="fake", **overrides):
    data = {
        "name": "测试品类",
        "keyword": "DDR5 5600 16G",
        "source": source_name,
        "interval_minutes": 30,
        "max_pages": 2,
        "enabled": True,
        "target_price": None,
    }
    data.update(overrides)
    with db.session() as conn:
        return repository.create_monitor(conn, data, clock())


def run(coro):
    return asyncio.run(coro)


def test_filter_change_wipes_old_listings_on_next_crawl_and_keeps_favorites(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, max_pages=1)
    source = ScriptedSource(
        [CrawlPage(items=[dto("A1", 350.0), dto("A2", 360.0), dto("A3", 370.0)], has_more=False)]
    )
    engine, _sleeps = make_engine(db, app_settings, clock, source)

    first = run(engine.run_monitor(monitor["id"]))
    assert first["new_items"] == 3
    with db.session() as conn:
        rows = {
            row["platform_item_id"]: row
            for row in conn.execute("SELECT id, platform_item_id FROM listings WHERE monitor_id = ?", (monitor["id"],))
        }
        repository.toggle_listing_favorite(conn, int(rows["A2"]["id"]), True, clock())
        repository.set_listing_excluded(conn, int(rows["A3"]["id"]), True)
        # 只改名称、或保存完全相同的规则都不会触发清空旧挂牌
        assert repository.update_monitor(conn, monitor["id"], {"name": "改名后的品类"}, clock())[
            "reset_listings_pending"
        ] is False
        assert repository.update_monitor(conn, monitor["id"], {"filters": {}}, clock())[
            "reset_listings_pending"
        ] is False
        updated = repository.update_monitor(conn, monitor["id"], {"filters": {"max_price": 400}}, clock())
        assert updated["reset_listings_pending"] is True

    clock.advance(minutes=31)
    source.pages = [CrawlPage(items=[dto("B1", 380.0)], has_more=False)]
    second = run(engine.run_monitor(monitor["id"]))
    assert second["status"] == "success"
    with db.session() as conn:
        rows = {
            row["platform_item_id"]: row
            for row in conn.execute(
                "SELECT platform_item_id, status, is_favorite FROM listings WHERE monitor_id = ?", (monitor["id"],)
            )
        }
        monitor_after = repository.get_monitor(conn, monitor["id"])
        logs = [row["message"] for row in repository.get_logs(conn, run_id=second["id"], limit=50)]
    assert "A1" not in rows  # 新规则以前的挂牌直接清空
    assert rows["B1"]["status"] == "active"
    assert rows["A2"]["is_favorite"] == 1  # 收藏保留
    assert rows["A3"]["status"] == "excluded"  # 手动排除保留
    assert monitor_after["reset_listings_pending"] is False
    assert any("清空此前的 1 条挂牌" in message and "保留收藏/已排除 2 条" in message for message in logs)


def test_demo_run_success_creates_snapshot_and_schedule(app_settings, db):
    clock = FakeClock()
    seed.seed_demo(db, clock())
    engine, sleeps = make_engine(db, app_settings, clock, ScriptedSource([]))
    run_record = run(engine.run_monitor(1, trigger="manual"))
    assert run_record["status"] == "success"
    assert run_record["pages"] == 1
    assert run_record["items_found"] > 0
    assert run_record["new_items"] == 0
    assert run_record["trigger"] == "manual"
    assert run_record["finished_at"] is not None
    assert run_record["details"]["snapshot_id"] is not None
    with db.session() as conn:
        monitor = repository.get_monitor(conn, 1)
        snaps = conn.execute("SELECT COUNT(*) AS c FROM snapshots WHERE monitor_id = 1 AND run_id = ?", (run_record["id"],)).fetchone()["c"]
        logs = repository.get_logs(conn, run_id=run_record["id"], limit=50)
    assert snaps == 1
    assert monitor["last_crawled_at"] == run_record["finished_at"]
    assert monitor["next_crawl_at"] is not None
    assert monitor["next_crawl_at"] > run_record["finished_at"]
    assert len(logs) >= 3
    status = engine.status()
    assert status["running"] is False
    assert status["daily_budget"]["used"] == 0  # 演示源不消耗闲鱼请求预算
    assert status["last_run"]["id"] == run_record["id"]


def test_real_source_pacing_challenge_cooldown_and_recovery(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, max_pages=2)
    source = ScriptedSource([ChallengeDetected("触发平台风控校验（RGV587），需要人工验证")])
    engine, sleeps = make_engine(db, app_settings, clock, source)

    blocked = run(engine.run_monitor(monitor["id"]))
    assert blocked["status"] == "blocked"
    assert "RGV587" in blocked["message"]
    assert blocked["pages"] == 0  # 首页尚未解析成功，不计入已完成页数
    assert blocked["details"]["cooldown_until"] is not None
    assert source.closed == 1
    status = engine.status()
    assert status["cooldown_until"] is not None
    assert status["cooldown_remaining_seconds"] == 45 * 60
    assert status["daily_budget"]["used"] == 1

    with pytest.raises(CrawlerCooldown) as exc:
        run(engine.run_monitor(monitor["id"]))
    assert exc.value.extra["remaining_seconds"] > 0
    assert len(source.calls) == 1  # 冷却期间不会再访问数据源
    assert run(engine.scheduler_tick()) is None
    assert len(source.calls) == 1

    clock.advance(minutes=46)
    blocked_again = run(engine.run_monitor(monitor["id"]))
    assert blocked_again["status"] == "blocked"
    assert len(source.calls) == 2
    with db.session() as conn:
        logs = [row["message"] for row in repository.get_logs(conn, limit=100)]
    assert any("冷却结束" in message for message in logs)


def test_clear_cooldown_closes_session_and_allows_immediate_run(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock)
    source = ScriptedSource([ChallengeDetected("触发平台风控校验（RGV587），需要人工验证")])
    engine, _sleeps = make_engine(db, app_settings, clock, source)

    blocked = run(engine.run_monitor(monitor["id"]))
    assert blocked["status"] == "blocked"
    with pytest.raises(CrawlerCooldown):
        run(engine.run_monitor(monitor["id"]))
    assert source.calls == [1]

    status = run(engine.clear_cooldown())
    assert status["cooldown_until"] is None
    assert status["cooldown_remaining_seconds"] == 0
    assert source.closed == 2  # 触发风控时关闭一次 + 解除冷却时再关闭一次

    retried = run(engine.run_monitor(monitor["id"]))
    assert retried["status"] == "blocked"
    assert source.calls == [1, 1]
    with db.session() as conn:
        logs = [row["message"] for row in repository.get_logs(conn, limit=100)]
    assert any("解除风控冷却" in message for message in logs)


def test_partial_pages_are_saved_when_second_page_hits_challenge(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, max_pages=3)
    source = ScriptedSource(
        [
            CrawlPage(items=[dto("A1", 350.0), dto("A2", 360.0)], has_more=True, total=40),
            ChallengeDetected("平台下发 x5sec 安全校验"),
        ]
    )
    engine, sleeps = make_engine(db, app_settings, clock, source, page_delay_min_seconds=6, page_delay_max_seconds=6)
    record = run(engine.run_monitor(monitor["id"]))
    assert record["status"] == "blocked"
    assert record["pages"] == 1
    assert record["items_found"] == 2
    assert record["new_items"] == 2
    assert record["details"]["complete"] is False
    assert record["details"]["applied"]["new_items"] == 2
    assert record["details"]["cooldown_until"] is not None
    assert sleeps == [6.0]  # 翻页停顿确实发生
    assert source.calls == [1, 2]
    with db.session() as conn:
        listings = repository.list_listings(conn, monitor["id"], limit=10)
        snaps = conn.execute("SELECT COUNT(*) AS c FROM snapshots WHERE monitor_id = ?", (monitor["id"],)).fetchone()["c"]
    assert listings["counts"]["active"] == 2
    assert listings["items"][0]["price"] == 350.0
    assert snaps == 1


def test_empty_result_does_not_end_existing_listings_and_schedules_retry(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock)
    source = ScriptedSource([CrawlPage(items=[dto("B1", 200.0), dto("B2", 210.0)], has_more=False)])
    engine, _sleeps = make_engine(db, app_settings, clock, source)
    first = run(engine.run_monitor(monitor["id"]))
    assert first["status"] == "success"
    clock.advance(minutes=31)

    source.pages = [CrawlPage(items=[], has_more=False)]
    second = run(engine.run_monitor(monitor["id"]))
    assert second["status"] == "failed"
    assert second["ended_items"] == 0
    assert second["details"]["snapshot_id"] is None
    with db.session() as conn:
        listings = repository.list_listings(conn, monitor["id"], limit=10)
        monitor_row = repository.get_monitor(conn, monitor["id"])
    assert listings["counts"]["active"] == 2
    assert listings["counts"]["sold"] == 0
    # 空结果会延后重试（至少比正常间隔更晚）
    assert monitor_row["next_crawl_at"] > clock.now.isoformat(timespec="seconds")


def test_legacy_long_break_defaults_are_migrated_once(db):
    db.set_setting("crawler", {"long_break_every": 5, "long_break_minutes": 12, "min_delay_seconds": 3.0})
    settings = load_crawler_settings(db)
    assert settings["long_break_every"] == DEFAULT_CRAWLER_SETTINGS["long_break_every"] == 20
    assert settings["long_break_minutes"] == DEFAULT_CRAWLER_SETTINGS["long_break_minutes"] == 2
    assert settings["min_delay_seconds"] == 3.0
    # 迁移只执行一次：之后用户手动改回 5 次 / 12 分钟不会被再次覆盖
    save_crawler_settings(db, {"long_break_every": 5, "long_break_minutes": 12})
    again = load_crawler_settings(db)
    assert again["long_break_every"] == 5
    assert again["long_break_minutes"] == 12


def test_custom_long_break_settings_are_not_migrated(db):
    save_crawler_settings(db, {"long_break_every": 5, "long_break_minutes": 30})
    settings = load_crawler_settings(db)
    assert settings["long_break_every"] == 5
    assert settings["long_break_minutes"] == 30


def test_budget_long_break_and_pacing(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, max_pages=2)
    source = ScriptedSource(
        [
            CrawlPage(items=[dto("C1", 100.0)], has_more=True),
            CrawlPage(items=[dto("C2", 110.0)], has_more=False),
        ]
    )
    engine, sleeps = make_engine(
        db,
        app_settings,
        clock,
        source,
        page_delay_min_seconds=5,
        page_delay_max_seconds=5,
        long_break_every=2,
        long_break_minutes=1,
        daily_request_limit=3,
    )
    first = run(engine.run_monitor(monitor["id"]))
    assert first["status"] == "success"
    assert source.calls == [1, 2]
    # 第一次运行只有翻页停顿 5s；第 3 次请求前才触发长休息（60s ±15%）
    assert sleeps == [5.0]
    assert engine.status()["daily_budget"]["used"] == 2

    clock.advance(minutes=31)
    second = run(engine.run_monitor(monitor["id"]))
    assert second["status"] == "partial"
    assert "预算" in second["message"]
    assert engine.status()["daily_budget"]["used"] == 3
    # 第 3 次请求前长休息，随后第 2 页因预算耗尽被拦截（此前翻页停顿 5s 已发生）
    assert 51.0 <= sleeps[1] <= 69.0
    assert sleeps[2] == 5.0

    clock.advance(minutes=31)
    with pytest.raises(CrawlerBudgetExceeded):
        run(engine.run_monitor(monitor["id"]))
    # 预算耗尽时调度器不会选择网络数据源
    with db.session() as conn:
        repository.update_crawl_schedule(conn, monitor["id"], last_crawled_at=None, next_crawl_at=clock.now.isoformat(timespec="seconds"))
    assert run(engine.scheduler_tick()) is None
    assert len(source.calls) == 3


def test_price_sorted_truncated_window_marks_missing_listings_sold(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, max_pages=2, filters={"xianyu_sort": "price_asc"})
    first_source = ScriptedSource(
        [
            CrawlPage(items=[dto("A", 500.0), dto("B", 600.0), dto("H", 1200.0)], has_more=True),
            CrawlPage(items=[dto("C", 700.0), dto("D", 800.0), dto("I", 900.0), dto("K", 950.0)], has_more=True),
        ]
    )
    engine, _ = make_engine(db, app_settings, clock, first_source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"

    # 结果仍有下一页（complete=False）：B/C/D 落在已扫描的价格区间内却消失 → 进入结束候选；
    # K 与窗口边界同价（可能与窗口末端商品互换位置）、H 高于边界 → 都保持 active
    second_source = ScriptedSource(
        [
            CrawlPage(items=[dto("A", 500.0), dto("E", 650.0)], has_more=True),
            CrawlPage(items=[dto("F", 750.0), dto("I", 900.0), dto("J", 950.0)], has_more=True),
        ]
    )
    engine, _ = make_engine(db, app_settings, clock, second_source)
    record = run(engine.run_monitor(monitor["id"]))
    assert record["status"] == "success"
    assert record["details"]["complete"] is False
    assert record["details"]["price_window"] == {"direction": "asc", "boundary": 950.0}
    assert record["details"]["applied"]["ended_items"] == 3

    with db.session() as conn:
        rows = {
            r["platform_item_id"]: r["status"]
            for r in conn.execute("SELECT platform_item_id, status FROM listings WHERE monitor_id = ?", (monitor["id"],))
        }
        sold_prices = sorted(
            r["price"] for r in conn.execute("SELECT price FROM transactions WHERE monitor_id = ?", (monitor["id"],))
        )
    assert rows["B"] == "sold" and rows["C"] == "sold" and rows["D"] == "sold"
    assert rows["K"] == "active" and rows["H"] == "active" and rows["A"] == "active"
    assert sold_prices == [600.0, 700.0, 800.0]


def test_non_price_sorted_truncated_window_keeps_missing_listings_active(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, max_pages=2)
    first_source = ScriptedSource(
        [
            CrawlPage(items=[dto("A", 500.0), dto("B", 600.0)], has_more=True),
            CrawlPage(items=[dto("C", 700.0)], has_more=True),
        ]
    )
    engine, _ = make_engine(db, app_settings, clock, first_source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"

    second_source = ScriptedSource(
        [
            CrawlPage(items=[dto("A", 500.0)], has_more=True),
            CrawlPage(items=[dto("D", 800.0)], has_more=True),
        ]
    )
    engine, _ = make_engine(db, app_settings, clock, second_source)
    record = run(engine.run_monitor(monitor["id"]))
    assert record["details"]["complete"] is False
    assert "price_window" not in record["details"]
    assert record["details"]["applied"]["ended_items"] == 0
    with db.session() as conn:
        statuses = {
            r["platform_item_id"]: r["status"]
            for r in conn.execute("SELECT platform_item_id, status FROM listings WHERE monitor_id = ?", (monitor["id"],))
        }
    assert statuses["B"] == "active" and statuses["C"] == "active"


def test_detail_status_separates_sold_delisted_and_online(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, interval_minutes=120)
    first_source = ScriptedSource(
        [CrawlPage(items=[dto("A", 500.0), dto("B", 600.0), dto("C", 700.0), dto("D", 800.0)], has_more=False)]
    )
    engine, _ = make_engine(db, app_settings, clock, first_source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"

    clock.advance(minutes=31)
    second_source = StatusSource(
        [CrawlPage(items=[dto("A", 500.0)], has_more=False)],
        {"B": "sold", "C": "delisted", "D": "online"},
    )
    engine, _ = make_engine(db, app_settings, clock, second_source)
    record = run(engine.run_monitor(monitor["id"]))
    assert record["status"] == "success"
    assert second_source.status_calls == []
    assert record["details"]["detail_checked"] == 0
    assert record["details"]["detail_queued"] == 3
    assert record["details"]["applied"]["ended_items"] == 0

    clock.advance(minutes=9)
    assert run(engine.scheduler_tick()) is None  # 巡检结束后 10~15 分钟内不发起核实
    assert second_source.status_calls == []

    clock.advance(minutes=7)
    batch = run(engine.scheduler_tick())
    assert batch is not None and batch["status"] == "success"
    assert second_source.status_calls == ["B", "C", "D"]
    assert batch["checked"] == 3
    assert batch["sold"] == 1 and batch["delisted"] == 1 and batch["online"] == 1
    assert engine.status()["detail_verify"]["queue"] == 0
    assert run(engine.scheduler_tick()) is None

    # 详情核实单独记录在 verify_runs / verify_logs，不与巡检记录、巡检日志混在一起
    with db.session() as conn:
        verify_runs = repository.get_verify_runs(conn, 10)
        crawl_runs = repository.get_runs(conn, 10)
    assert len(verify_runs) == 1
    verify_run = verify_runs[0]
    assert verify_run["status"] == "success"
    assert verify_run["monitor_id"] == monitor["id"]
    assert verify_run["checked"] == 3
    assert verify_run["sold"] == 1
    assert verify_run["delisted"] == 1
    assert verify_run["online"] == 1
    assert all(r["trigger"] != "verify" for r in crawl_runs)
    with db.session() as conn:
        verify_logs = repository.get_verify_logs(conn, run_id=verify_run["id"], limit=50)
        crawl_logs = repository.get_logs(conn, limit=300)
    assert any("核实为：成交" in log["message"] for log in verify_logs)
    assert any("核实为：已下架" in log["message"] for log in verify_logs)
    assert not any("核实为" in log.get("message", "") for log in crawl_logs)

    with db.session() as conn:
        rows = {
            r["platform_item_id"]: r["status"]
            for r in conn.execute("SELECT platform_item_id, status FROM listings WHERE monitor_id = ?", (monitor["id"],))
        }
        txs = {
            r["platform_item_id"]: r["kind"]
            for r in conn.execute(
                "SELECT l.platform_item_id, t.kind FROM transactions t JOIN listings l ON l.id = t.listing_id "
                "WHERE t.monitor_id = ?",
                (monitor["id"],),
            )
        }
        latest = conn.execute(
            "SELECT sold_count FROM snapshots WHERE monitor_id = ? ORDER BY id DESC LIMIT 1", (monitor["id"],)
        ).fetchone()
    assert rows == {"A": "active", "B": "sold", "C": "delisted", "D": "active"}
    assert txs == {"B": "sold", "C": "delisted"}
    assert latest["sold_count"] == 1


def test_detail_challenge_stops_and_keeps_unchecked_listings_active(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, interval_minutes=120)
    first_source = ScriptedSource([CrawlPage(items=[dto("A", 500.0), dto("B", 600.0), dto("C", 700.0)], has_more=False)])
    engine, _ = make_engine(db, app_settings, clock, first_source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"

    clock.advance(minutes=31)
    second_source = StatusSource(
        [CrawlPage(items=[dto("A", 500.0)], has_more=False)],
        {"B": "sold", "C": ChallengeDetected("RGV587 风控")},
    )
    engine, _ = make_engine(db, app_settings, clock, second_source)
    record = run(engine.run_monitor(monitor["id"]))
    assert record["status"] == "success"
    assert second_source.status_calls == []

    clock.advance(minutes=16)
    blocked = run(engine.scheduler_tick())
    assert blocked is not None
    assert blocked["status"] == "blocked"
    assert second_source.status_calls == ["B", "C"]
    assert engine.status()["cooldown_until"] is not None
    with db.session() as conn:
        verify_runs = repository.get_verify_runs(conn, 10)
    assert len(verify_runs) == 1 and verify_runs[0]["status"] == "blocked"
    with db.session() as conn:
        rows = {
            r["platform_item_id"]: r["status"]
            for r in conn.execute("SELECT platform_item_id, status FROM listings WHERE monitor_id = ?", (monitor["id"],))
        }
    assert rows == {"A": "active", "B": "sold", "C": "active"}


def test_detail_challenge_backs_off_item_and_pauses_next_run(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, interval_minutes=600)
    first_source = ScriptedSource(
        [CrawlPage(items=[dto("A", 500.0), dto("B", 600.0), dto("C", 700.0)], has_more=False)]
    )
    engine, _ = make_engine(db, app_settings, clock, first_source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"

    clock.advance(minutes=31)
    challenge_source = StatusSource(
        [CrawlPage(items=[dto("A", 500.0)], has_more=False)],
        {"B": ChallengeDetected("RGV587 风控"), "C": "sold"},
    )
    engine, _ = make_engine(db, app_settings, clock, challenge_source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"

    clock.advance(minutes=16)
    blocked = run(engine.scheduler_tick())
    assert blocked is not None and blocked["status"] == "blocked"
    assert challenge_source.status_calls == ["B"]

    clock.advance(hours=1)
    search_only = StatusSource(
        [CrawlPage(items=[dto("A", 500.0)], has_more=False)],
        {"B": "sold", "C": "sold"},
    )
    engine, _ = make_engine(db, app_settings, clock, search_only)
    ok = run(engine.run_monitor(monitor["id"]))
    assert ok["status"] == "success"
    assert search_only.status_calls == []

    clock.advance(seconds=10)
    assert run(engine.scheduler_tick()) is None
    assert search_only.status_calls == []

    clock.advance(hours=6)
    resume_source = StatusSource(
        [CrawlPage(items=[dto("A", 500.0)], has_more=False)],
        {"B": "sold", "C": "sold"},
    )
    engine, _ = make_engine(db, app_settings, clock, resume_source)
    resumed = run(engine.scheduler_tick())
    assert resumed is not None and resumed["status"] == "success"
    assert resume_source.status_calls == ["C"]


def test_detail_verify_runs_whole_queue_serially_with_short_spacing(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, interval_minutes=240)
    ids = [f"X{i}" for i in range(1, 9)]
    first_source = ScriptedSource(
        [CrawlPage(items=[dto(item_id, 500.0 + index) for index, item_id in enumerate(ids)], has_more=False)]
    )
    engine, _ = make_engine(db, app_settings, clock, first_source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"

    clock.advance(minutes=31)
    statuses = {item_id: "online" for item_id in ids[1:]}
    second_source = StatusSource([CrawlPage(items=[dto("X1", 500.0)], has_more=False)], statuses)
    engine, sleeps = make_engine(
        db, app_settings, clock, second_source, min_delay_seconds=3.0, max_delay_seconds=8.0
    )
    record = run(engine.run_monitor(monitor["id"]))
    assert record["status"] == "success"
    assert record["details"]["detail_queued"] == 7
    assert second_source.status_calls == []

    sleeps.clear()
    clock.advance(minutes=16)
    batch = run(engine.scheduler_tick())
    assert batch is not None and batch["status"] == "success"
    assert batch["checked"] == 7
    assert second_source.status_calls == ids[1:]
    # 整批一次跑完，严格串行，相邻两条之间按 3~8 秒随机停顿
    assert len(sleeps) == 6 and all(3.0 <= s <= 8.0 for s in sleeps)
    assert engine.status()["detail_verify"]["queue"] == 0

    clock.advance(minutes=11)
    assert run(engine.scheduler_tick()) is None


def test_detail_verify_directly_delists_stale_listings_without_detail_request(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, interval_minutes=600)
    first_source = ScriptedSource(
        [CrawlPage(items=[dto("A", 500.0), dto("B", 600.0), dto("C", 700.0)], has_more=False)]
    )
    engine, _ = make_engine(db, app_settings, clock, first_source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"

    clock.advance(minutes=31)
    stale_iso = (clock.now - timedelta(hours=25)).isoformat(timespec="seconds")
    with db.session() as conn:
        conn.execute(
            "UPDATE listings SET last_seen_at = ? WHERE monitor_id = ? AND platform_item_id = 'B'",
            (stale_iso, monitor["id"]),
        )
    second_source = StatusSource(
        [CrawlPage(items=[dto("A", 500.0)], has_more=False)],
        {"B": "sold", "C": "online"},
    )
    engine, _ = make_engine(db, app_settings, clock, second_source)
    record = run(engine.run_monitor(monitor["id"]))
    assert record["status"] == "success"
    # B 超过 1 天未再出现：不入队、不查详情，巡检时直接标下架；只入队 C
    assert record["details"]["detail_queued"] == 1
    assert record["details"]["applied"]["delisted_items"] == 1

    with db.session() as conn:
        statuses = {
            r["platform_item_id"]: r["status"]
            for r in conn.execute("SELECT platform_item_id, status FROM listings WHERE monitor_id = ?", (monitor["id"],))
        }
        tx_kinds = {
            r["platform_item_id"]: r["kind"]
            for r in conn.execute(
                "SELECT l.platform_item_id, t.kind FROM transactions t JOIN listings l ON l.id = t.listing_id "
                "WHERE t.monitor_id = ?",
                (monitor["id"],),
            )
        }
    assert statuses == {"A": "active", "B": "delisted", "C": "active"}
    assert tx_kinds == {"B": "delisted"}

    clock.advance(minutes=16)
    verified = run(engine.scheduler_tick())
    assert verified is not None and verified["status"] == "success"
    assert second_source.status_calls == ["C"]  # 旧链接 B 未被请求详情

    clock.advance(minutes=1)
    again = run(engine.run_monitor(monitor["id"]))
    assert again["status"] == "success"
    assert again["details"]["detail_queued"] == 0  # C 处于 24 小时复检冷却，B 已是下架状态


def test_detail_verify_directly_delists_queue_entry_that_became_stale(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, interval_minutes=600)
    first_source = ScriptedSource(
        [CrawlPage(items=[dto("A", 500.0), dto("B", 600.0)], has_more=False)]
    )
    engine, _ = make_engine(db, app_settings, clock, first_source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"

    clock.advance(minutes=31)
    source = StatusSource([CrawlPage(items=[dto("A", 500.0)], has_more=False)], {"B": "online"})
    engine, _ = make_engine(db, app_settings, clock, source)
    record = run(engine.run_monitor(monitor["id"]))
    assert record["details"]["detail_queued"] == 1

    # 队列等待期间 B 已超过 24 小时未在搜索中出现：核实阶段直接标下架，不再请求详情
    stale_iso = (clock.now - timedelta(hours=25)).isoformat(timespec="seconds")
    with db.session() as conn:
        conn.execute(
            "UPDATE listings SET last_seen_at = ? WHERE monitor_id = ? AND platform_item_id = 'B'",
            (stale_iso, monitor["id"]),
        )

    clock.advance(minutes=16)
    batch = run(engine.scheduler_tick())
    assert batch is not None and batch["status"] == "success"
    assert batch["checked"] == 0
    assert batch["delisted"] == 1
    assert source.status_calls == []

    with db.session() as conn:
        listing = conn.execute(
            "SELECT id, status FROM listings WHERE monitor_id = ? AND platform_item_id = 'B'",
            (monitor["id"],),
        ).fetchone()
        tx = conn.execute(
            "SELECT kind FROM transactions WHERE monitor_id = ? AND listing_id = ?",
            (monitor["id"], listing["id"]),
        ).fetchone()
    assert listing["status"] == "delisted"
    assert tx["kind"] == "delisted"


def test_detail_verify_and_crawl_are_spaced_by_random_gap(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, interval_minutes=60)
    first_source = ScriptedSource(
        [CrawlPage(items=[dto("A", 500.0), dto("B", 600.0)], has_more=False)]
    )
    engine, _ = make_engine(db, app_settings, clock, first_source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"

    clock.advance(minutes=31)
    source = StatusSource([CrawlPage(items=[dto("A", 500.0)], has_more=False)], {"B": "online"})
    engine, _ = make_engine(db, app_settings, clock, source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"
    assert source.status_calls == []

    # 巡检刚结束 9 分钟内不发起核实
    clock.advance(minutes=9)
    assert run(engine.scheduler_tick()) is None
    assert source.status_calls == []

    # 10~15 分钟间隙结束后才开始核实
    clock.advance(minutes=6)
    batch = run(engine.scheduler_tick())
    assert batch is not None and batch["status"] == "success"
    assert source.status_calls == ["B"]

    # 核实结束后 10~15 分钟内，即使监控项已到期，也不立即发起巡检
    with db.session() as conn:
        conn.execute(
            "UPDATE monitors SET next_crawl_at = ? WHERE id = ?",
            (clock.now.isoformat(timespec="seconds"), monitor["id"]),
        )
    clock.advance(minutes=9)
    assert run(engine.scheduler_tick()) is None
    clock.advance(minutes=6)
    crawl = run(engine.scheduler_tick())
    assert crawl is not None and crawl["status"] == "success"


def test_reset_source_session_during_run_is_deferred(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, source_name="slow")
    save_crawler_settings(db, DEFAULT_CRAWLER_SETTINGS)
    source = SlowSource()
    engine = CrawlerEngine(db, app_settings, now_fn=clock, sources={"slow": source}, tick_seconds=5.0)

    async def scenario():
        task = asyncio.create_task(engine.run_monitor(monitor["id"]))
        while not engine._run_lock.locked():
            await asyncio.sleep(0)
        immediate = await engine.reset_source_session("slow")
        during = source.closed
        result = await task
        return immediate, during, source.closed, result

    immediate, during, after, result = run(scenario())
    assert immediate is False
    assert during == 0
    assert after == 1
    assert result["status"] == "success"


def test_recheck_unverified_reclassifies_legacy_records(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock)
    first_source = ScriptedSource(
        [CrawlPage(items=[dto("A", 500.0), dto("B", 600.0), dto("C", 700.0)], has_more=False)]
    )
    engine, _ = make_engine(db, app_settings, clock, first_source)
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"
    iso = clock.now.isoformat(timespec="seconds")
    with db.session() as conn:
        conn.execute(
            "UPDATE listings SET status = 'unverified', ended_at = ?, ended_price = price, estimated = 1 "
            "WHERE monitor_id = ?",
            (iso, monitor["id"]),
        )
        conn.execute(
            "INSERT INTO transactions(monitor_id, listing_id, title, price, kind, estimated, occurred_at) "
            "SELECT monitor_id, id, title, price, 'unverified', 1, ? FROM listings WHERE monitor_id = ?",
            (iso, monitor["id"]),
        )

    source = StatusSource([], {"A": "sold", "B": "delisted", "C": "online"})
    engine, _ = make_engine(db, app_settings, clock, source)
    result = run(engine.recheck_unverified(monitor["id"], limit=20))
    assert result["status"] == "success"
    assert result["checked"] == 3
    assert result["sold"] == 1 and result["delisted"] == 1 and result["online"] == 1
    with db.session() as conn:
        statuses = {
            r["platform_item_id"]: r["status"]
            for r in conn.execute("SELECT platform_item_id, status FROM listings WHERE monitor_id = ?", (monitor["id"],))
        }
        tx_kinds = {
            r["platform_item_id"]: r["kind"]
            for r in conn.execute(
                "SELECT l.platform_item_id, t.kind FROM transactions t JOIN listings l ON l.id = t.listing_id "
                "WHERE t.monitor_id = ?",
                (monitor["id"],),
            )
        }
    assert statuses == {"A": "sold", "B": "delisted", "C": "active"}
    assert tx_kinds == {"A": "sold", "B": "delisted"}


def test_busy_while_running_and_missing_monitor(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, source_name="slow")
    save_crawler_settings(db, DEFAULT_CRAWLER_SETTINGS)
    engine = CrawlerEngine(
        db, app_settings, now_fn=clock, sources={"slow": SlowSource()}, tick_seconds=5.0
    )

    async def scenario():
        task = asyncio.create_task(engine.run_monitor(monitor["id"]))
        while not engine._run_lock.locked():
            await asyncio.sleep(0)
        with pytest.raises(CrawlerBusy) as exc_info:
            await engine.run_monitor(monitor["id"])
        assert exc_info.value.extra["current"]["monitor_id"] == monitor["id"]
        assert engine.status()["running"] is True
        result = await task
        return result

    result = run(scenario())
    assert result["status"] == "success"
    assert engine.status()["running"] is False
    with pytest.raises(MonitorNotFound):
        run(engine.run_monitor(99999))


def test_xianyu_monitor_without_cookie_is_skipped(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, source_name="xianyu")
    save_crawler_settings(db, DEFAULT_CRAWLER_SETTINGS)
    engine = CrawlerEngine(db, app_settings, now_fn=clock, rng=random.Random(1))
    record = run(engine.run_monitor(monitor["id"]))
    assert record["status"] == "skipped"
    assert record["details"]["code"] == "no_cookie"
    assert "Cookie" in record["message"]
    assert engine.status()["cooldown_until"] is None
    with db.session() as conn:
        row = repository.get_monitor(conn, monitor["id"])
    assert row["next_crawl_at"] is not None
    assert row["last_crawled_at"] is None


def test_scheduler_tick_respects_pause_hours_and_runs_due_demo(app_settings, db):
    clock = FakeClock()
    seed.seed_demo(db, clock())
    engine, _sleeps = make_engine(db, app_settings, clock, ScriptedSource([]))
    due_time = (clock.now - timedelta(minutes=1)).isoformat(timespec="seconds")
    with db.session() as conn:
        repository.update_crawl_schedule(conn, 1, last_crawled_at=None, next_crawl_at=due_time)

    save_crawler_settings(db, {"paused": True})
    assert run(engine.scheduler_tick()) is None

    save_crawler_settings(db, {"paused": False, "active_start": "21:00", "active_end": "23:00"})
    assert run(engine.scheduler_tick()) is None

    save_crawler_settings(db, {"active_start": "00:00", "active_end": "23:59"})
    record = run(engine.scheduler_tick())
    assert record is not None
    assert record["trigger"] == "scheduler"
    assert record["monitor_id"] == 1
    assert record["status"] == "success"
    with db.session() as conn:
        row = repository.get_monitor(conn, 1)
    assert row["next_crawl_at"] > clock.now.isoformat(timespec="seconds")
    # 再到期的下一个监控会被调度
    with db.session() as conn:
        repository.update_crawl_schedule(conn, 2, last_crawled_at=None, next_crawl_at=due_time)
    second = run(engine.scheduler_tick())
    assert second is not None and second["monitor_id"] == 2


def test_source_error_is_recorded_as_failed_and_next_run_delayed(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock)
    source = ScriptedSource([SourceError("闲鱼服务暂时不可用（HTTP 502）")])
    engine, _sleeps = make_engine(db, app_settings, clock, source)
    record = run(engine.run_monitor(monitor["id"]))
    assert record["status"] == "failed"
    assert "502" in record["message"]
    assert engine.status()["cooldown_until"] is None
    with db.session() as conn:
        row = repository.get_monitor(conn, monitor["id"])
        logs = repository.get_logs(conn, run_id=record["id"], limit=20)
    assert row["next_crawl_at"] is not None
    assert any(log["level"] == "error" for log in logs)


def test_all_filtered_results_produce_clear_failure_and_recover_after_relaxing(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(
        db,
        clock,
        filters={
            "required_keywords": [],
            "exclude_keywords": ["求购"],
            "min_price": 150,
            "max_price": 800,
        },
    )
    real_items = [
        dto("X1", 1180.0, "镁光 DDR5 5600 16G 笔记本内存 拆机 单条"),
        dto("X2", 1260.0, "三星 DDR5 5600 16G 笔记本内存 单条 99新"),
    ]
    source = ScriptedSource([CrawlPage(items=real_items, has_more=False, total=2)])
    engine, _sleeps = make_engine(db, app_settings, clock, source)
    record = run(engine.run_monitor(monitor["id"]))
    assert record["status"] == "failed"
    assert record["details"]["error_kind"] == "filtered"
    assert record["details"]["raw_items"] == 2
    assert record["details"]["filtered_out"] == 2
    assert record["details"]["snapshot_id"] is None
    assert "全部被筛选规则过滤" in record["message"]
    assert "最高价 ≤ ¥800" in record["message"]
    assert "镁光" in record["message"] and "1180" in record["message"]
    assert "放宽筛选条件" in record["message"]
    assert record["items_found"] == 0

    with db.session() as conn:
        assert repository.list_listings(conn, monitor["id"])["total"] == 0
        monitor_row = repository.get_monitor(conn, monitor["id"])
        detail = repository.monitor_with_stats(conn, monitor_row, clock())
        logs = repository.get_logs(conn, run_id=record["id"], limit=30)
    assert detail["last_run"]["id"] == record["id"]
    assert detail["last_run"]["status"] == "failed"
    assert any("过滤掉 2 条" in log["message"] and "高于筛选最高价" in log["message"] for log in logs)

    # 放宽价格区间后，同一批真实结果即可正常写入行情
    with db.session() as conn:
        repository.update_monitor(conn, monitor["id"], {"filters": {"required_keywords": [], "exclude_keywords": ["求购"]}}, clock())
    clock.advance(minutes=31)
    ok = run(engine.run_monitor(monitor["id"]))
    assert ok["status"] == "success"
    assert ok["items_found"] == 2
    assert ok["new_items"] == 2
    assert ok["details"]["filtered_out"] == 0
    with db.session() as conn:
        listing_res = repository.list_listings(conn, monitor["id"], limit=10)
        detail = repository.monitor_with_stats(conn, repository.get_monitor(conn, monitor["id"]), clock())
    assert listing_res["counts"]["active"] == 2
    assert listing_res["items"][0]["price"] == 1180.0
    assert detail["last_run"]["status"] == "success"
    assert detail["stats"]["avg_price"] == 1220.0


def test_native_xianyu_filters_returning_nothing_report_clear_failure(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(
        db,
        clock,
        filters={"xianyu_sort": "publish_3", "xianyu_quick_filters": ["filterNew", "filterFreePostage"]},
    )
    source = ScriptedSource([CrawlPage(items=[], has_more=False, total=0)])
    engine, _sleeps = make_engine(db, app_settings, clock, source)
    record = run(engine.run_monitor(monitor["id"]))
    assert record["status"] == "failed"
    assert record["details"]["error_kind"] == "filtered"
    assert record["details"]["snapshot_id"] is None
    assert "闲鱼搜索没有返回任何商品" in record["message"]
    assert "闲鱼排序「新发布（3天内）」" in record["message"]
    assert "闲鱼筛选 包邮、全新" in record["message"]
    assert "放宽筛选条件" in record["message"]
    with db.session() as conn:
        logs = repository.get_logs(conn, run_id=record["id"], limit=30)
    assert any("本次巡检筛选条件" in log["message"] for log in logs)


def test_filter_listings_applies_keyword_and_price_rules():
    from app.crawler import filter_listings

    items = [
        dto("1", 349.0, "海力士 DDR5 5600 16G 笔记本内存 单条 99新"),
        dto("2", 120.0, "DDR5 5600 16G 笔记本内存 散热马甲"),
        dto("3", 420.0, "求购 DDR5 5600 16G 笔记本内存"),
        dto("4", 900.0, "DDR5 5600 16G 笔记本内存 32G 套装"),
        dto("5", 360.0, "英睿达 DDR5 5600 16G 笔记本内存 拆机"),
    ]
    filters = {
        "required_keywords": ["DDR5", "16G"],
        "exclude_keywords": ["求购", "散热", "32G"],
        "min_price": 150,
        "max_price": 800,
    }
    kept, dropped = filter_listings(items, filters)
    assert [item.platform_item_id for item in kept] == ["1", "5"]
    assert dropped == 3
    assert filter_listings(items, {}) == (items, 0)
    kept2, dropped2 = filter_listings(items, {"exclude_keywords": "求购, 32G"})
    assert len(kept2) == 3 and dropped2 == 2


def test_filter_listings_excludes_items_published_too_long_ago():
    from app.crawler import filter_listings

    now = datetime(2026, 12, 30, 12, 0, 0).astimezone()
    recent = (now - timedelta(days=5)).isoformat(timespec="seconds")
    old = (now - timedelta(days=400)).isoformat(timespec="seconds")
    items = [
        ListingDTO("1", "RTX 5060 8G 显卡 全新", 2200.0, published_at=recent),
        ListingDTO("2", "RTX 5060 8G 显卡 一年前发布", 2100.0, published_at=old),
        ListingDTO("3", "RTX 5060 8G 显卡 无发布时间", 2000.0),
    ]
    kept, dropped = filter_listings(items, {"max_publish_age_days": 30}, now)
    assert [item.platform_item_id for item in kept] == ["1", "3"]
    assert dropped == 1
    kept2, dropped2 = filter_listings(items, {"max_publish_age_days": 0}, now)
    assert len(kept2) == 3 and dropped2 == 0


def test_filter_listings_excludes_blocked_sellers():
    from app.crawler import filter_listings

    items = [
        ListingDTO("1", "RTX 5060 8G 显卡 全新", 2200.0, seller_name="安家顾问_姜姐"),
        ListingDTO("2", "RTX 5060 8G 显卡 全新", 2300.0, seller_name="正常卖家"),
        ListingDTO("3", "RTX 5060 8G 显卡 全新", 2000.0, seller_name="", seller_id="seller-9"),
    ]
    kept, dropped = filter_listings(items, {"exclude_sellers": [" 安家顾问_姜姐 ", "SELLER-9"]})
    assert [item.platform_item_id for item in kept] == ["2"]
    assert dropped == 2
    assert filter_listings(items, {"exclude_sellers": []}) == (items, 0)


def test_filter_edits_during_run_apply_latest_rules_and_prune_old_listings(app_settings, db):
    clock = FakeClock()
    monitor = create_fake_monitor(db, clock, max_pages=2)
    first_items = [
        dto("K1", 500.0, "DDR5 16G 笔记本内存 诚心收"),
        dto("K2", 300.0, "DDR5 16G 笔记本内存 正常单条"),
    ]
    engine, _sleeps = make_engine(
        db, app_settings, clock, ScriptedSource([CrawlPage(items=first_items, has_more=False, total=2)])
    )
    assert run(engine.run_monitor(monitor["id"]))["status"] == "success"

    def second_page(mon, page, ctx):
        with db.session() as conn:
            repository.update_monitor(
                conn, monitor["id"], {"filters": {"exclude_keywords": ["诚心收"]}}, clock()
            )
        return CrawlPage(items=[dto("K3", 600.0, "DDR5 16G 笔记本内存 诚心收 全新")], has_more=False, total=4)

    engine2, _sleeps = make_engine(
        db,
        app_settings,
        clock,
        ScriptedSource([CrawlPage(items=first_items, has_more=True, total=4), second_page]),
    )
    record = run(engine2.run_monitor(monitor["id"]))
    assert record["status"] == "success"
    assert record["details"]["filtered_out"] == 2
    assert record["details"]["pruned_filtered"] == 1
    with db.session() as conn:
        listings = repository.list_listings(conn, monitor["id"], status="active", limit=10)
        transactions = conn.execute(
            "SELECT COUNT(*) AS c FROM transactions WHERE monitor_id = ?", (monitor["id"],)
        ).fetchone()["c"]
        logs = repository.get_logs(conn, run_id=record["id"], limit=50)
    assert [item["platform_item_id"] for item in listings["items"]] == ["K2"]
    assert listings["counts"]["active"] == 1
    assert transactions == 0
    assert any("巡检期间筛选规则已更新" in log["message"] for log in logs)
    assert any("清理 1 条" in log["message"] for log in logs)
