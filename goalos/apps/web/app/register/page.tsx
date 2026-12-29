"use client";

import { Suspense } from "react";
import { AuthSplitShell } from "@/components/AuthSplitShell";

export default function RegisterPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center text-sm text-muted">加载中…</div>
      }
    >
      <AuthSplitShell initialMode="register" />
    </Suspense>
  );
}
