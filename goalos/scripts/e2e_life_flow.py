"""模拟：登录 → 激活新闻任务 → 澄清 → 对话 → 细化 → 启动 → 查看子任务。"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
DEMO_PASSWORD = os.environ.get("GOALOS_DEMO_PASSWORD", "goalos-demo")
steps: list[tuple[str, bool, str]] = []


def req(method: str, path: str, token: str | None = None, body: dict | None = None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(f"{BASE}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code}: {detail}") from e


def step(name: str, fn):
    try:
        out = fn()
        detail = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)[:240]
        steps.append((name, True, detail))
        print(f"OK  {name}: {detail}")
        return out
    except Exception as e:  # noqa: BLE001
        steps.append((name, False, str(e)[:500]))
        print(f"FAIL {name}: {e}")
        return None


def main() -> int:
    health = step("health", lambda: req("GET", "/health"))
    if not health or not health.get("deepseek_configured"):
        print("DeepSeek 未配置或 API 未就绪")
        return 1

    login = step(
        "login",
        lambda: req("POST", "/api/auth/login", body={"email": "demo@goalos.local", "password": DEMO_PASSWORD}),
    )
    if not login:
        return 1
    token = login["access_token"]

    kinds = step("list_kinds", lambda: req("GET", "/api/life-goals/kinds", token))
    if not kinds or len(kinds) != 5:
        return 1

    goal = step(
        "activate",
        lambda: req(
            "POST",
            "/api/life-goals/activate",
            token,
            {
                "kind": "news_brief",
                "title": "官方新闻周报(E2E)",
                "description": (
                    "订阅每周官方新闻简报。关注：金融、粮食安全、房价、计算机技术"
                    "（AI、具身智能、大模型）。来源：新闻联播公开摘要、新华社。要求客观严谨，可溯源。"
                ),
                "auto_start": False,
            },
        ),
    )
    if not goal:
        return 1
    gid = goal["id"]
    print(f"  goal={gid} status={goal.get('status')} questions={goal.get('clarifying_questions')}")

    if goal.get("status") == "WAITING_USER" and goal.get("clarifying_questions"):
        answers = {q: "已确认：金融/粮食安全/房价/AI；来源新华社与新闻联播" for q in goal["clarifying_questions"]}
        goal = step(
            "answer",
            lambda: req("POST", f"/api/goals/{gid}/answer", token, {"answers": answers, "note": "e2e"}),
        ) or goal

    chat = step(
        "chat",
        lambda: req(
            "POST",
            f"/api/goals/{gid}/chat",
            token,
            {"content": "请记住本周重点关注国内大模型与粮食安全官方报道。"},
        ),
    )
    if not chat or chat.get("role") != "assistant":
        return 1

    ref = step(
        "refine",
        lambda: req(
            "POST",
            f"/api/goals/{gid}/refine",
            token,
            {
                "instruction": "排除娱乐八卦；主题加上粮食安全与大模型",
                "create_subtask": True,
                "update_description": True,
            },
        ),
    )

    started = step("start", lambda: req("POST", f"/api/goals/{gid}/start", token))
    if not started:
        # 仍 WAITING_USER 则强制清空问题再开
        g2 = req("GET", f"/api/goals/{gid}", token)
        if g2.get("clarifying_questions"):
            step(
                "answer_retry",
                lambda: req(
                    "POST",
                    f"/api/goals/{gid}/answer",
                    token,
                    {"answers": {q: "确认" for q in g2["clarifying_questions"]}, "note": "retry"},
                ),
            )
            started = step("start_retry", lambda: req("POST", f"/api/goals/{gid}/start", token))

    time.sleep(12)
    after = step(
        "after_start",
        lambda: {
            "goal": req("GET", f"/api/goals/{gid}", token),
            "tasks": req("GET", f"/api/goals/{gid}/tasks", token),
            "chat": req("GET", f"/api/goals/{gid}/chat", token),
        },
    )
    if after:
        g = after["goal"]
        tasks = after["tasks"]
        print(f"  status={g.get('status')} progress={g.get('progress')} tasks={len(tasks)} chat={len(after['chat'])}")
        for t in tasks[:10]:
            print(f"  - [{t.get('status')}] {t.get('title')}")

    print("\n==== SUMMARY ====")
    fails = 0
    for name, ok, detail in steps:
        mark = "PASS" if ok else "FAIL"
        if not ok:
            fails += 1
        print(f"{mark:4} {name}: {detail[:160]}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
