import { api } from "@/lib/api";

export type ChatJob = {
  goalId: string;
  sessionId?: string;
  status: "running" | "done" | "error";
  error?: string;
  partial?: string;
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

function publish(id: string, job: ChatJob) {
  jobs.set(id, job);
  emit();
}

async function readStream(
  goalId: string,
  text: string,
  sessionId: string | undefined,
  id: string,
  confirm?: string,
  confirmQuestion?: string,
) {
  const res = await api.chatStream(goalId, text, sessionId, confirm, confirmQuestion);
  if (res.status === 404) {
    await api.postChat(goalId, confirm ? `${text}\n已确认：${confirm}` : text, sessionId);
    return;
  }
  if (!res.ok || !res.body) {
    const raw = await res.text().catch(() => "");
    throw new Error(raw || "生成失败");
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let partial = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    const frames = buf.split("\n\n");
    buf = frames.pop() || "";
    for (const frame of frames) {
      const line = frame.split("\n").find((item) => item.startsWith("data:"));
      if (!line) continue;
      const data = JSON.parse(line.slice(5).trim()) as { type?: string; text?: string; message?: string };
      if (data.type === "reset") {
        partial = "";
        publish(id, { goalId, sessionId, status: "running", partial });
      } else if (data.type === "delta" && data.text) {
        partial += data.text;
        publish(id, { goalId, sessionId, status: "running", partial });
      } else if (data.type === "error") {
        throw new Error(data.message || "生成失败");
      }
    }
  }
}

/** 请求挂在模块上，离开页面不会中断。回复按片段推到页面，不等整段结束。 */
export function runChatInBackground(
  goalId: string,
  text: string,
  sessionId?: string,
  confirm?: string,
  confirmQuestion?: string,
) {
  const id = key(goalId, sessionId);
  const current = jobs.get(id);
  if (current?.status === "running") return Promise.resolve();
  publish(id, { goalId, sessionId, status: "running", partial: "" });
  return readStream(goalId, text, sessionId, id, confirm, confirmQuestion)
    .then(() => {
      publish(id, { goalId, sessionId, status: "done" });
    })
    .catch((e: unknown) => {
      publish(id, { goalId, sessionId, status: "error", error: String((e as Error).message || e) });
      throw e;
    });
}
