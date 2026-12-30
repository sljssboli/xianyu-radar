from __future__ import annotations

import hashlib
import json
import random
import re
import time
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx

from ..config import AppSettings
from ..timeutil import to_iso
from .base import BaseSource, ChallengeDetected, CrawlContext, CrawlPage, ListingDTO, SourceError

SEARCH_API = "mtop.taobao.idlemtopsearch.pc.search"
DETAIL_API = "mtop.taobao.idle.pc.detail"
APP_KEY = "34839810"
MTOP_URL = f"https://h5api.m.goofish.com/h5/{SEARCH_API}/1.0/"
DETAIL_URL = f"https://h5api.m.goofish.com/h5/{DETAIL_API}/1.0/"
HOME_URL = "https://www.goofish.com/"
ITEM_URL = "https://www.goofish.com/item?id={item_id}&categoryId={category_id}"
PAGE_SIZE = 30
ITEM_STATUS_SOLD = "卖掉了"
ITEM_STATUS_DELISTED = "已下架"
ITEM_STATUS_ONLINE = "在线"
ITEM_NOT_FOUND_MARKERS = ("FAIL_BIZ_ITEM_DEL_NOT_FOUND", "FAIL_BIZ_ITEM_NOT_FOUND")

USER_AGENT_PRESETS = [
    {
        "label": "Chrome 131 · Windows",
        "value": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    },
    {
        "label": "Chrome 132 · Windows",
        "value": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36",
    },
    {
        "label": "Edge 131 · Windows",
        "value": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
    },
    {
        "label": "Edge 130 · Windows",
        "value": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0",
    },
]
USER_AGENTS = [preset["value"] for preset in USER_AGENT_PRESETS]


def user_agent_for_cookie(cookie: str) -> str:
    """同一 Cookie 始终使用同一个桌面浏览器 UA，避免跨会话 UA 跳变触发风控。"""
    digest = hashlib.sha256((cookie or "").encode("utf-8")).digest()
    return USER_AGENTS[digest[0] % len(USER_AGENTS)]


def resolve_user_agent(configured: Any, cookie: str) -> str:
    text = str(configured or "").strip()
    return text or user_agent_for_cookie(cookie)


def user_agent_label(user_agent: str) -> str:
    for preset in USER_AGENT_PRESETS:
        if preset["value"] == user_agent:
            return preset["label"]
    return "自定义 UA"

HTML_CHALLENGE_MARKERS = (
    "非法访问",
    "为了保障您的体验，请使用正常浏览器访问",
    "rgv587",
    "fail_sys_user_validate",
    "captcha",
    "x5sec",
    "punish",
    "安全验证",
    "滑块验证",
    "验证码",
)

MTOP_CHALLENGE_MARKERS = (
    "rgv587",
    "fail_sys_user_validate",
    "fail_sys_illegal_access",
    "_____tmd_____",
    "punish",
    "captcha",
    "x5sec",
    "哎哟喂",
    "请稍后重试",
)

TOKEN_MARKERS = ("fail_sys_token_empty", "fail_sys_token_exoired", "fail_sys_token_expired", "令牌为空")

# 闲鱼网页版搜索页自带的排序与筛选（参数映射取自 www.goofish.com 搜索页前端 selectedSearchFilters / checkBoxFilters）
# 排序：sortField + sortValue；新发布使用 propValueStr.searchFilter 的 publishDays；其余快捷筛选进 quickFilter
XIANYU_SORT_LABELS: dict[str, str] = {
    "": "综合（默认）",
    "modify": "最近活跃",
    "credit": "信用排序",
    "reduce": "新降价",
    "publish_3": "新发布（3天内）",
    "publish_7": "新发布（7天内）",
    "publish_14": "新发布（14天内）",
    "price_asc": "价格从低到高",
    "price_desc": "价格从高到低",
}

XIANYU_SORT_PARAMS: dict[str, dict[str, str]] = {
    "modify": {"sortField": "modify", "sortValue": "desc"},
    "credit": {"sortField": "credit", "sortValue": "credit_desc"},
    "reduce": {"sortField": "reduce", "sortValue": "desc"},
    "price_asc": {"sortField": "price", "sortValue": "asc"},
    "price_desc": {"sortField": "price", "sortValue": "desc"},
}

XIANYU_PUBLISH_DAYS: dict[str, str] = {
    "publish_3": "3",
    "publish_7": "7",
    "publish_14": "14",
}

XIANYU_QUICK_FILTERS: dict[str, str] = {
    "filterPersonal": "个人闲置",
    "filterAppraise": "验货宝",
    "gameAccountInsurance": "验号担保",
    "filterFreePostage": "包邮",
    "filterHighLevelYxpSeller": "超赞鱼小铺",
    "filterNew": "全新",
    "inspectedPhone": "严选",
    "filterOneKeyResell": "转卖",
}


def normalize_xianyu_sort(value: Any) -> str:
    text = str(value or "").strip()
    return text if text in XIANYU_SORT_LABELS else ""


def normalize_xianyu_quick_filters(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = [part.strip() for part in re.split(r"[,，\s]+", value) if part.strip()]
    elif isinstance(value, (list, tuple, set)):
        items = [str(item).strip() for item in value if str(item).strip()]
    else:
        return []
    chosen = {item for item in items if item in XIANYU_QUICK_FILTERS}
    return [token for token in XIANYU_QUICK_FILTERS if token in chosen]


def _filter_price_value(filters: dict[str, Any], key: str) -> float | None:
    raw = filters.get(key)
    if raw is None or raw == "":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def _format_price(value: float) -> str:
    if value == int(value):
        return str(int(value))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def parse_cookie_string(raw: str) -> dict[str, str]:
    cookies: dict[str, str] = {}
    for line in (raw or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "\t" in stripped:
            parts = stripped.split("\t")
            if len(parts) >= 7:
                name, value = parts[-2].strip(), parts[-1].strip()
                if name:
                    cookies[name] = value
                continue
        for part in stripped.split(";"):
            part = part.strip()
            if "=" not in part:
                continue
            name, value = part.split("=", 1)
            name = name.strip()
            if name:
                cookies[name] = value.strip()
    return cookies


def _flatten_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "".join(_flatten_text(item) for item in value)
    if isinstance(value, dict):
        preferred = ("text", "content", "value", "price", "priceText")
        parts = []
        for key in preferred:
            if key in value:
                parts.append(_flatten_text(value[key]))
        if parts:
            return "".join(parts)
        return "".join(_flatten_text(v) for v in value.values() if isinstance(v, (str, int, float, list, dict)))
    return ""


def extract_price(value: Any) -> float | None:
    text = _flatten_text(value).replace(",", "").strip()
    match = re.search(r"\d+(?:\.\d+)?", text)
    if not match:
        return None
    price = float(match.group(0))
    if "万" in text:
        price *= 10000.0
    if price <= 0 or price > 10_000_000:
        return None
    return round(price, 2)


def _collect_tag_text(fish_tags: Any) -> str:
    if not isinstance(fish_tags, dict):
        return ""
    texts: list[str] = []

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            for key in ("textContent", "labelId", "content", "text"):
                val = node.get(key)
                if isinstance(val, str) and val.strip():
                    texts.append(val.strip())
            for val in node.values():
                if isinstance(val, (dict, list)):
                    visit(val)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(fish_tags)
    return " ".join(dict.fromkeys(texts))


def _detect_condition(text: str) -> str:
    for label in ("全新未拆", "全新", "99新", "95新", "9成新", "拆机", "自用"):
        if label in text:
            return label
    return ""


def detect_html_challenge(html: str, status_code: int = 200) -> bool:
    if status_code in (403, 429):
        return True
    text = (html or "").lower()
    return any(marker.lower() in text for marker in HTML_CHALLENGE_MARKERS)


def _ret_text(payload: dict[str, Any]) -> str:
    ret = payload.get("ret")
    if isinstance(ret, list):
        return "; ".join(str(item) for item in ret)
    return str(ret or "")


def _describe_network_error(exc: httpx.HTTPError) -> str:
    detail = str(exc).strip() or repr(exc)
    return f"{type(exc).__name__}: {detail}"


def friendly_challenge_reason(ret_text: str) -> str:
    lower = (ret_text or "").lower()
    if "rgv587" in lower:
        return "触发平台风控校验（RGV587），需要人工验证"
    if "fail_sys_user_validate" in lower:
        return "平台要求账号安全验证（FAIL_SYS_USER_VALIDATE）"
    if "fail_sys_illegal_access" in lower:
        return "平台判定当前会话为非法访问（FAIL_SYS_ILLEGAL_ACCESS）"
    if "x5sec" in lower:
        return "平台下发 x5sec 安全校验"
    cleaned = re.sub(r"[A-Za-z0-9_\-]{24,}", "…", ret_text or "").strip()
    return f"平台返回安全校验：{cleaned[:80]}" if cleaned else "平台返回安全校验"


class XianyuSource(BaseSource):
    name = "xianyu"
    label = "闲鱼公开页"
    description = "使用自备登录 Cookie 访问闲鱼公开搜索数据；遇到登录、滑块或风控校验会立即停止并冷却，不绕过任何验证。"
    requires_network = True

    def __init__(
        self,
        app_settings: AppSettings,
        rng: random.Random | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.app_settings = app_settings
        self._rng = rng or random.Random()
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._cookie_sig: str = ""
        self._warmed: bool = False
        self._ua: str = ""
        self._session_started_at: str | None = None
        self._requests_in_session: int = 0
        self._session_seq: int = 0
        self._has_cookie: bool = False
        self._last_block: dict[str, Any] | None = None

    async def close(self) -> None:
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception:
                pass
        self._client = None
        self._warmed = False
        self._cookie_sig = ""

    def reset_session(self) -> None:
        self._client = None
        self._warmed = False
        self._cookie_sig = ""
        self._requests_in_session = 0
        self._session_started_at = None
        self._has_cookie = False
        self._last_block = None

    def session_info(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "requires_network": self.requires_network,
            "session_open": self._client is not None,
            "session_seq": self._session_seq,
            "warmed": self._warmed,
            "has_cookie": self._has_cookie,
            "requests_in_session": self._requests_in_session,
            "session_started_at": self._session_started_at,
            "user_agent": self._ua,
            "last_block": self._last_block,
        }

    def _cookie_header_from_jar(self) -> str:
        if self._client is None:
            return ""
        return "; ".join(f"{c.name}={c.value}" for c in self._client.cookies.jar)

    def _get_cookie(self, name: str) -> str:
        if self._client is None:
            return ""
        for cookie in self._client.cookies.jar:
            if cookie.name == name:
                return cookie.value or ""
        return ""

    def _set_cookie(self, name: str, value: str) -> None:
        if self._client is None:
            return
        self._client.cookies.set(name, value, domain=".goofish.com", path="/")

    async def _ensure_client(self, cookie: str, log: Any, configured_user_agent: Any = None) -> None:
        sig = hashlib.sha256((cookie or "").encode("utf-8")).hexdigest()[:16]
        desired_ua = resolve_user_agent(configured_user_agent, cookie)
        if self._client is not None and sig == self._cookie_sig and self._ua == desired_ua:
            return
        if self._client is not None:
            await self.close()
        self._cookie_sig = sig
        self._has_cookie = bool(cookie.strip())
        self._ua = desired_ua
        headers = {
            "User-Agent": self._ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Cache-Control": "max-age=0",
        }
        self._client = httpx.AsyncClient(
            headers=headers,
            timeout=httpx.Timeout(25.0, connect=12.0),
            follow_redirects=True,
            transport=self._transport,
        )
        parsed = parse_cookie_string(cookie)
        for name, value in parsed.items():
            self._client.cookies.set(name, value, domain=".goofish.com", path="/")
        self._warmed = False
        self._session_started_at = to_iso()
        self._requests_in_session = 0
        self._session_seq += 1
        log(
            "info",
            f"建立闲鱼会话 #{self._session_seq}（"
            + (f"已加载 {len(parsed)} 个 Cookie" if parsed else "未配置 Cookie")
            + f"，浏览器标识：{user_agent_label(self._ua)}）",
        )

    async def _before_request(self, ctx: CrawlContext, path: str) -> None:
        await ctx.before_request()
        self._requests_in_session += 1
        ctx.log("debug", f"HTTP 请求 #{self._requests_in_session}：{path}")

    async def _active_client(self, ctx: CrawlContext) -> httpx.AsyncClient:
        """取当前会话客户端；若在请求间隙会话被外部重置，则按当前上下文重新建立。"""
        client = self._client
        if client is None:
            await self._ensure_client(ctx.cookie, ctx.log, ctx.settings.get("user_agent"))
            client = self._client
        if client is None:
            raise SourceError("闲鱼会话不可用，请稍后重试")
        return client

    async def _pause(self, ctx: CrawlContext, seconds: float, reason: str) -> None:
        if seconds <= 0:
            return
        ctx.log("info", f"{reason} {seconds:.1f} 秒（拟人节奏）")
        await ctx.sleep(seconds)

    async def _maybe_rotate(self, ctx: CrawlContext) -> None:
        limit = int(ctx.settings.get("session_rotate_after") or 0)
        if limit > 0 and self._requests_in_session >= limit:
            ctx.log("info", f"本会话请求数达到 {limit}，按计划轮换会话并重新预热")
            cookie = ctx.cookie
            await self.close()
            await self._ensure_client(cookie, ctx.log, ctx.settings.get("user_agent"))

    async def _reopen_session(self, ctx: CrawlContext, reason: str) -> None:
        ctx.log("warn", f"{reason}，关闭旧会话并重新建立")
        await self.close()
        await self._ensure_client(ctx.cookie, ctx.log, ctx.settings.get("user_agent"))

    async def _warmup(self, ctx: CrawlContext) -> None:
        if self._warmed or not ctx.settings.get("warmup_enabled", True) or self._client is None:
            return
        ctx.log("info", "会话预热：先浏览闲鱼首页，避免直接请求搜索接口")
        await self._before_request(ctx, "homepage")
        try:
            response = await self._client.get(HOME_URL)
        except httpx.HTTPError as exc:
            raise SourceError(f"访问闲鱼首页失败：{_describe_network_error(exc)}") from exc
        if response.status_code in (403, 429):
            raise ChallengeDetected(
                f"首页返回 HTTP {response.status_code}，已停止访问",
                str(response.url),
                response.status_code,
            )
        if response.status_code >= 500:
            raise SourceError(f"闲鱼首页暂时不可用（HTTP {response.status_code}）")
        if detect_html_challenge(response.text, response.status_code):
            raise ChallengeDetected(
                "首页返回访问校验页，平台要求人工验证",
                str(response.url),
                response.status_code,
            )
        self._warmed = True
        lo = float(ctx.settings.get("min_delay_seconds") or 3.0)
        hi = float(ctx.settings.get("max_delay_seconds") or 8.0)
        await self._pause(ctx, self._rng.uniform(lo, max(lo, min(hi, lo + 4.0))), "首页浏览停顿")

    def _build_search_data(self, keyword: str, page: int, filters: dict[str, Any] | None = None) -> str:
        filters = filters if isinstance(filters, dict) else {}
        data: dict[str, Any] = {
            "pageNumber": str(page),
            "keyword": keyword,
            "fromFilter": False,
            "rowsPerPage": PAGE_SIZE,
            "sortValue": "",
            "sortField": "",
            "customDistance": "",
            "gps": "",
            "propValueStr": {},
            "customGps": "",
            "searchReqFromPage": "pcSearch",
            "extraFilterValue": "",
            "userPositionJson": "",
        }
        sort = normalize_xianyu_sort(filters.get("xianyu_sort"))
        sort_params = XIANYU_SORT_PARAMS.get(sort)
        search_parts: list[str] = []
        if sort in XIANYU_PUBLISH_DAYS:
            search_parts.append(f"publishDays:{XIANYU_PUBLISH_DAYS[sort]};")
        min_price = _filter_price_value(filters, "min_price")
        max_price = _filter_price_value(filters, "max_price")
        if min_price is not None or max_price is not None:
            # 与网页版一致：只填下限时上限写 undefined，只填上限时下限留空
            from_part = _format_price(min_price) if min_price is not None else ""
            to_part = _format_price(max_price) if max_price is not None else "undefined"
            search_parts.append(f"priceRange:{from_part},{to_part};")
        quick_filters = normalize_xianyu_quick_filters(filters.get("xianyu_quick_filters"))
        if quick_filters:
            search_parts.append("quickFilter:" + ",".join(quick_filters) + ";")
        if sort_params or search_parts:
            data["fromFilter"] = True
            if sort_params:
                data["sortField"] = sort_params["sortField"]
                data["sortValue"] = sort_params["sortValue"]
            data["propValueStr"] = {"searchFilter": "".join(search_parts)}
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))

    async def _mtop_call(
        self,
        ctx: CrawlContext,
        monitor: dict[str, Any],
        page: int,
        token: str,
    ) -> httpx.Response:
        keyword = str(monitor.get("keyword") or monitor.get("name") or "").strip()
        filters = monitor.get("filters") if isinstance(monitor.get("filters"), dict) else None
        data_str = self._build_search_data(keyword, page, filters)
        timestamp = str(int(time.time() * 1000))
        sign = hashlib.md5(f"{token}&{timestamp}&{APP_KEY}&{data_str}".encode("utf-8")).hexdigest()
        params = {
            "jsv": "2.7.2",
            "appKey": APP_KEY,
            "t": timestamp,
            "sign": sign,
            "api": SEARCH_API,
            "v": "1.0",
            "type": "originaljson",
            "dataType": "json",
            "timeout": "20000",
            "data": data_str,
        }
        referer = "https://www.goofish.com/search?q=" + quote(keyword)
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Referer": referer,
            "Origin": "https://www.goofish.com",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-site",
        }
        await self._before_request(ctx, f"search page={page}")
        client = await self._active_client(ctx)
        try:
            return await client.get(MTOP_URL, params=params, headers=headers)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            delay = self._rng.uniform(2.0, 4.5)
            ctx.log(
                "warn",
                f"网络波动（{_describe_network_error(exc)}），{delay:.1f} 秒后重建会话并重试当前页一次",
            )
            await ctx.sleep(delay)
            await self._reopen_session(ctx, "搜索请求连接失败")
            await self._warmup(ctx)
            await self._before_request(ctx, f"search page={page} retry")
            retry_client = await self._active_client(ctx)
            try:
                return await retry_client.get(MTOP_URL, params=params, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as retry_exc:
                raise SourceError(f"请求闲鱼失败：{_describe_network_error(retry_exc)}") from retry_exc

    @staticmethod
    def _challenge_from_data(payload: dict[str, Any]) -> str | None:
        data = payload.get("data")
        if isinstance(data, dict):
            href = str(data.get("url") or data.get("h5url") or "")
            if href and ("passport.goofish.com" in href or "mini_login" in href or "_____tmd_____" in href):
                return "平台跳转到登录/安全校验页（会话可能已失效）"
        return None

    @classmethod
    def parse_search_payload(cls, payload: dict[str, Any], page: int = 1) -> CrawlPage:
        data = payload.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("resultList"), list):
            raise SourceError("闲鱼搜索返回结构异常，未找到 resultList")
        result_list = data.get("resultList") or []
        items: list[ListingDTO] = []
        for entry in result_list:
            if not isinstance(entry, dict):
                continue
            item_wrap = entry.get("data") or {}
            main = ((item_wrap.get("item") or {}).get("main") or {}) if isinstance(item_wrap, dict) else {}
            ex = main.get("exContent") or {}
            click_args = ((main.get("clickParam") or {}).get("args") or {}) if isinstance(main.get("clickParam"), dict) else {}
            if not isinstance(ex, dict):
                continue
            item_id = str(ex.get("itemId") or "").strip()
            title = str(ex.get("title") or "").strip()
            price = extract_price(ex.get("price"))
            if not item_id or not title or price is None:
                continue
            image_url = str(ex.get("picUrl") or ex.get("mainPicUrl") or "").strip()
            if image_url.startswith("//"):
                image_url = "https:" + image_url
            category_id = str(click_args.get("cCatId") or "0") or "0"
            tags_text = _collect_tag_text(ex.get("fishTags"))
            combined = f"{tags_text} {title}"
            want_match = re.search(r"(\d+)\s*人?想要", combined)
            want_count = int(want_match.group(1)) if want_match else 0
            location = str(ex.get("area") or ex.get("city") or "").strip()
            seller_name = str(
                ex.get("userNickName") or ex.get("sellerNick") or ex.get("userName") or ""
            ).strip()
            seller_id = str(ex.get("userId") or ex.get("sellerId") or click_args.get("seller_id") or "").strip()
            published_at = ""
            raw_publish_ms = click_args.get("publishTime")
            if raw_publish_ms is not None:
                try:
                    published_at = to_iso(datetime.fromtimestamp(float(raw_publish_ms) / 1000.0))
                except (TypeError, ValueError, OverflowError, OSError):
                    published_at = ""
            items.append(
                ListingDTO(
                    platform_item_id=item_id,
                    title=title,
                    price=price,
                    original_price=None,
                    image_url=image_url,
                    item_url=ITEM_URL.format(item_id=quote(item_id), category_id=quote(category_id)),
                    seller_name=seller_name,
                    seller_id=seller_id,
                    location=location,
                    condition=_detect_condition(combined),
                    want_count=want_count,
                    published_at=published_at,
                )
            )
        total: int | None = None
        result_info = data.get("resultInfo") or {}
        if isinstance(result_info, dict):
            control = result_info.get("searchResControlFields") or {}
            if isinstance(control, dict):
                try:
                    total = int(control.get("numFound"))
                except (TypeError, ValueError):
                    total = None
        if total is None:
            try:
                total = int(data.get("numFound"))
            except (TypeError, ValueError):
                total = None
        if total is not None:
            has_more = page * PAGE_SIZE < total
        else:
            has_more = len(items) >= PAGE_SIZE
        return CrawlPage(items=items, has_more=has_more, total=total)

    @staticmethod
    def parse_detail_status(payload: dict[str, Any]) -> str:
        data = payload.get("data")
        item: dict[str, Any] | None = None
        if isinstance(data, dict):
            if isinstance(data.get("itemDO"), dict):
                item = data["itemDO"]
            elif isinstance(data.get("itemDetailDO"), dict):
                nested = data["itemDetailDO"].get("itemDO")
                if isinstance(nested, dict):
                    item = nested
        if item is not None:
            status_text = str(item.get("itemStatusStr") or "").strip()
            if status_text == ITEM_STATUS_SOLD:
                return "sold"
            if status_text == ITEM_STATUS_DELISTED:
                return "delisted"
            if status_text == ITEM_STATUS_ONLINE:
                return "online"
            raise SourceError(f"商品详情返回未知状态：{status_text or '空'}")
        raise SourceError("商品详情未返回 itemStatusStr 状态字段")

    async def _mtop_detail_call(
        self,
        ctx: CrawlContext,
        item_id: str,
        token: str,
    ) -> httpx.Response:
        data_str = json.dumps({"itemId": item_id}, ensure_ascii=False, separators=(",", ":"))
        timestamp = str(int(time.time() * 1000))
        sign = hashlib.md5(f"{token}&{timestamp}&{APP_KEY}&{data_str}".encode("utf-8")).hexdigest()
        params = {
            "jsv": "2.7.2",
            "appKey": APP_KEY,
            "t": timestamp,
            "sign": sign,
            "api": DETAIL_API,
            "v": "1.0",
            "type": "originaljson",
            "dataType": "json",
            "timeout": "20000",
            "accountSite": "xianyu",
            "needLoginPC": "false",
            "showErrorToast": "false",
            "needLogin": "false",
            "sessionOption": "AutoLoginOnly",
            "ecode": "0",
        }
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": "https://www.goofish.com/item?id=" + quote(item_id),
            "Origin": "https://www.goofish.com",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-site",
        }
        await self._before_request(ctx, f"item detail {item_id}")
        client = await self._active_client(ctx)
        try:
            return await client.post(DETAIL_URL, params=params, data={"data": data_str}, headers=headers)
        except httpx.HTTPError as exc:
            raise SourceError(f"请求闲鱼商品详情失败：{_describe_network_error(exc)}") from exc

    async def fetch_item_status(self, item_id: str, ctx: CrawlContext) -> str:
        """查询商品详情页真实状态：online / sold / delisted。"""
        await self._ensure_client(ctx.cookie, ctx.log, ctx.settings.get("user_agent"))
        await self._maybe_rotate(ctx)
        await self._warmup(ctx)
        await self._active_client(ctx)
        token_tries = 0
        while True:
            token_cookie = self._get_cookie("_m_h5_tk")
            token = token_cookie.split("_")[0] if token_cookie else ""
            response = await self._mtop_detail_call(ctx, item_id, token)
            if response.status_code in (403, 429):
                reason = f"商品详情接口返回 HTTP {response.status_code}，疑似触发访问限制"
                self._last_block = {"at": to_iso(), "reason": reason}
                raise ChallengeDetected(reason, str(response.url), response.status_code)
            if response.status_code >= 500:
                raise SourceError(f"闲鱼商品详情服务暂时不可用（HTTP {response.status_code}）")
            try:
                payload = response.json()
            except ValueError:
                if detect_html_challenge(response.text, response.status_code):
                    reason = "商品详情接口返回访问校验页（可能需要登录或完成滑块验证）"
                    self._last_block = {"at": to_iso(), "reason": reason}
                    raise ChallengeDetected(reason, str(response.url), response.status_code)
                raise SourceError("闲鱼商品详情返回了非 JSON 内容，可能页面改版或会话无效")
            if not isinstance(payload, dict):
                raise SourceError("闲鱼商品详情返回内容格式异常")
            ret_text = _ret_text(payload)
            lower_ret = ret_text.lower()
            if any(marker in ret_text.upper() for marker in ITEM_NOT_FOUND_MARKERS):
                return "delisted"
            if "success" in lower_ret:
                return self.parse_detail_status(payload)
            challenge_hint = self._challenge_from_data(payload)
            if challenge_hint or any(marker in lower_ret for marker in MTOP_CHALLENGE_MARKERS):
                reason = friendly_challenge_reason(ret_text) if ret_text else (challenge_hint or "平台返回安全校验")
                self._last_block = {"at": to_iso(), "reason": reason}
                raise ChallengeDetected(reason, str(response.url), response.status_code)
            if any(marker in lower_ret for marker in TOKEN_MARKERS):
                if token_tries == 0:
                    token_tries += 1
                    if not self._get_cookie("_m_h5_tk"):
                        self._set_cookie("_m_h5_tk", "")
                    ctx.log("debug", "商品详情令牌为空或过期，重新获取 _m_h5_tk 后重试一次")
                    continue
                reason = "商品详情会话令牌失效（_m_h5_tk），请更新登录 Cookie 后重试"
                self._last_block = {"at": to_iso(), "reason": reason}
                raise ChallengeDetected(reason, str(response.url), response.status_code)
            raise SourceError(f"闲鱼商品详情接口返回异常：{(ret_text or '未知错误')[:120]}")

    async def fetch_page(self, monitor: dict[str, Any], page: int, ctx: CrawlContext) -> CrawlPage:
        await self._ensure_client(ctx.cookie, ctx.log, ctx.settings.get("user_agent"))
        await self._maybe_rotate(ctx)
        await self._warmup(ctx)
        await self._active_client(ctx)
        token_tries = 0
        while True:
            token_cookie = self._get_cookie("_m_h5_tk")
            token = token_cookie.split("_")[0] if token_cookie else ""
            try:
                response = await self._mtop_call(ctx, monitor, page, token)
            except httpx.HTTPError as exc:
                raise SourceError(f"请求闲鱼失败：{_describe_network_error(exc)}") from exc

            if response.status_code in (403, 429):
                reason = f"搜索接口返回 HTTP {response.status_code}，疑似触发访问限制"
                self._last_block = {"at": to_iso(), "reason": reason}
                raise ChallengeDetected(reason, str(response.url), response.status_code)
            if response.status_code >= 500:
                raise SourceError(f"闲鱼服务暂时不可用（HTTP {response.status_code}）")

            try:
                payload = response.json()
            except ValueError:
                if detect_html_challenge(response.text, response.status_code):
                    reason = (
                        "搜索接口返回访问校验页（可能需要登录或完成滑块验证）"
                        if "search" not in str(response.url)
                        else "平台返回访问校验页（可能要求登录或滑块验证）"
                    )
                    self._last_block = {"at": to_iso(), "reason": reason}
                    raise ChallengeDetected(reason, str(response.url), response.status_code)
                raise SourceError("闲鱼返回了非 JSON 内容，可能页面改版或会话无效")

            if not isinstance(payload, dict):
                raise SourceError("闲鱼返回内容格式异常")
            ret_text = _ret_text(payload)
            lower_ret = ret_text.lower()

            if "success" in lower_ret:
                page_result = self.parse_search_payload(payload, page)
                if not page_result.items:
                    raw_results = (payload.get("data") or {}).get("resultList") or []
                    if not raw_results:
                        ctx.log("info", f"第 {page} 页搜索结果为 0 条")
                        return CrawlPage(items=[], has_more=False, total=page_result.total or 0)
                    raise SourceError("搜索成功但未解析到有效商品，可能页面结构变化")
                ctx.log("info", f"第 {page} 页解析到 {len(page_result.items)} 件商品")
                return page_result

            challenge_hint = self._challenge_from_data(payload)
            if challenge_hint or any(marker in lower_ret for marker in MTOP_CHALLENGE_MARKERS):
                reason = friendly_challenge_reason(ret_text) if ret_text else (challenge_hint or "平台返回安全校验")
                self._last_block = {"at": to_iso(), "reason": reason}
                raise ChallengeDetected(reason, str(response.url), response.status_code)

            if any(marker in lower_ret for marker in TOKEN_MARKERS):
                if token_tries == 0:
                    token_tries += 1
                    fresh = self._get_cookie("_m_h5_tk")
                    if not fresh:
                        self._set_cookie("_m_h5_tk", "")
                    ctx.log("debug", "令牌为空或过期，重新获取 _m_h5_tk 后重试一次")
                    continue
                reason = "会话令牌失效（_m_h5_tk），请更新登录 Cookie 后重试"
                self._last_block = {"at": to_iso(), "reason": reason}
                raise ChallengeDetected(reason, str(response.url), response.status_code)

            raise SourceError(f"闲鱼接口返回异常：{(ret_text or '未知错误')[:120]}")

    async def probe(self, cookie: str = "", user_agent: Any = None) -> dict[str, Any]:
        """只探测首页可达性，不调用搜索接口；用于设置页的连接测试。"""
        started = time.perf_counter()
        ua = resolve_user_agent(user_agent, cookie)
        headers = {
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        try:
            async with httpx.AsyncClient(
                headers=headers,
                timeout=httpx.Timeout(15.0, connect=8.0),
                follow_redirects=True,
                transport=self._transport,
            ) as client:
                parsed = parse_cookie_string(cookie)
                for name, value in parsed.items():
                    client.cookies.set(name, value, domain=".goofish.com", path="/")
                response = await client.get(HOME_URL)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            if detect_html_challenge(response.text, response.status_code):
                return {
                    "ok": False,
                    "stage": "challenge",
                    "status_code": response.status_code,
                    "message": "首页返回访问校验页：当前网络或会话被平台要求人工验证。可稍后重试、更新 Cookie，或继续使用演示数据源。",
                    "elapsed_ms": elapsed_ms,
                }
            if response.status_code >= 400:
                return {
                    "ok": False,
                    "stage": "http",
                    "status_code": response.status_code,
                    "message": f"闲鱼首页返回 HTTP {response.status_code}。",
                    "elapsed_ms": elapsed_ms,
                }
            return {
                "ok": True,
                "stage": "homepage",
                "status_code": response.status_code,
                "message": "闲鱼首页可访问。搜索接口仍需有效登录 Cookie，且可能触发平台安全校验；巡检遇到校验会自动停止并冷却。",
                "elapsed_ms": elapsed_ms,
                "cookie_parsed": len(parse_cookie_string(cookie)),
            }
        except httpx.HTTPError as exc:
            return {
                "ok": False,
                "stage": "network",
                "status_code": None,
                "message": f"网络请求失败：{type(exc).__name__}",
                "elapsed_ms": int((time.perf_counter() - started) * 1000),
            }
