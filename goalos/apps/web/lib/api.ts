const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || res.statusText);
  }
  return res.json() as Promise<T>;
}

export type Goal = {
  id: string;
  title: string;
  description: string;
  status: string;
  progress: number;
  deadline?: string | null;
  acceptance_criteria: string[];
  open_items: string[];
};

export type Approval = {
  id: string;
  goal_id: string;
  tool_name: string;
  reason: string;
  risk_level: string;
  status: string;
  arguments: Record<string, unknown>;
};

export const api = {
  health: () => request<Record<string, unknown>>("/health"),
  listGoals: () => request<Goal[]>("/api/goals"),
  createGoal: (description: string, title?: string) =>
    request<Goal>("/api/goals", {
      method: "POST",
      body: JSON.stringify({ description, title }),
    }),
  startGoal: (id: string) => request<Record<string, unknown>>(`/api/goals/${id}/start`, { method: "POST" }),
  pauseGoal: (id: string) => request<Goal>(`/api/goals/${id}/pause`, { method: "POST" }),
  resumeGoal: (id: string) => request<Record<string, unknown>>(`/api/goals/${id}/resume`, { method: "POST" }),
  listApprovals: () => request<Approval[]>("/api/approvals"),
  decideApproval: (id: string, decision: string, modified_arguments?: Record<string, unknown>) =>
    request(`/api/approvals/${id}/decide`, {
      method: "POST",
      body: JSON.stringify({ decision, modified_arguments }),
    }),
  listTools: () => request<Array<Record<string, unknown>>>("/api/tools"),
  getTrace: (goalId: string) => request<Record<string, unknown>>(`/api/goals/${goalId}/trace`),
};
