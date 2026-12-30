"use client";

import { useEffect, useId, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const USERNAME_RE = /^[A-Za-z0-9._-]{2,20}$/;
const USERNAME_HINT = "请使用 2-20 个字母、数字、句点、下划线或连字符";

function Pencil() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden>
      <path d="M9.2 3.2 12.8 6.8 5.6 14H2v-3.6L9.2 3.2Z" strokeLinejoin="round" />
      <path d="M8.1 4.3 11.7 7.9" strokeLinecap="round" />
    </svg>
  );
}

function CloseIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
      <path d="M4 4 12 12M12 4 4 12" strokeLinecap="round" />
    </svg>
  );
}

function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const titleId = useId();
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center px-4 pt-[12vh]" role="presentation" onMouseDown={onClose}>
      <div className="absolute inset-0 bg-black/45" />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="relative w-full max-w-[32rem] rounded-2xl bg-white px-6 pb-5 pt-5 shadow-[0_16px_40px_rgba(0,0,0,0.18)]"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4">
          <h2 id={titleId} className="text-[1.35rem] font-semibold tracking-tight text-ink">
            {title}
          </h2>
          <button
            type="button"
            aria-label="关闭"
            onClick={onClose}
            className="rounded-md p-1 text-[#6e6e6e] hover:bg-[#F3F3F4] hover:text-ink"
          >
            <CloseIcon />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export default function SettingsPage() {
  const { user, refreshMe } = useAuth();
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [daily, setDaily] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [editing, setEditing] = useState<"username" | "email" | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .me()
      .then((me) => {
        setUsername(me.username || "");
        setEmail(me.email || "");
        setDaily(Boolean(me.daily_summary));
        setLoaded(true);
      })
      .catch((e) => setError(String((e as Error).message || e)));
  }, []);

  function open(kind: "username" | "email") {
    setError(null);
    setDraft(kind === "username" ? username : email);
    setEditing(kind);
  }

  function closeDialog() {
    if (busy) return;
    setError(null);
    setEditing(null);
  }

  async function saveUsername() {
    const next = draft.trim().replace(/^@/, "");
    if (!USERNAME_RE.test(next)) {
      setError(USERNAME_HINT);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const me = await api.updateMe({ username: next });
      if ((me.username || "") !== next) {
        throw new Error("用户名没有保存，请重启服务后再试");
      }
      setUsername(me.username || next);
      setEditing(null);
      await refreshMe(me);
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  }

  async function saveEmail() {
    const next = draft.trim().toLowerCase();
    if (!next.includes("@") || next.startsWith("@") || next.endsWith("@")) {
      setError("请输入有效的电子邮箱地址");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const me = await api.updateMe({ email: next });
      if ((me.email || "").toLowerCase() !== next) {
        throw new Error("电子邮箱没有保存，请重启服务后再试");
      }
      setEmail(me.email || next);
      setEditing(null);
      await refreshMe(me);
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  }

  async function toggleDaily() {
    const next = !daily;
    setDaily(next);
    setError(null);
    try {
      const me = await api.updateMe({ daily_summary: next });
      setDaily(Boolean(me.daily_summary));
      await refreshMe();
    } catch (e) {
      setDaily(!next);
      setError(String((e as Error).message || e));
    }
  }

  const usernameDraft = draft.trim().replace(/^@/, "");
  const usernameReady = USERNAME_RE.test(usernameDraft) && usernameDraft !== username;
  const emailDraft = draft.trim().toLowerCase();
  const emailReady = emailDraft.includes("@") && !emailDraft.startsWith("@") && !emailDraft.endsWith("@") && emailDraft !== email;

  return (
    <div className="mx-auto w-full max-w-3xl">
      <header className="pb-8">
        <h1 className="text-[1.65rem] font-semibold tracking-tight text-ink">账户</h1>
        <p className="mt-1 text-sm text-muted">查看你的账户详情</p>
      </header>

      <h2 className="text-base font-semibold text-ink">详细信息</h2>
      <div className="mt-3 divide-y divide-line border-y border-line">
        <div className="flex items-center justify-between gap-4 py-4">
          <span className="text-sm font-medium text-ink">用户名</span>
          <button
            type="button"
            disabled={!loaded}
            onClick={() => open("username")}
            className="flex items-center gap-2 text-sm text-[#5C5C5C] hover:text-ink disabled:opacity-50"
          >
            <span>{username || (user?.email ? "未设置" : "—")}</span>
            <Pencil />
          </button>
        </div>
        <div className="flex items-center justify-between gap-4 py-4">
          <span className="text-sm font-medium text-ink">电子邮箱</span>
          <button
            type="button"
            disabled={!loaded}
            onClick={() => open("email")}
            className="flex max-w-[70%] items-center gap-2 text-sm text-[#5C5C5C] hover:text-ink disabled:opacity-50"
          >
            <span className="truncate">{email || "—"}</span>
            <Pencil />
          </button>
        </div>
        <div className="flex items-center justify-between gap-4 py-4">
          <span className="text-sm font-medium text-ink">每日小结</span>
          <button
            type="button"
            role="switch"
            aria-checked={daily}
            aria-label="每日小结"
            disabled={!loaded}
            onClick={() => void toggleDaily()}
            className={`relative h-7 w-12 rounded-full border border-line transition ${daily ? "bg-ink" : "bg-[#E7E2D6]"}`}
          >
            <span className={`absolute top-0.5 block h-5 w-5 rounded-full bg-white shadow-sm transition ${daily ? "left-6" : "left-0.5"}`} />
          </button>
        </div>
      </div>
      {error && !editing && <p className="mt-3 text-sm text-[#B9382C]">{error}</p>}

      {editing === "email" && (
        <Dialog title="编辑电子邮箱" onClose={closeDialog}>
          <form
            className="mt-5"
            onSubmit={(e) => {
              e.preventDefault();
              if (emailReady && !busy) void saveEmail();
            }}
          >
            <label className="block text-sm font-medium text-ink" htmlFor="account-email">
              电子邮箱地址
            </label>
            <input
              id="account-email"
              type="email"
              autoFocus
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              className="mt-2 h-11 w-full rounded-xl border border-[#2F6FED] bg-white px-3 text-sm text-ink !outline-none ring-2 ring-[#2F6FED]/15 focus:!outline-none focus-visible:!outline-none"
            />
            {error && <p className="mt-2 text-sm text-[#B9382C]">{error}</p>}
            <div className="mt-6 flex justify-end gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={closeDialog}
                className="h-10 rounded-full bg-[#E8E8EA] px-5 text-sm font-medium text-ink hover:bg-[#DEDEE2]"
              >
                取消
              </button>
              <button
                type="submit"
                disabled={!emailReady || busy}
                className="h-10 rounded-full bg-ink px-5 text-sm font-medium text-white hover:bg-black disabled:bg-[#C8C8CC] disabled:text-white"
              >
                {busy ? "更改中…" : "更改电子邮箱"}
              </button>
            </div>
          </form>
        </Dialog>
      )}

      {editing === "username" && (
        <Dialog title="编辑用户名" onClose={closeDialog}>
          <form
            className="mt-5"
            onSubmit={(e) => {
              e.preventDefault();
              if (usernameReady && !busy) void saveUsername();
            }}
          >
            <label className="block text-sm font-medium text-ink" htmlFor="account-username">
              用户名
            </label>
            <p className="mt-1 text-sm text-muted">{USERNAME_HINT}</p>
            <div className="mt-3 flex h-11 items-center rounded-xl border border-line bg-white px-3 focus-within:border-[#2F6FED] focus-within:ring-2 focus-within:ring-[#2F6FED]/15">
              <input
                id="account-username"
                autoFocus
                autoCapitalize="off"
                spellCheck={false}
                value={draft.replace(/^@/, "")}
                onChange={(e) => setDraft(e.target.value.replace(/^@/, ""))}
                className="h-full w-full border-0 bg-transparent text-sm text-ink !outline-none focus:!outline-none focus-visible:!outline-none"
              />
            </div>
            {error && <p className="mt-2 text-sm text-[#B9382C]">{error}</p>}
            <div className="mt-6 flex justify-end gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={closeDialog}
                className="h-10 rounded-full bg-[#E8E8EA] px-5 text-sm font-medium text-ink hover:bg-[#DEDEE2]"
              >
                取消
              </button>
              <button
                type="submit"
                disabled={!usernameReady || busy}
                className="h-10 rounded-full bg-ink px-5 text-sm font-medium text-white hover:bg-black disabled:bg-[#C8C8CC] disabled:text-white"
              >
                {busy ? "更改中…" : "更改用户名"}
              </button>
            </div>
          </form>
        </Dialog>
      )}
    </div>
  );
}
