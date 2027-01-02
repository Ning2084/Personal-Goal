"""Run opt-in synthetic cases against DeepSeek and read back their Langfuse observations."""
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path

import httpx


async def main(folder):
    for key in ("REQUIRE_STACK", "AUTH_REQUIRED", "REDIS_ENABLED", "TEMPORAL_ENABLED", "MCP_ENABLED",
                "USE_PGVECTOR", "OTEL_ENABLED", "ALLOW_HEURISTIC"):
        os.environ["GOALOS_" + key] = "false"
    os.environ["GOALOS_DATABASE_URL"] = f"sqlite+aiosqlite:///{folder.as_posix()}/demo.db"
    os.environ["GOALOS_WORKSPACE_ROOT"] = str(folder / "workspaces")
    from goalos.services.api.main import app
    from goalos.db.base import init_db, engine
    from goalos.observability.quality import _pending
    from goalos.observability.trace import get_traces
    from goalos.config import settings
    assert settings.workspace_root == folder / "workspaces"
    assert settings.database_url.endswith(folder.as_posix()+"/demo.db")
    await init_db()
    lf = get_traces()._langfuse
    assert lf, "Langfuse not configured"
    traces = {}
    limited = set()
    failures = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://local/api") as c:
        async def stream(path, payload, label):
            start = time.monotonic()
            res = await c.post(path, json=payload)
            res.raise_for_status()
            frames = [json.loads(x[6:]) for x in res.text.splitlines() if x.startswith("data: ")]
            end = frames[-1]
            tid = end["trace_id"]
            assert tid == frames[0]["trace_id"]
            ops = [f["step"]["name"] for f in frames if f["type"]=="progress" and f["step"]["state"]=="running"]
            traces[tid] = (label,ops,end["type"])
            print(label,tid,round(time.monotonic()-start,2),ops,end["type"],end.get("code",""))
            return end

        async def case(kind,text,choices):
            try:
                end = await stream("/goals/stream", {"kind":kind,"description":text},kind+" intake")
                assert end["type"]=="done",end.get("code")
                goal = end["goal"]
                url = "/goals/"+goal["id"]
                msg = {"content":text}
                for n in range(10):
                    end = await stream(url+"/chat/stream",msg,kind+" turn"+str(n))
                    assert end["type"] == "done",end.get("message")
                    g = (await c.get(url)).json()
                    cfg = g["life_config"]
                    if not cfg["interrupts"]:
                        body = cfg["document"]["body"]
                        assert body == end["message"]["content"] and len(body) > 100
                        if kind=="media_reco":
                            assert len(cfg["last_reco_pipeline"]["items"]) == 3
                        if kind == "news_brief":
                            news = cfg["last_news_pipeline"]
                            print("news", {k:news[k] for k in ("raw_candidates", "article_candidates", "passed", "rounds")})
                            if news["passed"] == 0:
                                limited.add(end["trace_id"])
                        print(kind,"generated",len(body),body[:70],cfg["intake_call"]["state"])
                        if kind == "media_reco":
                            (await c.post(url+"/delivery",json={"enabled":False})).raise_for_status()
                            reply = await stream(url+"/chat/stream", {"content":"只回答第一部片名，无需修改。"}, "followup")
                            assert reply["type"] == "done" and reply["message"]["content"]
                            assert (await c.get(url)).json()["life_config"]["document"] == cfg["document"]
                            change = "把清单改成三部喜剧电影。先让我选地区，再更新。"
                            ask = await stream(url+"/chat/stream", {"content":change}, "revision")
                            assert ask["type"] == "done" and not ask["message"]["content"]
                            pending = (await c.get(url)).json()["life_config"]
                            assert pending["intake_steps"][-1]["name"] == "request_user_input"
                            assert pending["document"] == cfg["document"]
                            q = pending["interrupts"][0]
                            assert q["key"] == "region"
                            revised = await stream(url+"/chat/stream", {"content":change,
                                "confirm_question":q["question"],"confirm":"华语"}, "revise after confirmation")
                            updated = (await c.get(url)).json()
                            doc = updated["life_config"]["document"]
                            assert doc["body"] == revised["message"]["content"] and doc["version"] == 2
                            assert "科幻" not in doc["title"] and doc["title"] == updated["title"]
                            print("revision title", doc["title"])
                        return
                    assert not end["message"]["content"] and "document" not in cfg and g["status"]=="WAITING_USER"
                    q = cfg["interrupts"][0]
                    print(kind,"ask",q["key"],q["question"])
                    if not n and kind=="learn_tech":
                        bad = await stream(url+"/chat/stream",{"content":text,"confirm_question":"stale","confirm":"bad"},"invalid")
                        assert bad["code"]=="invalid"
                    msg = {"content":text,"confirm_question":q["question"],
                           "confirm":choices.get(q["key"],q["options"][0]["value"])}
                raise AssertionError("too many questions")
            except Exception as exc:
                failures.append((kind,type(exc).__name__))
                print("FAILED",kind,type(exc).__name__, str(exc)[:90])
        await asyncio.gather(
            case("learn_tech","帮我制定 Python 数据分析学习计划",{"week_count":"3周","hours":"每周4小时","level":"初学","outcome":"完成一份订单数据分析"}),
            case("media_reco","每月推荐三部适合周末看的科幻电影，不限地区和平台，不看恐怖片，直接给推荐。",{}),
            case("news_brief","每周出一份中文人工智能产业新闻简报，请先确认地区。",{"region":"中国","topics":"人工智能产业"}))
        # Synthetic transport failure after intake, isolated to this process.
        from unittest.mock import patch
        from goalos.observability import quality
        async def stall(*args, **kwargs):
            await asyncio.sleep(10)
        url = "/goals/" + (await c.get("/goals")).json()[0]["id"]
        with patch.object(quality,"CHAT_TIMEOUT",.1), patch("goalos.services.goal_chat._hold_for_required", stall):
            from goalos.db.models import GoalRow
            from goalos.db.base import SessionLocal
            async with SessionLocal() as db:
                row = await db.get(GoalRow,url.split("/")[-1])
                row.clarifying_questions = ["确认模拟场景？"]
                row.life_config = {**row.life_config, "delivery":{}, "interrupts":[
                    {"key":"region","question":"确认模拟场景？","options":[{"value":"中国"},{"value":"全球"}]}]}
                await db.commit()
            result = await stream(url+"/chat/stream",{"content":row.description},"timeout")
            assert result.get("code")=="timeout"
        result = await stream(url+"/chat/stream",{"content":row.description},"resume after timeout")
        assert result["type"]=="done"
    if _pending:
        await asyncio.gather(*list(_pending),return_exceptions=True)
    await engine.dispose()
    await asyncio.to_thread(lf.flush)
    await asyncio.sleep(5)
    for tid,(label,ops,end) in traces.items():
        rows = []
        for delay in (0,3,6):
            await asyncio.sleep(delay)
            rows = (await asyncio.to_thread(lf.api.observations.get_many,trace_id=tid,fields="core,basic,usage,model",limit=40)).data
            if len(rows)>=1+len(ops):break
        names = [r.name for r in rows]
        if label in {"timeout","invalid"} or tid in limited:
            expected = "ERROR" if label=="timeout" else "WARNING"
            if not any(r.name == "goal.chat" and r.level == expected for r in rows):
                failures.append((label,"incorrect level"))
        print("LF", label, [(r.name, r.level.value, (r.usage_details or {}).get("total")) for r in rows])
        if "document.save" in ops or label == "timeout":
            print("Trace", label, lf.get_trace_url(trace_id=tid))
        if not rows or any(not r.end_time or not r.session_id for r in rows) or any(names.count(n) < ops.count(n) for n in ops):
            failures.append((label,"missing observations"))
        if any(n in ops for n in ("learning.search","news.search")):
            for delay in (0, 2, 4):
                await asyncio.sleep(delay)
                scores = (await asyncio.to_thread(lf.api.scores.get_many,trace_id=tid)).data
                if len(scores) >= 7:
                    break
            print("scores",label,[(q.name,q.value) for q in scores])
    assert not failures,failures


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="goalos-check-") as tmp:
        asyncio.run(main(Path(tmp)))
