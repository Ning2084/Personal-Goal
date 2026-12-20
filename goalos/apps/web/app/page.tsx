"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, Goal } from "@/lib/api";

export default function DashboardPage() {
  const [goals, setGoals] = useState<Goal[]>([]);
  const [health, setHealth] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.listGoals(), api.health()])
      .then(([g, h]) => {
        setGoals(g);
        setHealth(h);
      })
      .catch((e) => setError(String(e.message || e)));
  }, []);

  return (
    <div className="space-y-8">
      <section>
        <h1 className="font-display text-4xl leading-tight text-ink md:text-5xl">
          Long-horizon goals,
          <br />
          <em className="text-moss">executed and verified.</em>
        </h1>
        <p className="mt-3 max-w-2xl text-moss/80">
          Create a goal, let agents plan and run, approve high-risk tools, then verify delivery.
        </p>
      </section>

      {health && (
        <div className="card grid gap-2 text-sm md:grid-cols-4">
          <div>Redis: {String(health.redis)}</div>
          <div>Sandbox: {String(health.sandbox)}</div>
          <div>Langfuse: {String(health.langfuse)}</div>
          <div>Temporal: {String(health.temporal)}</div>
        </div>
      )}

      {error && <div className="card border-amber/40 text-amber">API error: {error}</div>}

      <div className="grid gap-4 md:grid-cols-2">
        {goals.map((g) => (
          <article key={g.id} className="card">
            <div className="flex items-start justify-between gap-3">
              <h2 className="font-display text-xl text-moss">{g.title}</h2>
              <span className="rounded-full bg-sand px-2 py-0.5 text-xs">{g.status}</span>
            </div>
            <p className="mt-2 line-clamp-3 text-sm text-ink/70">{g.description}</p>
            <div className="mt-4 flex items-center justify-between text-sm">
              <span>Progress {(g.progress * 100).toFixed(0)}%</span>
              <div className="flex gap-2">
                <button
                  className="rounded-full bg-moss px-3 py-1 text-white"
                  onClick={() => api.startGoal(g.id).then(() => api.listGoals().then(setGoals))}
                >
                  Start / Continue
                </button>
                <Link className="rounded-full border border-moss/30 px-3 py-1" href={`/goals/${g.id}`}>
                  Detail
                </Link>
              </div>
            </div>
          </article>
        ))}
        {!goals.length && !error && <div className="card text-moss/70">No goals yet. Create one to begin.</div>}
      </div>
    </div>
  );
}
