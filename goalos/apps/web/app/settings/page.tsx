"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";

export default function SettingsPage() {
  const [enabled, setEnabled] = useState(false);
  const [mailOn, setMailOn] = useState(false);
  const [mailReady, setMailReady] = useState(false);
  const [email, setEmail] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .me()
      .then((me) => {
        setEnabled(Boolean(me.daily_summary));
        setMailOn(Boolean(me.mail_enabled));
        setMailReady(Boolean(me.mail_configured));
        setEmail(me.notify_email || "");
        setLoaded(true);
      })
      .catch((e) => setMessage(String((e as Error).message || e)));
  }, []);

  async function save() {
    setBusy(true);
    setMessage(null);
    try {
      const me = await api.updateMe({ daily_summary: enabled, notify_email: email.trim(), mail_enabled: mailOn });
      setEnabled(Boolean(me.daily_summary));
      setMailOn(Boolean(me.mail_enabled));
      setMailReady(Boolean(me.mail_configured));
      setEmail(me.notify_email || "");
      setMessage("已保存。开启邮件后，同一份内容会进收件箱，并再发到邮箱。");
    } catch (e) {
      setMessage(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-8">
      <div className="border-b border-line pb-5">
        <h1 className="page-title">设置</h1>
        <p className="page-lead">每日总结写进收件箱。开启邮件后，任务结果会再发一份到邮箱。</p>
      </div>
      <section className="panel space-y-4 p-5">
        <label className="flex items-center justify-between gap-4 text-sm text-ink">
          <span>每日总结</span>
          <button
            type="button"
            role="switch"
            aria-checked={enabled}
            disabled={!loaded || busy}
            onClick={() => setEnabled((v) => !v)}
            className={`relative h-7 w-12 rounded-full border border-line transition ${enabled ? "bg-moss" : "bg-[#E7E2D6]"}`}
          >
            <span
              className={`absolute top-0.5 block h-5 w-5 rounded-full bg-sheet shadow-paper transition ${enabled ? "left-6" : "left-0.5"}`}
            />
          </button>
        </label>
        <label className="flex items-center justify-between gap-4 text-sm text-ink">
          <span>发到邮箱</span>
          <button
            type="button"
            role="switch"
            aria-checked={mailOn}
            disabled={!loaded || busy || !mailReady}
            onClick={() => setMailOn((v) => !v)}
            className={`relative h-7 w-12 rounded-full border border-line transition ${mailOn ? "bg-moss" : "bg-[#E7E2D6]"}`}
          >
            <span
              className={`absolute top-0.5 block h-5 w-5 rounded-full bg-sheet shadow-paper transition ${mailOn ? "left-6" : "left-0.5"}`}
            />
          </button>
        </label>
        <p className="text-xs text-muted">
          {mailReady
            ? "开启后同一份内容进收件箱，并再发到下面的邮箱。没填则发到注册邮箱。收件邮箱不能和发件邮箱相同。"
            : "邮件服务器还没配好，目前只会写入收件箱。"}
        </p>
        <label className="block space-y-1.5 text-sm text-ink">
          <span>提醒邮箱</span>
          <input
            className="field w-full"
            value={email}
            placeholder="留空则用登录邮箱"
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <Button disabled={!loaded || busy} onClick={() => void save()}>
          {busy ? "保存中…" : "保存设置"}
        </Button>
        {message && <p className="text-sm text-muted">{message}</p>}
      </section>
    </div>
  );
}
