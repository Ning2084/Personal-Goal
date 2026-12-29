/** 页面轮询：兼顾实时与流畅 */

/** 前台轮询间隔（毫秒） */
export const POLL_VISIBLE_MS = 12_000;
/** 后台（切走标签）放慢 */
export const POLL_HIDDEN_MS = 45_000;

export function pollIntervalMs(): number {
  if (typeof document !== "undefined" && document.visibilityState === "hidden") {
    return POLL_HIDDEN_MS;
  }
  return POLL_VISIBLE_MS;
}

/** 在可见性变化时重置定时器 */
export function startAdaptivePoll(tick: () => void | Promise<void>): () => void {
  let timer: ReturnType<typeof setTimeout> | null = null;
  let stopped = false;

  const schedule = () => {
    if (stopped) return;
    if (timer) clearTimeout(timer);
    timer = setTimeout(async () => {
      try {
        await tick();
      } finally {
        schedule();
      }
    }, pollIntervalMs());
  };

  const onVis = () => {
    if (document.visibilityState === "visible") {
      void tick();
    }
    schedule();
  };

  void tick();
  schedule();
  document.addEventListener("visibilitychange", onVis);
  return () => {
    stopped = true;
    if (timer) clearTimeout(timer);
    document.removeEventListener("visibilitychange", onVis);
  };
}

export function sameJson(a: unknown, b: unknown): boolean {
  try {
    return JSON.stringify(a) === JSON.stringify(b);
  } catch {
    return false;
  }
}
