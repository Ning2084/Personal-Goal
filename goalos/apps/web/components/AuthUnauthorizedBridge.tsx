"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

/** 收到 401 时清会话并跳转登录 */
export function AuthUnauthorizedBridge() {
  const { logout, ready } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!ready) return;
    api.onUnauthorized(() => {
      void logout().then(() => {
        if (pathname !== "/login" && pathname !== "/register") {
          router.replace(`/login?next=${encodeURIComponent(pathname || "/")}`);
        }
      });
    });
    return () => api.onUnauthorized(null);
  }, [ready, logout, router, pathname]);

  return null;
}
