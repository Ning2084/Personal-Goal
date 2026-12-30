"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { api, type Approval, type LifeResult } from "@/lib/api";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { riskLabel } from "@/lib/labels";
import { inboxCategoryId, inboxCategoryLabel, kindLabel } from "@/lib/formatContent";
import { kindTone } from "@/lib/kindTone";
import { zhText, zhToolName } from "@/lib/zh";
import { peekInbox, putInbox } from "@/lib/viewCache";
import { UnreadCount } from "@/components/UnreadCount";
import { DeleteConfirm } from "@/components/DeleteConfirm";

type ReadFilter = "all" | "unread" | "read";
type CategoryFilter = "all" | "goal" | "plan" | "digest";

const CATEGORIES: { id: Exclude<CategoryFilter, "all">; label: string }[] = [
  { id: "goal", label: "目标" },
  { id: "plan", label: "计划" },
  { id: "digest", label: "每日小结" },
];

export default function InboxPage() {
  const [results, setResults] = useState<LifeResult[]>(() => peekInbox() ?? []);
  const [loaded, setLoaded] = useState(() => peekInbox() !== null);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<string[] | null>(null);
  const [kindFilter, setKindFilter] = useState<CategoryFilter>("all");
  const [readFilter, setReadFilter] = useState<ReadFilter>("all");

  const reload = async () => {
    try {
      const [r, a] = await Promise.all([api.listInboxResults(), api.listApprovals()]);
      putInbox(r);
      setLoaded(true);
      setResults((prev) => {
        const sig = (rows: LifeResult[]) => rows.map((x) => `${x.id}:${x.is_read}:${x.title}`).join("|");
        return sig(prev) === sig(r) ? prev : r;
      });
      setApprovals(
        a.filter((item) => item.arguments?.approval_source !== "chat")
      );
    } catch (e) {
      setError(String((e as Error).message || e));
    }
  };

  useEffect(() => {
    void reload();
    const t = setInterval(() => void reload(), 20000);
    return () => clearInterval(t);
  }, []);

  const unreadCount = useMemo(() => results.filter((r) => !r.is_read).length, [results]);

  const filtered = useMemo(() => {
    return results.filter((r) => {
      if (kindFilter !== "all" && inboxCategoryId(r.kind) !== kindFilter) return false;
      if (readFilter === "unread" && r.is_read) return false;
      if (readFilter === "read" && !r.is_read) return false;
      return true;
    });
  }, [results, kindFilter, readFilter]);

  function toggle(id: string) {
    setSelected((prev) => {
      const n = new Set(prev);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  }

  function toggleAll() {
    if (selected.size === filtered.length) setSelected(new Set());
    else setSelected(new Set(filtered.map((r) => r.id)));
  }

  async function confirmDelete() {
    if (!pendingDelete?.length) return;
    setBusy(true);
    try {
      if (pendingDelete.length === 1) await api.deleteInboxResult(pendingDelete[0]);
      else await api.batchDeleteInboxResults(pendingDelete);
      const removed = new Set(pendingDelete);
      setSelected((prev) => {
        const next = new Set(prev);
        for (const id of removed) next.delete(id);
        return next;
      });
      setPendingDelete(null);
      await reload();
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  }

  const chip = (active: boolean) =>
    `rounded-md px-2.5 py-1 text-xs font-medium transition ${
      active ? "bg-[#1F1E1A] text-white" : "text-[#666259] hover:bg-[#EFEAE2]"
    }`;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-5">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="page-title">收件箱</h1>
            {loaded ? <UnreadCount count={unreadCount} size="title" /> : null}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 items-center gap-x-3 gap-y-2 rounded-xl border border-[#E6E6E8] bg-[#FFFFFF] px-3 py-3 sm:grid-cols-[minmax(0,1fr)_auto]">
        <div className="flex flex-wrap items-center gap-2">
          <span className="mr-1 w-8 text-xs text-muted">类型</span>
          <button type="button" className={chip(kindFilter === "all")} onClick={() => setKindFilter("all")}>
            全部
          </button>
          {CATEGORIES.map((item) => (
            <button key={item.id} type="button" className={chip(kindFilter === item.id)} onClick={() => setKindFilter(item.id)}>
              {item.label}
            </button>
          ))}
        </div>
        <div className="row-start-2 flex flex-wrap items-center gap-2 sm:col-start-1">
          <span className="mr-1 w-8 text-xs text-muted">状态</span>
          {(
            [
              ["all", "全部"],
              ["unread", "未读"],
              ["read", "已读"],
            ] as const
          ).map(([k, label]) => (
            <button key={k} type="button" className={chip(readFilter === k)} onClick={() => setReadFilter(k)}>
              {label}
            </button>
          ))}
        </div>
        <div className="flex gap-2 sm:col-start-2 sm:row-span-2 sm:row-start-1 sm:self-center">
          <Button size="sm" variant="outline" className="h-8 border-[#DDD8CC] bg-[#FFFFFF] text-[13px]" onClick={toggleAll} disabled={!filtered.length}>
            {selected.size === filtered.length && filtered.length ? "取消全选" : "全选"}
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={busy || !selected.size}
            onClick={() => setPendingDelete([...selected])}
            className={`h-8 text-[13px] ${selected.size ? "border-[#E7C8C4] bg-[#F8E8E6] text-danger hover:bg-[#F3D9D6]" : "border-[#DDD8CC] text-faint"}`}
          >
            批量删除
          </Button>
        </div>
      </div>

      {error && <Card className="text-amber">提示：{error}</Card>}

      <div id="approvals" className="scroll-mt-4">
        {approvals.length > 0 ? (
          <Card className="space-y-4 border-amber/30">
            <div>
              <div className="font-medium text-amber">需要你确认（{approvals.length}）</div>
              <p className="mt-1 text-xs text-muted">
                任务推进中的高风险操作会在这里确认。会话里的生成确认留在该任务的对话窗口。
              </p>
            </div>
            {approvals.map((a) => (
              <div key={a.id} className="space-y-2 border border-line bg-[#F8EBE8] p-4 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-amber">待确认</span>
                  <span className="text-xs text-muted">{kindLabel(a.goal_kind || "") || "任务"}</span>
                  <span className="text-ink">{a.goal_title || a.goal_id}</span>
                  <span className="text-xs text-amber">风险：{riskLabel(a.risk_level)}</span>
                </div>
                {a.task_title && (
                  <div className="text-xs text-muted">关联事项：{a.task_title}</div>
                )}
                <div>
                  <div className="font-medium">申请操作</div>
                  <p className="mt-1 text-ink/80">{a.risk_summary || zhToolName(a.tool_name)}</p>
                </div>
                <div>
                  <div className="font-medium">内容与风险说明</div>
                  <p className="mt-1 break-all text-ink/80">
                    {a.action_summary || zhText(a.reason) || a.reason}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2 pt-1">
                  <Button
                    size="sm"
                    onClick={() =>
                      api.decideApproval(a.id, "APPROVED").then(() => {
                        setError(null);
                        void reload();
                      })
                    }
                  >
                    同意
                  </Button>
                  <Button
                    size="sm"
                    variant="amber"
                    onClick={() =>
                      api.decideApproval(a.id, "REJECTED").then(() => {
                        setError(null);
                        void reload();
                      })
                    }
                  >
                    拒绝
                  </Button>
                  <Link
                    href={`/goals/${a.goal_id}`}
                    prefetch
                    className={buttonVariants({ size: "sm", variant: "outline" })}
                  >
                    打开任务
                  </Link>
                </div>
              </div>
            ))}
          </Card>
        ) : null}
      </div>

      <div className="space-y-2">
          {filtered.map((r) => {
            const unread = !r.is_read;
            const taskName = (r.goal_title || "").trim() || inboxCategoryLabel(r.kind);
            return (
              <div
                key={r.id}
                className="group grid w-full grid-cols-[auto_minmax(0,1fr)_auto] items-stretch gap-3 rounded-xl border border-[#E6E6E8] bg-[#FFFFFF] px-4 py-2.5 shadow-paper transition hover:bg-white"
              >
                <label className="flex items-center self-stretch px-0.5">
                  <input
                    type="checkbox"
                    checked={selected.has(r.id)}
                    onChange={() => toggle(r.id)}
                    className="h-4 w-4 accent-ink"
                  />
                </label>
                <Link
                  href={`/inbox/${r.id}`}
                  className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-2 gap-y-1 py-1 text-left"
                >
                  <span
                    className="col-start-1 row-span-2 row-start-1 flex max-w-[9rem] items-center self-stretch truncate rounded-md px-2 font-mono text-[11px] leading-tight"
                    style={{ background: kindTone(inboxCategoryId(r.kind)).bg, color: kindTone(inboxCategoryId(r.kind)).fg }}
                    title={taskName}
                  >
                    {inboxCategoryLabel(r.kind)}
                  </span>
                  <span
                    className={`col-start-2 row-start-1 min-w-0 truncate text-[15px] leading-6 text-ink ${unread ? "font-semibold" : "font-normal"}`}
                  >
                    {r.title}
                  </span>
                  <span className="col-start-3 row-start-1 hidden pl-2 font-mono text-[11px] tabular-nums leading-6 text-faint sm:inline">
                    {new Date(r.created_at).toLocaleString()}
                  </span>
                  <span className="col-start-2 row-start-2 flex items-center gap-2 text-[13px] text-[#666259]">
                    {unread ? <span className="h-1.5 w-1.5 rounded-full bg-[#1C1C1C]" /> : null}
                    <span className="truncate">{r.goal_title || inboxCategoryLabel(r.kind)}</span>
                  </span>
                </Link>
                <button
                  type="button"
                  title="删除"
                  aria-label="删除这条结果"
                  disabled={busy}
                  onClick={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    setPendingDelete([r.id]);
                  }}
                  className="flex items-center self-stretch rounded-md px-1.5 text-faint opacity-70 transition hover:bg-[#F8E8E6] hover:text-danger group-hover:opacity-100 disabled:opacity-40"
                >
                  <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                    <path d="M3.5 4.5h9M6.2 4.4V3.2h3.6v1.2M4.5 4.5l.5 8.2h6l.5-8.2" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </button>
              </div>
            );
          })}
          {!filtered.length && (!loaded || results.length > 0) && (
            <p className="px-1 py-8 text-sm text-[#666259]">
              {!loaded ? "正在打开收件箱…" : "当前筛选下没有结果。"}
            </p>
          )}
      </div>
      {pendingDelete && (
        <DeleteConfirm
          title={pendingDelete.length > 1 ? `删除选中的 ${pendingDelete.length} 条记录？` : "删除这条记录？"}
          body={
            pendingDelete.length > 1
              ? "这将从收件箱删除这些记录。任务、对话不会被删除。"
              : "这将从收件箱删除这条记录。任务、对话不会被删除。"
          }
          busy={busy}
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => void confirmDelete()}
        />
      )}
    </div>
  );
}
