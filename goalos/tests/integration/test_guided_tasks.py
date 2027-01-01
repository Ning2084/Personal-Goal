import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from goalos.config import settings
from goalos.db.base import SessionLocal, init_db
from goalos.db.models import GoalRow
from goalos.life_goals import learn_pipeline, news_pipeline
from goalos.life_goals.interrupts import prepare_items, normalize
from goalos.observability.quality import retrieval_scores
from goalos.services import mailer
from goalos.services.api.main import app
from goalos.services.life_results import produce_period_result


@pytest.fixture
async def client(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    monkeypatch.setattr(settings, "deepseek_api_key", "local-test")
    monkeypatch.setattr(settings, "smtp_user", "test-sender@example.org")
    monkeypatch.setattr(settings, "smtp_password", "local-test")
    monkeypatch.setattr(mailer, "send_notice", AsyncMock(return_value={"sent": True}))
    await init_db()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


def stub_model(monkeypatch, facts, items=None):
    from goalos.llm import deepseek
    from goalos.services import goal_chat
    model = AsyncMock()
    model.model = "fixture"
    args = {"title": "示例", "facts": facts}
    if items:
        args["items"] = items
    model.select_tool.return_value = ("call_test", "request_user_input" if items else "prepare_task", args)
    monkeypatch.setattr(deepseek, "get_deepseek_client", lambda: model)
    monkeypatch.setattr(goal_chat, "get_deepseek_client", lambda: model)
    return model


@pytest.mark.asyncio
async def test_plan_one_intake_sequential_sse_and_review(client, monkeypatch):
    model = stub_model(monkeypatch, {}, [
        {"key": "week_count", "question": "用多久？", "options": [
            {"value": "8周"}, {"value": "6周", "recommended": True}, {"value": "其他"}]},
        {"key": "level", "question": "基础如何？", "options": [{"value": "初学"}, {"value": "熟练"}]},
    ])
    response = await client.post("/api/goals", json={"kind": "learn_tech", "description": "我要练习写作"})
    assert response.status_code == 200, response.text
    goal = response.json()
    path = "/api/goals/" + goal["id"]
    assert goal["clarifying_questions"] == ["用多久？", "基础如何？"]
    assert goal["life_config"]["interrupts"][0]["options"][0]["value"] == "6周"
    await client.post(path + "/chat", json={"content": "我要练习写作"})
    async def confirm(q, v):
        response = await client.post(path + "/chat/stream", json={"content": "我要练习写作", "confirm_question": q, "confirm": v})
        return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    assert (await confirm("基础如何？", "熟练"))[-1]["type"] == "error"
    assert (await confirm("用多久？", "3周"))[-1]["type"] == "done"
    state = (await client.get(path)).json()
    assert state["clarifying_questions"] == ["基础如何？"]
    assert "document" not in state["life_config"]
    assert model.select_tool.await_count == 1
    assert not model.complete_json.called
    monkeypatch.setattr(learn_pipeline, "gather_plan_evidence", AsyncMock(return_value=""))
    model.complete_json.return_value = {"weeks": [
        {"title": f"练习{i}", "requirement": f"每天写{i}篇短文并逐句修改，记录一个可复用的开头，完成后请同伴给出反馈。", "acceptance": "提交修改稿"}
        for i in range(1, 4)]}
    events = await confirm("基础如何？", "写过短篇小说")
    assert events[-1]["type"] == "done", events
    state = (await client.get(path)).json()["life_config"]
    assert state["preferences"]["level"] == "写过短篇小说"
    assert len(state["study"]["weeks"]) == 3
    assert "第3周" in state["document"]["body"]
    assert state["delivery"]["ask"] not in state["document"]["body"]
    assert events[-1]["message"]["content"] == state["document"]["body"]
    assert state["delivery"]["stage"] == "consent"
    assert (await client.post(path + "/delivery", json={"enabled": False})).status_code == 200
    reviewed = await client.post(path + "/study-review", json={"week": 1, "passed": True})
    assert reviewed.json()["life_config"]["document"]["version"] == 2
    model.select_tool.return_value = ("revision", "prepare_task", {"facts": {"week_count": "2周"}})
    changed = await client.post(path + "/chat", json={"content": "把计划改成2周"})
    assert changed.status_code == 200, changed.text
    updated = (await client.get(path)).json()["life_config"]
    assert updated["study"]["weeks"][0]["status"] == "passed"
    assert updated["document"]["version"] == 3
    assert "第3周" not in updated["document"]["body"]
    dashboard = (await client.get("/api/observe")).json()
    assert len(dashboard["quality"]) == 11
    assert next(m for m in dashboard["quality"] if m["key"] == "ttft")["n"] >= 1
    assert any(t["trace_id"] == events[-1]["message"]["metadata"]["trace_id"] for t in dashboard["requests"])


@pytest.mark.parametrize("channel", ["email", "inbox", "both"])
@pytest.mark.asyncio
async def test_news_opt_in_and_delivery_routing(client, monkeypatch, channel):
    stub_model(monkeypatch, {"topics": "科技", "content_language": "中文", "cadence": "每周"}, [
        {"key": "region", "question": "请确认地域", "options": [{"value":"中国"}, {"value":"全球"}]}])
    monkeypatch.setattr(news_pipeline, "run_news_pipeline", AsyncMock(return_value=(
        "科技", "测试报道", {"region": "华东", "topics": "科技", "items": []})))
    response = await client.post("/api/goals", json={"kind": "news_brief", "description": "每周中文科技新闻"})
    goal = response.json()
    path = "/api/goals/" + goal["id"]
    assert goal["clarifying_questions"] == ["请确认地域"]
    resp = await client.post(path + "/chat", json={"content": "科技", "confirm": "华东", "confirm_question": "请确认地域"})
    assert "每周发送华东" not in resp.json()["content"], resp.text
    assert "测试报道" in resp.json()["content"]
    before = (await client.get(path + "/chat")).json()
    yes = await client.post(path + "/chat", json={"content": "是"})
    assert yes.status_code == 200, yes.text
    assert yes.json()["content"] == ""
    assert (await client.get(path + "/chat")).json() == before
    state = (await client.get(path)).json()["life_config"]["delivery"]
    assert state["stage"] == "channel" and state["enabled"] is None
    assert (await client.post(path + "/delivery", json={"enabled": True, "channel": "other"})).status_code == 422
    response = await client.post(path + "/delivery", json={"enabled": True, "channel": channel})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ACTIVE"
    async with SessionLocal() as session:
        row = await session.get(GoalRow, goal["id"])
        from goalos.services.cadence import PeriodWindow
        now = datetime.now(timezone.utc)
        result = await produce_period_result(session, row, row.user_id, source="schedule", window=PeriodWindow(now-timedelta(days=7), now))
        assert result
    inbox = (await client.get("/api/inbox/results")).json()
    assert any(r["goal_id"] == goal["id"] for r in inbox) == (channel != "email")
    assert mailer.send_notice.await_count == int(channel != "inbox")


def test_ranking_and_invalid_custom_values():
    scores = retrieval_scores([2, 4, 7], 8, 5)
    assert scores == {"hit": 1, "precision": .4, "recall": 2/3, "mrr": .5}
    assert retrieval_scores([], 8, 5) == {"hit": 0, "precision": 0, "mrr": 0}
    for value in ("120周", "未知", "0周"):
        with pytest.raises(ValueError):
            normalize("week_count", value, {})
    for kind in ("media_reco", "novel_reco", "dining_reco", "trip_plan", "news_brief", "learn_tech"):
        _, items = prepare_items(kind, "新任务", {}, {})
        assert not items  # No synthetic questions when the model chooses to proceed.


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["media_reco", "novel_reco", "dining_reco", "trip_plan"])
async def test_recommended_tasks_finish_with_document(client, monkeypatch, kind):
    from goalos.life_goals.interrupts import fallback_interrupts
    items = fallback_interrupts("", {}, kind)
    if kind == "trip_plan":
        items.extend([{"key": key, "question": q, "options": [{"value": date+" 12:00"},{"value":date+" 13:00"}]}
                      for key, q, date in [("depart_at","何时出发？","2028-04-01"),("return_at","何时返回？","2028-04-05")]])
    model = stub_model(monkeypatch, {}, items)
    state = (await client.post("/api/life-goals/activate", json={"kind": kind, "description": "帮我做推荐"})).json()
    path = "/api/goals/" + state["id"]
    model.complete_json.return_value = {
        "summary": "精选", "sections": [{"title": "第一组", "items": [{"name": "测试选项", "why": "与需求相符"}]}]
    }
    for _ in range(8):
        items = state["life_config"]["interrupts"]
        if not items:
            break
        data = {"content": "帮我做推荐", "confirm": items[0]["options"][0]["value"], "confirm_question": items[0]["question"]}
        reply = await client.post(path + "/chat", json=data)
        assert reply.status_code == 200, reply.text
        state = (await client.get(path)).json()
    cfg = state["life_config"]
    assert "测试选项" in cfg["document"]["body"]
    assert cfg["delivery"]["pending"] and cfg["delivery"]["enabled"] is None
    assert model.select_tool.await_count == 1
    assert model.complete_json.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("supplied", [None, 6])
async def test_rag_judgements_are_persisted_and_visible(client, monkeypatch, supplied):
    from goalos.db.models import EventRow
    from goalos.observability.quality import evaluate

    model = stub_model(monkeypatch, {})
    goal = (await client.post("/api/goals", json={"kind": "news_brief", "description": "科技新闻"})).json()
    async with SessionLocal() as session:
        event = EventRow(goal_id=goal["id"], kind="request_trace", message="goal.chat",
                         payload={"trace_id": "1" * 32, "status": "ok", "stages": []})
        session.add(event)
        await session.commit()
    model.complete_json.return_value = {"relevant": [2, 6], "relevance": .8, "faithfulness": .6, "context_accuracy": .5}
    rag = ("科技", ["候选"] * 6, 5)
    await evaluate(event.id, "1" * 32, rag + ((supplied,) if supplied else ()), "正文")
    assert json.loads(model.complete_json.await_args.args[1])["supplied"] == (supplied or 5)
    summary = (await client.get("/api/observe")).json()
    metrics = {m["key"]: m["value"] for m in summary["quality"]}
    assert metrics["recall"] == .5 and metrics["precision"] == .2
    assert metrics["mrr"] == .5 and metrics["hit"] == 1
    assert metrics["relevance"] == .8 and metrics["faithfulness"] == .6 and metrics["context_accuracy"] == .5


def test_weekend_is_not_a_subscription_and_study_title_is_concise():
    from goalos.life_goals.interrupts import prepare_items
    from goalos.life_goals.learn_pipeline import phrase_for_goal

    prefs, items = prepare_items("media_reco", "适合周末看的电影", {}, {"facts": {}, "items": [
        {"key":"cadence", "question":"刊期？", "options":[{"value":"每月"},{"value":"每季度"}]}]})
    assert "cadence" not in prefs
    assert any(row["key"] == "cadence" for row in items)
    assert phrase_for_goal("帮我制定一个学习 Python 数据分析的计划")[1] == "学Python数据分析"


def test_news_matches_ai_industry_and_uses_topic_sources():
    from goalos.life_goals.topic_filter import extra_listings_for_topics, text_matches_topics

    assert text_matches_topics("新一代大模型上线", "人工智能产业")
    assert not text_matches_topics("旅游旺季到来", "人工智能产业")
    assert extra_listings_for_topics("人工智能产业")

@pytest.mark.asyncio
async def test_tool_choice_not_triggered_by_missing_fields(client, monkeypatch):
    model = stub_model(monkeypatch, {"media_types": "电影"})
    payload = {"kind":"media_reco","description":"推荐影视"}
    resp = await client.post("/api/goals/stream", json=payload)
    frames = [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]
    assert frames[0]["type"] == "start" and frames[-1]["type"] == "done"
    goal = frames[-1]["goal"]
    assert goal["clarifying_questions"] == []
    assert goal["life_config"]["intake_call"]["name"] == "prepare_task"
    model.select_tool.return_value = ("other","request_user_input",{"facts":{},"items":[
        {"key":"platform","question":"观看平台？","options":[{"value":"影院"},{"value":"流媒体"}]}]})
    goal = (await client.post("/api/goals",json=payload)).json()
    assert goal["clarifying_questions"] == ["观看平台？"]
    assert {t["function"]["name"] for t in model.select_tool.await_args.args[2]} == {"prepare_task","request_user_input"}


@pytest.mark.asyncio
async def test_timeout_after_last_answer_then_retry(client, monkeypatch):
    import asyncio
    from goalos.observability import quality
    model = stub_model(monkeypatch, {"media_types":"电影"}, [
        {"key":"genres","question":"哪种题材？","options":[{"value":"喜剧"},{"value":"科幻"}]}])
    goal = (await client.post("/api/goals",json={"kind":"media_reco","description":"推荐影视"})).json()
    path = "/api/goals/"+goal["id"]
    async def stall(*args, **kwargs):
        await asyncio.sleep(10)
    model.complete_json.side_effect = stall
    monkeypatch.setattr(quality, "CHAT_TIMEOUT", .5)
    res = await client.post(path+"/chat/stream",json={"content":"推荐影视","confirm_question":"哪种题材？","confirm":"科幻"})
    frames = [json.loads(line[6:]) for line in res.text.splitlines() if line.startswith("data: ")]
    assert frames[-1]["type"]=="error" and frames[-1]["code"]=="timeout"
    assert any(f.get("step",{}).get("state")=="running" for f in frames)
    g = (await client.get(path)).json()
    assert not g["clarifying_questions"] and g["life_config"]["preferences"]["genres"] == "科幻"
    assert g["life_config"]["execution_error"]["trace_id"] == frames[-1]["trace_id"]
    monkeypatch.setattr(quality, "CHAT_TIMEOUT", 10)
    model.complete_json.side_effect = None
    model.complete_json.return_value = {"sections":[{"items":[{"name":"测试电影"}]}]}
    res = await client.post(path+"/chat/stream",json={"content":"重新生成"})
    assert '"type": "done"' in res.text
    assert not (await client.get(path)).json()["life_config"].get("execution_error")
    assert model.select_tool.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["wait", "tool_failure", "timeout"])
async def test_agent_tool_terminal_states(client, monkeypatch, outcome):
    from sqlalchemy import select
    from goalos.agent_kernel.loop import AgentRuntime
    from goalos.db.models import RunRow

    model = stub_model(monkeypatch, {})
    resp = await client.post("/api/goals", json={"kind": "news_brief", "description": "关注科技新闻"})
    gid = resp.json()["id"]
    model.select_tool.return_value = ("agent_call_1", "request_user_input", {"items": [
        {"key": "region", "question": "希望关注哪里？", "options": [{"value": "中国"}, {"value": "全球"}]}]})
    async with SessionLocal() as session:
        runtime = AgentRuntime(session)
        if outcome == "tool_failure":
            runtime.gateway.execute = AsyncMock(return_value={"ok": False, "error": "unavailable"})
        if outcome == "timeout":
            model.select_tool.side_effect = TimeoutError()
            with pytest.raises(TimeoutError):
                await runtime.run_goal(gid, max_steps=1)
        else:
            await runtime.run_goal(gid, max_steps=1)
    async with SessionLocal() as session:
        goal = await session.get(GoalRow, gid)
        run = (await session.execute(select(RunRow).where(RunRow.goal_id == gid))).scalar_one()
        if outcome == "wait":
            assert goal.status == run.status == "WAITING_USER"
            assert goal.life_config["interrupts"][0]["key"] == "region"
            assert run.steps[-1]["pause"]
            assert goal.life_config["intake_call"]["id"] == "agent_call_1"
            assert [t["function"]["name"] for t in model.select_tool.await_args.args[-1]] == [
                "request_user_input", "execute_step"]
        else:
            assert goal.status == run.status == "FAILED" and run.error


@pytest.mark.asyncio
async def test_news_insufficient_sources_not_success(client, monkeypatch):
    from sqlalchemy import select
    from goalos.db.models import EventRow
    stub_model(monkeypatch, {"topics": "科技", "region": "中国", "cadence": "每周"})
    monkeypatch.setattr(news_pipeline, "run_news_pipeline", AsyncMock(return_value=(
        "科技", "来源索引", {"region":"中国", "topics":"科技", "passed":0, "article_candidates":1})))
    goal = (await client.post("/api/goals", json={"kind":"news_brief", "description":"每周中文科技新闻"})).json()
    resp = await client.post(f"/api/goals/{goal['id']}/chat/stream", json={"content": "每周中文科技新闻"})
    events = [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]
    assert events[-1]["type"] == "done"
    assert any(e.get("step", {}).get("state") == "limited" for e in events)
    async with SessionLocal() as session:
        event = (await session.execute(select(EventRow).where(
            EventRow.goal_id == goal["id"], EventRow.kind == "request_trace"))).scalar_one()
        assert event.payload["status"] == "limited"
        assert event.payload["code"] == "no_verified_news"


@pytest.mark.asyncio
async def test_verify_urls_once_preserve_event_order(monkeypatch):
    from goalos.life_goals import link_verify as verify
    async def check(url, **kwargs):
        return verify.LinkCheck(url=url, ok=True)
    probe = AsyncMock(side_effect=check)
    monkeypatch.setattr(verify, "check_url", probe)
    urls = ["https://example.org/articles/2026/100009.html", "https://example.org/articles/2026/100010.html"]
    events = [verify.EventDraft(title=str(i), brief="概要", detail="正文", url=urls[i % 2]) for i in range(3)]
    result = await verify.verify_events(events, region="中国")
    assert probe.await_count == 2
    assert [e.title for e in result.passed] == ["0", "1", "2"]


@pytest.mark.asyncio
@pytest.mark.parametrize("manual", [False, True])
async def test_revision_shows_current_tool_and_preserves_manual_title(client, monkeypatch, manual):
    model = stub_model(monkeypatch, {"genres": "科幻", "cadence": "每月"})
    from goalos.life_goals import reco_pipeline
    monkeypatch.setattr(reco_pipeline, "run_reco_pipeline", AsyncMock(side_effect=[
        ("科幻", "科幻电影清单", {}), ("喜剧", "华语喜剧清单", {})]))
    goal = (await client.post("/api/goals", json={"kind":"media_reco","description":"科幻片推荐"})).json()
    path = "/api/goals/" + goal["id"]
    await client.post(path+"/chat", json={"content":"科幻片推荐"})
    await client.post(path+"/delivery", json={"enabled":False})
    if manual:
        (await client.patch(path, json={"title":"我的电影单"})).raise_for_status()
    model.select_tool.return_value = ("rev_1", "request_user_input", {
        "title":"喜剧电影推荐", "facts":{"genres":"喜剧"},
        "items":[{"key":"region", "question":"哪个地区？","options":[{"value":"华语"},{"value":"欧洲"}]}]})
    request = "改成喜剧，先确认地区"
    (await client.post(path+"/chat", json={"content":request})).raise_for_status()
    cfg = (await client.get(path)).json()["life_config"]
    assert cfg["intake_steps"][-1]["name"] == "request_user_input"
    assert cfg["document"]["version"] == 1
    (await client.post(path+"/chat", json={"content":request, "confirm_question":"哪个地区？","confirm":"华语"})).raise_for_status()
    result = (await client.get(path)).json()
    doc = result["life_config"]["document"]
    assert doc["title"] == result["title"] == ("我的电影单" if manual else "喜剧电影推荐")
    assert doc["version"] == 2 and not result["life_config"].get("pending_title")


@pytest.mark.asyncio
async def test_slow_source_does_not_drop_peer_excerpt(monkeypatch):
    root = "https://example.org/reference/"
    async def search(query, client):
        return [{"title": query, "snippet": "摘录", "url": root + query}]
    async def read(url, client):
        if url.endswith("slow"):
            raise TimeoutError()
        return "另一个页面的完整摘录"
    monkeypatch.setattr(learn_pipeline, "evidence_queries", lambda *_: ("slow", "fast"))
    monkeypatch.setattr(learn_pipeline, "_search_snippets", search)
    monkeypatch.setattr(learn_pipeline, "_page_excerpt", read)
    evidence = await learn_pipeline.gather_plan_evidence("学技术", "Python")
    assert "另一个页面的完整摘录" in evidence
    assert learn_pipeline._sources_of([root, root+"fast"], evidence) == [root+"fast"]
