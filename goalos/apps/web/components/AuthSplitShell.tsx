"use client";

import { FormEvent, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { clsx } from "clsx";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Logo } from "@/components/Logo";

export const authFieldClass = "auth-field";

type Mode = "login" | "register";

const points = [
  { title: "任务专属 Memory", note: "偏好跨周期保留" },
  { title: "周期结果", note: "主动汇总到收件箱" },
  { title: "高风险操作走审批", note: "日常推进可自动执行" },
];

export function AuthSplitShell({ initialMode = "login" }: { initialMode?: Mode }) {
  const { login, register } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next") || "/";

  const [mode, setMode] = useState<Mode>(initialMode);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState(false);

  function switchMode(nextMode: Mode) {
    if (nextMode === mode) return;
    setMode(nextMode);
    setError(null);
    const q = next && next !== "/" ? `?next=${encodeURIComponent(next)}` : "";
    window.history.replaceState(null, "", nextMode === "register" ? `/register${q}` : `/login${q}`);
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "login") {
        await login(email.trim(), password);
      } else {
        if (password.length < 8) {
          setError("密码至少 8 位");
          setBusy(false);
          return;
        }
        await register(email.trim(), password, name.trim() || "用户");
      }
      router.replace(next.startsWith("/") ? next : "/");
    } catch (err) {
      setError(String((err as Error).message || err));
    } finally {
      setBusy(false);
    }
  }

  const submitLabel = busy ? (mode === "login" ? "登录中…" : "注册中…") : mode === "login" ? "登录" : "注册并登录";

  return (
    <div className="grid min-h-screen w-full lg:grid-cols-2">
      <aside className="flex min-h-screen items-center justify-center border-b border-[#E2DDD2] bg-[#F4F1EA] px-8 py-14 lg:border-b-0 lg:border-r lg:px-12">
        <div className="w-full max-w-[38rem]">
          <Logo mark={44} />
          <h2 className="mt-10 text-[32px] font-semibold leading-[1.16] tracking-tight text-ink sm:text-[42px] lg:text-[48px]">
            <span className="block">你的专属</span>
            <span className="block whitespace-nowrap">Personal Agent 助手</span>
          </h2>
          <p className="mt-6 text-[18px] leading-[1.7] text-muted">长期对话、周期产出，结果进入收件箱。</p>
          <ol className="mt-10 border-t border-[#E2DDD2]">
            {points.map((item, index) => (
              <li key={item.title} className="flex items-baseline gap-6 border-b border-[#E2DDD2] py-6">
                <span className="w-10 shrink-0 font-mono text-sm tabular-nums text-[#969084]">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <p className="min-w-0 text-[17px] leading-7">
                  <span className="font-semibold text-ink">{item.title}</span>
                  <span className="text-muted"> {item.note}</span>
                </p>
              </li>
            ))}
          </ol>
          <p className="mt-10 font-mono text-xs tracking-[0.14em] text-muted">LOCAL-FIRST PERSONAL AGENT WORKSPACE</p>
        </div>
      </aside>

      <section className="flex min-h-screen items-center justify-center bg-[#EFECE4] px-8 py-14">
        <div className="w-full max-w-[540px] rounded-xl border border-[#E2DDD2] bg-[#FCFBF8] p-12 shadow-[0_1px_0_rgba(28,25,23,0.06)]">
          <div className="relative grid h-11 grid-cols-2 rounded-lg bg-[#ECE7DC] p-1">
            <span
              aria-hidden
              className={clsx(
                "pointer-events-none absolute bottom-1 left-1 top-1 w-[calc(50%-4px)] rounded-md bg-white shadow-paper transition-transform duration-200 ease-[cubic-bezier(0.16,1,0.3,1)]",
                mode === "register" ? "translate-x-full" : "translate-x-0"
              )}
            />
            {(["login", "register"] as const).map((item) => (
              <button
                key={item}
                type="button"
                aria-pressed={mode === item}
                onClick={() => switchMode(item)}
                className={clsx(
                  "relative z-10 rounded-[5px] text-sm transition-colors duration-200 ease-out",
                  mode === item ? "text-ink" : "text-muted hover:text-ink"
                )}
              >
                <span className="auth-trim">{item === "login" ? "登录" : "注册"}</span>
              </button>
            ))}
          </div>

          <h1 className="sr-only">{mode === "login" ? "登录" : "注册"}</h1>

          <form className="mt-6" onSubmit={onSubmit} autoComplete="off">
            <div
              className={clsx(
                "grid transition-[grid-template-rows,opacity] duration-200 ease-[cubic-bezier(0.16,1,0.3,1)]",
                mode === "register" ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"
              )}
              inert={mode === "register" ? undefined : true}
              aria-hidden={mode !== "register"}
            >
              <div className="overflow-hidden">
                <label className="mb-4 block text-[13px] font-medium text-ink">
                  <span className="auth-trim">昵称</span>
                  <input
                    className={`${authFieldClass} mt-2`}
                    name="nickname"
                    placeholder="请输入昵称"
                    autoComplete="off"
                    tabIndex={mode === "register" ? 0 : -1}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                </label>
              </div>
            </div>

            <label className="mb-4 block text-[13px] font-medium text-ink">
              <span className="auth-trim">邮箱</span>
              <input
                className={`${authFieldClass} mt-2`}
                type="email"
                name="email"
                autoComplete="off"
                placeholder="请输入邮箱"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </label>

            <label className="mb-6 block text-[13px] font-medium text-ink">
              <span className="auth-trim">密码</span>
              <span className="relative mt-2 block">
                <input
                  className={`${authFieldClass} pr-12`}
                  type={showPassword ? "text" : "password"}
                  name="password"
                  autoComplete="new-password"
                  placeholder="至少 8 位"
                  minLength={mode === "register" ? 8 : undefined}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
                <button
                  type="button"
                  className="absolute right-1 top-1/2 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-md text-muted transition-colors hover:bg-[#F4F1EA] hover:text-ink"
                  aria-label={showPassword ? "隐藏密码" : "显示密码"}
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword((v) => !v)}
                >
                  <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                    {showPassword ? (
                      <path d="M2.5 2.5l11 11M6.4 6.6A2 2 0 0 0 9.4 9.6M4.2 4.6C2.9 5.5 2 6.7 2 8c1.4 2.4 3.6 4 6 4 1.1 0 2.1-.3 3-.8M7.2 4.1A6.4 6.4 0 0 1 8 4c2.4 0 4.6 1.6 6 4-.4.7-.9 1.3-1.5 1.8" strokeLinecap="round" />
                    ) : (
                      <>
                        <path d="M2 8c1.4-2.4 3.6-4 6-4s4.6 1.6 6 4c-1.4 2.4-3.6 4-6 4s-4.6-1.6-6-4Z" />
                        <circle cx="8" cy="8" r="1.6" />
                      </>
                    )}
                  </svg>
                </button>
              </span>
            </label>

            {error && <p className="mb-4 text-sm text-amber">{error}</p>}
            <Button className="h-[3.25rem] w-full bg-[#1F4E3D] text-[15px] active:translate-y-px" disabled={busy} type="submit">
              <span className="auth-trim">{submitLabel}</span>
            </Button>
          </form>
        </div>
      </section>
    </div>
  );
}
