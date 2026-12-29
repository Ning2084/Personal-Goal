"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { clsx } from "clsx";
import { useAuth } from "@/lib/auth";
import { api, INBOX_CHANGED_EVENT } from "@/lib/api";
import { Logo } from "@/components/Logo";
import { UnreadCount } from "@/components/UnreadCount";
import { zhText } from "@/lib/zh";

const links = [
  { href: "/", label: "工作台", icon: "desk" },
  { href: "/create", label: "创建任务", icon: "plus" },
  { href: "/inbox", label: "收件箱", icon: "inbox" },
  { href: "/tools", label: "工具", icon: "sliders" },
  { href: "/observe", label: "观测", icon: "pulse" },
  { href: "/settings", label: "设置", icon: "gear" },
] as const;

function NavGlyph({ name }: { name: (typeof links)[number]["icon"] }) {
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
  if (name === "desk") {
    return (
      <svg {...common}>
        <rect x="2" y="2.5" width="12" height="11" rx="1" />
        <path d="M2 6.5h12" />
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
  if (name === "inbox") {
    return (
      <svg {...common}>
        <path d="M2.5 8.5 4.2 3.5h7.6l1.7 5" />
        <path d="M2.5 8.5h3l1 1.8h3l1-1.8h3V12.5H2.5V8.5Z" />
      </svg>
    );
  }
  if (name === "sliders") {
    return (
      <svg {...common}>
        <path d="M3 4.5h10M3 8h10M3 11.5h10" />
        <circle cx="6" cy="4.5" r="1.15" />
        <circle cx="10" cy="8" r="1.15" />
        <circle cx="7" cy="11.5" r="1.15" />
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
  return (
    <svg {...common}>
      <circle cx="8" cy="8" r="2.2" />
      <path d="M8 2.4v1.6M8 12v1.6M2.4 8h1.6M12 8h1.6M4 4l1.1 1.1M10.9 10.9 12 12M12 4l-1.1 1.1M5.1 10.9 4 12" />
    </svg>
  );
}

function LogoutMark() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
      <path d="M6.5 3.5H3.8v9h2.7" strokeLinecap="round" />
      <path d="M7 8h6.2M10.8 5.6 13.2 8l-2.4 2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function isCurrent(pathname: string, href: string) {
  return pathname === href || (href !== "/" && pathname.startsWith(href));
}

export function Nav() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, ready, logout } = useAuth();
  const hideAppLinks = pathname === "/login" || pathname === "/register";
  const [unread, setUnread] = useState(0);

  useEffect(() => {
    if (!ready || !user || hideAppLinks) {
      setUnread(0);
      return;
    }
    const load = () => {
      api
        .inboxUnreadCount()
        .then((r) => setUnread(r.count || 0))
        .catch(() => setUnread(0));
    };
    load();
    const t = setInterval(load, 15000);
    window.addEventListener(INBOX_CHANGED_EVENT, load);
    return () => {
      clearInterval(t);
      window.removeEventListener(INBOX_CHANGED_EVENT, load);
    };
  }, [ready, user, hideAppLinks]);

  async function onLogout() {
    await logout();
    router.replace("/login");
  }

  if (hideAppLinks) return null;

  const account = ready && user ? zhText(user.name) || user.email : "";

  return (
    <>
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[15.25rem] flex-col border-r border-[#DDD8CC] bg-[#ECE8DF] lg:flex">
        <div className="px-5 pb-5 pt-7">
          <Link href="/" className="block rounded-sm" aria-label="GoalOS">
            <Logo mark={30} />
          </Link>
        </div>
        <nav className="flex flex-1 flex-col gap-1 px-3">
          {links.map((l) => {
            const on = isCurrent(pathname, l.href);
            return (
              <Link
                key={l.href}
                href={l.href}
                className={clsx(
                  "relative flex items-center justify-between rounded-md px-2.5 py-2 text-sm transition",
                  on ? "border border-line bg-sheet text-ink shadow-paper" : "border border-transparent text-muted hover:text-ink"
                )}
              >
                {on ? <span className="absolute bottom-2 left-1.5 top-2 w-[3px] rounded-full bg-moss" /> : null}
                <span className="flex items-center gap-2.5">
                  <NavGlyph name={l.icon} />
                  {l.label}
                </span>
                {l.href === "/inbox" ? <UnreadCount count={unread} /> : null}
              </Link>
            );
          })}
        </nav>
        {account ? (
          <div className="mt-2 flex items-center gap-2 border-t border-[#DDD8CC] px-4 pb-3 pt-4">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-sheet font-mono text-[11px] text-ink">
              {(account.trim().slice(0, 1) || "用").toUpperCase()}
            </span>
            <span className="min-w-0 flex-1 truncate text-sm text-ink" title={user?.email}>
              {account}
            </span>
            <button
              type="button"
              title="退出登录"
              aria-label="退出登录"
              className="rounded-md border border-transparent p-1.5 text-faint transition hover:border-[#DDD8CC] hover:bg-[#E4DFD4] hover:text-ink"
              onClick={onLogout}
            >
              <LogoutMark />
            </button>
          </div>
        ) : null}
      </aside>

      <header className="sticky top-0 z-20 border-b border-[#DDD8CC] bg-[#ECE8DF] lg:hidden">
        <div className="flex items-center justify-between gap-3 px-4 py-3">
          <Link href="/" aria-label="GoalOS">
            <Logo mark={24} wordClassName="text-xs" />
          </Link>
          {account ? (
            <button type="button" title="退出登录" aria-label="退出登录" className="text-faint" onClick={onLogout}>
              <LogoutMark />
            </button>
          ) : null}
        </div>
        <nav className="flex flex-wrap gap-1 px-3 pb-2">
          {links.map((l) => {
            const on = isCurrent(pathname, l.href);
            return (
              <Link
                key={l.href}
                href={l.href}
                className={clsx(
                  "shrink-0 whitespace-nowrap px-2.5 py-1.5 text-sm",
                  on ? "border-b border-ink text-ink" : "text-muted"
                )}
              >
                <span className="inline-flex items-center gap-1.5">
                  {l.label}
                  {l.href === "/inbox" ? <UnreadCount count={unread} /> : null}
                </span>
              </Link>
            );
          })}
        </nav>
      </header>
    </>
  );
}
