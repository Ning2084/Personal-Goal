"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";

const PUBLIC_PATHS = new Set(["/login", "/register"]);

export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, ready } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const isPublic = PUBLIC_PATHS.has(pathname);
  const isHome = pathname === "/";

  useEffect(() => {
    if (!ready) return;
    if (user && isPublic) {
      router.replace("/");
      return;
    }
    if (!user && !isPublic && !isHome) {
      router.replace(`/login?next=${encodeURIComponent(pathname || "/")}`);
    }
  }, [ready, user, isPublic, isHome, pathname, router]);

  if (!ready) {
    return <div className="flex min-h-[40vh] items-center justify-center text-muted">正在检查登录状态…</div>;
  }
  if (user && isPublic) {
    return <div className="flex min-h-screen items-center justify-center text-muted">已登录，正在进入…</div>;
  }
  if (!user && !isPublic && !isHome) {
    return <div className="flex min-h-[40vh] items-center justify-center text-muted">正在打开登录…</div>;
  }
  return <>{children}</>;
}
