import { api, type Goal } from "@/lib/api";

export type Step = {
  id: number; name: string; label: string; summary?: string; ms: number; duration_ms?: number;
  kind: "tool" | "generation" | "retriever" | "chain";
  state: "running" | "done" | "failed" | "cancelled" | "limited";
};
export type ChatJob = {
  goalId: string; sessionId?: string; status: "running" | "done" | "error" | "stopped";
  error?: string; partial?: string; steps: Step[]; traceId?: string; input: string;
};
type Frame = { type: string; text?: string; message?: unknown; step?: Step; trace_id?: string; goal?: Goal };
const jobs = new Map<string, ChatJob>();
const controllers = new Map<string, AbortController>();
const listeners = new Set<() => void>();

function key(goalId: string, sessionId?: string) {
  return goalId + ":" + (sessionId || "");
}
export function chatJob(goalId: string, sessionId?: string) {
  return jobs.get(key(goalId, sessionId));
}
export function stopChat(goalId: string, sessionId?: string) {
  controllers.get(key(goalId, sessionId))?.abort();
}
export function subscribeChatJobs(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
function publish(id: string, job: ChatJob) {
  jobs.set(id, job);
  listeners.forEach(fn => fn());
}

// Heartbeats renew the idle timer only. A missing terminal frame is always an error.
export async function readEvents(
  open: (signal: AbortSignal) => Promise<Response>, control: AbortController,
  onFrame: (frame: Frame) => void, limit = 170000
): Promise<Frame> {
  let expired = false;
  const expire = () => { expired = true; control.abort(); };
  const deadline = setTimeout(expire, limit);
  let idle = setTimeout(expire, 30000);
  let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;
  try {
    const response = await open(control.signal);
    if (!response.ok || !response.body) {
      const data = await response.json().catch(() => ({}));
      throw new Error(typeof data.detail === "string" ? data.detail : "服务暂时不可用，请重试。");
    }
    reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    while (true) {
      const next = await reader.read();
      if (next.done) throw new Error("连接提前结束，未收到完成确认。请刷新查看结果或重试。");
      clearTimeout(idle);
      idle = setTimeout(expire, 30000);
      buf += decoder.decode(next.value, { stream: true });
      const frames = buf.split(/\r?\n\r?\n/);
      buf = frames.pop() || "";
      for (const frame of frames) {
        const line = frame.split("\n").find(item => item.startsWith("data:"));
        if (!line) continue;
        const data = JSON.parse(line.slice(5)) as Frame;
        onFrame(data);
        if (data.type === "error") throw new Error(String(data.message || "执行失败，请重试。"));
        if (data.type === "done") return data;
      }
    }
  } catch (e) {
    if (expired) throw new Error("服务响应超时，请重试。");
    if (e instanceof TypeError) throw new Error("连接中断，请检查网络后重试。");
    if (e instanceof SyntaxError) throw new Error("收到不完整的响应，请重试。");
    throw e;
  } finally {
    clearTimeout(deadline);
    clearTimeout(idle);
    void reader?.cancel().catch(() => undefined);
  }
}

export async function createTask(description: string, kind: string, controller: AbortController,
  onSteps: (steps: Step[]) => void, config?: Record<string, unknown>) {
  const steps: Step[] = [];
  const end = await readEvents(signal => api.createTaskStream(description, kind, signal, config), controller, frame => {
    if (frame.step) { steps[frame.step.id] = frame.step; onSteps([...steps]); }
  }, 55000);
  if (!end.goal?.id) throw new Error("没有收到任务编号，请重试。");
  return end.goal;
}

export async function runChatInBackground(
  goalId: string, text: string, sessionId?: string, confirm?: string, confirmQuestion?: string,
  marker?: string | null, answers?: { question: string; value: string }[],
) {
  const id = key(goalId, sessionId);
  if (controllers.has(id)) return;
  const controller = new AbortController();
  controllers.set(id, controller);
  let job: ChatJob = { goalId, sessionId, status: "running", steps: [], input:text, partial:"" };
  publish(id, job);
  try {
    await readEvents(signal => api.chatStream(goalId,text,sessionId,confirm,confirmQuestion,marker,answers,signal), controller, f => {
      const steps = [...job.steps];
      if (f.step) steps[f.step.id] = f.step;
      job = { ...job, steps, traceId: f.trace_id || job.traceId,
        partial: f.type === "reset" ? "" : (job.partial || "") + (f.type === "delta" ? f.text || "" : "") };
      if (f.type !== "done" && f.type !== "error") publish(id, job);
    });
    publish(id, { ...job, status:"done", partial:"" });
  } catch (e) {
    const stopped = controller.signal.aborted && (e as Error).name === "AbortError";
    publish(id,{...job,status:stopped ? "stopped" : "error", partial:"",error:stopped ? undefined : (e as Error).message});
    if (!stopped) throw e;
  } finally {
    controllers.delete(id);
  }
}
