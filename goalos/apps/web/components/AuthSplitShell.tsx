"use client";

import { FormEvent, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { clsx } from "clsx";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";

export const authFieldClass = "auth-field";

type Mode = "login" | "register";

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
    <div className="flex min-h-screen items-center justify-center bg-[#F7F7F8] px-4 py-16">
      <div className="w-full max-w-[420px] rounded-2xl border border-[#E6E6E8] bg-white p-8 shadow-[0_12px_40px_rgba(0,0,0,0.06)]">
        <div className="relative grid h-10 grid-cols-2 rounded-lg bg-[#F3F3F4] p-1">
          <span
            aria-hidden
            className={clsx(
                "pointer-events-none absolute bottom-1 left-1 top-1 w-[calc(50%-4px)] rounded-md bg-white shadow-[0_1px_2px_rgba(0,0,0,0.06)] transition-transform duration-200 ease-[cubic-bezier(0.16,1,0.3,1)]",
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
                  className="absolute right-1 top-1/2 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-md text-muted transition-colors hover:bg-[#F3F3F4] hover:text-ink"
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
          <Button className="h-11 w-full rounded-lg bg-[#1C1C1C] text-[15px] hover:bg-black" disabled={busy} type="submit">
            <span className="auth-trim">{submitLabel}</span>
          </Button>
        </form>
      </div>
    </div>
  );
}
