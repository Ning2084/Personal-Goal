/** 默认走 Next.js 同源代理（见 next.config.ts rewrites），避免跨域 Failed to fetch */
const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "";

let authToken: string | null = null;
let onUnauthorized: (() => void) | null = null;

export class ApiError extends Error {
  status: number;
  code?: string;
  questions?: string[];

  constructor(message: string, status: number, extra?: { code?: string; questions?: string[] }) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = extra?.code;
    this.questions = extra?.questions;
  }
}

export type AuthUser = {
  id: string;
  email: string;
  name: string;
  username?: string;
  daily_summary?: boolean;
  notify_email?: string;
  mail_enabled?: boolean;
  mail_configured?: boolean;
  approval_mode?: "ask" | "auto" | "full";
};

export type AuthResponse = {
  access_token: string;
  token_type: string;
  expires_in?: number;
  user: AuthUser;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (authToken) headers.Authorization = `Bearer ${authToken}`;

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      signal: init?.signal ?? AbortSignal.timeout(55000),
      headers,
      cache: "no-store",
    });
  } catch (error) {
    if ((error as Error).name === "TimeoutError") throw new ApiError("请求超时，请重试。", 0);
    throw new ApiError("无法连接后端（Failed to fetch）。请确认 API 已启动，并刷新页面后重试。", 0);
  }

  const isAuthCredentialCall =
    path === "/api/auth/login" || path === "/api/auth/register";

  if (!res.ok) {
    const text = await res.text();
    let message = text || res.statusText;
    let code: string | undefined;
    let questions: string[] | undefined;
    try {
      const j = JSON.parse(text) as { detail?: unknown };
      const d = j.detail;
      if (typeof d === "string") {
        message = d;
      } else if (d && typeof d === "object") {
        const obj = d as { message?: string; code?: string; questions?: string[] };
        message = obj.message || JSON.stringify(d);
        code = obj.code;
        questions = obj.questions;
      } else if (j.detail != null) {
        message = JSON.stringify(j.detail);
      }
    } catch {
      /* keep raw */
    }
    if (res.status === 401) {
      if (isAuthCredentialCall) {
        message = "无该用户或密码错误";
      } else {
        onUnauthorized?.();
        if (!message || message === res.statusText) {
          message = "未登录或登录已失效，请重新登录";
        }
      }
    }
    throw new ApiError(message, res.status, { code, questions });
  }
  return res.json() as Promise<T>;
}

export type LifeGoalKind = {
  kind: string;
  title_zh: string;
  summary_zh: string;
  tone: string;
  tone_prompt: string;
  memory_namespace: string;
  default_cadence: string;
  cadence_options: string[];
  required_fields: string[];
  optional_fields: string[];
  memory_keys: string[];
  deliverables: string[];
  acceptance_criteria: string[];
  mcp_tools: string[];
  sample_description: string;
};

export type Goal = {
  id: string;
  kind?: string;
  title: string;
  description: string;
  status: string;
  progress: number;
  deadline?: string | null;
  weekly_hours?: number | null;
  acceptance_criteria: string[];
  open_items: string[];
  clarifying_questions?: string[];
  background?: string | null;
  life_config?: Record<string, unknown>;
  tone?: string | null;
  memory_namespace?: string | null;
  created_at?: string;
  updated_at?: string;
};

export type Approval = {
  id: string;
  goal_id: string;
  tool_name: string;
  reason: string;
  risk_level: string;
  status: string;
  arguments: Record<string, unknown>;
  goal_title?: string | null;
  goal_kind?: string | null;
  task_title?: string | null;
  risk_summary?: string | null;
  action_summary?: string | null;
};

export type GoalTask = {
  id: string;
  goal_id: string;
  title: string;
  description?: string | null;
  status: string;
  priority: number;
  required_agent?: string | null;
  risk_level?: string;
  result_summary?: string | null;
};

export type Milestone = {
  id: string;
  goal_id: string;
  title: string;
  description?: string | null;
  order_index: number;
  status: string;
};

export type ChatMessage = {
  id: string;
  goal_id: string;
  role: string;
  content: string;
  created_at: string;
  metadata?: Record<string, unknown>;
};

export type RefineResult = {
  goal: Goal;
  reply: string;
  subtask: GoalTask | null;
  applied: Record<string, unknown>;
};

export type LifeResult = {
  id: string;
  user_id: string;
  goal_id: string;
  kind: string;
  title: string;
  summary: string;
  body: string;
  read_at?: string | null;
  created_at: string;
  is_read: boolean;
  goal_title?: string | null;
};

export const INBOX_CHANGED_EVENT = "goalos-inbox-changed";
export const GOALS_CHANGED_EVENT = "goalos-goals-changed";

export function notifyGoalsChanged() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(GOALS_CHANGED_EVENT));
  }
}

/** 收件箱增删或已读变化后，通知导航未读数立即重查。 */
export function notifyInboxChanged() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(INBOX_CHANGED_EVENT));
  }
}

export const DONE_STATUSES = new Set(["COMPLETED", "CANCELLED", "FAILED", "EXPIRED"]);

export function isActiveGoal(g: Goal) {
  return !DONE_STATUSES.has(g.status);
}

export const api = {
  setToken(token: string | null) {
    authToken = token;
  },
  onUnauthorized(handler: (() => void) | null) {
    onUnauthorized = handler;
  },
  health: () => request<Record<string, unknown>>("/health"),
  register: (email: string, password: string, name: string) =>
    request<AuthResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password, name }),
    }),
  login: (email: string, password: string) =>
    request<AuthResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  logout: () => request<{ ok: boolean; message: string }>("/api/auth/logout", { method: "POST" }),
  me: () => request<AuthUser>("/api/auth/me"),
  updateMe: (body: {
    daily_summary?: boolean;
    notify_email?: string;
    mail_enabled?: boolean;
    approval_mode?: "ask" | "auto" | "full";
    username?: string;
    email?: string;
  }) =>
    request<AuthUser>("/api/auth/me", { method: "PATCH", body: JSON.stringify(body) }),
  studyReview: (id: string, passed: boolean, note: string, week?: number) =>
    request<Goal>(`/api/goals/${id}/study-review`, {
      method: "POST",
      body: JSON.stringify({ passed, note, week }),
    }),
  studyDay: (id: string) =>
    request<Goal>(`/api/goals/${id}/study-day`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  listLifeGoalKinds: () => request<LifeGoalKind[]>("/api/life-goals/kinds"),
  activateLifeGoal: (kind: string, description?: string, title?: string) =>
    request<Goal>("/api/life-goals/activate", {
      method: "POST",
      body: JSON.stringify({ kind, description, title, auto_start: false }),
    }),
  listGoals: () => request<Goal[]>("/api/goals?compact=true"),
  getGoal: (id: string) => request<Goal>(`/api/goals/${id}`),
  createGoal: (description: string, title?: string, kind?: string, life_config?: Record<string, unknown>) =>
    request<Goal>("/api/goals", {
      method: "POST",
      body: JSON.stringify({ description, title, kind, life_config }),
    }),
  deleteGoal: async (id: string) => {
    const out = await request<{ ok: boolean }>(`/api/goals/${id}`, {
      method: "DELETE",
    });
    notifyInboxChanged();
    return out;
  },
  purgeActiveGoals: () =>
    request<{ deleted: number }>("/api/goals/purge-active", {
      method: "POST",
    }),
  purgeNonLifeGoals: () =>
    request<{ deleted: number }>("/api/goals/purge-non-life", {
      method: "POST",
    }),
  listInboxResults: () => request<LifeResult[]>("/api/inbox/results"),
  getInboxResult: (id: string) => request<LifeResult>(`/api/inbox/results/${id}`),
  markInboxRead: async (id: string) => {
    const out = await request<LifeResult>(`/api/inbox/results/${id}/read`, { method: "POST" });
    notifyInboxChanged();
    return out;
  },
  deleteInboxResult: async (id: string) => {
    const out = await request<{ ok: boolean }>(`/api/inbox/results/${id}`, { method: "DELETE" });
    notifyInboxChanged();
    return out;
  },
  batchDeleteInboxResults: async (ids: string[]) => {
    const out = await request<{ deleted: number }>("/api/inbox/results/batch-delete", {
      method: "POST",
      body: JSON.stringify({ ids }),
    });
    notifyInboxChanged();
    return out;
  },
  listGoalResults: (goalId: string) => request<LifeResult[]>(`/api/goals/${goalId}/results`),
  produceGoalResult: (goalId: string, source: "manual" | "schedule" = "manual") =>
    request<{ ok: boolean; status: string; message: string }>(`/api/goals/${goalId}/results/produce`, {
      method: "POST",
      body: JSON.stringify({ source }),
    }),
  markPlanRead: (goalId: string) =>
    request<Goal>(`/api/goals/${goalId}/plan/read`, { method: "POST" }),
  inboxUnreadCount: () => request<{ count: number }>("/api/inbox/unread-count"),
  reverseGeocode: (lat: number, lng: number) =>
    request<{ address: string; lat: number; lng: number; provider: string }>(
      `/api/geo/reverse?lat=${encodeURIComponent(lat)}&lng=${encodeURIComponent(lng)}`
    ),
  updateGoal: (
    id: string,
    payload: { title?: string; description?: string; life_config?: Record<string, unknown> }
  ) =>
    request<Goal>(`/api/goals/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  startGoal: (id: string) => request<Record<string, unknown>>(`/api/goals/${id}/start`, { method: "POST" }),
  pauseGoal: (id: string) => request<Goal>(`/api/goals/${id}/pause`, { method: "POST" }),
  resumeGoal: (id: string) => request<Record<string, unknown>>(`/api/goals/${id}/resume`, { method: "POST" }),
  answerGoal: (
    id: string,
    payload: { answers?: Record<string, string>; note?: string; weekly_hours?: number; deadline?: string }
  ) =>
    request<Goal>(`/api/goals/${id}/answer`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createProject: (title: string) =>
    request<Goal>("/api/projects", {
      method: "POST",
      body: JSON.stringify({ title }),
    }),
  addProjectSession: (goalId: string) =>
    request<Goal>(`/api/goals/${goalId}/sessions`, {
      method: "POST",
    }),
  listChat: (goalId: string) => request<ChatMessage[]>(`/api/goals/${goalId}/chat`),
  postChat: (
    goalId: string,
    content: string,
    sessionId?: string,
    marker?: string | null,
    answers?: { question: string; value: string }[],
  ) =>
    request<ChatMessage>(`/api/goals/${goalId}/chat`, {
      method: "POST",
      body: JSON.stringify({
        content,
        session_id: sessionId || undefined,
        marker: marker || undefined,
        answers: answers?.length ? answers : undefined,
      }),
    }),
  createTaskStream: (description: string, kind: string, signal: AbortSignal, life_config?: Record<string, unknown>) =>
    fetch(API_BASE + "/api/goals/stream", {
      method: "POST", signal,
      headers: { "Content-Type": "application/json", ...(authToken ? { Authorization: "Bearer " + authToken } : {}) },
      body: JSON.stringify({ description, kind, life_config }),
      cache: "no-store",
    }),
  chatStream: (
    goalId: string,
    content: string,
    sessionId?: string,
    confirm?: string,
    confirmQuestion?: string,
    marker?: string | null,
    answers?: { question: string; value: string }[],
    signal?: AbortSignal,
  ) =>
    fetch(`${API_BASE}/api/goals/${goalId}/chat/stream`, {
      method: "POST", signal,
      headers: {
        "Content-Type": "application/json",
        ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
      },
      body: JSON.stringify({
        content,
        session_id: sessionId || undefined,
        confirm: confirm || undefined,
        confirm_question: confirmQuestion || undefined,
        marker: marker || undefined,
        answers: answers?.length ? answers : undefined,
      }),
      cache: "no-store",
    }),
  clearChat: (goalId: string) =>
    request<{ ok: boolean; deleted: number }>(`/api/goals/${goalId}/chat`, { method: "DELETE" }),
  refineGoal: (
    goalId: string,
    instruction: string,
    opts?: { create_subtask?: boolean; update_description?: boolean }
  ) =>
    request<RefineResult>(`/api/goals/${goalId}/refine`, {
      method: "POST",
      body: JSON.stringify({
        instruction,
        create_subtask: opts?.create_subtask ?? true,
        update_description: opts?.update_description ?? false,
      }),
    }),
  createTask: (goalId: string, title: string, description?: string) =>
    request<GoalTask>(`/api/goals/${goalId}/tasks`, {
      method: "POST",
      body: JSON.stringify({ title, description, priority: 5, required_agent: "goal_manager" }),
    }),
  listApprovals: () => request<Approval[]>("/api/approvals"),
  decideApproval: (id: string, decision: string, modified_arguments?: Record<string, unknown>) =>
    request(`/api/approvals/${id}/decide`, {
      method: "POST",
      body: JSON.stringify({ decision, modified_arguments }),
    }),
  listTools: () => request<Array<Record<string, unknown>>>("/api/tools"),
  observe: () =>
    request<{
      langfuse: { enabled: boolean; host: string };
      quality: Array<{ group: string; label: string; key: string; detail: string; value: number | null; n: number }>;
      requests: Array<{ trace_id: string; goal: string; at: string; status: string; duration_ms?: number; first_activity_ms?: number; code?: string; ttft?: number | null; k?: number; pool?: number; stages: Array<{name: string; ms?: number}> }>;
      metrics: Array<{ group: string; label: string; available: boolean; value: string | null; detail: string }>;
      agent_runs: Array<{
        id: string;
        goal_id: string;
        goal_title: string;
        agent_name: string;
        status: string;
        steps: number;
        error?: string | null;
        at?: string | null;
      }>;
      tool_uses: Array<{
        id: string;
        goal_id: string;
        goal_title: string;
        tool_name: string;
        status: string;
        duration_ms?: number | null;
        at?: string | null;
      }>;
      series?: Array<{ name: string; source: string; points: Array<{ t: string; v: number }> }>;
      headline?: { title: string; source: string; points: Array<{ t: string; v: number }> };
      radar?: Array<{ label: string; ratio: number }>;
      bars?: Array<{ label: string; value: number }>;
    }>("/api/observe"),
  setDelivery: (goalId: string, enabled: boolean, channel?: "inbox" | "email" | "both") =>
    request<Goal>(`/api/goals/${goalId}/delivery`, {
      method: "POST",
      body: JSON.stringify({ enabled, channel }),
    }),
  getTrace: (goalId: string) => request<Record<string, unknown>>(`/api/goals/${goalId}/trace`),
  listTasks: (goalId: string) => request<GoalTask[]>(`/api/goals/${goalId}/tasks`),
  listMilestones: (goalId: string) => request<Milestone[]>(`/api/goals/${goalId}/milestones`),
};
