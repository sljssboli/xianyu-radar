from __future__ import annotations

import asyncio
import json
import random

import httpx
import pytest

from app.config import AppSettings
from app.preferences import DEFAULT_CRAWLER_SETTINGS
from app.sources.base import ChallengeDetected, CrawlContext, SourceError
from app.sources.xianyu import (
    USER_AGENTS,
    XianyuSource,
    detect_html_challenge,
    extract_price,
    normalize_xianyu_quick_filters,
    normalize_xianyu_sort,
    parse_cookie_string,
    resolve_user_agent,
    user_agent_for_cookie,
)


def _settings(**overrides):
    data = dict(DEFAULT_CRAWLER_SETTINGS)
    data.update(
        {
            "min_delay_seconds": 0.0,
            "max_delay_seconds": 0.0,
            "page_delay_min_seconds": 0.0,
            "page_delay_max_seconds": 0.0,
            "long_break_every": 0,
            "warmup_enabled": True,
            "session_rotate_after": 0,
        }
    )
    data.update(overrides)
    return data


def _context(monitor=None, settings=None, cookie=""):
    logs: list[tuple[str, str]] = []
    sleeps: list[float] = []
    requests: list[int] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def before_request() -> None:
        requests.append(1)

    ctx = CrawlContext(
        monitor=monitor or {"name": "DDR5 SO 5600 16G", "keyword": "DDR5 5600 16G 笔记本内存", "max_pages": 2},
        run_id=1,
        settings=_settings(**(settings or {})),
        cookie=cookie,
        tick=1,
        log=lambda level, message: logs.append((level, message)),
        before_request=before_request,
        sleep=fake_sleep,
    )
    return ctx, logs, sleeps, requests


def _sample_result_list():
    return [
        {
            "data": {
                "item": {
                    "main": {
                        "exContent": {
                            "itemId": "812345678901",
                            "title": "海力士 DDR5 5600 16G 笔记本内存 单条 99新",
                            "price": [{"text": "¥"}, {"text": "358.00"}],
                            "picUrl": "//img.alicdn.com/bao/uploaded/abc.jpg",
                            "area": "上海",
                            "userNickName": "数码小铺",
                            "fishTags": {
                                "r1": {"tagList": [{"data": {"type": "text", "textContent": "99新"}}]},
                                "r2": {"tagList": [{"data": {"type": "text", "textContent": "12人想要"}}]},
                            },
                        },
                        "clickParam": {
                            "args": {
                                "cCatId": "50023914",
                                "publishTime": 1796270321000,
                                "seller_id": "seller-hash-01",
                            }
                        },
                    }
                }
            }
        },
        {
            "data": {
                "item": {
                    "main": {
                        "exContent": {
                            "itemId": "812345678902",
                            "title": "英睿达 DDR5 5600 16G 笔记本内存 拆机",
                            "price": {"price": "329", "priceText": "¥329"},
                            "picUrl": "https://img.alicdn.com/bao/uploaded/def.jpg",
                            "area": "广东 深圳",
                            "userNickName": "小周严选",
                        }
                    }
                }
            }
        },
        # 缺少 itemId / 价格，应被丢弃
        {"data": {"item": {"main": {"exContent": {"itemId": "", "title": "广告", "price": "1"}}}}},
        {"data": {"item": {"main": {"exContent": {"itemId": "999", "title": "无价格"}}}}},
    ]


def _success_payload():
    return {
        "api": "mtop.taobao.idlemtopsearch.pc.search",
        "ret": ["SUCCESS::调用成功"],
        "data": {
            "resultList": _sample_result_list(),
            "resultInfo": {"searchResControlFields": {"numFound": 75}},
        },
    }


def test_extract_price_variants():
    assert extract_price("¥1,234.50") == 1234.5
    assert extract_price([{"text": "¥"}, {"text": "358"}.get("text")]) == 358.0
    assert extract_price({"priceText": "¥ 299.00"}) == 299.0
    assert extract_price("1.2万") == 12000.0
    assert extract_price("面议") is None
    assert extract_price(0) is None
    assert extract_price("") is None


def test_parse_cookie_string_accepts_header_and_netscape():
    assert parse_cookie_string("a=1; b=2; c=x=y") == {"a": "1", "b": "2", "c": "x=y"}
    netscape = "# comment\n.goofish.com\tTRUE\t/\tFALSE\t0\t_m_h5_tk\tabc_123\n"
    assert parse_cookie_string(netscape) == {"_m_h5_tk": "abc_123"}
    assert parse_cookie_string("") == {}
    assert "\n" not in parse_cookie_string("a=1\nb=2")


def test_user_agent_is_stable_for_same_cookie_and_supports_custom():
    cookie = "t=abc; _m_h5_tk=def_123; cookie2=xyz"
    ua1 = user_agent_for_cookie(cookie)
    ua2 = user_agent_for_cookie(cookie)
    assert ua1 == ua2
    assert ua1 in USER_AGENTS
    assert "HeadlessChrome" not in ua1
    assert resolve_user_agent("Custom-Agent/1.0", cookie) == "Custom-Agent/1.0"
    assert resolve_user_agent("", cookie) == ua1


def test_fetch_page_uses_configured_user_agent():
    seen_uas: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_uas.append(request.headers.get("user-agent", ""))
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html><title>闲鱼</title></html>")
        return httpx.Response(200, json=_success_payload())

    source = _make_source(handler)
    ctx, _logs, _sleeps, _requests = _context(settings={"user_agent": "Custom-Observed-UA/1.0"})
    page = _run_fetch(source, ctx)
    assert len(page.items) == 2
    assert seen_uas == ["Custom-Observed-UA/1.0", "Custom-Observed-UA/1.0"]


def test_detect_html_challenge_markers():
    assert detect_html_challenge("<html>非法访问 为了保障您的体验，请使用正常浏览器访问闲鱼~</html>", 200) is True
    assert detect_html_challenge("<html>ok</html>", 403) is True
    assert detect_html_challenge("<html>ok</html>", 429) is True
    assert detect_html_challenge("<html><title>闲鱼</title></html>", 200) is False


def test_parse_search_payload_extracts_items_and_pagination():
    page = XianyuSource.parse_search_payload(_success_payload(), page=1)
    assert len(page.items) == 2
    assert page.total == 75
    assert page.has_more is True
    first, second = page.items
    assert first.platform_item_id == "812345678901"
    assert first.price == 358.0
    assert first.image_url == "https://img.alicdn.com/bao/uploaded/abc.jpg"
    assert first.item_url == "https://www.goofish.com/item?id=812345678901&categoryId=50023914"
    assert first.seller_name == "数码小铺"
    assert first.location == "上海"
    assert first.condition == "99新"
    assert first.want_count == 12
    assert first.seller_id == "seller-hash-01"
    from datetime import datetime

    assert first.published_at == datetime.fromtimestamp(1796270321).astimezone().isoformat(timespec="seconds")
    assert second.price == 329.0
    assert second.published_at == ""
    assert second.item_url.endswith("categoryId=0")

    last_page = XianyuSource.parse_search_payload(_success_payload(), page=3)
    assert last_page.has_more is False

    with pytest.raises(SourceError):
        XianyuSource.parse_search_payload({"ret": ["SUCCESS::调用成功"], "data": {}})


def _make_source(handler):
    settings = AppSettings(data_dir=".", static_dir=".", port=8000)
    return XianyuSource(settings, rng=random.Random(7), transport=httpx.MockTransport(handler))


def _run_fetch(source, ctx, page=1):
    return asyncio.run(source.fetch_page(ctx.monitor, page, ctx))


def test_fetch_page_homepage_challenge_stops_before_search():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, text="<html><body>非法访问 为了保障您的体验，请使用正常浏览器访问闲鱼~</body></html>")

    source = _make_source(handler)
    ctx, logs, _sleeps, requests = _context()
    with pytest.raises(ChallengeDetected) as exc:
        _run_fetch(source, ctx)
    assert "校验" in exc.value.reason
    assert len(calls) == 1 and "goofish.com" in calls[0] and "h5api" not in calls[0]
    assert len(requests) == 1
    assert any("首页" in msg for _lvl, msg in logs)


def test_fetch_page_recovers_when_session_closed_during_warmup_pause():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html><title>闲鱼</title></html>")
        return httpx.Response(200, json=_success_payload())

    source = _make_source(handler)
    ctx, logs, sleeps, _requests = _context(settings={"min_delay_seconds": 1.0, "max_delay_seconds": 1.0})

    async def closing_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        await source.close()

    ctx.sleep = closing_sleep
    page = _run_fetch(source, ctx)
    assert len(page.items) == 2
    assert source.session_info()["session_open"] is True
    assert any("建立闲鱼会话 #2" in msg for _lvl, msg in logs)


def test_fetch_page_success_parses_items_and_logs():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html><title>闲鱼</title></html>")
        assert request.url.host == "h5api.m.goofish.com"
        assert "mtop.taobao.idlemtopsearch.pc.search" in str(request.url)
        return httpx.Response(200, json=_success_payload())

    source = _make_source(handler)
    ctx, logs, _sleeps, requests = _context()
    page = _run_fetch(source, ctx)
    assert len(page.items) == 2
    assert page.total == 75
    assert len(calls) == 2 and "goofish.com/" in calls[0].rstrip("/") + "/"
    assert len(requests) == 2
    info = source.session_info()
    assert info["session_open"] is True
    assert info["warmed"] is True
    assert info["requests_in_session"] == 2
    assert any("第 1 页解析到 2 件商品" in msg for _lvl, msg in logs)


def test_fetch_page_rgv587_triggers_challenge_with_friendly_reason():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html><title>闲鱼</title></html>")
        return httpx.Response(
            200,
            json={
                "api": "mtop.taobao.idlemtopsearch.pc.search",
                "ret": ["RGV587_ERROR::SM::哎哟喂,被挤爆啦,请稍后重试!"],
                "data": {"url": "https://passport.goofish.com/mini_login.htm?_____tmd_____=x"},
            },
        )

    source = _make_source(handler)
    ctx, _logs, _sleeps, _requests = _context()
    with pytest.raises(ChallengeDetected) as exc:
        _run_fetch(source, ctx)
    assert "RGV587" in exc.value.reason or "风控" in exc.value.reason
    assert source.session_info()["last_block"] is not None


def test_fetch_page_http_403_and_html_challenge_on_api():
    def handler_403(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html>ok</html>")
        return httpx.Response(403, text="forbidden")

    source = _make_source(handler_403)
    ctx, _logs, _sleeps, _requests = _context()
    with pytest.raises(ChallengeDetected) as exc:
        _run_fetch(source, ctx)
    assert exc.value.status_code == 403

    def handler_html(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html>ok</html>")
        return httpx.Response(200, text="<html><body>请完成滑块验证</body></html>")

    source2 = _make_source(handler_html)
    ctx2, _logs2, _sleeps2, _requests2 = _context()
    with pytest.raises(ChallengeDetected):
        _run_fetch(source2, ctx2)


def test_fetch_page_retries_once_after_token_empty():
    state = {"mtop_calls": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html>ok</html>")
        state["mtop_calls"] += 1
        if state["mtop_calls"] == 1:
            return httpx.Response(200, json={"ret": ["FAIL_SYS_TOKEN_EMPTY::令牌为空"]})
        return httpx.Response(200, json=_success_payload())

    source = _make_source(handler)
    ctx, _logs, _sleeps, requests = _context()
    page = _run_fetch(source, ctx)
    assert len(page.items) == 2
    assert state["mtop_calls"] == 2
    assert len(requests) == 3  # 首页预热 + 两次搜索请求


def test_fetch_page_rebuilds_session_after_connect_error():
    state = {"mtop_calls": 0, "home_calls": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.goofish.com":
            state["home_calls"] += 1
            return httpx.Response(200, text="<html><title>闲鱼</title></html>")
        state["mtop_calls"] += 1
        if state["mtop_calls"] == 1:
            raise httpx.ConnectError("connection refused")
        return httpx.Response(200, json=_success_payload())

    source = _make_source(handler)
    ctx, logs, sleeps, _requests = _context()
    page = _run_fetch(source, ctx)
    assert len(page.items) == 2
    assert state["mtop_calls"] == 2
    assert state["home_calls"] == 2  # 重建会话后重新预热首页
    info = source.session_info()
    assert info["session_seq"] == 2
    assert info["warmed"] is True
    assert sleeps
    assert any("重建会话" in msg for _lvl, msg in logs)
    assert any("ConnectError" in msg and "connection refused" in msg for _lvl, msg in logs)


def test_fetch_page_connect_error_reports_underlying_reason():
    calls = {"mtop": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html>ok</html>")
        calls["mtop"] += 1
        raise httpx.ConnectError("[WinError 10061] connection refused")

    source = _make_source(handler)
    ctx, _logs, _sleeps, _requests = _context()
    with pytest.raises(SourceError) as exc:
        _run_fetch(source, ctx)
    assert calls["mtop"] == 2
    assert "ConnectError" in str(exc.value)
    assert "10061" in str(exc.value)


def test_fetch_page_missing_cookie_is_sent_as_challenge_after_failed_retry():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html>ok</html>")
        return httpx.Response(200, json={"ret": ["FAIL_SYS_TOKEN_EMPTY::令牌为空"]})

    source = _make_source(handler)
    ctx, _logs, _sleeps, _requests = _context()
    with pytest.raises(ChallengeDetected) as exc:
        _run_fetch(source, ctx)
    assert "Cookie" in exc.value.reason


def test_probe_homepage_ok_and_challenge():
    settings = AppSettings(data_dir=".", static_dir=".", port=8000)

    def ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html><title>闲鱼</title></html>")

    src_ok = XianyuSource(settings, transport=httpx.MockTransport(ok_handler))
    res = asyncio.run(src_ok.probe("a=1; b=2"))
    assert res["ok"] is True and res["stage"] == "homepage" and res["cookie_parsed"] == 2

    def challenge_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>非法访问 为了保障您的体验</html>")

    src_bad = XianyuSource(settings, transport=httpx.MockTransport(challenge_handler))
    res_bad = asyncio.run(src_bad.probe(""))
    assert res_bad["ok"] is False and res_bad["stage"] == "challenge"
    assert "人工验证" in res_bad["message"]


def _build_data(filters=None, keyword="DDR5 5600 16G", page=1):
    settings = AppSettings(data_dir=".", static_dir=".", port=8000)
    source = XianyuSource(settings, rng=random.Random(7))
    return json.loads(source._build_search_data(keyword, page, filters))


def test_build_search_data_default_has_no_native_filters():
    data = _build_data()
    assert data["fromFilter"] is False
    assert data["sortField"] == ""
    assert data["sortValue"] == ""
    assert data["propValueStr"] == {}
    assert data["rowsPerPage"] == 30


def test_build_search_data_maps_native_sort_fields():
    asc = _build_data({"xianyu_sort": "price_asc"})
    assert asc["fromFilter"] is True
    assert asc["sortField"] == "price" and asc["sortValue"] == "asc"
    assert asc["propValueStr"] == {"searchFilter": ""}
    desc = _build_data({"xianyu_sort": "price_desc"})
    assert desc["sortField"] == "price" and desc["sortValue"] == "desc"
    reduce = _build_data({"xianyu_sort": "reduce"})
    assert reduce["sortField"] == "reduce" and reduce["sortValue"] == "desc"
    credit = _build_data({"xianyu_sort": "credit"})
    assert credit["sortField"] == "credit" and credit["sortValue"] == "credit_desc"
    modify = _build_data({"xianyu_sort": "modify"})
    assert modify["sortField"] == "modify" and modify["sortValue"] == "desc"


def test_build_search_data_maps_publish_days_price_range_and_quick_filters():
    data = _build_data(
        {
            "xianyu_sort": "publish_7",
            "min_price": 100,
            "max_price": 800.5,
            "xianyu_quick_filters": ["filterFreePostage", "filterPersonal", "filterPersonal", "bogus"],
        }
    )
    assert data["fromFilter"] is True
    assert data["sortField"] == ""
    assert data["sortValue"] == ""
    assert data["propValueStr"] == {
        "searchFilter": "publishDays:7;priceRange:100,800.5;quickFilter:filterPersonal,filterFreePostage;"
    }


def test_build_search_data_open_ended_price_range_matches_web_behavior():
    assert _build_data({"min_price": 500})["propValueStr"]["searchFilter"] == "priceRange:500,undefined;"
    assert _build_data({"max_price": 800})["propValueStr"]["searchFilter"] == "priceRange:,800;"
    quick_only = _build_data({"xianyu_quick_filters": ["filterNew", "inspectedPhone"]})
    assert quick_only["fromFilter"] is True
    assert quick_only["propValueStr"] == {"searchFilter": "quickFilter:filterNew,inspectedPhone;"}


def test_build_search_data_ignores_unknown_native_filter_values():
    data = _build_data({"xianyu_sort": "not-a-sort", "xianyu_quick_filters": ["notAFilter"], "required_keywords": ["DDR5"]})
    assert data["fromFilter"] is False
    assert data["propValueStr"] == {}
    assert data["sortField"] == ""


def test_native_filter_normalizers():
    assert normalize_xianyu_sort("price_asc") == "price_asc"
    assert normalize_xianyu_sort("bogus") == ""
    assert normalize_xianyu_sort(None) == ""
    assert normalize_xianyu_quick_filters("filterNew, filterPersonal，bogus") == ["filterPersonal", "filterNew"]
    assert normalize_xianyu_quick_filters(["filterOneKeyResell", "filterOneKeyResell"]) == ["filterOneKeyResell"]
    assert normalize_xianyu_quick_filters(123) == []


def test_fetch_page_sends_native_filters_in_request_data():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html><title>闲鱼</title></html>")
        captured.update(json.loads(request.url.params["data"]))
        return httpx.Response(200, json=_success_payload())

    source = _make_source(handler)
    ctx, _logs, _sleeps, _requests = _context(
        monitor={
            "name": "DDR5 SO 5600 16G",
            "keyword": "DDR5 5600 16G 笔记本内存",
            "max_pages": 1,
            "filters": {
                "xianyu_sort": "price_asc",
                "xianyu_quick_filters": ["filterPersonal", "filterNew"],
                "min_price": 300,
                "max_price": 500,
            },
        }
    )
    page = _run_fetch(source, ctx)
    assert len(page.items) == 2
    assert captured["fromFilter"] is True
    assert captured["sortField"] == "price" and captured["sortValue"] == "asc"
    assert captured["propValueStr"] == {
        "searchFilter": "priceRange:300,500;quickFilter:filterPersonal,filterNew;"
    }


def test_fetch_page_empty_result_list_returns_empty_page():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html><title>闲鱼</title></html>")
        return httpx.Response(
            200,
            json={
                "api": "mtop.taobao.idlemtopsearch.pc.search",
                "ret": ["SUCCESS::调用成功"],
                "data": {"resultList": [], "resultInfo": {"searchResControlFields": {"numFound": 0}}},
            },
        )

    source = _make_source(handler)
    ctx, logs, _sleeps, _requests = _context()
    page = _run_fetch(source, ctx)
    assert page.items == []
    assert page.total == 0
    assert page.has_more is False
    assert any("搜索结果为 0 条" in msg for _lvl, msg in logs)


def test_parse_detail_status_distinguishes_sold_delisted_and_online():
    def payload(status_text):
        return {"ret": ["SUCCESS::调用成功"], "data": {"itemDO": {"itemStatusStr": status_text}}}

    assert XianyuSource.parse_detail_status(payload("卖掉了")) == "sold"
    assert XianyuSource.parse_detail_status(payload("已下架")) == "delisted"
    assert XianyuSource.parse_detail_status(payload("在线")) == "online"
    with pytest.raises(SourceError):
        XianyuSource.parse_detail_status({"ret": ["SUCCESS::调用成功"], "data": {}})


def test_fetch_item_status_posts_detail_and_handles_not_found_and_challenge():
    posts: list[dict] = []
    responses = {
        "1001": {"ret": ["SUCCESS::调用成功"], "data": {"itemDO": {"itemStatusStr": "卖掉了"}}},
        "1002": {"ret": ["SUCCESS::调用成功"], "data": {"itemDO": {"itemStatusStr": "已下架"}}},
        "1003": {"ret": ["FAIL_BIZ_ITEM_DEL_NOT_FOUND::宝贝被删掉了"], "data": {}},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html><title>闲鱼</title></html>")
        assert request.method == "POST"
        assert "mtop.taobao.idle.pc.detail" in str(request.url)
        body = request.content.decode("utf-8")
        item_id = next(key for key in responses if key in body)
        posts.append({"query": dict(request.url.params), "body": body})
        return httpx.Response(200, json=responses[item_id])

    source = _make_source(handler)
    ctx, _logs, _sleeps, requests = _context(cookie="t=1; _m_h5_tk=abc_123")

    async def scenario():
        return [
            await source.fetch_item_status("1001", ctx),
            await source.fetch_item_status("1002", ctx),
            await source.fetch_item_status("1003", ctx),
        ]

    assert asyncio.run(scenario()) == ["sold", "delisted", "delisted"]
    assert len(posts) == 3
    assert posts[0]["query"]["accountSite"] == "xianyu"
    assert "1001" in posts[0]["body"]

    def challenge_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.goofish.com":
            return httpx.Response(200, text="<html><title>闲鱼</title></html>")
        return httpx.Response(
            200,
            json={"ret": ["RGV587_ERROR::SM::被挤爆啦"], "data": {"url": "https://passport.goofish.com/mini_login.htm"}},
        )

    bad_source = _make_source(challenge_handler)
    bad_ctx, _logs, _sleeps, _requests = _context(cookie="t=1; _m_h5_tk=abc_123")
    with pytest.raises(ChallengeDetected):
        asyncio.run(bad_source.fetch_item_status("1001", bad_ctx))
