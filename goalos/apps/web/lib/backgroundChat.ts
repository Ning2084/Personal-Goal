import { api } from "@/lib/api";

export type ChatJob = {
  goalId: string;
  sessionId?: string;
  status: "running" | "done" | "error";
  error?: string;
};

type Listener = () => void;

const jobs = new Map<string, ChatJob>();
const listeners = new Set<Listener>();

function key(goalId: string, sessionId?: string) {
  return `${goalId}:${sessionId || ""}`;
}

function emit() {
  listeners.forEach((fn) => fn());
}

export function chatJob(goalId: string, sessionId?: string) {
  return jobs.get(key(goalId, sessionId));
}

export function subscribeChatJobs(listener: Listener) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** 请求挂在模块上，离开页面不会中断。完成后仍可从任务会话里读到回复。 */
export function runChatInBackground(goalId: string, text: string, sessionId?: string) {
  const id = key(goalId, sessionId);
  const current = jobs.get(id);
  if (current?.status === "running") return Promise.resolve();
  jobs.set(id, { goalId, sessionId, status: "running" });
  emit();
  return api
    .postChat(goalId, text, sessionId)
    .then(() => {
      jobs.set(id, { goalId, sessionId, status: "done" });
      emit();
    })
    .catch((e: unknown) => {
      jobs.set(id, { goalId, sessionId, status: "error", error: String((e as Error).message || e) });
      emit();
      throw e;
    });
}
