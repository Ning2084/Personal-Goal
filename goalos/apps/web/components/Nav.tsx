"use client";

import { useEffect, useState, type ReactNode } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { clsx } from "clsx";
import { useAuth } from "@/lib/auth";
import { api, GOALS_CHANGED_EVENT, INBOX_CHANGED_EVENT, type Goal } from "@/lib/api";
import { longGoalTitle } from "@/lib/formatContent";
import { isProject, sessionsOf } from "@/lib/project";
import { zhText } from "@/lib/zh";
import { DeleteConfirm } from "@/components/DeleteConfirm";

function loginHref(next: string) {
  return `/login?next=${encodeURIComponent(next || "/")}`;
}

export function Nav() {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const router = useRouter();
  const { user: accountUser, ready, logout } = useAuth();
  // The auth effect may finish before this Suspense boundary hydrates.
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const user = mounted && ready ? accountUser : null;
  const hide = pathname === "/login" || pathname === "/register";
  const [unread, setUnread] = useState(0);
  const [goals, setGoals] = useState<Goal[]>([]);
  const [menu, setMenu] = useState(false);
  const [rowMenu, setRowMenu] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Goal | null>(null);
  const [renameId, setRenameId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [pins, setPins] = useState<string[]>([]);
  const [creating, setCreating] = useState(false);
  const [projectName, setProjectName] = useState("");
  const [projectBusy, setProjectBusy] = useState(false);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [openFolders, setOpenFolders] = useState<string[]>([]);

  useEffect(() => {
    if (!ready || !user || hide) {
      setUnread(0);
      setGoals([]);
      return;
    }
    const loadUnread = () => {
      api
        .inboxUnreadCount()
        .then((r) => setUnread(r.count || 0))
        .catch(() => setUnread(0));
    };
    const loadGoals = () => {
      api
        .listGoals()
        .then(setGoals)
        .catch(() => setGoals([]));
    };
    loadUnread();
    loadGoals();
    const t = setInterval(() => {
      if (document.hidden) return;
      loadUnread();
      loadGoals();
    }, 20000);
    window.addEventListener(INBOX_CHANGED_EVENT, loadUnread);
    window.addEventListener(GOALS_CHANGED_EVENT, loadGoals);
    return () => {
      clearInterval(t);
      window.removeEventListener(INBOX_CHANGED_EVENT, loadUnread);
      window.removeEventListener(GOALS_CHANGED_EVENT, loadGoals);
    };
  }, [ready, user, hide]);

  useEffect(() => {
    try {
      const raw = JSON.parse(localStorage.getItem("goalos_pins") || "[]");
      setPins(Array.isArray(raw) ? raw.filter((id) => typeof id === "string") : []);
    } catch {
      setPins([]);
    }
  }, []);

  if (hide) return null;

  function go(href: string) {
    if (!user) {
      router.push(loginHref(href));
      return;
    }
    router.push(href);
  }

  function byPin(a: Goal, b: Goal) {
    const pin = Number(pins.includes(b.id)) - Number(pins.includes(a.id));
    if (pin) return pin;
    return String(b.updated_at || "").localeCompare(String(a.updated_at || ""));
  }
  const projects = goals.filter(isProject).sort(byPin);
  const recent = goals.filter((g) => !isProject(g)).sort(byPin).slice(0, 8);
  const handle = user?.username?.replace(/^@/, "").trim() || "";
  const account = handle || (user ? zhText(user.name) || user.email : "");
  const initial = (handle || account).replace(/^@/, "").trim().slice(0, 1) || "用";

  async function rename(id: string) {
    const title = renameValue.trim();
    if (!title) return;
    const next = await api.updateGoal(id, { title });
    setGoals((rows) => rows.map((g) => (g.id === id ? { ...g, ...next } : g)));
    setRenameId(null);
  }

  function togglePin(id: string) {
    setPins((prev) => {
      const next = prev.includes(id) ? prev.filter((item) => item !== id) : [id, ...prev];
      localStorage.setItem("goalos_pins", JSON.stringify(next));
      return next;
    });
  }

  async function createProject() {
    const title = projectName.trim();
    if (!title || projectBusy) return;
    if (!user) {
      router.push(loginHref("/"));
      return;
    }
    setProjectBusy(true);
    setProjectError(null);
    try {
      const goal = await api.createProject(title);
      setGoals((rows) => [goal, ...rows.filter((item) => item.id !== goal.id)]);
      setOpenFolders((ids) => (ids.includes(goal.id) ? ids : [...ids, goal.id]));
      setCreating(false);
      setProjectName("");
      const session = sessionsOf(goal)[0];
      router.push(session ? `/goals/${goal.id}?session=${session.id}` : `/goals/${goal.id}`);
    } catch (e) {
      setProjectError(String((e as Error).message || e));
    } finally {
      setProjectBusy(false);
    }
  }

  async function addSession(goal: Goal) {
    const next = await api.addProjectSession(goal.id);
    setGoals((rows) => rows.map((item) => (item.id === goal.id ? { ...item, ...next } : item)));
    setOpenFolders((ids) => (ids.includes(goal.id) ? ids : [...ids, goal.id]));
    setRowMenu(null);
    const session = sessionsOf(next).at(-1);
    if (session) router.push(`/goals/${goal.id}?session=${session.id}`);
  }

  async function remove(goal: Goal) {
    await api.deleteGoal(goal.id);
    setGoals((rows) => rows.filter((g) => g.id !== goal.id));
    setPendingDelete(null);
    setRowMenu(null);
    if (pathname === `/goals/${goal.id}`) router.replace("/");
  }

  const itemClass = (on: boolean) =>
    clsx(
      "flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-sm",
      on ? "bg-white text-ink shadow-[0_1px_2px_rgba(0,0,0,0.04)]" : "text-[#5C5C5C] hover:bg-white/70 hover:text-ink"
    );

  return (
    <>
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[15.25rem] flex-col bg-[#F3F3F4] lg:flex">
        <div className="flex flex-1 flex-col gap-0.5 overflow-y-auto px-3 pb-3 pt-4">
          <div className="flex flex-col gap-0.5">
            <RailButton label="新对话" on={pathname === "/"} onClick={() => go("/")}>
              <NavIcon name="chat" />
            </RailButton>
            <RailButton label="收件箱" on={pathname.startsWith("/inbox")} onClick={() => go("/inbox")} count={user ? unread : 0}>
              <NavIcon name="inbox" />
            </RailButton>
            <RailButton label="观测" on={pathname.startsWith("/observe")} onClick={() => go("/observe")}>
              <NavIcon name="pulse" />
            </RailButton>
            <div className="group mt-4 flex items-center gap-2 px-2.5 py-1 text-xs text-[#6E6E6E]">
              <NavIcon name="folder" />
              <span className="min-w-0 flex-1">项目</span>
              <button
                type="button"
                aria-label="创建项目"
                title="创建项目"
                className="hidden h-5 w-5 items-center justify-center rounded-md text-[#5C5C5C] hover:bg-white hover:text-ink group-hover:flex"
                onClick={() => {
                  if (!user) {
                    router.push(loginHref("/"));
                    return;
                  }
                  setProjectError(null);
                  setCreating(true);
                }}
              >
                <NavIcon name="plus" />
              </button>
            </div>
            {user
              ? projects.map((g) => {
                  const sessions = sessionsOf(g);
                  const open = openFolders.includes(g.id);
                  const activeSession = searchParams.get("session");
                  return (
                    <div key={g.id} className="relative">
                      {renameId === g.id ? (
                        <form
                          className="flex items-center gap-1 px-1 py-1"
                          onSubmit={(e) => {
                            e.preventDefault();
                            void rename(g.id);
                          }}
                        >
                          <input
                            className="min-w-0 flex-1 rounded-md border border-[#E6E6E8] bg-white px-2 py-1 text-sm text-ink !outline-none"
                            value={renameValue}
                            autoFocus
                            onChange={(e) => setRenameValue(e.target.value)}
                            onBlur={() => void rename(g.id)}
                          />
                        </form>
                      ) : (
                        <div className="group flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-sm text-[#5C5C5C] hover:bg-[#E7E7E9] hover:text-ink">
                          <button
                            type="button"
                            className="flex min-w-0 flex-1 items-center gap-2 text-left"
                            onClick={() => {
                              setOpenFolders((ids) => (ids.includes(g.id) ? ids.filter((id) => id !== g.id) : [...ids, g.id]));
                              const session = sessions.find((item) => item.id === activeSession) || sessions[0];
                              if (session) go(`/goals/${g.id}?session=${session.id}`);
                            }}
                          >
                            <NavIcon name="folder" />
                            <span className="truncate">{longGoalTitle(g)}</span>
                          </button>
                          {pins.includes(g.id) ? (
                            <span className="shrink-0 text-ink" aria-hidden>
                              <NavIcon name="pin" />
                            </span>
                          ) : null}
                          <button
                            type="button"
                            className="hidden shrink-0 rounded-md p-1 text-[#6E6E6E] hover:bg-[#F3F3F4] hover:text-ink group-hover:block"
                            aria-label="项目操作"
                            onClick={() => setRowMenu((id) => (id === g.id ? null : g.id))}
                          >
                            <NavIcon name="more" />
                          </button>
                        </div>
                      )}
                      {open &&
                        sessions.map((session) => (
                          <button
                            key={session.id}
                            type="button"
                            className={clsx(
                              "flex w-full items-center truncate rounded-lg py-2 pl-9 pr-2.5 text-left text-sm",
                              pathname === `/goals/${g.id}` && activeSession === session.id
                                ? "bg-[#E7E7E9] text-ink"
                                : "text-[#5C5C5C] hover:bg-[#E7E7E9] hover:text-ink"
                            )}
                            onClick={() => go(`/goals/${g.id}?session=${session.id}`)}
                          >
                            {session.title}
                          </button>
                        ))}
                      {rowMenu === g.id && renameId !== g.id && (
                        <div className="absolute right-0 top-9 z-40 w-36 rounded-xl border border-[#EEE] bg-white py-1 shadow-[0_8px_24px_rgba(0,0,0,0.08)]">
                          <button
                            type="button"
                            className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-ink hover:bg-[#F3F3F4]"
                            onClick={() => {
                              togglePin(g.id);
                              setRowMenu(null);
                            }}
                          >
                            <NavIcon name={pins.includes(g.id) ? "unpin" : "pin"} />
                            {pins.includes(g.id) ? "取消置顶" : "置顶"}
                          </button>
                          <button
                            type="button"
                            className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-ink hover:bg-[#F3F3F4]"
                            onClick={() => void addSession(g)}
                          >
                            <NavIcon name="plus" />
                            添加会话
                          </button>
                          <button
                            type="button"
                            className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-ink hover:bg-[#F7F7F8]"
                            onClick={() => {
                              setRenameId(g.id);
                              setRenameValue(g.title);
                              setRowMenu(null);
                            }}
                          >
                            <NavIcon name="edit" />
                            重命名
                          </button>
                          <button
                            type="button"
                            className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-[#E5484D] hover:bg-[#FFF5F5]"
                            onClick={() => {
                              setPendingDelete(g);
                              setRowMenu(null);
                            }}
                          >
                            <NavIcon name="trash" />
                            删除项目
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })
              : null}
            <div className="mt-3 flex items-center gap-2 px-2.5 py-1 text-xs text-[#6E6E6E]">
              <NavIcon name="clock" />
              最近
            </div>
          </div>
          <div className="mt-3">
            {user
              ? recent.map((g) => (
                  <div key={g.id} className="relative pl-4">
                    {renameId === g.id ? (
                      <form
                        className="flex items-center gap-1 px-1 py-1"
                        onSubmit={(e) => {
                          e.preventDefault();
                          void rename(g.id);
                        }}
                      >
                        <input
                          className="min-w-0 flex-1 rounded-md border border-[#E6E6E8] bg-white px-2 py-1 text-sm text-ink outline-none"
                          value={renameValue}
                          autoFocus
                          onChange={(e) => setRenameValue(e.target.value)}
                          onBlur={() => void rename(g.id)}
                        />
                      </form>
                    ) : (
                      <div className={clsx(itemClass(pathname === `/goals/${g.id}`), "group pr-1")}>
                        <button type="button" className="min-w-0 flex-1 truncate text-left" onClick={() => go(`/goals/${g.id}`)}>
                          {longGoalTitle(g)}
                        </button>
                        {pins.includes(g.id) ? (
                          <span className="shrink-0 text-ink" aria-hidden>
                            <NavIcon name="pin" />
                          </span>
                        ) : null}
                        <button
                          type="button"
                          className="hidden shrink-0 rounded-md p-1 text-[#6E6E6E] hover:bg-[#F3F3F4] hover:text-ink group-hover:block"
                          aria-label="任务操作"
                          onClick={() => setRowMenu((id) => (id === g.id ? null : g.id))}
                        >
                          <NavIcon name="more" />
                        </button>
                      </div>
                    )}
                    {rowMenu === g.id && renameId !== g.id && (
                      <div className="absolute right-0 top-9 z-40 w-36 rounded-xl border border-[#EEE] bg-white py-1 shadow-[0_8px_24px_rgba(0,0,0,0.08)]">
                        <button
                          type="button"
                          className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-ink hover:bg-[#F3F3F4]"
                          onClick={() => {
                            togglePin(g.id);
                            setRowMenu(null);
                          }}
                        >
                          <NavIcon name={pins.includes(g.id) ? "unpin" : "pin"} />
                          {pins.includes(g.id) ? "取消置顶" : "置顶"}
                        </button>
                        <button
                          type="button"
                          className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-ink hover:bg-[#F7F7F8]"
                          onClick={() => {
                            setRenameId(g.id);
                            setRenameValue(g.title);
                            setRowMenu(null);
                          }}
                        >
                          <NavIcon name="edit" />
                          重命名
                        </button>
                        <button
                          type="button"
                          className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-[#E5484D] hover:bg-[#FFF5F5]"
                          onClick={() => {
                            setPendingDelete(g);
                            setRowMenu(null);
                          }}
                        >
                          <NavIcon name="trash" />
                          删除
                        </button>
                      </div>
                    )}
                  </div>
                ))
              : null}
          </div>
        </div>
        <div className="relative px-3 py-3">
          {user && menu && (
            <div className="absolute bottom-full right-3 z-40 mb-2 w-40 overflow-hidden rounded-xl border border-[#EEE] bg-white py-1 shadow-[0_8px_28px_rgba(0,0,0,0.1)]">
              <button
                type="button"
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-ink hover:bg-[#F7F7F8]"
                onClick={() => {
                  setMenu(false);
                  go("/settings");
                }}
              >
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                  <circle cx="8" cy="5.5" r="2" />
                  <path d="M3.5 13.2c.6-2 2.3-3 4.5-3s3.9 1 4.5 3" strokeLinecap="round" />
                </svg>
                用户资料
              </button>
              <div className="mx-2 my-1 h-px bg-[#EEE]" />
              <button
                type="button"
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-[#E5484D] hover:bg-[#FFF5F5]"
                onClick={() => {
                  setMenu(false);
                  void logout().then(() => router.replace("/"));
                }}
              >
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                  <path d="M6.5 3.5H3.8v9h2.7" strokeLinecap="round" />
                  <path d="M7 8h6.2M10.8 5.6 13.2 8l-2.4 2.4" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                退出登录
              </button>
            </div>
          )}
          {user ? (
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-white text-xs text-ink">
                {initial.toUpperCase()}
              </span>
              <span className="min-w-0 flex-1 truncate text-sm text-ink">{account}</span>
              <button
                type="button"
                className="rounded-md p-1.5 text-[#5C5C5C] hover:bg-white hover:text-ink"
                aria-label="设置"
                aria-expanded={menu}
                onClick={() => setMenu((v) => !v)}
              >
                <NavIcon name="gear" />
              </button>
            </div>
          ) : (
            <button
              type="button"
              className="w-full rounded-lg bg-[#1C1C1C] px-3 py-2 text-sm text-white"
              onClick={() => router.push(loginHref(pathname || "/"))}
            >
              登录
            </button>
          )}
        </div>
      </aside>
      <header className="sticky top-0 z-20 border-b border-[#E6E6E8] bg-[#F3F3F4] lg:hidden">
        <div className="flex items-center justify-between px-4 py-3">
          <div className="flex gap-1">
            <IconButton label="新对话" on={pathname === "/"} onClick={() => go("/")}>
              <NavIcon name="chat" />
            </IconButton>
            <IconButton label="收件箱" on={pathname.startsWith("/inbox")} onClick={() => go("/inbox")}>
              <NavIcon name="inbox" />
            </IconButton>
            <IconButton label="观测" on={pathname.startsWith("/observe")} onClick={() => go("/observe")}>
              <NavIcon name="pulse" />
            </IconButton>
          </div>
          {user ? (
            <button type="button" className="text-sm text-[#E5484D]" onClick={() => void logout().then(() => router.replace("/"))}>
              退出登录
            </button>
          ) : (
            <button type="button" className="rounded-lg bg-[#1C1C1C] px-3 py-1.5 text-sm text-white" onClick={() => router.push(loginHref("/"))}>
              登录
            </button>
          )}
        </div>
      </header>
      {creating && (
        <div className="fixed inset-0 z-50 flex items-start justify-center px-4 pt-[14vh]" role="presentation" onMouseDown={() => !projectBusy && setCreating(false)}>
          <div className="absolute inset-0 bg-black/45" />
          <form
            role="dialog"
            aria-modal="true"
            aria-labelledby="create-project-title"
            className="relative w-full max-w-[32rem] rounded-2xl bg-white px-6 pb-5 pt-5 shadow-[0_16px_40px_rgba(0,0,0,0.18)]"
            onMouseDown={(e) => e.stopPropagation()}
            onSubmit={(e) => {
              e.preventDefault();
              void createProject();
            }}
          >
            <div className="flex items-start justify-between gap-4">
              <h2 id="create-project-title" className="text-[1.35rem] font-semibold tracking-tight text-ink">
                创建项目
              </h2>
              <button
                type="button"
                aria-label="关闭"
                className="rounded-md p-1 text-[#6e6e6e] hover:bg-[#F3F3F4] hover:text-ink"
                onClick={() => setCreating(false)}
              >
                <NavIcon name="close" />
              </button>
            </div>
            <label className="mt-5 block text-sm font-medium text-ink" htmlFor="project-name">
              项目名称
            </label>
            <div className="mt-2 flex h-11 items-center rounded-xl border border-line bg-white px-3 focus-within:border-[#2F6FED] focus-within:ring-2 focus-within:ring-[#2F6FED]/15">
              <span className="text-[#6e6e6e]">
                <NavIcon name="folder" />
              </span>
              <input
                id="project-name"
                autoFocus
                value={projectName}
                onChange={(e) => setProjectName(e.target.value)}
                className="ml-2 h-full w-full border-0 bg-transparent text-sm text-ink !outline-none"
              />
            </div>
            {projectError && <p className="mt-2 text-sm text-[#B9382C]">{projectError}</p>}
            <div className="mt-6 flex justify-end">
              <button
                type="submit"
                disabled={!projectName.trim() || projectBusy}
                className="h-10 rounded-full bg-ink px-5 text-sm font-medium text-white hover:bg-black disabled:bg-[#C8C8CC]"
              >
                {projectBusy ? "创建中…" : "创建项目"}
              </button>
            </div>
          </form>
        </div>
      )}
      {pendingDelete && (
        <DeleteConfirm
          title={isProject(pendingDelete) ? "删除这个项目？" : "删除这条任务？"}
          body={
            isProject(pendingDelete)
              ? "这将删除项目文件夹，以及里面的会话、对话和已经生成的内容。"
              : "这将删除这条任务里的对话、回复，以及已经生成的内容。"
          }
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => void remove(pendingDelete)}
        />
      )}
    </>
  );
}

function IconButton({
  label,
  on,
  onClick,
  children,
}: {
  label: string;
  on: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      className={clsx(
        "relative flex h-9 w-9 items-center justify-center rounded-lg",
        on ? "bg-white text-ink shadow-[0_1px_2px_rgba(0,0,0,0.04)]" : "text-[#5C5C5C] hover:bg-white/80 hover:text-ink"
      )}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

function NavIcon({ name }: { name: "chat" | "inbox" | "pulse" | "folder" | "clock" | "more" | "edit" | "trash" | "gear" | "pin" | "unpin" | "plus" | "close" }) {
  const common = {
    width: 16,
    height: 16,
    viewBox: "0 0 16 16",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.5,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true,
  };
  if (name === "chat") {
    return (
      <svg {...common}>
        <path d="M3 4.5h10v6.2H6.2L3 12.8V4.5Z" />
      </svg>
    );
  }
  if (name === "inbox") {
    return (
      <svg {...common}>
        <path d="M2.5 8.5 4.2 3.5h7.6l1.7 5" />
        <path d="M2.5 8.5h3l1 1.8h3l1-1.8h3V12.5H2.5V8.5Z" />
      </svg>
    );
  }
  if (name === "pulse") {
    return (
      <svg {...common}>
        <path d="M2 10.5 5.2 7l2.2 2.2L14 3.5" />
        <path d="M2 13.2h12" />
      </svg>
    );
  }
  if (name === "folder") {
    return (
      <svg {...common}>
        <path d="M2.5 4.5h4l1.2 1.4H13.5v6.6H2.5V4.5Z" />
      </svg>
    );
  }
  if (name === "plus") {
    return (
      <svg {...common}>
        <path d="M8 3.5v9M3.5 8h9" />
      </svg>
    );
  }
  if (name === "close") {
    return (
      <svg {...common}>
        <path d="M4 4 12 12M12 4 4 12" />
      </svg>
    );
  }
  if (name === "clock") {
    return (
      <svg {...common}>
        <circle cx="8" cy="8" r="5.2" />
        <path d="M8 5.2V8l2 1.4" />
      </svg>
    );
  }
  if (name === "more") {
    return (
      <svg {...common}>
        <circle cx="3.5" cy="8" r="0.8" fill="currentColor" stroke="none" />
        <circle cx="8" cy="8" r="0.8" fill="currentColor" stroke="none" />
        <circle cx="12.5" cy="8" r="0.8" fill="currentColor" stroke="none" />
      </svg>
    );
  }
  if (name === "edit") {
    return (
      <svg {...common}>
        <path d="M9.2 3.2 12.8 6.8 6 13.5H2.5V10L9.2 3.2Z" />
      </svg>
    );
  }
  if (name === "pin") {
    return (
      <svg {...common}>
        <path d="M6 2.5h4l-.4 3.2 2.2 2.1H4.2l2.2-2.1L6 2.5Z" />
        <path d="M8 7.8V13.5" />
      </svg>
    );
  }
  if (name === "unpin") {
    return (
      <svg {...common}>
        <path d="M6.3 3.2h3.4l-.35 2.4 1.7 1.6H4.95l1.7-1.6-.35-2.4Z" />
        <path d="M8 7.2v4.6" />
        <path d="M3.4 3.6 12.6 12.6" />
      </svg>
    );
  }
  if (name === "trash") {
    return (
      <svg {...common}>
        <path d="M3.5 4.5h9M6.2 4.4V3.2h3.6v1.2M4.5 4.5l.5 8.2h6l.5-8.2" />
      </svg>
    );
  }
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
      <path
        strokeLinejoin="round"
        d="M12 15.2a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4Z"
      />
      <path
        strokeLinejoin="round"
        d="M19.4 13.1a7.7 7.7 0 0 0 .05-2.2l1.9-1.1-1.9-3.3-2.1.7a7.8 7.8 0 0 0-1.9-1.1L15.1 3.5h-3.8l-.35 2.6a7.8 7.8 0 0 0-1.9 1.1l-2.1-.7-1.9 3.3 1.9 1.1a7.7 7.7 0 0 0 .05 2.2l-1.9 1.1 1.9 3.3 2.1-.7c.58.46 1.22.83 1.9 1.1l.35 2.6h3.8l.35-2.6a7.8 7.8 0 0 0 1.9-1.1l2.1.7 1.9-3.3-1.9-1.1Z"
      />
    </svg>
  );
}

function RailButton({
  label,
  on,
  onClick,
  count = 0,
  children,
}: {
  label: string;
  on: boolean;
  onClick: () => void;
  count?: number;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      className={clsx(
        "flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-sm",
        on ? "bg-white text-ink shadow-[0_1px_2px_rgba(0,0,0,0.04)]" : "text-[#5C5C5C] hover:bg-white/70 hover:text-ink"
      )}
      onClick={onClick}
    >
      {children}
      <span className="min-w-0 flex-1 truncate">{label}</span>
      {count > 0 ? <span className="rounded-full bg-[#1C1C1C] px-1.5 font-mono text-[11px] tabular-nums text-white">{count}</span> : null}
    </button>
  );
}
