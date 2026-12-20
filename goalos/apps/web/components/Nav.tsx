"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { clsx } from "clsx";

const links = [
  { href: "/", label: "Dashboard" },
  { href: "/create", label: "Create Goal" },
  { href: "/approvals", label: "Approvals" },
  { href: "/tools", label: "Tools" },
];

export function Nav() {
  const pathname = usePathname();
  return (
    <header className="border-b border-moss/10 bg-white/50 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-4">
        <div>
          <div className="font-display text-2xl text-moss">GoalOS</div>
          <div className="text-xs tracking-wide text-moss/70">Personal Goal Harness</div>
        </div>
        <nav className="flex gap-2">
          {links.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              className={clsx(
                "rounded-full px-3 py-1.5 text-sm transition",
                pathname === l.href ? "bg-moss text-white" : "text-moss hover:bg-moss/10"
              )}
            >
              {l.label}
            </Link>
          ))}
        </nav>
      </div>
    </header>
  );
}
