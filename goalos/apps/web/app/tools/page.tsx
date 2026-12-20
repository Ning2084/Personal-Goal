"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

export default function ToolsPage() {
  const [tools, setTools] = useState<Array<Record<string, unknown>>>([]);

  useEffect(() => {
    api.listTools().then(setTools).catch(() => setTools([]));
  }, []);

  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl text-moss">Tool Policies</h1>
      <div className="grid gap-3 md:grid-cols-2">
        {tools.map((t) => (
          <div key={String(t.name)} className="card">
            <div className="flex justify-between">
              <div className="font-medium">{String(t.name)}</div>
              <span className="text-xs uppercase text-amber">{String(t.risk_level)}</span>
            </div>
            <p className="mt-2 text-sm text-ink/70">{String(t.description)}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
