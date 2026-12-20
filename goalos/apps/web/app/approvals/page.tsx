"use client";

import { useEffect, useState } from "react";
import { api, Approval } from "@/lib/api";

export default function ApprovalsPage() {
  const [rows, setRows] = useState<Approval[]>([]);
  const [error, setError] = useState<string | null>(null);

  const reload = () => api.listApprovals().then(setRows).catch((e) => setError(String(e.message || e)));

  useEffect(() => {
    reload();
  }, []);

  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl text-moss">Approval Inbox</h1>
      {error && <div className="card text-amber">{error}</div>}
      <div className="grid gap-4">
        {rows.map((a) => (
          <article key={a.id} className="card space-y-3">
            <div className="flex justify-between gap-3">
              <div>
                <div className="font-medium">{a.tool_name}</div>
                <div className="text-sm text-moss/70">{a.reason}</div>
              </div>
              <span className="text-xs uppercase tracking-wide text-amber">{a.risk_level}</span>
            </div>
            <pre className="overflow-auto rounded-xl bg-ink/5 p-3 text-xs">{JSON.stringify(a.arguments, null, 2)}</pre>
            <div className="flex gap-2">
              <button
                className="rounded-full bg-moss px-3 py-1 text-white"
                onClick={() => api.decideApproval(a.id, "APPROVED").then(reload)}
              >
                Approve
              </button>
              <button
                className="rounded-full border border-moss/30 px-3 py-1"
                onClick={() =>
                  api
                    .decideApproval(a.id, "EDITED_AND_APPROVED", {
                      ...a.arguments,
                      timeout_seconds: 20,
                    })
                    .then(reload)
                }
              >
                Edit & Approve
              </button>
              <button
                className="rounded-full border border-amber/40 px-3 py-1 text-amber"
                onClick={() => api.decideApproval(a.id, "REJECTED").then(reload)}
              >
                Reject
              </button>
            </div>
          </article>
        ))}
        {!rows.length && <div className="card text-moss/70">No pending approvals.</div>}
      </div>
    </div>
  );
}
