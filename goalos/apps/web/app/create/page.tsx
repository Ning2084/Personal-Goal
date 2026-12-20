"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";

const SAMPLE = `我希望在 8 周内掌握 Agent Harness，并完成一个可以用于面试展示的 Personal Agent 项目。
每周可以投入 15 小时。使用 Python。需要包含 Sandbox、HITL、Multi-Agent、Memory 和 Langfuse。
验收：可以创建长期 Goal；Agent 能自主拆解任务；任务状态可持久化；可暂停恢复；高风险工具需人工审批；最终结果通过 Verifier 验证。`;

export default function CreatePage() {
  const [text, setText] = useState(SAMPLE);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const router = useRouter();

  async function onCreate() {
    setBusy(true);
    setError(null);
    try {
      const goal = await api.createGoal(text);
      router.push(`/goals/${goal.id}`);
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <h1 className="font-display text-3xl text-moss">Create Goal</h1>
      <textarea
        className="min-h-64 w-full rounded-2xl border border-moss/20 bg-white/80 p-4 outline-none focus:border-moss"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {error && <div className="text-amber">{error}</div>}
      <button
        disabled={busy}
        onClick={onCreate}
        className="rounded-full bg-moss px-5 py-2 text-white disabled:opacity-50"
      >
        {busy ? "Creating…" : "Parse & Create"}
      </button>
    </div>
  );
}
