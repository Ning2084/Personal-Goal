import type { Goal } from "@/lib/api";

export type ProjectSession = {
  id: string;
  title: string;
  created_at?: string;
};

export function isProject(goal: { life_config?: Record<string, unknown> | null }) {
  return Boolean(goal.life_config?.is_project);
}

export function sessionsOf(goal: Pick<Goal, "life_config"> | null | undefined): ProjectSession[] {
  const raw = goal?.life_config?.sessions;
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((item) => {
    if (!item || typeof item !== "object") return [];
    const row = item as { id?: unknown; title?: unknown; created_at?: unknown };
    if (typeof row.id !== "string" || !row.id) return [];
    return [
      {
        id: row.id,
        title: typeof row.title === "string" && row.title.trim() ? row.title : "新会话",
        created_at: typeof row.created_at === "string" ? row.created_at : undefined,
      },
    ];
  });
}
