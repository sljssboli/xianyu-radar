from __future__ import annotations

import hashlib
import io
import logging
import platform
import re
import socket
import sys
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

from . import repository
from .ai import AIError, merge_filters, preview_filter_removals, suggest_rule_suggestions, test_ai_connection
from .config import APP_NAME, APP_SUBTITLE, VERSION, AppSettings, browser_extension_dir, get_settings
from .cookies import CookieParseError, is_loopback_host, normalize_cookie_input
from .crawler import CrawlerEngine, CrawlerError, prune_filtered_listings
from .db import Database
from .preferences import (
    DEFAULT_AI_SETTINGS,
    DEFAULT_CRAWLER_SETTINGS,
    ai_config_ready,
    effective_ai_config,
    effective_cookie,
    load_ai_settings,
    load_crawler_settings,
    public_ai_settings,
    public_crawler_settings,
    save_ai_settings,
    save_crawler_settings,
)
from .seed import reset_demo_data, seed_demo
from .sources.xianyu import (
    USER_AGENT_PRESETS,
    normalize_xianyu_quick_filters,
    normalize_xianyu_sort,
    resolve_user_agent,
    user_agent_for_cookie,
    user_agent_label,
)
from .timeutil import local_now, to_iso

logger = logging.getLogger("xianyu_radar.api")

HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
COMPLIANCE_NOTICE = (
    "仅访问公开页面与公开接口，遇到登录、滑块或风控校验立即停止并冷却；"
    "不破解、不绕过任何验证码或安全策略。"
)


# ------------------------------------------------------------------ schemas
def _clean_keywords(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = re.split(r"[,，\n]", value)
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        return []
    result: list[str] = []
    for item in items:
        text = str(item).strip()
        if text and text not in result:
            result.append(text)
    return result[:30]


class FilterConfig(BaseModel):
    required_keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    exclude_sellers: list[str] = Field(default_factory=list)
    min_price: float | None = Field(default=None, ge=0, le=1_000_000)
    max_price: float | None = Field(default=None, ge=0, le=1_000_000)
    max_publish_age_days: float | None = Field(default=None, ge=0, le=3650)
    xianyu_sort: str = ""
    xianyu_quick_filters: list[str] = Field(default_factory=list)

    @field_validator("required_keywords", "exclude_keywords", "exclude_sellers", mode="before")
    @classmethod
    def _normalize_keywords(cls, value: Any) -> list[str]:
        return _clean_keywords(value)

    @field_validator("xianyu_sort", mode="before")
    @classmethod
    def _normalize_xianyu_sort(cls, value: Any) -> str:
        return normalize_xianyu_sort(value)

    @field_validator("xianyu_quick_filters", mode="before")
    @classmethod
    def _normalize_xianyu_quick(cls, value: Any) -> list[str]:
        return normalize_xianyu_quick_filters(value)

    @model_validator(mode="after")
    def _check_price_range(self) -> "FilterConfig":
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValueError("筛选最低价不能高于最高价")
        return self


class MonitorBase(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    keyword: str = Field(min_length=1, max_length=120)
    category: str = Field(default="", max_length=40)
    target_price: float | None = Field(default=None, ge=0, le=1_000_000)
    source: Literal["demo", "xianyu"] = "demo"
    interval_minutes: int = Field(default=30, ge=5, le=1440)
    max_pages: int = Field(default=2, ge=1, le=3)
    enabled: bool = True
    is_favorite: bool = False
    filters: FilterConfig = Field(default_factory=FilterConfig)
    notes: str = Field(default="", max_length=500)

    @field_validator("name", "keyword", "category", "notes", mode="before")
    @classmethod
    def _strip_text(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class MonitorCreate(MonitorBase):
    run_now: bool = True


class MonitorUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    keyword: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = Field(default=None, max_length=40)
    target_price: float | None = Field(default=None, ge=0, le=1_000_000)
    source: Literal["demo", "xianyu"] | None = None
    interval_minutes: int | None = Field(default=None, ge=5, le=1440)
    max_pages: int | None = Field(default=None, ge=1, le=3)
    enabled: bool | None = None
    is_favorite: bool | None = None
    filters: FilterConfig | None = None
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("name", "keyword", "category", "notes", mode="before")
    @classmethod
    def _strip_text(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class FavoriteBody(BaseModel):
    favorite: bool | None = None


class ExcludeBody(BaseModel):
    excluded: bool = True


class PauseBody(BaseModel):
    paused: bool


class TestSourceBody(BaseModel):
    source: str = "xianyu"
    cookie: str | None = None
    user_agent: str | None = Field(default=None, max_length=500)


class CookieImportBody(BaseModel):
    text: str = Field(min_length=1, max_length=40000)
    source: str = Field(default="import", max_length=40)
    user_agent: str | None = Field(default=None, max_length=500)


class AISettingsUpdate(BaseModel):
    enabled: bool | None = None
    provider: str | None = Field(default=None, max_length=40)
    base_url: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=120)
    api_key: str | None = Field(default=None, max_length=400)
    clear_api_key: bool = False
    timeout_seconds: int | None = Field(default=None, ge=5, le=180)
    max_listings: int | None = Field(default=None, ge=10, le=200)

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip().rstrip("/")
        if text and not re.match(r"^https?://", text, re.IGNORECASE):
            raise ValueError("AI 接口地址需以 http:// 或 https:// 开头")
        return text


class AITestBody(BaseModel):
    provider: str | None = Field(default=None, max_length=40)
    base_url: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=120)
    api_key: str | None = Field(default=None, max_length=400)

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip().rstrip("/")
        if text and not re.match(r"^https?://", text, re.IGNORECASE):
            raise ValueError("AI 接口地址需以 http:// 或 https:// 开头")
        return text


class AISuggestBody(BaseModel):
    listing_ids: list[int] = Field(default_factory=list, max_length=200)


class RecheckEndedBody(BaseModel):
    limit: int = Field(default=20, ge=1, le=100)


class CrawlerSettingsUpdate(BaseModel):
    default_source: Literal["demo", "xianyu"] | None = None
    scheduler_enabled: bool | None = None
    paused: bool | None = None
    min_delay_seconds: float | None = Field(default=None, ge=0.5, le=120)
    max_delay_seconds: float | None = Field(default=None, ge=0.5, le=300)
    page_delay_min_seconds: float | None = Field(default=None, ge=0.5, le=300)
    page_delay_max_seconds: float | None = Field(default=None, ge=0.5, le=600)
    active_start: str | None = None
    active_end: str | None = None
    daily_request_limit: int | None = Field(default=None, ge=0, le=5000)
    long_break_every: int | None = Field(default=None, ge=0, le=200)
    long_break_minutes: float | None = Field(default=None, ge=0, le=240)
    session_rotate_after: int | None = Field(default=None, ge=0, le=1000)
    warmup_enabled: bool | None = None
    block_cooldown_minutes: int | None = Field(default=None, ge=5, le=1440)
    jitter_pct: int | None = Field(default=None, ge=0, le=50)
    max_pages_cap: int | None = Field(default=None, ge=1, le=5)
    detail_verify_max_age_hours: int | None = Field(default=None, ge=0, le=720)
    user_agent: str | None = Field(default=None, max_length=500)
    xianyu_cookie: str | None = None
    clear_cookie: bool = False

    @field_validator("active_start", "active_end")
    @classmethod
    def _check_hhmm(cls, value: str | None) -> str | None:
        if value is not None and not HHMM_RE.match(value.strip()):
            raise ValueError("时间格式需为 HH:MM，例如 07:30")
        return value.strip() if value is not None else None

    @field_validator("user_agent")
    @classmethod
    def _check_user_agent(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        if any(ord(ch) < 32 for ch in text):
            raise ValueError("User-Agent 不能包含换行或控制字符")
        return text


# ------------------------------------------------------------------ helpers
def _client_host(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _is_lan_ipv4(ip: str) -> bool:
    try:
        parts = [int(p) for p in ip.split(".")]
    except ValueError:
        return False
    if len(parts) != 4 or any(p < 0 or p > 255 for p in parts):
        return False
    a, b = parts[0], parts[1]
    if a == 127 or a == 0 or a >= 224:
        return False
    if a == 169 and b == 254:
        return False
    return a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168)


def _lan_priority(ip: str) -> tuple[int, int, int]:
    parts = [int(p) for p in ip.split(".")]
    a, b, c = parts[0], parts[1], parts[2]
    if a == 192 and b == 168:
        return (1, a, b * 256 + c)
    if a == 10:
        return (2, a, b * 256 + c)
    if a == 172:
        return (3, a, b * 256 + c)
    return (9, a, b * 256 + c)


def lan_urls(port: int, public_url: str = "") -> list[str]:
    urls: list[str] = []
    if public_url:
        urls.append(public_url)
    primary: str = ""
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("10.255.255.255", 1))
            candidate = probe.getsockname()[0]
            if _is_lan_ipv4(candidate):
                primary = candidate
        finally:
            probe.close()
    except OSError:
        pass
    candidates: set[str] = set()
    if primary:
        candidates.add(primary)
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = str(info[4][0])
            if _is_lan_ipv4(ip):
                candidates.add(ip)
    except OSError:
        pass
    ordered = sorted(candidates, key=_lan_priority)
    if primary and primary in ordered:
        ordered.remove(primary)
        ordered.insert(0, primary)
    for ip in ordered[:4]:
        urls.append(f"http://{ip}:{port}")
    urls.append(f"http://127.0.0.1:{port}")
    return list(dict.fromkeys(urls))


def _db(request: Request) -> Database:
    return request.app.state.db


def _engine(request: Request) -> CrawlerEngine:
    return request.app.state.engine


def _now():
    return local_now()


def _overview_payload(db: Database, engine: CrawlerEngine) -> dict[str, Any]:
    now = _now()
    with db.session() as conn:
        overview = repository.get_overview(conn, now)
        monitors = repository.list_monitors_with_stats(conn, now)
    crawler_status = engine.status()
    return {**overview, "monitors": monitors, "crawler": crawler_status}


def _monitor_detail(conn, monitor_id: int) -> dict[str, Any] | None:
    monitor = repository.get_monitor(conn, monitor_id)
    if monitor is None:
        return None
    now = _now()
    detail = repository.monitor_with_stats(conn, monitor, now)
    detail["frequency"] = repository.get_frequency(conn, monitor_id, now)
    detail["recent_runs"] = repository.get_runs_for_monitor(conn, monitor_id, 8)
    detail["counts"] = repository.list_listings(conn, monitor_id, limit=1)["counts"]
    return detail


def _human_validation_message(err: dict[str, Any]) -> str:
    msg = str(err.get("msg") or "格式不正确")
    ctx = err.get("ctx") or {}
    if "at least 1 character" in msg:
        return "不能为空"
    if "at most" in msg and "max_length" in ctx:
        return f"长度不能超过 {ctx['max_length']} 个字符"
    if "greater than or equal to" in msg:
        return f"不能小于 {ctx.get('ge', '下限')}"
    if "less than or equal to" in msg:
        return f"不能大于 {ctx.get('le', '上限')}"
    if "valid integer" in msg:
        return "必须是整数"
    if "valid number" in msg:
        return "必须是数字"
    if "valid boolean" in msg:
        return "必须是布尔值"
    if "Field required" in msg:
        return "缺少必填字段"
    if "'demo' or 'xianyu'" in msg:
        return "只能是 demo 或 xianyu"
    return msg


def _not_found_monitor(monitor_id: int) -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "monitor_not_found", "message": f"监控项 #{monitor_id} 不存在"},
    )


def _not_found_listing(listing_id: int) -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "listing_not_found", "message": f"商品 #{listing_id} 不存在"},
    )


class _NoCacheStaticFiles(StaticFiles):
    """静态资源保留 ETag/Last-Modified 协商缓存，但强制每次回源校验，升级后不会继续用旧 JS。"""

    async def get_response(self, path: str, scope: Any) -> Response:
        response = await super().get_response(path, scope)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response


def _static_asset_version(static_dir: Path) -> str:
    """按 js/css 文件的修改时间和大小生成短版本号，文件变化后 index.html 里的 ?v= 随之变化。"""
    digest = hashlib.sha1()
    for path in sorted(static_dir.rglob("*")):
        if path.is_file() and path.suffix in {".js", ".css"}:
            stat = path.stat()
            digest.update(f"{path.name}:{stat.st_mtime_ns}:{stat.st_size}".encode("utf-8"))
    return digest.hexdigest()[:10]


# ------------------------------------------------------------------ factory
def create_app(
    app_settings: AppSettings | None = None,
    *,
    db: Database | None = None,
    engine: CrawlerEngine | None = None,
    start_scheduler: bool = True,
) -> FastAPI:
    settings = app_settings or get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    database = db or Database(settings.data_dir / "xianyu_radar.db")
    database.init_schema()

    crawler = engine or CrawlerEngine(database, settings)
    cleaned = 0
    with database.session() as conn:
        recovered = repository.recover_running_runs(conn, _now())
        for monitor in repository.list_monitors(conn):
            source = crawler.sources.get(monitor.get("source") or "")
            if source is not None and source.requires_network:
                cleaned += prune_filtered_listings(conn, int(monitor["id"]), monitor.get("filters"))
    if settings.demo_seed:
        seed_demo(database)
    if cleaned:
        crawler.log("info", f"启动时按当前筛选规则清理了 {cleaned} 条不再符合条件的旧挂牌")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if start_scheduler:
            await app.state.engine.start()
            app.state.engine.log(
                "info",
                f"服务启动：{APP_NAME} v{VERSION}，调度循环每 {app.state.engine.tick_seconds:g} 秒检查一次到期任务",
            )
        try:
            yield
        finally:
            await app.state.engine.stop()

    app = FastAPI(
        title=APP_NAME,
        description=APP_SUBTITLE,
        version=VERSION,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.db = database
    app.state.engine = crawler
    app.state.start_scheduler = start_scheduler
    app.state.recovered_runs = recovered
    app.state.extension_dir = browser_extension_dir()

    # ---------------------------------------------------------- error handlers
    @app.exception_handler(CrawlerError)
    async def _crawler_error_handler(request: Request, exc: CrawlerError) -> JSONResponse:
        payload: dict[str, Any] = {"code": exc.code, "message": exc.message}
        payload.update(exc.extra)
        return JSONResponse(status_code=exc.status_code, content={"detail": payload})

    @app.exception_handler(AIError)
    async def _ai_error_handler(request: Request, exc: AIError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": {"code": exc.code, "message": exc.message}})

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        parts: list[str] = []
        for err in exc.errors():
            loc = [str(p) for p in err.get("loc", ()) if p not in ("body", "query", "path")]
            field = ".".join(loc) or "请求参数"
            parts.append(f"{field}: {_human_validation_message(err)}")
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": "validation_error", "message": "；".join(parts[:6]) or "请求参数校验失败"}},
        )

    @app.middleware("http")
    async def _no_store_api(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # ------------------------------------------------------------------ system
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "app": APP_NAME, "version": VERSION, "time": to_iso()}

    @app.get("/api/system/info")
    def system_info(request: Request) -> dict[str, Any]:
        cfg: AppSettings = request.app.state.settings
        ext_dir: Path = request.app.state.extension_dir
        return {
            "app_name": APP_NAME,
            "subtitle": APP_SUBTITLE,
            "version": VERSION,
            "platform": platform.platform(),
            "python": platform.python_version(),
            "frozen": bool(getattr(sys, "frozen", False)),
            "host": cfg.host,
            "port": cfg.port,
            "urls": lan_urls(cfg.port, cfg.public_url),
            "time": to_iso(),
            "timezone": str(_now().tzinfo),
            "data_dir": str(cfg.data_dir),
            "static_ready": (cfg.static_dir / "index.html").exists(),
            "browser_extension_ready": (ext_dir / "manifest.json").exists(),
            "demo_seed": cfg.demo_seed,
            "sources": [source.describe() for source in request.app.state.engine.sources.values()],
            "compliance": COMPLIANCE_NOTICE,
        }

    @app.get("/api/overview")
    def overview(request: Request) -> dict[str, Any]:
        return _overview_payload(_db(request), _engine(request))

    # ---------------------------------------------------------------- monitors
    @app.get("/api/monitors")
    def list_monitors(request: Request) -> dict[str, Any]:
        now = _now()
        with _db(request).session() as conn:
            items = repository.list_monitors_with_stats(conn, now)
        return {"items": items}

    @app.post("/api/monitors", status_code=201)
    async def create_monitor(payload: MonitorCreate, request: Request) -> dict[str, Any]:
        database = _db(request)
        crawler = _engine(request)
        now = _now()
        data = payload.model_dump(exclude={"run_now"})
        data["filters"] = payload.filters.model_dump()
        with database.session() as conn:
            monitor = repository.create_monitor(conn, data, now)
        monitor_id = int(monitor["id"])
        crawler.log(
            "info",
            f"新增监控项「{monitor['name']}」（关键词：{monitor['keyword']}，数据源：{monitor['source']}）",
            monitor_id=monitor_id,
        )
        initial_run: dict[str, Any] | None = None
        run_error: str | None = None
        if payload.run_now:
            try:
                initial_run = await crawler.run_monitor(monitor_id, trigger="manual")
            except CrawlerError as exc:
                run_error = exc.message
        with database.session() as conn:
            detail = _monitor_detail(conn, monitor_id)
        assert detail is not None
        detail["initial_run"] = initial_run
        detail["run_error"] = run_error
        return detail

    @app.get("/api/monitors/{monitor_id}")
    def get_monitor(monitor_id: int, request: Request) -> dict[str, Any]:
        with _db(request).session() as conn:
            detail = _monitor_detail(conn, monitor_id)
        if detail is None:
            raise _not_found_monitor(monitor_id)
        return detail

    @app.patch("/api/monitors/{monitor_id}")
    async def update_monitor(monitor_id: int, payload: MonitorUpdate, request: Request) -> dict[str, Any]:
        database = _db(request)
        crawler = _engine(request)
        patch = payload.model_dump(exclude_unset=True)
        if "filters" in patch:
            patch["filters"] = payload.filters.model_dump() if payload.filters is not None else {}
        now = _now()
        source_changed = False
        with database.session() as conn:
            existing = repository.get_monitor(conn, monitor_id)
            if existing is None:
                raise _not_found_monitor(monitor_id)
            if patch.get("source") and patch["source"] != existing["source"]:
                source_changed = True
                repository.clear_monitor_data(conn, monitor_id)
                patch["last_crawled_at"] = None
            updated = repository.update_monitor(conn, monitor_id, patch, now)
            if source_changed:
                conn.execute(
                    "UPDATE monitors SET last_crawled_at = NULL, next_crawl_at = ? WHERE id = ?",
                    (to_iso(now) if updated and updated.get("enabled") else None, monitor_id),
                )
            pruned_filtered = 0
            if updated is not None and not source_changed:
                source_obj = crawler.sources.get(updated.get("source") or "")
                if source_obj is not None and source_obj.requires_network:
                    pruned_filtered = prune_filtered_listings(conn, monitor_id, updated.get("filters"))
            detail = _monitor_detail(conn, monitor_id)
        assert detail is not None
        crawler.log(
            "info",
            f"更新监控项「{detail['name']}」"
            + ("，数据源变更后已清空旧行情数据" if source_changed else "")
            + (f"，按当前筛选规则清理 {pruned_filtered} 条不符合条件的挂牌" if pruned_filtered else "")
            + ("，下次巡检将清空原有挂牌（仅保留收藏与已排除）" if detail.get("reset_listings_pending") else ""),
            monitor_id=monitor_id,
        )
        detail["data_reset"] = source_changed
        detail["filtered_pruned"] = pruned_filtered
        return detail

    @app.post("/api/monitors/{monitor_id}/ai-suggest")
    async def ai_suggest_monitor_rules(
        monitor_id: int,
        request: Request,
        payload: AISuggestBody | None = None,
    ) -> dict[str, Any]:
        database = _db(request)
        app_settings: AppSettings = request.app.state.settings
        config = effective_ai_config(database, app_settings)
        if not ai_config_ready(config):
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "ai_not_configured",
                    "message": "尚未启用或配置 AI 模型：请先到「设置 → AI 模型」填写接口地址与模型并启用",
                },
            )
        with database.session() as conn:
            monitor = repository.get_monitor(conn, monitor_id)
            if monitor is None:
                raise _not_found_monitor(monitor_id)
            rows = conn.execute(
                "SELECT id, title, price, first_seen_at, seller_name, seller_id, published_at FROM listings "
                "WHERE monitor_id = ? AND status = 'active' ORDER BY first_seen_at DESC, id DESC",
                (monitor_id,),
            ).fetchall()
        if not rows:
            raise HTTPException(
                status_code=400,
                detail={"code": "ai_no_listings", "message": "当前没有在售挂牌可供审查，请先执行一次巡检采集数据"},
            )
        all_listings = [
            {
                "id": int(row["id"]),
                "title": str(row["title"] or ""),
                "price": float(row["price"]),
                "seller_name": str(row["seller_name"] or ""),
                "seller_id": str(row["seller_id"] or ""),
                "published_at": str(row["published_at"] or ""),
            }
            for row in rows
        ]
        selected_ids: list[int] = []
        if payload is not None:
            for raw_id in payload.listing_ids:
                value_id = int(raw_id)
                if value_id not in selected_ids:
                    selected_ids.append(value_id)
        selection_mode = bool(selected_ids)
        if selection_mode:
            listing_by_id = {item["id"]: item for item in all_listings}
            selected_listings = [listing_by_id[lid] for lid in selected_ids if lid in listing_by_id]
            if not selected_listings:
                raise HTTPException(
                    status_code=400,
                    detail={"code": "ai_no_listings", "message": "勾选的挂牌已不在当前在售列表中，请刷新页面后重新勾选"},
                )
            sample = selected_listings[:200]
        else:
            try:
                max_listings = int(config.get("max_listings") or DEFAULT_AI_SETTINGS["max_listings"])
            except (TypeError, ValueError):
                max_listings = int(DEFAULT_AI_SETTINGS["max_listings"])
            sample = all_listings[: max(10, min(max_listings, 200))]
        suggestion = await suggest_rule_suggestions(config, monitor, sample, selected_only=selection_mode)
        suggested = suggestion["suggested_filters"]
        current_filters = monitor.get("filters") if isinstance(monitor.get("filters"), dict) else {}
        merged_filters = merge_filters(current_filters, suggested)
        preview = preview_filter_removals(all_listings, merged_filters)
        listing_by_id = {item["id"]: item for item in all_listings}
        flagged: list[dict[str, Any]] = []
        for item in suggestion["flagged_listings"]:
            row = listing_by_id.get(int(item["id"]))
            if row is None:
                continue
            flagged.append(
                {
                    "id": row["id"],
                    "title": row["title"],
                    "price": row["price"],
                    "reason": item.get("reason") or "",
                }
            )
        _engine(request).log(
            "info",
            f"AI 规则助手已审查「{monitor['name']}」的 {len(sample)} 条"
            + ("所选挂牌" if selection_mode else "在售挂牌")
            + f"（模型：{config.get('model') or '未知'}）",
            monitor_id=monitor_id,
        )
        return {
            "monitor_id": monitor_id,
            "provider": str(config.get("provider") or ""),
            "model": str(config.get("model") or ""),
            "selection_mode": selection_mode,
            "selected_count": len(sample),
            "analyzed_count": len(sample),
            "active_total": len(all_listings),
            "current_filters": monitor.get("filters") if isinstance(monitor.get("filters"), dict) else {},
            "suggested_filters": suggested,
            "merged_filters": merged_filters,
            "summary": suggestion["summary"],
            "notes": suggestion["notes"],
            "flagged_listings": flagged[:20],
            "preview": preview,
        }

    @app.delete("/api/monitors/{monitor_id}")
    async def delete_monitor(monitor_id: int, request: Request) -> dict[str, Any]:
        database = _db(request)
        with database.session() as conn:
            existing = repository.get_monitor(conn, monitor_id)
            if existing is None:
                raise _not_found_monitor(monitor_id)
            repository.delete_monitor(conn, monitor_id)
        _engine(request).log("info", f"删除监控项「{existing['name']}」")
        return {"ok": True, "id": monitor_id}

    @app.post("/api/monitors/{monitor_id}/favorite")
    def favorite_monitor(monitor_id: int, payload: FavoriteBody, request: Request) -> dict[str, Any]:
        database = _db(request)
        with database.session() as conn:
            result = repository.toggle_monitor_favorite(conn, monitor_id, payload.favorite, _now())
            if result is None:
                raise _not_found_monitor(monitor_id)
            detail = _monitor_detail(conn, monitor_id)
        assert detail is not None
        return detail

    @app.post("/api/monitors/{monitor_id}/run")
    async def run_monitor(monitor_id: int, request: Request) -> dict[str, Any]:
        crawler = _engine(request)
        run = await crawler.run_monitor(monitor_id, trigger="manual")
        return {"run": run, "crawler": crawler.status()}

    @app.post("/api/monitors/{monitor_id}/recheck-ended")
    async def recheck_ended(
        monitor_id: int,
        payload: RecheckEndedBody,
        request: Request,
    ) -> dict[str, Any]:
        result = await _engine(request).recheck_unverified(monitor_id, limit=payload.limit)
        return {"result": result, "crawler": _engine(request).status()}

    @app.get("/api/monitors/{monitor_id}/series")
    def monitor_series(
        monitor_id: int,
        request: Request,
        range_key: str = Query("7d", alias="range", pattern="^(24h|7d|30d|all)$"),
    ) -> dict[str, Any]:
        with _db(request).session() as conn:
            monitor = repository.get_monitor(conn, monitor_id)
            if monitor is None:
                raise _not_found_monitor(monitor_id)
            return repository.get_series(conn, monitor, range_key, _now())

    @app.get("/api/monitors/{monitor_id}/listings")
    def monitor_listings(
        monitor_id: int,
        request: Request,
        status: str = Query("active", pattern="^(active|sold|delisted|unverified|ended|excluded|all)$"),
        sort: str = Query("price_asc", pattern="^(price_asc|price_desc|newest|want|first_seen)$"),
        favorite: bool = False,
        q: str = "",
        limit: int = Query(60, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ) -> dict[str, Any]:
        with _db(request).session() as conn:
            if repository.get_monitor(conn, monitor_id) is None:
                raise _not_found_monitor(monitor_id)
            return repository.list_listings(
                conn,
                monitor_id,
                status=status,
                sort=sort,
                favorite_only=favorite,
                q=q,
                limit=limit,
                offset=offset,
            )

    @app.get("/api/monitors/{monitor_id}/transactions")
    def monitor_transactions(
        monitor_id: int,
        request: Request,
        limit: int = Query(50, ge=1, le=200),
    ) -> dict[str, Any]:
        with _db(request).session() as conn:
            if repository.get_monitor(conn, monitor_id) is None:
                raise _not_found_monitor(monitor_id)
            return {"items": repository.get_transactions(conn, monitor_id=monitor_id, limit=limit)}

    @app.get("/api/monitors/{monitor_id}/frequency")
    def monitor_frequency(monitor_id: int, request: Request) -> dict[str, Any]:
        with _db(request).session() as conn:
            if repository.get_monitor(conn, monitor_id) is None:
                raise _not_found_monitor(monitor_id)
            return repository.get_frequency(conn, monitor_id, _now())

    # ----------------------------------------------------------------- listings
    @app.get("/api/listings/{listing_id}")
    def get_listing(listing_id: int, request: Request) -> dict[str, Any]:
        with _db(request).session() as conn:
            listing = repository.get_listing(conn, listing_id)
        if listing is None:
            raise _not_found_listing(listing_id)
        return listing

    @app.post("/api/listings/{listing_id}/favorite")
    def favorite_listing(listing_id: int, payload: FavoriteBody, request: Request) -> dict[str, Any]:
        database = _db(request)
        with database.session() as conn:
            result = repository.toggle_listing_favorite(conn, listing_id, payload.favorite, _now())
            if result is None:
                raise _not_found_listing(listing_id)
            listing = repository.get_listing(conn, listing_id)
        assert listing is not None
        return listing

    @app.post("/api/listings/{listing_id}/exclude")
    def exclude_listing(listing_id: int, payload: ExcludeBody, request: Request) -> dict[str, Any]:
        database = _db(request)
        with database.session() as conn:
            if not repository.set_listing_excluded(conn, listing_id, payload.excluded):
                raise _not_found_listing(listing_id)
            listing = repository.get_listing(conn, listing_id)
        assert listing is not None
        return listing

    @app.post("/api/listings/{listing_id}/block-seller")
    def block_listing_seller(listing_id: int, request: Request) -> dict[str, Any]:
        database = _db(request)
        crawler = _engine(request)
        now = _now()
        with database.session() as conn:
            row = conn.execute(
                "SELECT id, monitor_id, seller_name, seller_id FROM listings WHERE id = ?", (listing_id,)
            ).fetchone()
            if row is None:
                raise _not_found_listing(listing_id)
            seller = str(row["seller_name"] or "").strip() or str(row["seller_id"] or "").strip()
            if not seller:
                raise HTTPException(
                    status_code=400,
                    detail={"code": "listing_seller_missing", "message": "该挂牌没有卖家信息，无法屏蔽卖家"},
                )
            monitor = repository.get_monitor(conn, int(row["monitor_id"]))
            if monitor is None:
                raise _not_found_monitor(int(row["monitor_id"]))
            monitor_id = int(monitor["id"])
            filters = dict(monitor.get("filters") or {})
            sellers = [str(name).strip() for name in (filters.get("exclude_sellers") or []) if str(name).strip()]
            if not any(name.lower() == seller.lower() for name in sellers):
                sellers.append(seller)
            filters["exclude_sellers"] = sellers
            updated = repository.update_monitor(
                conn, monitor_id, {"filters": filters}, now, mark_listings_reset=False
            )
            pruned = 0
            if updated is not None:
                source_obj = crawler.sources.get(updated.get("source") or "")
                if source_obj is not None and source_obj.requires_network:
                    pruned = prune_filtered_listings(conn, monitor_id, updated.get("filters"))
            detail = _monitor_detail(conn, monitor_id)
        assert detail is not None
        crawler.log(
            "info",
            f"屏蔽卖家「{seller}」（监控项「{detail['name']}」）"
            + (f"，已清理 {pruned} 条在售挂牌" if pruned else ""),
            monitor_id=monitor_id,
        )
        detail["blocked_seller"] = seller
        detail["filtered_pruned"] = pruned
        return detail

    @app.get("/api/favorites")
    def favorites(request: Request) -> dict[str, Any]:
        with _db(request).session() as conn:
            return repository.get_favorites(conn, _now())

    @app.get("/api/activity")
    def activity(
        request: Request,
        limit: int = Query(80, ge=1, le=300),
        monitor_id: int | None = Query(None),
    ) -> dict[str, Any]:
        with _db(request).session() as conn:
            items = repository.get_transactions(conn, monitor_id=monitor_id, limit=limit)
        return {"items": items}

    # ------------------------------------------------------------------ crawler
    @app.get("/api/crawler/status")
    def crawler_status(request: Request) -> dict[str, Any]:
        return _engine(request).status()

    @app.post("/api/crawler/pause")
    async def crawler_pause(payload: PauseBody, request: Request) -> dict[str, Any]:
        database = _db(request)
        crawler = _engine(request)
        save_crawler_settings(database, {"paused": payload.paused})
        crawler.log("info", "已暂停自动巡检调度（手动巡检仍可执行）" if payload.paused else "已恢复自动巡检调度")
        return crawler.status()

    @app.post("/api/crawler/clear-cooldown")
    async def crawler_clear_cooldown(request: Request) -> dict[str, Any]:
        return await _engine(request).clear_cooldown()

    @app.post("/api/crawler/tick")
    async def crawler_tick(request: Request) -> dict[str, Any]:
        crawler = _engine(request)
        run = await crawler.scheduler_tick()
        return {"run": run, "crawler": crawler.status()}

    @app.get("/api/runs")
    def runs(
        request: Request,
        limit: int = Query(20, ge=1, le=100),
        monitor_id: int | None = Query(None),
    ) -> dict[str, Any]:
        with _db(request).session() as conn:
            if monitor_id is not None:
                items = repository.get_runs_for_monitor(conn, monitor_id, limit)
            else:
                items = repository.get_runs(conn, limit)
        return {"items": items}

    @app.get("/api/logs")
    def logs(
        request: Request,
        after_id: int = Query(0, ge=0),
        limit: int = Query(120, ge=1, le=300),
        run_id: int | None = Query(None),
    ) -> dict[str, Any]:
        with _db(request).session() as conn:
            items = repository.get_logs(conn, after_id=after_id, limit=limit, run_id=run_id)
        return {"items": items}

    @app.get("/api/verify-runs")
    def verify_runs(
        request: Request,
        limit: int = Query(20, ge=1, le=100),
        monitor_id: int | None = Query(None),
    ) -> dict[str, Any]:
        with _db(request).session() as conn:
            if monitor_id is not None:
                items = repository.get_verify_runs_for_monitor(conn, monitor_id, limit)
            else:
                items = repository.get_verify_runs(conn, limit)
        return {"items": items}

    @app.get("/api/verify-logs")
    def verify_logs(
        request: Request,
        after_id: int = Query(0, ge=0),
        limit: int = Query(120, ge=1, le=300),
        run_id: int | None = Query(None),
    ) -> dict[str, Any]:
        with _db(request).session() as conn:
            items = repository.get_verify_logs(conn, after_id=after_id, limit=limit, run_id=run_id)
        return {"items": items}

    # ----------------------------------------------------------------- settings
    @app.get("/api/settings")
    def get_settings_api(request: Request) -> dict[str, Any]:
        database = _db(request)
        cfg: AppSettings = request.app.state.settings
        crawler_settings = load_crawler_settings(database)
        defaults = {k: v for k, v in DEFAULT_CRAWLER_SETTINGS.items() if k != "xianyu_cookie"}
        cookie = effective_cookie(crawler_settings, cfg)
        auto_user_agent = user_agent_for_cookie(cookie)
        effective_user_agent = resolve_user_agent(crawler_settings.get("user_agent"), cookie)
        return {
            "app": {
                "name": APP_NAME,
                "subtitle": APP_SUBTITLE,
                "version": VERSION,
                "host": cfg.host,
                "port": cfg.port,
                "public_url": cfg.public_url,
            },
            "crawler": public_crawler_settings(crawler_settings, cfg),
            "defaults": defaults,
            "user_agent_presets": USER_AGENT_PRESETS,
            "auto_user_agent": {"label": user_agent_label(auto_user_agent), "value": auto_user_agent},
            "effective_user_agent": {
                "label": user_agent_label(effective_user_agent),
                "value": effective_user_agent,
                "source": "custom" if str(crawler_settings.get("user_agent") or "").strip() else "auto",
            },
            "ai": public_ai_settings(database, cfg),
            "ai_defaults": {k: v for k, v in DEFAULT_AI_SETTINGS.items() if k != "api_key"},
            "sources": [source.describe() for source in request.app.state.engine.sources.values()],
            "compliance": COMPLIANCE_NOTICE,
        }

    @app.put("/api/settings/ai")
    async def update_ai_settings(payload: AISettingsUpdate, request: Request) -> dict[str, Any]:
        database = _db(request)
        cfg: AppSettings = request.app.state.settings
        raw = payload.model_dump(exclude_unset=True)
        clear_key = bool(raw.pop("clear_api_key", False))
        key_value = raw.pop("api_key", None)
        patch: dict[str, Any] = {}
        for key in ("enabled", "provider", "base_url", "model", "timeout_seconds", "max_listings"):
            if key in raw and raw[key] is not None:
                patch[key] = raw[key]
        if "provider" in patch:
            patch["provider"] = str(patch["provider"]).strip()[:40] or "custom"
        if "model" in patch:
            patch["model"] = str(patch["model"]).strip()
        if clear_key:
            patch["api_key"] = ""
        elif key_value is not None:
            patch["api_key"] = key_value.strip()
        save_ai_settings(database, patch)
        saved = load_ai_settings(database)
        crawler = _engine(request)
        if "enabled" in patch:
            crawler.log("info", "已启用 AI 规则助手" if saved.get("enabled") else "已停用 AI 规则助手")
        else:
            crawler.log("info", f"AI 模型设置已更新（模型：{saved.get('model') or '未设置'}）")
        return {"ai": public_ai_settings(database, cfg)}

    @app.post("/api/settings/ai/test")
    async def test_ai_settings(payload: AITestBody, request: Request) -> dict[str, Any]:
        database = _db(request)
        cfg: AppSettings = request.app.state.settings
        config = effective_ai_config(database, cfg)
        if payload.base_url and payload.base_url.strip():
            config["base_url"] = payload.base_url.strip().rstrip("/")
        if payload.model and payload.model.strip():
            config["model"] = payload.model.strip()
        if payload.api_key and payload.api_key.strip():
            config["api_key"] = payload.api_key.strip()
        if not str(config.get("base_url") or "").strip() or not str(config.get("model") or "").strip():
            raise HTTPException(
                status_code=422,
                detail={"code": "ai_not_configured", "message": "请先填写 AI 接口地址与模型名称"},
            )
        return await test_ai_connection(config)

    @app.put("/api/settings/crawler")
    async def update_crawler_settings(payload: CrawlerSettingsUpdate, request: Request) -> dict[str, Any]:
        database = _db(request)
        cfg: AppSettings = request.app.state.settings
        crawler = _engine(request)
        raw = payload.model_dump(exclude_unset=True)
        clear_cookie = bool(raw.pop("clear_cookie", False))
        cookie_value = raw.pop("xianyu_cookie", None)
        patch = {k: v for k, v in raw.items() if v is not None and k in DEFAULT_CRAWLER_SETTINGS}
        if clear_cookie:
            patch["xianyu_cookie"] = ""
        elif cookie_value is not None:
            cookie_text = cookie_value.strip()
            if cookie_text:
                try:
                    cookie_text = normalize_cookie_input(cookie_text)["cookie"]
                except CookieParseError as exc:
                    raise HTTPException(status_code=422, detail={"code": "validation_error", "message": str(exc)})
            patch["xianyu_cookie"] = cookie_text

        current = load_crawler_settings(database)
        merged = dict(current)
        merged.update(patch)
        errors: list[str] = []
        if float(merged["min_delay_seconds"]) > float(merged["max_delay_seconds"]):
            errors.append("最小请求间隔不能大于最大请求间隔")
        if float(merged["page_delay_min_seconds"]) > float(merged["page_delay_max_seconds"]):
            errors.append("最小翻页间隔不能大于最大翻页间隔")
        if errors:
            raise HTTPException(status_code=422, detail={"code": "validation_error", "message": "；".join(errors)})

        cookie_changed = "xianyu_cookie" in patch and patch["xianyu_cookie"] != str(current.get("xianyu_cookie") or "")
        user_agent_changed = "user_agent" in patch and patch["user_agent"] != str(current.get("user_agent") or "")
        save_crawler_settings(database, patch)
        if cookie_changed or user_agent_changed:
            reset_now = await crawler.reset_source_session("xianyu")
            suffix = "" if reset_now else "（当前巡检结束后生效）"
            if cookie_changed:
                crawler.log(
                    "info",
                    ("闲鱼 Cookie 已更新并重置会话（保留当前风控冷却）" if patch.get("xianyu_cookie") else "已清除闲鱼 Cookie 并重置会话") + suffix,
                )
            if user_agent_changed:
                ua_text = str(patch.get("user_agent") or "").strip()
                crawler.log(
                    "info",
                    "User-Agent 已更新并重置闲鱼会话" + ("" if ua_text else "（恢复按 Cookie 自动固定）") + suffix,
                )
        if "paused" in patch:
            crawler.log("info", "已暂停自动巡检调度（手动巡检仍可执行）" if patch["paused"] else "已恢复自动巡检调度")
        saved = load_crawler_settings(database)
        return {
            "crawler": public_crawler_settings(saved, cfg),
            "status": crawler.status(),
        }

    @app.post("/api/settings/import-cookie")
    async def import_cookie(payload: CookieImportBody, request: Request) -> dict[str, Any]:
        host = _client_host(request)
        if not is_loopback_host(host):
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "local_only",
                    "message": "一键导入仅支持在运行本服务的电脑上，通过 http://127.0.0.1:端口 打开页面后操作",
                },
            )
        try:
            info = normalize_cookie_input(payload.text)
        except CookieParseError as exc:
            raise HTTPException(status_code=422, detail={"code": "validation_error", "message": str(exc)})

        database = _db(request)
        cfg: AppSettings = request.app.state.settings
        crawler = _engine(request)
        current = load_crawler_settings(database)
        changed = info["cookie"] != str(current.get("xianyu_cookie") or "")
        patch: dict[str, Any] = {"xianyu_cookie": info["cookie"]}
        ua_text = (payload.user_agent or "").strip()
        if ua_text and any(ord(ch) < 32 for ch in ua_text):
            raise HTTPException(
                status_code=422,
                detail={"code": "validation_error", "message": "User-Agent 不能包含换行或控制字符"},
            )
        ua_changed = bool(ua_text) and ua_text != str(current.get("user_agent") or "")
        if ua_text:
            patch["user_agent"] = ua_text
        save_crawler_settings(database, patch)
        reset_now = await crawler.reset_source_session("xianyu")
        source_label = (payload.source or "import").strip()[:24]
        crawler.log(
            "info",
            f"已导入闲鱼 Cookie（来源：{source_label}，共 {info['count']} 项，{info['length']} 字符"
            + ("，内容有更新" if changed else "，内容未变化")
            + "），已重置闲鱼会话（保留当前风控冷却）"
            + ("" if reset_now else "（当前巡检结束后生效）")
            + ("；已按当前浏览器固定 User-Agent" if ua_changed else ""),
        )
        saved = load_crawler_settings(database)
        return {
            "ok": True,
            "count": info["count"],
            "length": info["length"],
            "parsed_from": info["source"],
            "changed": changed,
            "crawler": public_crawler_settings(saved, cfg),
            "status": crawler.status(),
        }

    @app.get("/api/browser-extension.zip", include_in_schema=False)
    def browser_extension_zip(request: Request) -> Response:
        ext_dir: Path = request.app.state.extension_dir
        if not ext_dir.is_dir() or not (ext_dir / "manifest.json").is_file():
            raise HTTPException(
                status_code=404,
                detail={"code": "extension_unavailable", "message": "未找到随附的浏览器扩展文件"},
            )
        buffer = io.BytesIO()
        root_name = "xianyu-radar-cookie-helper"
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(ext_dir.rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    archive.write(path, f"{root_name}/{path.relative_to(ext_dir).as_posix()}")
        return Response(
            content=buffer.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": 'attachment; filename="xianyu-radar-cookie-helper.zip"',
                "Cache-Control": "no-store",
            },
        )

    @app.post("/api/settings/test-source")
    async def test_source(payload: TestSourceBody, request: Request) -> dict[str, Any]:
        crawler = _engine(request)
        if payload.source != "xianyu":
            return {
                "ok": True,
                "stage": "local",
                "message": "演示数据源离线生成数据，无需网络探测。",
            }
        cookie = payload.cookie.strip() if payload.cookie else None
        if cookie:
            try:
                cookie = normalize_cookie_input(cookie)["cookie"]
            except CookieParseError as exc:
                raise HTTPException(status_code=422, detail={"code": "validation_error", "message": str(exc)})
        ua = payload.user_agent.strip() if payload.user_agent is not None else None
        if ua is not None and any(ord(ch) < 32 for ch in ua):
            raise HTTPException(status_code=422, detail={"code": "validation_error", "message": "User-Agent 不能包含换行或控制字符"})
        return await crawler.probe_xianyu(cookie, ua)

    @app.post("/api/demo/reset")
    async def demo_reset(request: Request) -> dict[str, Any]:
        database = _db(request)
        crawler = _engine(request)
        if crawler.status().get("running"):
            raise CrawlerError("已有巡检任务正在进行，请稍后再重置演示数据", extra={})
        reset_demo_data(database)
        crawler.log("info", "已重置为演示数据（全部监控项、行情、运行记录与日志已重建）")
        return _overview_payload(database, crawler)

    # ------------------------------------------------------------------- static
    static_dir: Path = settings.static_dir
    if static_dir.exists():
        app.mount("/static", _NoCacheStaticFiles(directory=str(static_dir)), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> Any:
        index_file = static_dir / "index.html"
        if index_file.exists():
            html = index_file.read_text(encoding="utf-8")
            asset_version = _static_asset_version(static_dir)
            html = re.sub(r"\?v=[0-9A-Za-z._-]+", f"?v={asset_version}", html)
            return Response(
                html,
                media_type="text/html; charset=utf-8",
                headers={"Cache-Control": "no-cache"},
            )
        return JSONResponse(
            status_code=503,
            content={"message": f"{APP_NAME} 后端已启动，但未找到前端文件：{index_file}"},
        )

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest() -> Any:
        manifest_file = static_dir / "manifest.webmanifest"
        if manifest_file.exists():
            return FileResponse(manifest_file, media_type="application/manifest+json")
        raise HTTPException(status_code=404, detail="manifest not found")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Any:
        icon = static_dir / "icons" / "icon-192.png"
        if icon.exists():
            return FileResponse(icon, media_type="image/png")
        raise HTTPException(status_code=404, detail="favicon not found")

    return app
