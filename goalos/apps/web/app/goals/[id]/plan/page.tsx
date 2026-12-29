"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { api, type Goal } from "@/lib/api";
import { BackLink } from "@/components/BackLink";
import { Card } from "@/components/ui/card";
import { ResultBody } from "@/components/ResultBody";

export default function PlanPage() {
  const params = useParams<{ id: string }>();
  const [goal, setGoal] = useState<Goal | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!params.id) return;
    let gone = false;
    api
      .getGoal(params.id)
      .then(async (g) => {
        if (gone) return;
        setGoal(g);
        const plan = (g.life_config?.plan || {}) as { unread?: boolean; body?: string };
        if (plan.body && plan.unread !== false) {
          const next = await api.markPlanRead(params.id);
          if (!gone) setGoal(next);
        }
      })
      .catch((e) => {
        if (!gone) setError(String((e as Error).message || e));
      });
    return () => {
      gone = true;
    };
  }, [params.id]);

  if (error) return <Card>{error}</Card>;
  if (!goal) return <Card>正在打开清单…</Card>;

  const plan = (goal.life_config?.plan || {}) as { summary?: string; body?: string };
  const title = goal.kind === "dining_reco" ? "推荐清单" : "旅游清单";

  return (
    <div className="w-full">
      <div className="sticky top-16 z-10 mb-4 bg-paper/95 py-3 lg:top-0">
        <BackLink href={`/goals/${goal.id}`}>返回任务</BackLink>
      </div>
      <article className="rounded-card border border-line bg-sheet px-8 py-9 shadow-paper md:px-12 md:py-11">
        <p className="font-mono text-[11px] tabular-nums text-faint">{goal.title}</p>
        <h1 className="mt-3 text-[25px] font-semibold tracking-tight text-ink">{title}</h1>
        {plan.summary ? (
          <div className="summary-wash mt-5 px-4 py-3 text-[15px] leading-[1.85]">
            {plan.summary}
          </div>
        ) : null}
        <div className="mt-6">
          {plan.body ? <ResultBody body={plan.body} /> : <p className="text-sm text-muted">还没有生成内容。</p>}
        </div>
      </article>
    </div>
  );
}
