from __future__ import annotations

import asyncio
import logging
import random
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable

from . import repository
from .config import AppSettings
from .db import Database
from .preferences import effective_cookie, load_crawler_settings
from .sources.base import (
    BaseSource,
    BudgetExceeded,
    ChallengeDetected,
    CrawlContext,
    CrawlPage,
    ListingDTO,
    SourceError,
)
from .sources.demo import DemoSource
from .sources.xianyu import (
    XIANYU_QUICK_FILTERS,
    XIANYU_SORT_LABELS,
    XianyuSource,
    normalize_xianyu_quick_filters,
    normalize_xianyu_sort,
)
from .timeutil import add_seconds, day_key, in_active_hours, local_now, next_active_start, parse_dt, to_iso

logger = logging.getLogger("xianyu_radar.crawler")

TRIGGER_LABELS = {"manual": "手动", "scheduler": "定时"}
LEVEL_MAP = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warn": logging.WARNING,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}

# 详情核实：与搜索巡检解耦为独立任务，串行逐条核实消失挂牌，两类任务之间留出随机间隙
DETAIL_VERIFY_INTERVAL_MINUTES = 10
DETAIL_VERIFY_BATCH_SIZE = 0  # 0 表示每批不限条数，直到核实完队列或遇到风控/预算上限
DETAIL_VERIFY_PAUSE_HOURS = 6
DETAIL_ITEM_BACKOFF_HOURS = 24
DETAIL_ITEM_RECHECK_HOURS = 24
DETAIL_VERIFY_MAX_MISSING_HOURS = 24
TASK_GAP_MIN_MINUTES = 10
TASK_GAP_MAX_MINUTES = 15
DETAIL_PAUSE_KEY = "detail_verify_pause_until"
DETAIL_ITEM_BACKOFF_KEY = "detail_item_backoff"
DETAIL_ITEM_VERIFIED_KEY = "detail_item_verified_at"
DETAIL_VERIFY_QUEUE_KEY = "detail_verify_queue"
DETAIL_VERIFY_LAST_AT_KEY = "detail_verify_last_at"
DETAIL_VERIFY_NOT_BEFORE_KEY = "detail_verify_not_before"
CRAWL_NOT_BEFORE_KEY = "crawl_not_before"


class CrawlerError(Exception):
    status_code = 400
    code = "crawler_error"

    def __init__(self, message: str, *, extra: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.extra = extra or {}


class MonitorNotFound(CrawlerError):
    status_code = 404
    code = "monitor_not_found"


class UnknownSource(CrawlerError):
    status_code = 400
    code = "unknown_source"


class CrawlerBusy(CrawlerError):
    status_code = 409
    code = "crawler_busy"


class CrawlerCooldown(CrawlerError):
    status_code = 429
    code = "cooldown"


class CrawlerBudgetExceeded(CrawlerError):
    status_code = 429
    code = "budget_exhausted"


def _fmt_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    if seconds >= 3600:
        return f"{seconds // 3600} 小时 {(seconds % 3600) // 60} 分钟"
    if seconds >= 60:
        return f"{seconds // 60} 分 {seconds % 60} 秒"
    return f"{seconds} 秒"


def _clean_keyword_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = value.replace("，", ",").split(",")
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item).strip().lower() for item in value if str(item).strip()]


def _filter_price(filters: dict[str, Any], key: str) -> float | None:
    raw = filters.get(key)
    if raw is None or raw == "":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def filter_rejection_reason(dto: ListingDTO, filters: Any, now: datetime | None = None) -> str | None:
    if not isinstance(filters, dict) or not filters:
        return None
    required = _clean_keyword_list(filters.get("required_keywords"))
    excluded = _clean_keyword_list(filters.get("exclude_keywords"))
    blocked_sellers = _clean_keyword_list(filters.get("exclude_sellers"))
    min_price = _filter_price(filters, "min_price")
    max_price = _filter_price(filters, "max_price")
    max_publish_age_days = _filter_price(filters, "max_publish_age_days")
    title = (dto.title or "").lower()
    if required and not any(keyword in title for keyword in required):
        return "标题不包含必含关键词"
    if excluded:
        hits = [keyword for keyword in excluded if keyword in title]
        if hits:
            return f"标题含排除词「{hits[0]}」"
    if blocked_sellers:
        seller_keys = {(dto.seller_name or "").strip().lower(), (dto.seller_id or "").strip().lower()}
        seller_keys.discard("")
        if seller_keys & set(blocked_sellers):
            return f"卖家「{dto.seller_name or dto.seller_id}」已屏蔽"
    if max_publish_age_days is not None and max_publish_age_days > 0 and dto.published_at:
        try:
            age_days = ((now or local_now()) - parse_dt(dto.published_at)).total_seconds() / 86400.0
        except Exception:
            age_days = None
        if age_days is not None and age_days > max_publish_age_days:
            return f"发布于约 {age_days:.0f} 天前，超过「最大发布天数」{max_publish_age_days:g} 天"
    if min_price is not None and dto.price < min_price:
        return f"价格 ¥{dto.price:g} 低于筛选最低价 ¥{min_price:g}"
    if max_price is not None and dto.price > max_price:
        return f"价格 ¥{dto.price:g} 高于筛选最高价 ¥{max_price:g}"
    return None


def filter_listings(items: list[ListingDTO], filters: Any, now: datetime | None = None) -> tuple[list[ListingDTO], int]:
    if not isinstance(filters, dict) or not filters:
        return items, 0
    kept = [dto for dto in items if filter_rejection_reason(dto, filters, now) is None]
    return kept, len(items) - len(kept)


def prune_filtered_listings(
    conn: sqlite3.Connection,
    monitor_id: int,
    filters: Any,
    now: datetime | None = None,
) -> int:
    """删除在售但不符合当前本地筛选规则的旧挂牌，使新规则立即生效。"""
    if not isinstance(filters, dict) or not filters:
        return 0
    rows = conn.execute(
        "SELECT id, title, price, seller_name, seller_id, published_at FROM listings "
        "WHERE monitor_id = ? AND status = 'active'",
        (monitor_id,),
    ).fetchall()
    rejected = [
        int(row["id"])
        for row in rows
        if filter_rejection_reason(
            ListingDTO(
                str(row["id"]),
                row["title"] or "",
                float(row["price"]),
                seller_name=row["seller_name"] or "",
                seller_id=row["seller_id"] or "",
                published_at=row["published_at"] or "",
            ),
            filters,
            now,
        )
    ]
    if not rejected:
        return 0
    placeholders = ",".join("?" for _ in rejected)
    conn.execute(f"DELETE FROM listing_price_history WHERE listing_id IN ({placeholders})", rejected)
    conn.execute(f"DELETE FROM listings WHERE id IN ({placeholders})", rejected)
    return len(rejected)


def explain_filter_rejections(items: list[ListingDTO], filters: Any, limit: int = 2) -> list[str]:
    examples: list[str] = []
    for dto in items:
        reason = filter_rejection_reason(dto, filters)
        if not reason:
            continue
        title = (dto.title or "").strip()
        if len(title) > 26:
            title = title[:26] + "…"
        examples.append(f"「{title}」¥{dto.price:g}（{reason}）")
        if len(examples) >= limit:
            break
    return examples


def describe_filters(filters: Any) -> str:
    if not isinstance(filters, dict) or not filters:
        return "未设置筛选规则"
    parts: list[str] = []
    min_price = _filter_price(filters, "min_price")
    max_price = _filter_price(filters, "max_price")
    if min_price is not None:
        parts.append(f"最低价 ≥ ¥{min_price:g}")
    if max_price is not None:
        parts.append(f"最高价 ≤ ¥{max_price:g}")
    max_publish_age_days = _filter_price(filters, "max_publish_age_days")
    if max_publish_age_days is not None and max_publish_age_days > 0:
        parts.append(f"发布 ≤ {max_publish_age_days:g} 天内")
    sort = normalize_xianyu_sort(filters.get("xianyu_sort"))
    if sort:
        parts.append(f"闲鱼排序「{XIANYU_SORT_LABELS.get(sort, sort)}」")
    quick_filters = normalize_xianyu_quick_filters(filters.get("xianyu_quick_filters"))
    if quick_filters:
        parts.append("闲鱼筛选 " + "、".join(XIANYU_QUICK_FILTERS[token] for token in quick_filters))
    required = _clean_keyword_list(filters.get("required_keywords"))
    excluded = _clean_keyword_list(filters.get("exclude_keywords"))
    if required:
        shown = "、".join(required[:4]) + (f" 等 {len(required)} 个" if len(required) > 4 else "")
        parts.append("必含 " + shown)
    if excluded:
        shown = "、".join(excluded[:6]) + (f" 等 {len(excluded)} 个" if len(excluded) > 6 else "")
        parts.append("排除 " + shown)
    blocked_sellers = [str(name).strip() for name in (filters.get("exclude_sellers") or []) if str(name).strip()]
    if blocked_sellers:
        shown = "、".join(blocked_sellers[:3]) + (f" 等 {len(blocked_sellers)} 个" if len(blocked_sellers) > 3 else "")
        parts.append("屏蔽卖家 " + shown)
    return "，".join(parts) if parts else "未设置筛选规则"


class CrawlerEngine:
    """单飞巡检引擎：同一时刻只运行一个巡检任务，并统一执行拟人节奏、预算与风控冷却。"""

    def __init__(
        self,
        db: Database,
        app_settings: AppSettings,
        *,
        now_fn: Callable[[], datetime] | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
        rng: random.Random | None = None,
        sources: dict[str, BaseSource] | None = None,
        tick_seconds: float = 5.0,
    ):
        self.db = db
        self.app_settings = app_settings
        self._now = now_fn or local_now
        self._sleep = sleep_fn or asyncio.sleep
        self.rng = rng or random.Random()
        if sources is None:
            sources = {
                "demo": DemoSource(),
                "xianyu": XianyuSource(app_settings, rng=self.rng),
            }
        self.sources: dict[str, BaseSource] = sources
        self.tick_seconds = tick_seconds
        self._task: asyncio.Task[Any] | None = None
        self._run_lock = asyncio.Lock()
        self._current: dict[str, Any] | None = None
        self._tick = 0
        self._next_allowed_at: datetime | None = None
        self._pending_source_resets: set[str] = set()

    # ------------------------------------------------------------------ basics
    def now(self) -> datetime:
        return self._now()

    def _fresh_monitor(self, monitor_id: int, fallback: dict[str, Any]) -> dict[str, Any]:
        with self.db.session() as conn:
            latest = repository.get_monitor(conn, monitor_id)
        return latest or fallback

    def _log(
        self,
        run_id: int | None,
        monitor_id: int | None,
        level: str,
        message: str,
    ) -> None:
        level = level if level in LEVEL_MAP else "info"
        with self.db.session() as conn:
            repository.add_log(conn, level, message, self.now(), run_id=run_id, monitor_id=monitor_id)
        logger.log(LEVEL_MAP[level], "[run=%s monitor=%s] %s", run_id, monitor_id, message)

    def log(self, level: str, message: str, *, monitor_id: int | None = None, run_id: int | None = None) -> None:
        self._log(run_id, monitor_id, level, message)

    def _verify_log(self, verify_run_id: int | None, monitor_id: int | None, level: str, message: str) -> None:
        """详情核实日志单独写入 verify_logs，与巡检日志（crawl_logs）互不混淆。"""
        level = level if level in LEVEL_MAP else "info"
        with self.db.session() as conn:
            repository.add_verify_log(conn, verify_run_id, level, message, self.now(), monitor_id=monitor_id)
        logger.log(LEVEL_MAP[level], "[verify=%s monitor=%s] %s", verify_run_id, monitor_id, message)

    # --------------------------------------------------------------- scheduler
    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._scheduler_loop(), name="xianyu-radar-scheduler")

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except BaseException:
                pass
        for source in self.sources.values():
            try:
                await source.close()
            except Exception:
                pass

    async def _scheduler_loop(self) -> None:
        while True:
            try:
                await self.scheduler_tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("scheduler tick failed")
                self._log(None, None, "error", "调度循环出现异常，已记录并继续运行")
            await self._sleep(self.tick_seconds)

    async def scheduler_tick(self) -> dict[str, Any] | None:
        if self._run_lock.locked():
            return None
        settings = load_crawler_settings(self.db)
        if not settings.get("scheduler_enabled") or settings.get("paused"):
            return None
        now = self.now()
        if not in_active_hours(now, str(settings.get("active_start")), str(settings.get("active_end"))):
            return None
        if self._next_allowed_at is not None and now < self._next_allowed_at:
            return None

        cooldown = self._cooldown_until()
        if cooldown is not None and now >= cooldown:
            await self._clear_expired_cooldown(now)
            cooldown = None

        with self.db.session() as conn:
            due = repository.get_due_monitors(conn, to_iso(now))
        if not due:
            return await self._maybe_run_detail_verify(settings, now)

        # 详情核实刚结束的一段时间内不发起巡检，两类网络任务错开执行
        crawl_not_before = self._crawl_not_before()
        if crawl_not_before is not None and now < crawl_not_before:
            return None

        budget_remaining = self._budget_remaining(now, settings)
        candidate: dict[str, Any] | None = None
        for monitor in due:
            source = self.sources.get(monitor.get("source") or "")
            if source is None:
                continue
            if source.requires_network:
                if cooldown is not None and now < cooldown:
                    continue
                if budget_remaining is not None and budget_remaining <= 0:
                    continue
            candidate = monitor
            break
        if candidate is None:
            return None

        try:
            run = await self.run_monitor(int(candidate["id"]), trigger="scheduler")
        except CrawlerCooldown:
            return None
        except CrawlerBudgetExceeded as exc:
            self._log(None, int(candidate["id"]), "warn", f"调度跳过：{exc.message}")
            return None
        except CrawlerBusy:
            return None
        except CrawlerError as exc:
            self._log(None, int(candidate["id"]), "warn", f"调度巡检失败：{exc.message}")
            return None
        return run

    # ------------------------------------------------------------------ status
    def status(self) -> dict[str, Any]:
        now = self.now()
        settings = load_crawler_settings(self.db)
        cooldown = self._cooldown_until()
        remaining = 0
        if cooldown is not None:
            remaining = int((cooldown - now).total_seconds())
            if remaining <= 0:
                cooldown = None
                remaining = 0
        limit = self._budget_limit(settings)
        used = self._budget_used(now)
        detail_paused = self._detail_verify_paused_until(now)
        with self.db.session() as conn:
            next_row = conn.execute("SELECT MIN(next_crawl_at) AS t FROM monitors WHERE enabled = 1").fetchone()
            last_runs = repository.get_runs(conn, 1)
        session_info: dict[str, Any] | None = None
        xianyu = self.sources.get("xianyu")
        if xianyu is not None:
            session_info = xianyu.session_info()
            session_info["cookie_configured"] = bool(effective_cookie(settings, self.app_settings))
        return {
            "running": self._run_lock.locked(),
            "current": dict(self._current) if self._current else None,
            "scheduler_running": self._task is not None and not self._task.done(),
            "tick_seconds": self.tick_seconds,
            "paused": bool(settings.get("paused")),
            "scheduler_enabled": bool(settings.get("scheduler_enabled")),
            "cooldown_until": to_iso(cooldown) if cooldown else None,
            "cooldown_remaining_seconds": remaining,
            "daily_budget": {
                "date": day_key(now),
                "used": used,
                "limit": limit,
                "remaining": max(0, limit - used) if limit > 0 else None,
            },
            "next_crawl_at": next_row["t"] if next_row else None,
            "in_active_hours": in_active_hours(now, str(settings.get("active_start")), str(settings.get("active_end"))),
            "last_run": last_runs[0] if last_runs else None,
            "source_session": session_info,
            "detail_verify": {
                "queue": len(self._detail_verify_queue()),
                "paused_until": to_iso(detail_paused) if detail_paused else None,
                "max_age_hours": self._detail_max_age_hours(settings),
                "interval_minutes": DETAIL_VERIFY_INTERVAL_MINUTES,
                "batch_size": DETAIL_VERIFY_BATCH_SIZE,
            },
            "server_time": to_iso(now),
        }

    # ------------------------------------------------------- runtime helpers
    def _cooldown_until(self) -> datetime | None:
        raw = self.db.get_runtime_state("cooldown_until")
        if not raw:
            return None
        try:
            return parse_dt(raw)
        except Exception:
            return None

    async def reset_source_session(self, source_name: str = "xianyu") -> bool:
        """重置数据源会话；巡检/核实进行中时延迟到任务结束后关闭，避免打断正在进行的请求。"""
        source = self.sources.get(source_name)
        if source is None:
            return False
        if self._run_lock.locked():
            self._pending_source_resets.add(source_name)
            return False
        await source.close()
        return True

    async def _apply_pending_source_resets(self) -> None:
        if not self._pending_source_resets:
            return
        names = list(self._pending_source_resets)
        self._pending_source_resets.clear()
        for name in names:
            source = self.sources.get(name)
            if source is None:
                continue
            try:
                await source.close()
            except Exception:
                logger.exception("failed to reset source session %s", name)

    async def clear_cooldown(self, *, reason: str = "已手动解除风控冷却") -> dict[str, Any]:
        until = self._cooldown_until()
        self.db.set_runtime_state("cooldown_until", None)
        for source in self.sources.values():
            if source.requires_network:
                await self.reset_source_session(source.name)
        if until is not None:
            self.log("warn", f"{reason}：已关闭旧会话，下次巡检会重新预热并访问闲鱼")
        return self.status()

    async def _clear_expired_cooldown(self, now: datetime) -> None:
        until = self._cooldown_until()
        if until is None or now < until:
            return
        self.db.set_runtime_state("cooldown_until", None)
        xianyu = self.sources.get("xianyu")
        if xianyu is not None:
            await xianyu.close()
        self._log(None, None, "info", "风控冷却结束：已关闭旧会话，恢复后首次访问会重新预热")

    def _detail_verify_paused_until(self, now: datetime) -> datetime | None:
        raw = self.db.get_runtime_state(DETAIL_PAUSE_KEY)
        if not raw:
            return None
        try:
            until = parse_dt(str(raw))
        except Exception:
            return None
        return until if until > now else None

    def _detail_verify_last_at(self) -> datetime | None:
        raw = self.db.get_runtime_state(DETAIL_VERIFY_LAST_AT_KEY)
        if not raw:
            return None
        try:
            return parse_dt(str(raw))
        except Exception:
            return None

    def _task_gap(self) -> timedelta:
        return timedelta(minutes=self.rng.uniform(TASK_GAP_MIN_MINUTES, TASK_GAP_MAX_MINUTES))

    def _crawl_not_before(self) -> datetime | None:
        raw = self.db.get_runtime_state(CRAWL_NOT_BEFORE_KEY)
        if not raw:
            return None
        try:
            return parse_dt(str(raw))
        except Exception:
            return None

    def _detail_verify_not_before(self) -> datetime | None:
        raw = self.db.get_runtime_state(DETAIL_VERIFY_NOT_BEFORE_KEY)
        if raw:
            try:
                return parse_dt(str(raw))
            except Exception:
                pass
        # 兼容旧数据：没有记录过间隙时，以最近一次巡检结束时间 + 最小间隙兜底
        with self.db.session() as conn:
            recent_runs = repository.get_runs(conn, 5)
        for recent in recent_runs:
            if recent.get("status") == "skipped":
                continue
            finished_raw = recent.get("finished_at") or recent.get("started_at")
            if finished_raw:
                try:
                    return parse_dt(str(finished_raw)) + timedelta(minutes=TASK_GAP_MIN_MINUTES)
                except Exception:
                    pass
            break
        return None

    def _detail_verify_queue(self) -> list[dict[str, Any]]:
        raw = self.db.get_runtime_state(DETAIL_VERIFY_QUEUE_KEY, [])
        if not isinstance(raw, list):
            return []
        return [item for item in raw if isinstance(item, dict) and item.get("item_id")]

    def _save_detail_verify_queue(self, entries: list[dict[str, Any]]) -> None:
        self.db.set_runtime_state(DETAIL_VERIFY_QUEUE_KEY, entries[:500])

    @staticmethod
    def _detail_max_age_hours(settings: dict[str, Any]) -> float:
        raw = settings.get("detail_verify_max_age_hours", DETAIL_VERIFY_MAX_MISSING_HOURS)
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = float(DETAIL_VERIFY_MAX_MISSING_HOURS)
        return max(0.0, value)

    def _detail_recently_verified(self, now: datetime) -> dict[str, datetime]:
        raw = self.db.get_runtime_state(DETAIL_ITEM_VERIFIED_KEY, {})
        result: dict[str, datetime] = {}
        if isinstance(raw, dict):
            for item_id, at_text in raw.items():
                try:
                    at = parse_dt(str(at_text))
                except Exception:
                    continue
                if at + timedelta(hours=DETAIL_ITEM_RECHECK_HOURS) > now:
                    result[str(item_id)] = at
        return result

    def _record_detail_verified(self, item_id: str, now: datetime) -> None:
        recent = self._detail_recently_verified(now)
        recent[item_id] = now
        self.db.set_runtime_state(
            DETAIL_ITEM_VERIFIED_KEY,
            {key: to_iso(value) for key, value in recent.items()},
        )

    def _enqueue_detail_candidates(
        self,
        monitor_id: int,
        candidates: list[dict[str, Any]],
        seen_ids: set[str],
        now: datetime,
        max_age_hours: float,
    ) -> tuple[int, set[str]]:
        """返回 (新增入队的条数, 超龄直接标下架的 item_id 集合)。"""
        backoff = self._detail_item_backoff(now)
        recent_verified = self._detail_recently_verified(now)
        cutoff = now - timedelta(hours=max_age_hours) if max_age_hours > 0 else None

        def is_stale(candidate: dict[str, Any]) -> bool:
            if cutoff is None:
                return False
            last_seen_raw = candidate.get("last_seen_at")
            if not last_seen_raw:
                return False
            try:
                return parse_dt(str(last_seen_raw)) < cutoff
            except Exception:
                return False

        # 超过阈值（默认 1 天）的旧链接不具备核实价值：不再请求详情，直接标记为已下架
        stale_ids = {
            str(candidate["platform_item_id"])
            for candidate in candidates
            if str(candidate["platform_item_id"]) not in seen_ids and is_stale(candidate)
        }
        queue = [
            entry
            for entry in self._detail_verify_queue()
            if str(entry.get("item_id")) not in seen_ids
            and str(entry.get("item_id")) not in backoff
            and str(entry.get("item_id")) not in stale_ids
        ]
        known = {str(entry.get("item_id")) for entry in queue}
        added = 0
        for candidate in candidates:
            item_id = str(candidate["platform_item_id"])
            if (
                item_id in seen_ids
                or item_id in stale_ids
                or item_id in known
                or item_id in backoff
                or item_id in recent_verified
            ):
                continue
            queue.append({"monitor_id": int(monitor_id), "item_id": item_id, "queued_at": to_iso(now)})
            known.add(item_id)
            added += 1
        self._save_detail_verify_queue(queue)
        return added, stale_ids

    def _persist_published_at(self, monitor_id: int, items: list[ListingDTO]) -> None:
        """旧库数据没有发布时间：被筛掉的已解析结果也补写发布时间，以便按当前规则清理旧挂牌。"""
        rows = [(dto.published_at, monitor_id, str(dto.platform_item_id)) for dto in items if dto.published_at]
        if not rows:
            return
        with self.db.session() as conn:
            conn.executemany(
                "UPDATE listings SET published_at = ? WHERE monitor_id = ? AND platform_item_id = ? "
                "AND status = 'active' AND (published_at IS NULL OR published_at = '')",
                rows,
            )

    def _drop_detail_queue_entries(self, monitor_id: int) -> int:
        queue = self._detail_verify_queue()
        kept = [entry for entry in queue if int(entry.get("monitor_id") or 0) != int(monitor_id)]
        removed = len(queue) - len(kept)
        if removed:
            self._save_detail_verify_queue(kept)
        return removed

    def _requeue_detail_entries(self, entries: list[dict[str, Any]]) -> None:
        if not entries:
            return
        queue = self._detail_verify_queue()
        known = {str(entry.get("item_id")) for entry in queue}
        for entry in entries:
            item_id = str(entry.get("item_id") or "")
            if item_id and item_id not in known:
                queue.append(entry)
                known.add(item_id)
        self._save_detail_verify_queue(queue)

    def _detail_item_backoff(self, now: datetime) -> dict[str, datetime]:
        raw = self.db.get_runtime_state(DETAIL_ITEM_BACKOFF_KEY, {})
        result: dict[str, datetime] = {}
        if isinstance(raw, dict):
            for item_id, until_text in raw.items():
                try:
                    until = parse_dt(str(until_text))
                except Exception:
                    continue
                if until > now:
                    result[str(item_id)] = until
        return result

    def _record_detail_challenge(self, item_id: str, now: datetime) -> None:
        backoff = self._detail_item_backoff(now)
        backoff[item_id] = now + timedelta(hours=DETAIL_ITEM_BACKOFF_HOURS)
        self.db.set_runtime_state(
            DETAIL_ITEM_BACKOFF_KEY,
            {key: to_iso(value) for key, value in backoff.items()},
        )
        self.db.set_runtime_state(DETAIL_PAUSE_KEY, to_iso(now + timedelta(hours=DETAIL_VERIFY_PAUSE_HOURS)))

    def _budget_limit(self, settings: dict[str, Any]) -> int:
        try:
            return max(0, int(settings.get("daily_request_limit") or 0))
        except (TypeError, ValueError):
            return 0

    def _budget_used(self, now: datetime) -> int:
        state = self.db.get_runtime_state("daily_budget", {})
        if not isinstance(state, dict) or state.get("date") != day_key(now):
            return 0
        try:
            return int(state.get("count") or 0)
        except (TypeError, ValueError):
            return 0

    def _budget_remaining(self, now: datetime, settings: dict[str, Any]) -> int | None:
        limit = self._budget_limit(settings)
        if limit <= 0:
            return None
        return max(0, limit - self._budget_used(now))

    async def _before_network_request(
        self,
        settings: dict[str, Any],
        run_id: int,
        monitor_id: int,
        *,
        log_fn: Callable[[str, str], None] | None = None,
    ) -> None:
        now = self.now()
        limit = self._budget_limit(settings)
        used = self._budget_used(now)
        if limit > 0 and used >= limit:
            raise BudgetExceeded(f"已达到每日请求预算上限（{limit} 次），今日不再访问外部平台")
        since_break = int(self.db.get_runtime_state("requests_since_break", 0) or 0)
        every = int(settings.get("long_break_every") or 0)
        if every > 0 and since_break >= every:
            minutes = float(settings.get("long_break_minutes") or 0)
            if minutes > 0:
                pause = minutes * 60 * self.rng.uniform(0.85, 1.15)
                message = f"已连续请求 {since_break} 次，进入 {pause / 60:.1f} 分钟长休息（拟人节奏）"
                if log_fn is not None:
                    log_fn("info", message)
                else:
                    self._log(run_id, monitor_id, "info", message)
                await self._sleep(pause)
            since_break = 0
        self.db.set_runtime_state("daily_budget", {"date": day_key(now), "count": used + 1})
        self.db.set_runtime_state("requests_since_break", since_break + 1)

    def _jitter_factor(self, settings: dict[str, Any]) -> float:
        try:
            pct = max(0.0, min(float(settings.get("jitter_pct") or 0), 50.0)) / 100.0
        except (TypeError, ValueError):
            pct = 0.0
        return 1.0 + self.rng.uniform(-pct, pct)

    def compute_next_crawl(
        self,
        monitor: dict[str, Any],
        settings: dict[str, Any],
        now: datetime,
        *,
        extra_seconds: float = 0.0,
        not_before: datetime | None = None,
    ) -> str:
        interval = max(1, int(monitor.get("interval_minutes") or 30)) * 60
        candidate = add_seconds(now, interval * self._jitter_factor(settings) + extra_seconds)
        if not_before is not None and candidate < not_before:
            candidate = not_before
        if not in_active_hours(candidate, str(settings.get("active_start")), str(settings.get("active_end"))):
            candidate = next_active_start(candidate, str(settings.get("active_start"))) + timedelta(
                seconds=self.rng.uniform(0, 900)
            )
        return to_iso(candidate)

    def _page_delay_seconds(self, settings: dict[str, Any]) -> float:
        try:
            lo = max(0.0, float(settings.get("page_delay_min_seconds") or 0))
            hi = max(lo, float(settings.get("page_delay_max_seconds") or lo))
        except (TypeError, ValueError):
            lo, hi = 5.0, 12.0
        return self.rng.uniform(lo, hi)

    def _detail_delay_seconds(self, settings: dict[str, Any]) -> float:
        try:
            raw_lo = settings.get("min_delay_seconds")
            raw_hi = settings.get("max_delay_seconds")
            lo = max(0.0, float(raw_lo)) if raw_lo is not None else 3.0
            hi = max(lo, float(raw_hi)) if raw_hi is not None else max(lo, 8.0)
        except (TypeError, ValueError):
            lo, hi = 3.0, 8.0
        return self.rng.uniform(lo, hi)

    # ------------------------------------------------------------- run logic
    async def run_monitor(self, monitor_id: int, trigger: str = "manual") -> dict[str, Any]:
        with self.db.session() as conn:
            monitor = repository.get_monitor(conn, monitor_id)
        if monitor is None:
            raise MonitorNotFound(f"监控项 #{monitor_id} 不存在")
        source = self.sources.get(monitor.get("source") or "")
        if source is None:
            raise UnknownSource(f"未知数据源：{monitor.get('source')}（可选：{', '.join(self.sources)}）")
        if self._run_lock.locked():
            current = self._current or {}
            name = current.get("monitor_name")
            if current.get("task") == "recheck":
                raise CrawlerBusy(
                    "正在核实待定记录" + (f"（{name}）" if name else "") + "，核实结束后才能再次巡检",
                    extra={"current": current},
                )
            raise CrawlerBusy(
                "已有巡检任务正在进行" + (f"（{name}）" if name else ""),
                extra={"current": current},
            )
        async with self._run_lock:
            try:
                return await self._run_locked(monitor, source, trigger)
            except asyncio.CancelledError:
                raise
            except CrawlerError:
                raise
            except Exception as exc:
                logger.exception("crawl run crashed")
                current = self._current or {}
                run_id = current.get("run_id")
                if run_id:
                    try:
                        with self.db.session() as conn:
                            repository.finish_run(
                                conn,
                                int(run_id),
                                status="failed",
                                started=parse_dt(current["started_at"]),
                                now=self.now(),
                                message=f"巡检异常中止：{type(exc).__name__}: {exc}",
                                details={"error_kind": "unexpected"},
                            )
                    except Exception:
                        logger.exception("failed to mark crashed run")
                raise CrawlerError(f"巡检异常中止：{type(exc).__name__}: {exc}") from exc

    def _record_skipped_run(
        self,
        monitor: dict[str, Any],
        trigger: str,
        now: datetime,
        message: str,
        code: str,
    ) -> dict[str, Any]:
        settings = load_crawler_settings(self.db)
        monitor_id = int(monitor["id"])
        next_at = self.compute_next_crawl(monitor, settings, now, extra_seconds=self.rng.uniform(600, 1800))
        with self.db.session() as conn:
            run_id = repository.create_run(conn, monitor, trigger, now)
            repository.finish_run(
                conn,
                run_id,
                status="skipped",
                started=now,
                now=now,
                message=message,
                details={"code": code, "source": monitor.get("source")},
            )
            repository.update_crawl_schedule(conn, monitor_id, last_crawled_at=None, next_crawl_at=next_at)
        self._log(run_id, monitor_id, "warn", f"已跳过巡检：{message}")
        with self.db.session() as conn:
            run = repository.get_run(conn, run_id)
        assert run is not None
        return run

    async def _run_locked(self, monitor: dict[str, Any], source: BaseSource, trigger: str) -> dict[str, Any]:
        settings = load_crawler_settings(self.db)
        cookie = effective_cookie(settings, self.app_settings)
        started = self.now()
        monitor_id = int(monitor["id"])

        if source.requires_network:
            cooldown = self._cooldown_until()
            if cooldown is not None and cooldown > started:
                remaining = int((cooldown - started).total_seconds())
                raise CrawlerCooldown(
                    f"平台风控冷却中，还需等待 {_fmt_duration(remaining)}，期间不再访问闲鱼",
                    extra={"cooldown_until": to_iso(cooldown), "remaining_seconds": remaining},
                )
            if cooldown is not None:
                await self._clear_expired_cooldown(started)
            if source.name == "xianyu" and not cookie:
                return self._record_skipped_run(
                    monitor,
                    trigger,
                    started,
                    "未配置闲鱼登录 Cookie：请先在「设置」粘贴浏览器 Cookie，或改用演示数据源",
                    "no_cookie",
                )
            limit = self._budget_limit(settings)
            used = self._budget_used(started)
            if limit > 0 and used >= limit:
                raise CrawlerBudgetExceeded(
                    f"已达到每日请求预算（{limit} 次），今日不再访问外部平台",
                    extra={"limit": limit, "used": used},
                )

        self._tick += 1
        with self.db.session() as conn:
            run_id = repository.create_run(conn, monitor, trigger, started)
        self._current = {
            "task": "crawl",
            "run_id": run_id,
            "monitor_id": monitor_id,
            "monitor_name": monitor["name"],
            "source": source.name,
            "trigger": trigger,
            "started_at": to_iso(started),
        }
        self._log(
            run_id,
            monitor_id,
            "info",
            f"开始巡检「{monitor['name']}」（触发：{TRIGGER_LABELS.get(trigger, trigger)}，数据源：{source.label}）",
        )

        # 规则更新后的首次巡检：旧挂牌全部作废，只保留收藏与手动排除的记录
        if source.requires_network and self._fresh_monitor(monitor_id, monitor).get("reset_listings_pending"):
            with self.db.session() as conn:
                removed, kept = repository.reset_monitor_listings(conn, monitor_id)
                conn.execute("UPDATE monitors SET reset_listings_pending = 0 WHERE id = ?", (monitor_id,))
            dropped = self._drop_detail_queue_entries(monitor_id)
            self._log(
                run_id,
                monitor_id,
                "info",
                f"筛选规则已更新：清空此前的 {removed} 条挂牌"
                + (f"，保留收藏/已排除 {kept} 条" if kept else "")
                + "，本次巡检结果作为新的挂牌数据",
            )
            if dropped:
                self._log(run_id, monitor_id, "info", f"同时移除 {dropped} 条过期的详情核实队列条目")

        monitor_ctx = dict(monitor)
        monitor_ctx["_now"] = started
        ctx = CrawlContext(
            monitor=monitor_ctx,
            run_id=run_id,
            settings=settings,
            cookie=cookie,
            tick=self._tick,
            log=lambda level, msg: self._log(run_id, monitor_id, level, msg),
            before_request=lambda: self._before_network_request(settings, run_id, monitor_id),
            sleep=self._sleep,
        )

        collected: dict[str, ListingDTO] = {}
        pages_done = 0
        last_has_more = False
        error_kind: str | None = None
        failure_message = ""
        cooldown_until: datetime | None = None
        raw_seen = 0
        filtered_out = 0
        raw_sample: list[ListingDTO] = []
        raw_prices: list[float] = []

        try:
            filter_summary = describe_filters(monitor.get("filters"))
            if source.requires_network and filter_summary != "未设置筛选规则":
                ctx.log("info", f"本次巡检筛选条件：{filter_summary}")
            if source.requires_network:
                max_pages = max(
                    1,
                    min(int(monitor.get("max_pages") or 1), max(1, int(settings.get("max_pages_cap") or 3))),
                )
            else:
                max_pages = 1

            for page in range(1, max_pages + 1):
                if page > 1:
                    delay = self._page_delay_seconds(settings)
                    if delay > 0:
                        ctx.log("info", f"翻页暂停 {delay:.1f} 秒（拟人节奏）")
                        await self._sleep(delay)
                try:
                    result: CrawlPage = await source.fetch_page(monitor_ctx, page, ctx)
                except ChallengeDetected as exc:
                    error_kind = "challenge"
                    failure_message = f"第 {page} 页触发平台安全校验：{exc.reason}"
                    break
                except BudgetExceeded as exc:
                    error_kind = "budget"
                    failure_message = str(exc)
                    break
                except SourceError as exc:
                    error_kind = "source"
                    failure_message = f"第 {page} 页获取失败：{exc}"
                    break
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.exception("unexpected crawl error")
                    error_kind = "unexpected"
                    failure_message = f"第 {page} 页出现未预期错误：{type(exc).__name__}: {exc}"
                    break
                pages_done += 1
                last_has_more = bool(result.has_more)
                page_items = result.items
                raw_seen += len(result.items)
                for dto in result.items:
                    raw_prices.append(float(dto.price))
                    if len(raw_sample) < 5:
                        raw_sample.append(dto)
                if source.requires_network:
                    latest_filters = self._fresh_monitor(monitor_id, monitor).get("filters")
                    filter_now = self.now()
                    page_items, dropped = filter_listings(page_items, latest_filters, filter_now)
                    if dropped:
                        filtered_out += dropped
                        dropped_dtos = [
                            dto
                            for dto in result.items
                            if filter_rejection_reason(dto, latest_filters, filter_now) is not None
                        ]
                        self._persist_published_at(monitor_id, dropped_dtos)
                        examples = explain_filter_rejections(result.items, latest_filters, limit=2)
                        ctx.log(
                            "info",
                            f"第 {page} 页按筛选规则过滤掉 {dropped} 条不相关结果"
                            + ("；例如 " + "；".join(examples) if examples else ""),
                        )
                ctx.log(
                    "info",
                    f"第 {page} 页完成：解析 {len(result.items)} 条，"
                    f"结果总数 {result.total if result.total is not None else '未知'}",
                )
                for dto in page_items:
                    key = dto.platform_item_id
                    if key and key not in collected:
                        collected[key] = dto
                if not last_has_more:
                    break
        except asyncio.CancelledError:
            with self.db.session() as conn:
                repository.finish_run(
                    conn,
                    run_id,
                    status="failed",
                    started=started,
                    now=self.now(),
                    message="服务停止或任务被取消，本次巡检中断",
                    pages=pages_done,
                    items_found=len(collected),
                    details={"error_kind": "cancelled"},
                )
            self._current = None
            raise

        try:
            finished_at = self.now()
            latest_monitor = self._fresh_monitor(monitor_id, monitor)
            items_list = list(collected.values())
            pruned_filtered = 0
            if source.requires_network:
                items_list, late_filtered = filter_listings(items_list, latest_monitor.get("filters"), finished_at)
                if late_filtered:
                    filtered_out += late_filtered
                    ctx.log(
                        "info",
                        f"巡检期间筛选规则已更新，按最新规则过滤掉 {late_filtered} 条已解析结果",
                    )
                with self.db.session() as conn:
                    pruned_filtered = prune_filtered_listings(
                        conn, monitor_id, latest_monitor.get("filters"), finished_at
                    )
                if pruned_filtered:
                    ctx.log("info", f"按当前筛选规则清理 {pruned_filtered} 条不再符合条件的旧挂牌")
            monitor = latest_monitor
            complete = error_kind is None and not last_has_more

            # 结果数超过翻页上限时无法遍历全部结果，但对价格排序的搜索，扫描窗口已覆盖一段完整的
            # 价格区间：落在该区间内却未出现的挂牌可作为待核实候选，再查商品详情确认状态。
            price_window: tuple[str, float] | None = None
            if error_kind is None and not complete and source.requires_network and raw_prices:
                sort_key = normalize_xianyu_sort((monitor.get("filters") or {}).get("xianyu_sort"))
                if sort_key == "price_asc":
                    price_window = ("asc", max(raw_prices))
                elif sort_key == "price_desc":
                    price_window = ("desc", min(raw_prices))

            if error_kind is None and not items_list:
                complete = False
                filter_summary = describe_filters(monitor.get("filters"))
                if raw_seen > 0 and filtered_out > 0:
                    error_kind = "filtered"
                    examples = explain_filter_rejections(raw_sample, monitor.get("filters"), limit=2)
                    failure_message = (
                        f"搜索到 {raw_seen} 条商品，但全部被筛选规则过滤（{filter_summary}）"
                        + ("，例如 " + "；".join(examples) if examples else "")
                        + "。请编辑监控项放宽筛选条件（尤其是价格区间与排除关键词）后重试"
                    )
                elif source.requires_network and filter_summary != "未设置筛选规则":
                    error_kind = "filtered"
                    failure_message = (
                        f"闲鱼搜索没有返回任何商品（当前筛选条件：{filter_summary}）。"
                        "可能是闲鱼原生筛选/排序条件过严、发布时间范围过窄或关键词无匹配结果；"
                        "请编辑监控项放宽筛选条件后重试"
                    )
                else:
                    error_kind = "empty"
                    failure_message = "未获取到任何商品数据，为避免误判本次不更新挂牌状态"

            detail_checked = 0
            detail_statuses: dict[str, str] | None = None
            detail_queued = 0
            detail_stale_ids: set[str] = set()
            if (
                error_kind is None
                and items_list
                and (complete or price_window is not None)
                and hasattr(source, "fetch_item_status")
            ):
                detail_statuses = {}
                seen_ids = {str(dto.platform_item_id) for dto in items_list}
                with self.db.session() as conn:
                    candidates = repository.list_end_candidates(
                        conn,
                        monitor_id,
                        seen_ids,
                        complete=complete,
                        price_window=price_window,
                    )
                if candidates:
                    detail_queued, detail_stale_ids = self._enqueue_detail_candidates(
                        monitor_id,
                        candidates,
                        seen_ids,
                        finished_at,
                        self._detail_max_age_hours(settings),
                    )
                    batch_text = (
                        f"每批最多 {DETAIL_VERIFY_BATCH_SIZE} 条"
                        if DETAIL_VERIFY_BATCH_SIZE > 0
                        else "每批不限条数"
                    )
                    queue_text = (
                        f"新增 {detail_queued} 条进入详情核实队列（每 {DETAIL_VERIFY_INTERVAL_MINUTES} 分钟一批，{batch_text}）"
                        if detail_queued
                        else ""
                    )
                    stale_text = (
                        f"{len(detail_stale_ids)} 条超过 {self._detail_max_age_hours(settings):g} 小时未再出现，直接标记为已下架"
                        if detail_stale_ids
                        else ""
                    )
                    detail_text = "；".join(part for part in (queue_text, stale_text) if part)
                    if detail_text:
                        ctx.log(
                            "info",
                            f"搜索中消失的 {len(candidates)} 条挂牌中：{detail_text}（本轮不请求详情接口）",
                        )

            if error_kind is None:
                run_status = "success"
            elif error_kind == "challenge":
                run_status = "blocked"
                minutes = max(1, int(settings.get("block_cooldown_minutes") or 45))
                cooldown_until = finished_at + timedelta(minutes=minutes)
            elif error_kind in ("empty", "filtered"):
                run_status = "failed"
            else:
                run_status = "partial" if items_list else "failed"

            applied: dict[str, int] | None = None
            snapshot: dict[str, Any] | None = None
            next_at = self.compute_next_crawl(monitor, settings, finished_at)

            if error_kind == "challenge" and cooldown_until is not None:
                next_at = self.compute_next_crawl(
                    monitor,
                    settings,
                    finished_at,
                    not_before=cooldown_until + timedelta(seconds=self.rng.uniform(60, 300)),
                )
                self.db.set_runtime_state("cooldown_until", to_iso(cooldown_until))
            elif error_kind in ("empty", "unexpected"):
                next_at = self.compute_next_crawl(
                    monitor, settings, finished_at, extra_seconds=self.rng.uniform(120, 300)
                )

            should_apply = bool(items_list) and run_status in ("success", "partial", "blocked")
            if should_apply:
                with self.db.session() as conn:
                    applied = repository.apply_crawl_results(
                        conn,
                        monitor,
                        items_list,
                        complete=complete,
                        now=finished_at,
                        estimated=not source.requires_network,
                        price_window=price_window,
                        end_statuses=detail_statuses,
                        expired_delist_ids=detail_stale_ids,
                    )
                    snapshot = repository.create_snapshot(
                        conn,
                        monitor,
                        run_id=run_id,
                        now=finished_at,
                        new_count=applied["new_items"],
                        sold_count=applied["sold_items"],
                    )
                    repository.update_crawl_schedule(
                        conn,
                        monitor_id,
                        last_crawled_at=to_iso(finished_at),
                        next_crawl_at=next_at,
                    )
            else:
                with self.db.session() as conn:
                    repository.update_crawl_schedule(
                        conn,
                        monitor_id,
                        last_crawled_at=to_iso(finished_at),
                        next_crawl_at=next_at,
                    )
                    # 其他监控若正在等待同一数据源，交由调度器按冷却窗口跳过；这里只需保留冷却时间。

            applied_text = ""
            if applied is not None and snapshot is not None:
                applied_text = (
                    f"新增 {applied['new_items']}，价格变动 {applied['price_changes']}，"
                    f"成交 {applied['sold_items']}，下架 {applied['delisted_items']}，"
                    f"当前在售 {snapshot['active_count']}，"
                    f"均价 {snapshot['avg_price'] if snapshot['avg_price'] is not None else '—'}，"
                    f"最低价 {snapshot['min_price'] if snapshot['min_price'] is not None else '—'}"
                )

            if run_status == "success":
                run_message = f"巡检完成：{applied_text}"
            elif run_status == "blocked":
                run_message = failure_message + ("；此前页面数据已保存" if should_apply else "；本次未写入行情数据")
            elif run_status == "partial":
                run_message = failure_message + "；此前页面数据已保存"
            else:
                run_message = failure_message
                if error_kind == "empty" and pages_done > 0:
                    run_message = failure_message

            details: dict[str, Any] = {
                "error_kind": error_kind,
                "complete": complete,
                "has_more": last_has_more,
                "snapshot_id": snapshot["id"] if snapshot else None,
                "raw_items": raw_seen,
                "filtered_out": filtered_out,
                "pruned_filtered": pruned_filtered,
                "detail_checked": detail_checked,
                "detail_queued": detail_queued,
            }
            if detail_statuses is not None:
                details["detail_resolved"] = {
                    "sold": sum(1 for status in detail_statuses.values() if status == "sold"),
                    "delisted": sum(1 for status in detail_statuses.values() if status == "delisted"),
                }
            if price_window is not None:
                details["price_window"] = {"direction": price_window[0], "boundary": price_window[1]}
            if cooldown_until is not None:
                details["cooldown_until"] = to_iso(cooldown_until)
            if applied is not None:
                details["applied"] = applied

            with self.db.session() as conn:
                repository.finish_run(
                    conn,
                    run_id,
                    status=run_status,
                    started=started,
                    now=finished_at,
                    message=run_message,
                    pages=pages_done,
                    items_found=len(items_list),
                    new_items=applied["new_items"] if applied else 0,
                    price_changes=applied["price_changes"] if applied else 0,
                    ended_items=applied["ended_items"] if applied else 0,
                    details=details,
                )

            if run_status == "blocked":
                self._log(
                    run_id,
                    monitor_id,
                    "warn",
                    f"{failure_message}。已停止访问并冷却至 {to_iso(cooldown_until)}；不会尝试绕过验证，"
                    "请人工打开闲鱼确认账号状态，或稍后更新 Cookie。",
                )
                if source.requires_network:
                    await source.close()
                self.db.set_runtime_state("requests_since_break", 0)
            elif run_status == "failed":
                self._log(run_id, monitor_id, "error", f"巡检失败：{run_message}")
            else:
                if applied_text:
                    self._log(run_id, monitor_id, "info", applied_text)
                self._log(run_id, monitor_id, "info", f"巡检结束：{run_message}，下次计划 {next_at}")

            if source.requires_network:
                lo = float(settings.get("min_delay_seconds") or 3.0)
                hi = max(lo, float(settings.get("max_delay_seconds") or lo))
                self._next_allowed_at = add_seconds(finished_at, self.rng.uniform(lo, hi))
                # 详情核实与搜索巡检错开：本次巡检结束后 10~15 分钟内不发起详情核实
                self.db.set_runtime_state(
                    DETAIL_VERIFY_NOT_BEFORE_KEY,
                    to_iso(finished_at + self._task_gap()),
                )

            with self.db.session() as conn:
                run = repository.get_run(conn, run_id)
            assert run is not None
            return run
        finally:
            self._current = None
            await self._apply_pending_source_resets()

    async def _maybe_run_detail_verify(
        self,
        settings: dict[str, Any],
        now: datetime,
    ) -> dict[str, Any] | None:
        if self._run_lock.locked() or not self._detail_verify_queue():
            return None
        if self._detail_verify_paused_until(now) is not None:
            return None
        cooldown = self._cooldown_until()
        if cooldown is not None and cooldown > now:
            return None
        last = self._detail_verify_last_at()
        if last is not None and last + timedelta(minutes=DETAIL_VERIFY_INTERVAL_MINUTES) > now:
            return None
        not_before = self._detail_verify_not_before()
        if not_before is not None and now < not_before:
            return None
        limit = self._budget_limit(settings)
        if limit > 0 and self._budget_used(now) >= limit:
            return None
        async with self._run_lock:
            result = await self._detail_verify_locked(settings, now)
        if result is not None:
            lo = float(settings.get("min_delay_seconds") or 3.0)
            hi = max(lo, float(settings.get("max_delay_seconds") or lo))
            self._next_allowed_at = add_seconds(self.now(), self.rng.uniform(lo, hi))
            self.db.set_runtime_state(CRAWL_NOT_BEFORE_KEY, to_iso(self.now() + self._task_gap()))
        return result

    def _start_verify_run(self, batch: list[dict[str, Any]], now: datetime) -> int:
        monitor_ids: list[int] = []
        for entry in batch:
            mid = int(entry.get("monitor_id") or 0)
            if mid and mid not in monitor_ids:
                monitor_ids.append(mid)
        monitor_id = monitor_ids[0] if monitor_ids else None
        with self.db.session() as conn:
            monitor = repository.get_monitor(conn, monitor_id) if monitor_id is not None else None
            if monitor is not None:
                name = str(monitor["name"])
                if len(monitor_ids) > 1:
                    name = f"{name} 等 {len(monitor_ids)} 个监控项"
                return repository.create_verify_run(
                    conn,
                    monitor_id=int(monitor["id"]),
                    monitor_name=name,
                    source=str(monitor.get("source") or "xianyu"),
                    now=now,
                )
            return repository.create_verify_run(
                conn,
                monitor_id=None,
                monitor_name="详情核实",
                source="xianyu",
                now=now,
            )

    def _finish_verify_run(self, run_id: int, started: datetime, result: dict[str, Any]) -> None:
        status = str(result.get("status") or "success")
        if status not in ("success", "blocked", "partial", "skipped", "failed"):
            status = "success"
        try:
            with self.db.session() as conn:
                repository.finish_verify_run(
                    conn,
                    run_id,
                    status=status,
                    started=started,
                    now=self.now(),
                    message=str(result.get("message") or "详情核实完成"),
                    checked=int(result.get("checked") or 0),
                    sold=int(result.get("sold") or 0),
                    delisted=int(result.get("delisted") or 0),
                    online=int(result.get("online") or 0),
                    details={
                        "detail_checked": int(result.get("checked") or 0),
                        "sold": int(result.get("sold") or 0),
                        "delisted": int(result.get("delisted") or 0),
                        "online": int(result.get("online") or 0),
                        "queue_remaining": len(self._detail_verify_queue()),
                    },
                )
        except Exception:
            logger.exception("failed to finish detail verify run #%s", run_id)

    async def _detail_verify_locked(self, settings: dict[str, Any], now: datetime) -> dict[str, Any] | None:
        queue = self._detail_verify_queue()
        if not queue:
            return None
        if DETAIL_VERIFY_BATCH_SIZE > 0:
            batch = queue[:DETAIL_VERIFY_BATCH_SIZE]
            self._save_detail_verify_queue(queue[DETAIL_VERIFY_BATCH_SIZE:])
        else:
            batch = queue
            self._save_detail_verify_queue([])
        verify_run_id = self._start_verify_run(batch, now)
        self.db.set_runtime_state(DETAIL_VERIFY_LAST_AT_KEY, to_iso(now))
        self._current = {"task": "verify", "started_at": to_iso(now), "total": len(queue), "checked": 0}
        result: dict[str, Any] = {
            "status": "success",
            "checked": 0,
            "sold": 0,
            "delisted": 0,
            "online": 0,
        }
        self._verify_log(verify_run_id, None, "info", f"开始详情核实：本批 {len(batch)} 条，队列原有 {len(queue)} 条")
        try:
            for index, entry in enumerate(batch):
                item_id = str(entry.get("item_id") or "")
                monitor_id = int(entry.get("monitor_id") or 0)
                if not item_id:
                    continue
                if index > 0:
                    await self._sleep(self._detail_delay_seconds(settings))
                with self.db.session() as conn:
                    monitor = repository.get_monitor(conn, monitor_id)
                    listing = conn.execute(
                        "SELECT id, status, last_seen_at FROM listings WHERE monitor_id = ? AND platform_item_id = ?",
                        (monitor_id, item_id),
                    ).fetchone()
                if monitor is None or listing is None or listing["status"] != "active":
                    continue
                max_age_hours = self._detail_max_age_hours(settings)
                stale_cutoff = now - timedelta(hours=max_age_hours) if max_age_hours > 0 else None
                if stale_cutoff is not None and listing["last_seen_at"]:
                    stale = False
                    try:
                        stale = parse_dt(str(listing["last_seen_at"])) < stale_cutoff
                    except Exception:
                        pass
                    if stale:
                        # 超过核实时限的旧链接不具备核实价值：不请求详情，直接标记为已下架
                        with self.db.session() as conn:
                            applied = repository.apply_detail_verification(
                                conn, int(listing["id"]), "delisted", self.now()
                            )
                        if applied:
                            result["delisted"] += 1
                        self._log(
                            verify_run_id,
                            monitor_id,
                            "info",
                            f"商品 {item_id} 上次在搜索中出现超过 {max_age_hours:g} 小时，不再请求详情核实，直接标记为已下架",
                        )
                        continue
                if item_id in self._detail_item_backoff(now):
                    continue
                source = self.sources.get(monitor.get("source") or "")
                if source is None or not hasattr(source, "fetch_item_status"):
                    continue
                cookie = effective_cookie(settings, self.app_settings)
                if source.name == "xianyu" and not cookie:
                    self._verify_log(verify_run_id, monitor_id, "warn", "低频详情核实跳过：未配置闲鱼登录 Cookie")
                    self._requeue_detail_entries(batch[index:])
                    result["status"] = "skipped"
                    result["message"] = "详情核实跳过：未配置闲鱼登录 Cookie"
                    return result
                ctx = CrawlContext(
                    monitor=dict(monitor),
                    run_id=verify_run_id,
                    settings=settings,
                    cookie=cookie,
                    tick=self._tick,
                    log=lambda level, msg, mid=monitor_id: self._verify_log(verify_run_id, mid, level, msg),
                    before_request=lambda mid=monitor_id: self._before_network_request(
                        settings,
                        verify_run_id,
                        mid,
                        log_fn=lambda level, msg, mid=mid: self._verify_log(verify_run_id, mid, level, msg),
                    ),
                    sleep=self._sleep,
                )
                queue_remaining = len(self._detail_verify_queue()) + len(batch) - index - 1
                self._log(
                    verify_run_id,
                    monitor_id,
                    "info",
                    f"详情核实商品 {item_id}（第 {index + 1}/{len(batch)} 条，队列剩余 {queue_remaining} 条）",
                )
                result["checked"] += 1
                self._current["checked"] = result["checked"]
                try:
                    status = await source.fetch_item_status(item_id, ctx)  # type: ignore[attr-defined]
                except ChallengeDetected as exc:
                    minutes = max(1, int(settings.get("block_cooldown_minutes") or 45))
                    cooldown_until = self.now() + timedelta(minutes=minutes)
                    self.db.set_runtime_state("cooldown_until", to_iso(cooldown_until))
                    self.db.set_runtime_state("requests_since_break", 0)
                    self._record_detail_challenge(item_id, self.now())
                    await source.close()
                    self._requeue_detail_entries(batch[index + 1:])
                    result["status"] = "blocked"
                    result["message"] = (
                        f"详情核实商品 {item_id} 时触发平台安全校验：{exc.reason}；已停止并冷却至 {to_iso(cooldown_until)}"
                    )
                    self._log(
                        verify_run_id,
                        monitor_id,
                        "warn",
                        f"{result['message']}；自动详情核实暂停 {DETAIL_VERIFY_PAUSE_HOURS} 小时，"
                        f"该商品退避 {DETAIL_ITEM_BACKOFF_HOURS} 小时",
                    )
                    return result
                except BudgetExceeded as exc:
                    self._requeue_detail_entries(batch[index:])
                    result["status"] = "partial"
                    result["message"] = str(exc)
                    self._verify_log(verify_run_id, monitor_id, "warn", f"低频详情核实中断：{exc}")
                    return result
                except asyncio.CancelledError:
                    self._requeue_detail_entries(batch[index:])
                    raise
                except SourceError as exc:
                    # 批量不设上限时，单个传输类错误多半意味着网络不可用：停止本批，避免逐条空耗预算
                    self._requeue_detail_entries(batch[index:])
                    result["status"] = "partial"
                    result["message"] = f"详情核实中断：{exc}"
                    self._verify_log(verify_run_id, monitor_id, "warn", f"核实商品 {item_id} 详情状态失败：{exc}；稍后重试")
                    return result
                except Exception as exc:
                    logger.exception("unexpected detail status error")
                    self._requeue_detail_entries([entry])
                    self._log(
                        verify_run_id,
                        monitor_id,
                        "warn",
                        f"核实商品 {item_id} 详情状态出现异常：{type(exc).__name__}: {exc}；稍后重试",
                    )
                    continue
                if status == "online":
                    result["online"] += 1
                    self._record_detail_verified(item_id, self.now())
                    self._verify_log(verify_run_id, monitor_id, "info", f"商品 {item_id} 详情仍为在线，保留在售状态")
                elif status in ("sold", "delisted"):
                    self._record_detail_verified(item_id, self.now())
                    with self.db.session() as conn:
                        applied = repository.apply_detail_verification(
                            conn, int(listing["id"]), status, self.now()
                        )
                    if applied:
                        result[status] += 1
                        label = "成交" if status == "sold" else "已下架"
                        self._verify_log(verify_run_id, monitor_id, "info", f"商品 {item_id} 核实为：{label}")
                else:
                    self._verify_log(verify_run_id, monitor_id, "warn", f"商品 {item_id} 返回未知状态：{status}")
            result["message"] = (
                f"低频详情核实完成：核实 {result['checked']} 条，成交 {result['sold']}，下架 {result['delisted']}，"
                f"仍在线 {result['online']}，队列剩余 {len(self._detail_verify_queue())} 条"
            )
            self._verify_log(verify_run_id, None, "info", result["message"])
            return result
        except asyncio.CancelledError:
            result["status"] = "failed"
            result["message"] = "服务停止或任务被取消，本次核实中断"
            self._verify_log(verify_run_id, None, "error", result["message"])
            raise
        finally:
            self._current = None
            self._finish_verify_run(verify_run_id, now, result)
            await self._apply_pending_source_resets()

    async def recheck_unverified(self, monitor_id: int, *, limit: int = 20) -> dict[str, Any]:
        """逐条核实旧版遗留的“待核实”挂牌状态，区分成交、下架与恢复在售。"""
        with self.db.session() as conn:
            monitor = repository.get_monitor(conn, monitor_id)
        if monitor is None:
            raise MonitorNotFound(f"监控项 #{monitor_id} 不存在")
        source = self.sources.get(monitor.get("source") or "")
        if source is None:
            raise UnknownSource(f"未知数据源：{monitor.get('source')}")
        if not hasattr(source, "fetch_item_status"):
            raise CrawlerError("当前数据源不支持商品详情状态核实")
        if self._run_lock.locked():
            current = self._current or {}
            if current.get("task") == "recheck":
                name = current.get("monitor_name")
                raise CrawlerBusy(
                    "正在核实待定记录" + (f"（{name}）" if name else "") + "，请等待当前核实结束",
                    extra={"current": current},
                )
            raise CrawlerBusy(
                "已有巡检任务正在进行" + (f"（{current.get('monitor_name')}）" if current.get("monitor_name") else ""),
                extra={"current": current},
            )
        async with self._run_lock:
            return await self._recheck_locked(monitor, source, monitor_id, limit)

    async def _recheck_locked(
        self,
        monitor: dict[str, Any],
        source: BaseSource,
        monitor_id: int,
        limit: int,
    ) -> dict[str, Any]:
        settings = load_crawler_settings(self.db)
        cookie = effective_cookie(settings, self.app_settings)
        now = self.now()
        if source.requires_network:
            cooldown = self._cooldown_until()
            if cooldown is not None and cooldown > now:
                remaining = int((cooldown - now).total_seconds())
                raise CrawlerCooldown(
                    f"平台风控冷却中，还需等待 {_fmt_duration(remaining)}，期间不再访问闲鱼",
                    extra={"cooldown_until": to_iso(cooldown), "remaining_seconds": remaining},
                )
            if cooldown is not None:
                await self._clear_expired_cooldown(now)
            if source.name == "xianyu" and not cookie:
                raise CrawlerError("未配置闲鱼登录 Cookie，无法核实商品状态")
            budget_limit = self._budget_limit(settings)
            budget_used = self._budget_used(now)
            if budget_limit > 0 and budget_used >= budget_limit:
                raise CrawlerBudgetExceeded(
                    f"已达到每日请求预算（{budget_limit} 次），今日不再访问外部平台",
                    extra={"limit": budget_limit, "used": budget_used},
                )
        with self.db.session() as conn:
            rows = repository.list_unverified_listings(conn, monitor_id, limit)
        result = {
            "monitor_id": monitor_id,
            "checked": 0,
            "sold": 0,
            "delisted": 0,
            "online": 0,
            "failed": 0,
            "remaining": 0,
            "status": "success",
            "message": "",
        }

        def remaining_unverified() -> int:
            with self.db.session() as conn:
                row = conn.execute(
                    "SELECT COUNT(*) AS c FROM listings WHERE monitor_id = ? AND status = 'unverified'",
                    (monitor_id,),
                ).fetchone()
            return int(row["c"] or 0)

        if not rows:
            result["message"] = "没有待核实的挂牌记录"
            return result
        self._current = {
            "task": "recheck",
            "monitor_id": monitor_id,
            "monitor_name": monitor["name"],
            "source": source.name,
            "started_at": to_iso(now),
            "checked": 0,
            "total": len(rows),
        }
        try:
            ctx = CrawlContext(
                monitor=dict(monitor),
                run_id=0,
                settings=settings,
                cookie=cookie,
                tick=self._tick,
                log=lambda level, msg: self._log(None, monitor_id, level, msg),
                before_request=lambda: self._before_network_request(settings, 0, monitor_id),
                sleep=self._sleep,
            )
            self._log(None, monitor_id, "info", f"开始核实「{monitor['name']}」的 {len(rows)} 条待定结束记录")
            for index, row in enumerate(rows):
                if index > 0:
                    await self._sleep(self._detail_delay_seconds(settings))
                item_id = str(row["platform_item_id"])
                result["checked"] += 1
                self._current["checked"] = result["checked"]
                try:
                    status = await source.fetch_item_status(item_id, ctx)  # type: ignore[attr-defined]
                except ChallengeDetected as exc:
                    minutes = max(1, int(settings.get("block_cooldown_minutes") or 45))
                    cooldown_until = self.now() + timedelta(minutes=minutes)
                    self.db.set_runtime_state("cooldown_until", to_iso(cooldown_until))
                    self.db.set_runtime_state("requests_since_break", 0)
                    await source.close()
                    result["status"] = "blocked"
                    result["remaining"] = remaining_unverified()
                    result["message"] = f"核实过程中触发平台安全校验：{exc.reason}；已停止并冷却至 {to_iso(cooldown_until)}"
                    self._log(None, monitor_id, "warn", result["message"])
                    return result
                except BudgetExceeded as exc:
                    result["status"] = "partial"
                    result["remaining"] = remaining_unverified()
                    result["message"] = str(exc)
                    self._log(None, monitor_id, "warn", f"核实待定记录中断：{exc}")
                    return result
                except SourceError as exc:
                    result["failed"] += 1
                    self._log(None, monitor_id, "warn", f"核实商品 {item_id} 状态失败：{exc}；保持待核实")
                    continue
                except asyncio.CancelledError:
                    raise
                if status not in ("sold", "delisted", "online"):
                    result["failed"] += 1
                    continue
                with self.db.session() as conn:
                    updated = repository.apply_verified_listing_status(conn, int(row["id"]), status, now)
                if not updated:
                    result["failed"] += 1
                    continue
                result[status] += 1
                label = {"sold": "成交", "delisted": "已下架", "online": "仍在售"}[status]
                self._log(None, monitor_id, "info", f"商品 {item_id} 核实结果：{label}")
            result["remaining"] = remaining_unverified()
            remaining_text = (
                f"；还剩 {result['remaining']} 条，请再次点击继续核实" if result["remaining"] > 0 else "；已全部核实完成"
            )
            result["message"] = (
                f"本批已核实 {result['checked']} 条：成交 {result['sold']}，下架 {result['delisted']}，"
                f"恢复在售 {result['online']}，失败 {result['failed']}{remaining_text}"
            )
            self._log(None, monitor_id, "info", result["message"])
            return result
        finally:
            self._current = None
            await self._apply_pending_source_resets()

    # ---------------------------------------------------------------- probe
    async def probe_xianyu(
        self,
        cookie: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        settings = load_crawler_settings(self.db)
        if cookie is None:
            cookie = effective_cookie(settings, self.app_settings)
        if user_agent is None:
            user_agent = str(settings.get("user_agent") or "")
        source = self.sources.get("xianyu")
        if source is None or not hasattr(source, "probe"):
            return {"ok": False, "stage": "unavailable", "message": "当前未启用闲鱼数据源"}
        assert isinstance(source, XianyuSource)
        now = self.now()
        cooldown = self._cooldown_until()
        if cooldown is not None and cooldown > now:
            remaining = int((cooldown - now).total_seconds())
            return {
                "ok": False,
                "stage": "cooldown",
                "message": f"平台风控冷却中，还需等待 {_fmt_duration(remaining)}，期间不发起探测请求",
            }
        return await source.probe(cookie, user_agent)
