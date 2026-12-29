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

  useEffect(() => {
    if (!ready) return;
    if (!user && !isPublic) {
      const next = encodeURIComponent(pathname || "/");
      router.replace(`/login?next=${next}`);
    }
    if (user && isPublic) {
      router.replace("/");
    }
  }, [ready, user, isPublic, pathname, router]);

  if (!ready) {
    return <div className="flex min-h-screen items-center justify-center text-muted">正在检查登录状态…</div>;
  }
  if (!user && !isPublic) {
    return <div className="flex min-h-screen items-center justify-center text-muted">正在跳转登录页…</div>;
  }
  if (user && isPublic) {
    return <div className="flex min-h-screen items-center justify-center text-muted">已登录，正在进入工作台…</div>;
  }
  return <>{children}</>;
}
