"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { APPROVAL_MODES, isApprovalMode, type ApprovalModeId } from "@/lib/approvalMode";

type Props = {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (value: string, marker: QuickMarker | null) => void;
  disabled?: boolean;
  placeholder?: string;
  onNeedLogin?: () => void;
  onStop?: () => void;
};

const QUICK = [
  { id: "goal", label: "目标", chip: "bg-[#FDE7F1] text-[#E24B8A]" },
  { id: "plan", label: "计划", chip: "bg-[#E7F3EC] text-[#3C8F68]" },
] as const;

export type QuickMarker = (typeof QUICK)[number]["id"];

/** 旧版本把标记写成了用户正文的第一行。展示时拆开，不再当成用户输入。 */
const MARKER_LEADS: Record<QuickMarker, string> = {
  goal: "帮我建立一个长期目标：",
  plan: "把这个目标拆成可执行的计划。",
};

export function markerView(id: string | null | undefined): { label: string; chip: string } | null {
  const item = QUICK.find((entry) => entry.id === id);
  return item ? { label: item.label, chip: item.chip } : null;
}

export function splitMarkerLead(content: string): { marker: QuickMarker | null; label: string | null; chip: string | null; text: string } {
  const lines = content.split("\n");
  const lead = lines[0]?.trim() || "";
  const item = QUICK.find((entry) => MARKER_LEADS[entry.id] === lead);
  if (!item || lines.length < 2) return { marker: null, label: null, chip: null, text: content };
  return { marker: item.id, label: item.label, chip: item.chip, text: lines.slice(1).join("\n").trim() };
}

export function Composer({ value, onChange, onSubmit, disabled, placeholder, onNeedLogin, onStop }: Props) {
  const { user, refreshMe } = useAuth();
  const ref = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const folderRef = useRef<HTMLInputElement>(null);
  const [mode, setMode] = useState<ApprovalModeId>("ask");
  const [panel, setPanel] = useState<"plus" | "file" | "mode" | null>(null);
  const [listening, setListening] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const [levels, setLevels] = useState<number[]>(() => Array(18).fill(0.22));
  const recRef = useRef<SpeechRec | null>(null);
  const baseRef = useRef("");
  const meterRef = useRef<number>(0);
  const stopRef = useRef<() => void>(() => undefined);
  const streamRef = useRef<MediaStream | null>(null);
  const audioRef = useRef<AudioContext | null>(null);

  useEffect(() => {
    if (isApprovalMode(user?.approval_mode)) setMode(user.approval_mode);
  }, [user?.approval_mode]);

  function gate() {
    if (!onNeedLogin) return false;
    onNeedLogin();
    return true;
  }

  function submit(raw: string) {
    if (gate()) return;
    const text = raw.trim();
    if (!text || disabled) return;
    const marker = QUICK.find((item) => item.id === picked)?.id ?? null;
    onSubmit(text, marker);
    setPicked(null);
  }

  function toggleQuick(id: string) {
    if (gate()) return;
    setPicked((prev) => (prev === id ? null : id));
    setPanel(null);
  }

  function insert(text: string) {
    if (gate()) return;
    onChange(value ? `${value}${value.endsWith("\n") ? "" : "\n"}${text}` : text);
    setPanel(null);
    ref.current?.focus();
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    const composing = e.nativeEvent.isComposing || e.keyCode === 229;
    if (composing || e.key !== "Enter" || e.repeat) return;
    if (e.shiftKey) {
      e.preventDefault();
      const el = e.currentTarget;
      const start = el.selectionStart ?? value.length;
      const end = el.selectionEnd ?? value.length;
      onChange(`${value.slice(0, start)}\n${value.slice(end)}`);
      const caret = start + 1;
      requestAnimationFrame(() => {
        ref.current?.focus();
        ref.current?.setSelectionRange(caret, caret);
      });
      return;
    }
    e.preventDefault();
    submit(e.currentTarget.value);
  }

  useEffect(() => () => stopRef.current(), []);

  function stopMeter() {
    if (meterRef.current) cancelAnimationFrame(meterRef.current);
    meterRef.current = 0;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    void audioRef.current?.close();
    audioRef.current = null;
    setLevels(Array(18).fill(0.22));
  }
  stopRef.current = stopMeter;

  async function startMeter() {
    if (!navigator.mediaDevices?.getUserMedia) return;
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    streamRef.current = stream;
    const ctx = new AudioContext();
    audioRef.current = ctx;
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 64;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const data = new Uint8Array(analyser.frequencyBinCount);
    let last = 0;
    const tick = (now: number) => {
      meterRef.current = requestAnimationFrame(tick);
      if (now - last < 70) return;
      last = now;
      analyser.getByteFrequencyData(data);
      const energy = data.reduce((sum, n) => sum + n, 0) / data.length;
      if (energy < 10) {
        setLevels(Array(18).fill(0.22));
        return;
      }
      setLevels(
        Array.from({ length: 18 }, (_, i) => {
          const sample = data[Math.floor((i / 18) * data.length)] / 255;
          return 0.18 + sample * 0.82;
        })
      );
    };
    meterRef.current = requestAnimationFrame(tick);
  }

  function listen() {
    if (gate()) return;
    if (listening) {
      recRef.current?.stop();
      stopMeter();
      setListening(false);
      return;
    }
    const Ctor =
      (window as unknown as { SpeechRecognition?: new () => SpeechRec }).SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => SpeechRec }).webkitSpeechRecognition;
    if (!Ctor) return;
    baseRef.current = value;
    setLevels(Array(18).fill(0.22));
    setListening(true);
    const rec = new Ctor();
    recRef.current = rec;
    rec.lang = "zh-CN";
    rec.continuous = true;
    rec.interimResults = true;
    rec.onstart = () => {
      void startMeter().catch(() => undefined);
    };
    rec.onend = () => {
      stopMeter();
      setListening(false);
    };
    rec.onerror = () => {
      stopMeter();
      setListening(false);
    };
    rec.onresult = (ev) => {
      const results = ev.results;
      if (!results) return;
      let said = "";
      for (let i = 0; i < results.length; i += 1) {
        said += results[i]?.[0]?.transcript || "";
      }
      if (said) onChange(`${baseRef.current}${said}`);
    };
    rec.start();
  }

  async function choose(id: ApprovalModeId) {
    setMode(id);
    setPanel(null);
    if (!user) return;
    await api.updateMe({ approval_mode: id });
    await refreshMe();
  }

  function attach(files: FileList | null) {
    if (!files?.length) return;
    const lines = Array.from(files).map((file) => `@${file.webkitRelativePath || file.name}`);
    insert(lines.join("\n"));
  }

  const current = APPROVAL_MODES.find((m) => m.id === mode) || APPROVAL_MODES[0];
  const sending = Boolean(disabled);
  const canSend = !sending && Boolean(value.trim());
  const active = QUICK.find((item) => item.id === picked) || null;

  return (
    <div className="rounded-2xl border border-[#E6E6E8] bg-white px-3 py-2 shadow-[0_8px_28px_rgba(0,0,0,0.05)]">
      <div className="relative">
      <textarea
        ref={ref}
        writingsuggestions="false"
        className="max-h-36 min-h-12 w-full resize-none bg-transparent px-1 py-2 text-sm text-ink outline-none placeholder:text-[#8A8A8A] focus:outline-none focus-visible:outline-none"
        placeholder={placeholder || "输入消息，回车发送"}
        value={value}
        rows={1}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={onKeyDown}
      />
      </div>
      <div className="flex items-center justify-between gap-2 pb-1">
        <div className="flex items-center gap-0.5">
          <div className="relative">
            <button
              type="button"
              className="flex h-8 w-8 items-center justify-center rounded-full border border-[#E6E6E8] text-ink hover:bg-[#F7F7F8]"
              aria-label={panel === "plus" ? "关闭" : "更多"}
              onClick={() => setPanel((p) => (p === "plus" ? null : "plus"))}
            >
              {panel === "plus" ? (
                <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
                  <path d="M4 4l8 8M12 4l-8 8" strokeLinecap="round" />
                </svg>
              ) : (
                <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
                  <path d="M8 3.5v9M3.5 8h9" strokeLinecap="round" />
                </svg>
              )}
            </button>
            {panel === "plus" && (
              <div className="absolute bottom-10 left-0 z-20 w-44 rounded-xl border border-[#EEE] bg-white py-1 shadow-[0_12px_32px_rgba(0,0,0,0.1)]">
                {QUICK.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-ink hover:bg-[#F7F7F8]"
                    onClick={() => toggleQuick(item.id)}
                  >
                    <QuickIcon id={item.id} />
                    {item.label}
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="relative">
            <button
              type="button"
              className="flex h-8 w-8 items-center justify-center rounded-full text-[#5C5C5C] hover:bg-[#F7F7F8] hover:text-ink"
              aria-label="添加资料"
              onClick={() => setPanel((p) => (p === "file" ? null : "file"))}
            >
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                <path d="M6.2 8.6 9.8 5a2 2 0 0 1 2.8 2.8l-4.2 4.2a3.2 3.2 0 0 1-4.5-4.5L8.2 3.2" strokeLinecap="round" />
              </svg>
            </button>
            {panel === "file" && (
              <div className="absolute bottom-10 left-0 z-20 w-36 rounded-xl border border-[#EEE] bg-white py-1 shadow-[0_12px_32px_rgba(0,0,0,0.1)]">
                <button type="button" className="block w-full px-3 py-2 text-left text-sm text-ink hover:bg-[#F3F3F4]" onClick={() => fileRef.current?.click()}>
                  添加文件
                </button>
                <button type="button" className="block w-full px-3 py-2 text-left text-sm text-ink hover:bg-[#F3F3F4]" onClick={() => folderRef.current?.click()}>
                  添加文件夹
                </button>
              </div>
            )}
            <input ref={fileRef} type="file" multiple className="hidden" onChange={(e) => attach(e.target.files)} />
            <input
              ref={folderRef}
              type="file"
              className="hidden"
              multiple
              {...{ webkitdirectory: "", directory: "" }}
              onChange={(e) => attach(e.target.files)}
            />
          </div>
          <div className="relative">
            <button
              type="button"
              className={`flex items-center gap-1 rounded-full px-2 py-1 text-sm ${mode === "full" ? "text-[#D4552B]" : "text-[#5C5C5C] hover:bg-[#F7F7F8] hover:text-ink"}`}
              aria-expanded={panel === "mode"}
              onClick={() => {
                if (gate()) return;
                setPanel((p) => (p === "mode" ? null : "mode"));
              }}
            >
              <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                <path d="M8 2.2 3.2 4v3.2c0 2.8 2 4.6 4.8 5.6 2.8-1 4.8-2.8 4.8-5.6V4L8 2.2Z" />
              </svg>
              {current.short}
              <svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                <path d="M4.5 6.5 8 10l3.5-3.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </button>
            {panel === "mode" && (
              <div className="absolute bottom-10 left-0 z-20 w-[22rem] rounded-xl border border-[#EEE] bg-white p-1 shadow-[0_12px_32px_rgba(0,0,0,0.1)]">
                {APPROVAL_MODES.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className="flex w-full items-start gap-2 rounded-lg px-3 py-2 text-left hover:bg-[#F7F7F8]"
                    onClick={() => void choose(item.id)}
                  >
                    <span className="min-w-0 flex-1">
                      <span className={`block text-sm ${item.id === "full" ? "text-[#D4552B]" : "text-ink"}`}>{item.short}</span>
                      <span className={`mt-0.5 block text-xs ${item.id === "full" ? "text-[#D4552B]" : "text-[#5C5C5C]"}`}>{item.detail}</span>
                    </span>
                    {mode === item.id ? (
                      <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8" className="mt-0.5 shrink-0" aria-hidden>
                        <path d="M3.5 8.2 6.4 11 12.5 5" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    ) : null}
                  </button>
                ))}
              </div>
            )}
          </div>
          {active && (
            <button
              type="button"
              className={`ml-1 inline-flex items-center gap-1 rounded-md px-2 py-1 text-sm ${active.chip}`}
              aria-label={`取消${active.label}标记`}
              title="取消标记"
              onClick={() => setPicked(null)}
            >
              <QuickIcon id={active.id} />
              {active.label}
              <svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
                <path d="M4 4l8 8M12 4l-8 8" strokeLinecap="round" />
              </svg>
            </button>
          )}
        </div>
        <div className="flex items-center gap-1">
          {listening && (
            <span className="flex h-8 items-center gap-[2px] px-1" aria-hidden>
              {levels.map((level, i) => (
                <span key={i} className="w-[2px] rounded-full bg-[#1C1C1C]" style={{ height: `${3 + level * 14}px` }} />
              ))}
            </span>
          )}
          <button
            type="button"
            className={`flex h-8 w-8 items-center justify-center rounded-lg ${listening ? "bg-[#FDECEC] text-[#E5484D]" : "text-[#5C5C5C] hover:bg-[#F7F7F8] hover:text-ink"}`}
            aria-label={listening ? "停止语音输入" : "语音输入"}
            aria-pressed={listening}
            title={listening ? "停止语音输入" : "语音输入"}
            onClick={listen}
          >
            {listening ? (
              <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden>
                <rect x="2" y="2" width="8" height="8" rx="1.5" fill="currentColor" />
              </svg>
            ) : (
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                <rect x="6" y="2" width="4" height="7" rx="2" />
                <path d="M4 7.5a4 4 0 0 0 8 0M8 11.5V14" strokeLinecap="round" />
              </svg>
            )}
          </button>
          <button
            type="button"
            className={`flex h-8 w-8 items-center justify-center rounded-lg text-white ${
              sending ? "bg-[#1C1C1C] hover:bg-black" : canSend ? "bg-[#1F7A4D] hover:bg-[#186540]" : "cursor-not-allowed bg-[#D9D9DC]"
            }`}
            aria-label={sending ? "停下" : "发送"}
            aria-disabled={!sending && !canSend}
            disabled={sending ? !onStop : !canSend}
            onClick={() => (sending ? onStop?.() : submit(value))}
          >
            {sending ? (
              <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden>
                <rect x="2" y="2" width="8" height="8" rx="1.5" fill="currentColor" />
              </svg>
            ) : (
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
                <path d="M8 12.5V3.5M4.8 6.6 8 3.4l3.2 3.2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}

type SpeechAlt = { transcript?: string };
type SpeechRow = { isFinal?: boolean; 0?: SpeechAlt; length: number };
type SpeechRec = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start: () => void;
  stop: () => void;
  onstart: (() => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
  onresult: ((ev: { results?: { length: number; [index: number]: SpeechRow } }) => void) | null;
};

function QuickIcon({ id }: { id: string }) {
  if (id === "plan") {
    return (
      <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
        <rect x="3" y="3.2" width="10" height="10" rx="1.5" />
        <path d="M3 6.2h10M6 2.6v2.2M10 2.6v2.2" strokeLinecap="round" />
      </svg>
    );
  }
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
      <circle cx="8" cy="8" r="5" />
      <circle cx="8" cy="8" r="1.4" />
      <path d="M8 3.2v1.4M8 11.4V13M3.2 8h1.4M11.4 8H13" strokeLinecap="round" />
    </svg>
  );
}
