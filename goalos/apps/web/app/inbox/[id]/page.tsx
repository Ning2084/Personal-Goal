"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { api, type LifeResult } from "@/lib/api";
import { BackLink, tactileClass } from "@/components/BackLink";
import { kindTone } from "@/lib/kindTone";
import { Card } from "@/components/ui/card";
import { ResultBody } from "@/components/ResultBody";
import { inboxCategoryId, inboxCategoryLabel, isEarliestPeriodTitle, plainSummary } from "@/lib/formatContent";
import { peekInbox, peekResult, putInbox, putResult } from "@/lib/viewCache";
import { DeleteConfirm } from "@/components/DeleteConfirm";

export default function InboxDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [row, setRow] = useState<LifeResult | null>(() => (params.id ? peekResult(params.id) : null));
  const [siblings, setSiblings] = useState(() => peekInbox() ?? []);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pendingDelete, setPendingDelete] = useState(false);

  useEffect(() => {
    let cancel = false;
    api
      .listInboxResults()
      .then((rows) => {
        putInbox(rows);
        if (!cancel) setSiblings(rows);
      })
      .catch(() => undefined);
    return () => {
      cancel = true;
    };
  }, []);

  useEffect(() => {
    if (!params.id) return;
    const cached = peekResult(params.id);
    if (cached) setRow(cached);
    let cancel = false;
    api
      .getInboxResult(params.id)
      .then(async (r) => {
        putResult(r);
        if (!cancel) setRow(r);
        if (!r.is_read) {
          const updated = await api.markInboxRead(r.id);
          putResult(updated);
          if (!cancel) setRow(updated);
        }
      })
      .catch((e) => {
        if (!cancel && !peekResult(params.id)) setError(String(e.message || e));
      });
    return () => {
      cancel = true;
    };
  }, [params.id]);

  const dropContinuation = Boolean(
    row && isEarliestPeriodTitle(row.title, siblings.map((item) => item.title)),
  );

  async function onDelete() {
    if (!row) return;
    setBusy(true);
    try {
      await api.deleteInboxResult(row.id);
      router.replace("/inbox");
    } catch (e) {
      setError(String((e as Error).message || e));
      setBusy(false);
    }
  }

  if (error) return <Card className="text-amber">{error}</Card>;
  if (!row) return <Card>加载中…</Card>;

  const tone = kindTone(inboxCategoryId(row.kind));
  return (
    <div className="w-full">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <BackLink href="/inbox">返回收件箱</BackLink>
        <div className="flex items-center gap-2">
          {row.kind === "daily_digest" ? (
            <Link href="/settings" prefetch className={tactileClass}>
              打开设置
            </Link>
          ) : (
            <Link href={`/goals/${row.goal_id}`} prefetch className={tactileClass}>
              打开任务
            </Link>
          )}
          <button
            type="button"
            title="删除"
            aria-label="删除这条结果"
            disabled={busy}
            onClick={() => setPendingDelete(true)}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-[#DDD8CC] bg-[#FFFFFF] text-faint shadow-[0_1px_0_rgba(28,25,23,0.06)] transition hover:border-[#E7C8C4] hover:bg-[#F8E8E6] hover:text-danger disabled:opacity-40"
          >
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
              <path d="M3.5 4.5h9M6.2 4.4V3.2h3.6v1.2M4.5 4.5l.5 8.2h6l.5-8.2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        </div>
      </div>

      <article className="min-h-[calc(100vh-8rem)] w-full bg-white px-6 py-6 md:px-10 md:py-8">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] tabular-nums text-faint">
          <span className="rounded-md px-2 py-0.5" style={{ background: tone.bg, color: tone.fg }}>
            {inboxCategoryLabel(row.kind)}
          </span>
          <span>{new Date(row.created_at).toLocaleString()}</span>
          <span className="rounded-md bg-[#EFEAE2] px-2 py-0.5 text-[#666259]">{row.is_read ? "已读" : "未读"}</span>
        </div>
        <h1 className="mt-3 text-[24px] font-semibold leading-snug tracking-tight text-ink">{row.title}</h1>
        {row.summary && (
          <div className="mt-5 border-l-[3px] border-moss bg-[#F7F7F8] px-4 py-3 text-[15px] leading-[1.75] text-ink/90">
            {plainSummary(row.summary, 240)}
          </div>
        )}
        <div className="mt-6">
          {row.body ? (
            <ResultBody body={row.body} dropContinuation={dropContinuation} />
          ) : (
            <p className="text-sm text-muted">正在载入正文…</p>
          )}
        </div>
      </article>
      {pendingDelete && (
        <DeleteConfirm
          title="删除这条记录？"
          body="这将从收件箱删除这条记录。任务、对话不会被删除。"
          busy={busy}
          onCancel={() => setPendingDelete(false)}
          onConfirm={() => void onDelete()}
        />
      )}
    </div>
  );
}
