"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

/** 原「审批收件箱」已合并为「收件箱」 */
export default function ApprovalsRedirectPage() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/inbox");
  }, [router]);
  return <p className="text-sm text-muted">正在跳转到收件箱…</p>;
}
