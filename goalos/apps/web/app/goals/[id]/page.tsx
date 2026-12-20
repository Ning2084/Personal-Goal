"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { api, Goal } from "@/lib/api";

export default function GoalDetailPage() {
  const params = useParams<{ id: string }>();
  const [goal, setGoal] = useState<Goal | null>(null);
  const [trace, setTrace] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    if (!params.id) return;
    api.listGoals().then((goals) => setGoal(goals.find((g) => g.id === params.id) || null));
    api.getTrace(params.id).then(setTrace).catch(() => setTrace(null));
  }, [params.id]);

  if (!goal) return <div className="card">Loading goal…</div>;

  return (
    <div className="space-y-6">
      <div className="card">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="font-display text-3xl text-moss">{goal.title}</h1>
            <p className="mt-2 text-ink/70">{goal.description}</p>
          </div>
          <span className="rounded-full bg-sand px-3 py-1 text-sm">{goal.status}</span>
        </div>
        <div className="mt-4 flex gap-2">
          <button className="rounded-full bg-moss px-4 py-1.5 text-white" onClick={() => api.startGoal(goal.id)}>
            Start / Continue
          </button>
          <button className="rounded-full border border-moss/30 px-4 py-1.5" onClick={() => api.pauseGoal(goal.id)}>
            Pause
          </button>
          <button className="rounded-full border border-moss/30 px-4 py-1.5" onClick={() => api.resumeGoal(goal.id)}>
            Resume
          </button>
        </div>
      </div>

      <div className="card">
        <h2 className="font-display text-xl text-moss">Acceptance</h2>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
          {goal.acceptance_criteria.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      </div>

      <div className="card">
        <h2 className="font-display text-xl text-moss">Langfuse-style Trace</h2>
        <pre className="mt-3 max-h-96 overflow-auto rounded-xl bg-ink/5 p-3 text-xs">
          {JSON.stringify(trace, null, 2)}
        </pre>
      </div>
    </div>
  );
}
