"""对话、任务清单与侧栏共用一份生成结果。"""

from datetime import datetime, timezone

from goalos.life_goals.learn_pipeline import ensure_study, format_checklist
from goalos.services.cadence import manual_search_window


def sync_document(cfg, title, body):
    old = cfg.get("document") or {}
    if old.get("body") == body and title == old.get("title"):
        return
    cfg["document"] = {
        "body": body, "title": title, "version": int(old.get("version", 0)) + 1,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def sync_study(cfg, study):
    cfg["study"] = study
    sync_document(cfg, study.get("title") or "任务清单", format_checklist(study))


async def generate_document(session, goal, client, *, revision=""):
    cfg = dict(goal.life_config or {})
    kind = goal.kind
    if kind == "learn_tech":
        if revision and cfg.get("study"):
            from goalos.life_goals.learn_pipeline import build_study_plan, merge_progress, propose_week_specs
            previous = cfg["study"]
            specs = await propose_week_specs(goal, client)
            study = merge_progress(previous, build_study_plan(goal, specs=specs))
            for i, old in enumerate(previous["weeks"][:len(specs)]):
                if old["status"] == "passed":
                    study["weeks"][i] = old
        else:
            study = await ensure_study(goal, client)
        sync_study(cfg, study)
        cfg["study_job"] = {"status": "done"}
        goal.title = study["title"]
        body = cfg["document"]["body"]
    elif kind in {"trip_plan", "dining_reco"}:
        from goalos.services.occasion import save_occasion_plan

        await save_occasion_plan(session, goal, commit=False, client=client)
        cfg = dict(goal.life_config)
        body = cfg["plan"]["body"]
    else:
        from goalos.life_goals.news_pipeline import run_news_pipeline
        from goalos.life_goals.reco_pipeline import run_reco_pipeline

        window = manual_search_window(goal)
        news = kind == "news_brief"
        generate = run_news_pipeline if news else run_reco_pipeline
        _, body, meta = await generate(goal, client, window_label=window.label_zh(), day_span=window.day_span_zh())
        cfg["last_news_pipeline" if news else "last_reco_pipeline"] = meta
        if news:
            body = f"{window.day_span_zh()} · {meta.get('region', '')} · {meta.get('topics', '')}\n\n{body}"
    if not body.strip():
        raise ValueError("没有生成有效内容，请重试")
    sync_document(cfg, goal.title, body)
    goal.life_config = cfg
    return body
