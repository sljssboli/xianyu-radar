from __future__ import annotations

import asyncio
import json

from app import repository
from app.ai import AIError, _chat_structured, merge_filters, parse_rule_suggestion
from app.sources.base import ListingDTO
from app.timeutil import local_now


def test_parse_rule_suggestion_sanitizes_and_dedupes():
    content = "```json\n" + json.dumps(
        {
            "summary": "  发现诚心收购帖  ",
            "exclude_keywords": ["求购", "诚心收", " 诚心收 ", "求购", "x" * 30],
            "required_keywords": ["DDR5", "ddr5"],
            "min_price": 500,
            "max_price": 100,
            "flagged_listings": [
                {"id": 2, "reason": "  求购贴  "},
                {"id": 999, "reason": "不在样本中"},
                {"id": "bad", "reason": "无效 ID"},
            ],
            "notes": "仅作参考",
        },
        ensure_ascii=False,
    ) + "\n```"
    result = parse_rule_suggestion(content, {"exclude_keywords": ["求购"], "required_keywords": []}, {1, 2})
    assert result["summary"] == "发现诚心收购帖"
    assert result["suggested_filters"]["exclude_keywords"] == ["诚心收"]
    assert result["suggested_filters"]["required_keywords"] == ["DDR5"]
    assert result["suggested_filters"]["min_price"] is None
    assert result["suggested_filters"]["max_price"] is None
    assert result["flagged_listings"] == [{"id": 2, "reason": "求购贴"}]
    assert result["notes"] == ["仅作参考"]

    long_keyword = "这是一个超过二十个字符长度限制的现有排除关键词"
    merged = merge_filters(
        {"exclude_keywords": [long_keyword], "required_keywords": [], "min_price": 50},
        {"exclude_keywords": ["求购"], "required_keywords": ["DDR5"], "min_price": None, "max_price": 800},
    )
    assert merged["exclude_keywords"] == [long_keyword, "求购"]
    assert merged["required_keywords"] == ["DDR5"]
    assert merged["min_price"] == 50
    assert merged["max_price"] == 800


def test_parse_rule_suggestion_accepts_chatty_json_with_alias_keys():
    content = (
        "分析结果如下：\n```json\n"
        + json.dumps(
            {
                "分析结果": {
                    "追加排除关键词": ["求购", "诚心收", " 诚心收 "],
                    "必含关键词": ["DDR5"],
                    "价格规则": {"最低价格": 200, "最高价格": 800},
                    "明显不相关的挂牌": [{"挂牌ID": 2, "原因": "买家求购贴"}],
                },
                "建议": {"关键词优化": "排除买家求购贴"},
            },
            ensure_ascii=False,
        )
        + "\n```\n以上为审查结果。"
    )
    result = parse_rule_suggestion(content, {"exclude_keywords": ["求购"], "required_keywords": []}, {1, 2})
    assert result["suggested_filters"]["exclude_keywords"] == ["诚心收"]
    assert result["suggested_filters"]["required_keywords"] == ["DDR5"]
    assert result["suggested_filters"]["min_price"] == 200.0
    assert result["suggested_filters"]["max_price"] == 800.0
    assert result["flagged_listings"] == [{"id": 2, "reason": "买家求购贴"}]
    assert any("关键词优化" in note for note in result["notes"])


def test_parse_rule_suggestion_error_includes_model_snippet():
    try:
        parse_rule_suggestion("### 需追加的排除关键词\n1. 求购", {}, set())
    except AIError as exc:
        assert exc.code == "ai_bad_response"
        assert "模型返回片段" in exc.message
    else:
        raise AssertionError("expected AIError")


def test_chat_structured_falls_back_when_provider_rejects_json_schema(monkeypatch):
    seen: list[object] = []

    async def fake_chat(config, messages, *, max_tokens=None, response_format=None):
        seen.append(response_format)
        if response_format and response_format.get("type") == "json_schema":
            raise AIError("response_format json_schema not supported", code="ai_bad_request", status_code=400)
        return '{"summary": "ok"}'

    monkeypatch.setattr("app.ai.chat_complete", fake_chat)
    content = asyncio.run(_chat_structured({"base_url": "http://example/v1", "model": "m"}, [{"role": "user", "content": "hi"}]))
    assert content == '{"summary": "ok"}'
    assert [fmt.get("type") if isinstance(fmt, dict) else None for fmt in seen] == ["json_schema", "json_object"]


def test_ai_settings_suggest_and_apply_rules(client, db, monkeypatch):
    settings = client.get("/api/settings").json()
    assert settings["ai"]["enabled"] is False
    assert settings["ai"]["ready"] is False
    assert settings["ai"]["api_key_set"] is False
    assert "api_key" not in settings["ai"]

    r = client.put(
        "/api/settings/ai",
        json={
            "enabled": True,
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com/v1/",
            "model": "deepseek-chat",
            "api_key": "secret-ai-key",
            "timeout_seconds": 30,
            "max_listings": 20,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()["ai"]
    assert body["enabled"] is True
    assert body["ready"] is True
    assert body["base_url"] == "https://api.deepseek.com/v1"
    assert body["api_key_set"] is True
    assert body["api_key_source"] == "settings"
    assert "secret-ai-key" not in r.text
    assert "secret-ai-key" not in client.get("/api/settings").text

    r = client.post(
        "/api/monitors",
        json={
            "name": "AI 规则测试",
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
                ListingDTO("A1", "DDR5 16G 笔记本内存 诚心收 一根", 300.0),
                ListingDTO("A2", "DDR5 16G 笔记本内存 单条 正常", 320.0),
                ListingDTO("A3", "DDR5 16G 笔记本内存 拆机单条", 310.0),
            ],
            complete=True,
            now=local_now(),
            estimated=False,
        )

    calls: list[dict] = []

    async def fake_chat(config, messages, *, max_tokens=None, response_format=None):
        calls.append(
            {
                "config": dict(config),
                "messages": messages,
                "max_tokens": max_tokens,
                "response_format": response_format,
            }
        )
        if len(calls) == 1:
            return "OK"
        with db.session() as conn:
            rows = conn.execute(
                "SELECT id, title FROM listings WHERE monitor_id = ? AND status = 'active'", (monitor_id,)
            ).fetchall()
        flagged = next({"id": int(row["id"]), "title": row["title"]} for row in rows if "诚心收" in row["title"])
        return json.dumps(
            {
                "summary": "存在求购贴与无关挂牌",
                "exclude_keywords": ["诚心收", "求购"],
                "required_keywords": [],
                "min_price": None,
                "max_price": None,
                "flagged_listings": [{"id": flagged["id"], "reason": "买家求购贴"}],
                "notes": ["排除后仅保留正常挂牌"],
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr("app.ai.chat_complete", fake_chat)

    r = client.post("/api/settings/ai/test", json={})
    assert r.status_code == 200, r.text
    test_body = r.json()
    assert test_body["ok"] is True
    assert test_body["model"] == "deepseek-chat"
    assert calls[0]["config"]["api_key"] == "secret-ai-key"
    assert calls[0]["response_format"] is None

    r = client.post(f"/api/monitors/{monitor_id}/ai-suggest")
    assert r.status_code == 200, r.text
    suggestion = r.json()
    assert calls[1]["response_format"]["type"] == "json_schema"
    assert calls[1]["response_format"]["json_schema"]["strict"] is True
    assert suggestion["model"] == "deepseek-chat"
    assert suggestion["selection_mode"] is False
    assert suggestion["analyzed_count"] == 3
    assert suggestion["active_total"] == 3
    assert suggestion["suggested_filters"]["exclude_keywords"] == ["诚心收"]
    assert suggestion["suggested_filters"]["required_keywords"] == []
    assert suggestion["preview"]["would_remove"] == 1
    assert "诚心收" in suggestion["preview"]["removed_examples"][0]["title"]
    assert len(suggestion["flagged_listings"]) == 1
    assert suggestion["flagged_listings"][0]["title"].startswith("DDR5 16G")
    assert suggestion["summary"] == "存在求购贴与无关挂牌"
    prompt = calls[1]["messages"][1]["content"]
    assert "DDR5 5600 16G 笔记本内存" in prompt
    assert "诚心收" in prompt

    with db.session() as conn:
        active_rows = conn.execute(
            "SELECT id, title FROM listings WHERE monitor_id = ? AND status = 'active'", (monitor_id,)
        ).fetchall()
    selected_id = next(int(row["id"]) for row in active_rows if "诚心收" in row["title"])

    r = client.post(f"/api/monitors/{monitor_id}/ai-suggest", json={"listing_ids": [selected_id]})
    assert r.status_code == 200, r.text
    selected_suggestion = r.json()
    assert selected_suggestion["selection_mode"] is True
    assert selected_suggestion["selected_count"] == 1
    assert selected_suggestion["analyzed_count"] == 1
    assert selected_suggestion["active_total"] == 3
    assert selected_suggestion["flagged_listings"][0]["id"] == selected_id
    selected_prompt = calls[-1]["messages"][1]["content"]
    assert "仅针对这些挂牌审查" in selected_prompt
    assert "诚心收" in selected_prompt
    assert "拆机单条" not in selected_prompt
    assert "单条 正常" not in selected_prompt

    r = client.post(f"/api/monitors/{monitor_id}/ai-suggest", json={"listing_ids": [99999999]})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "ai_no_listings"
    assert len(calls) == 3

    merged = suggestion["merged_filters"]
    r = client.patch(f"/api/monitors/{monitor_id}", json={"filters": merged})
    assert r.status_code == 200, r.text
    detail = r.json()
    assert detail["filtered_pruned"] == 1
    assert detail["counts"]["active"] == 2
    listing_res = client.get(f"/api/monitors/{monitor_id}/listings?status=active").json()
    titles = [item["title"] for item in listing_res["items"]]
    assert all("诚心收" not in title and "求购" not in title for title in titles)


def test_ai_suggest_requires_enabled_config_and_listings(client, db, monkeypatch):
    async def fail_chat(config, messages, *, max_tokens=None, response_format=None):
        raise AssertionError("未启用 AI 时不应发起模型请求")

    monkeypatch.setattr("app.ai.chat_complete", fail_chat)
    r = client.post(
        "/api/monitors",
        json={"name": "空监控", "keyword": "DDR5 5600 16G", "source": "xianyu", "run_now": False},
    )
    monitor_id = r.json()["id"]

    r = client.post(f"/api/monitors/{monitor_id}/ai-suggest")
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "ai_not_configured"

    r = client.put(
        "/api/settings/ai",
        json={"enabled": True, "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
    )
    assert r.status_code == 200, r.text
    r = client.post(f"/api/monitors/{monitor_id}/ai-suggest")
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "ai_no_listings"

    with db.session() as conn:
        monitor = repository.get_monitor(conn, monitor_id)
        repository.apply_crawl_results(
            conn,
            monitor,
            [ListingDTO("C1", "DDR5 16G 正常挂牌", 300.0)],
            complete=True,
            now=local_now(),
            estimated=False,
        )

    async def auth_error(config, messages, *, max_tokens=None, response_format=None):
        raise AIError("AI 接口鉴权失败（HTTP 401），请检查 API Key", code="ai_auth_error", status_code=400)

    monkeypatch.setattr("app.ai.chat_complete", auth_error)
    r = client.post(f"/api/monitors/{monitor_id}/ai-suggest")
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "ai_auth_error"
    assert "鉴权失败" in r.json()["detail"]["message"]
