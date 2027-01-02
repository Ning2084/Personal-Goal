"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { BookOpen, Clapperboard, Map, Newspaper, UtensilsCrossed, type LucideIcon } from "lucide-react";
import { notifyGoalsChanged } from "@/lib/api";
import { createTask, runChatInBackground, type Step } from "@/lib/backgroundChat";
import { useAuth } from "@/lib/auth";
import { Composer, markerView, splitMarkerLead, type QuickMarker } from "@/components/Composer";
import { Logo } from "@/components/Logo";
import { ExecutionTrail } from "@/components/ExecutionTrail";

const CHIPS: { label: string; kind: string; text: string; icon: LucideIcon; color: string }[] = [
  { label: "新闻报道", kind: "news_brief", text: "帮我做一期新闻报道", icon: Newspaper, color: "#2F6FED" },
  { label: "影视推荐", kind: "media_reco", text: "帮我推荐影视", icon: Clapperboard, color: "#7A45E6" },
  { label: "旅游规划", kind: "trip_plan", text: "帮我做一次旅游规划", icon: Map, color: "#2F9E62" },
  { label: "饭馆推荐", kind: "dining_reco", text: "帮我推荐饭馆", icon: UtensilsCrossed, color: "#E08A1E" },
  { label: "小说推荐", kind: "novel_reco", text: "帮我推荐小说", icon: BookOpen, color: "#E24B8A" },
];

export default function HomePage() {
  const { user } = useAuth();
  const router = useRouter();
  const [input, setInput] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [sentMarker, setSentMarker] = useState<QuickMarker | null>(null);
  const [thinking, setThinking] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const control = useRef<AbortController | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const lastKind = useRef<string | undefined>(undefined);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  function needLogin() {
    router.push("/login?next=%2F");
  }

  async function start(text: string, kind?: string, marker: QuickMarker | null = null) {
    if (!user) {
      needLogin();
      return;
    }
    const trimmed = text.trim();
    if (!trimmed) return;
    setSent(trimmed);
    setSentMarker(marker);
    setInput("");
    const controller = new AbortController();
    control.current = controller;
    lastKind.current = kind;
    setSteps([]);
    setStopped(false);
    setError(null);
    setThinking(true);
    try {
      const inferred = kind || (/新闻|简报/.test(trimmed) ? "news_brief" : /旅游|旅行|行程规划/.test(trimmed) ? "trip_plan" : /推荐.*(电影|影视|剧集)/.test(trimmed) ? "media_reco" : /推荐.*小说/.test(trimmed) ? "novel_reco" : /饭馆|餐厅推荐|吃什么/.test(trimmed) ? "dining_reco" : undefined);
      const goal = await createTask(trimmed, inferred || "learn_tech", controller, result => {
        if (alive.current && control.current === controller) setSteps(result);
      });
      if (control.current !== controller) return;
      notifyGoalsChanged();
      void runChatInBackground(goal.id, trimmed, undefined, undefined, undefined, marker).catch(() => undefined);
      if (alive.current) router.push(`/goals/${goal.id}`);
    } catch (e) {
      if (!alive.current || control.current !== controller) return;
      setError(String((e as Error).message || e));
      setThinking(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-[calc(100vh-4.5rem)] w-full max-w-3xl flex-col lg:min-h-[calc(100vh-3.5rem)]">
      <div className={sent ? "chat-log flex w-full flex-1 flex-col justify-end pb-4" : "flex flex-1 flex-col items-center justify-center pb-8"}>
        {!sent && (
          <div className="flex items-center justify-center gap-3">
            <Logo />
            <h1 className="text-[28px] font-semibold tracking-tight text-ink">随时可以开始</h1>
          </div>
        )}
        {sent && (
          <div className="mb-4 flex w-full justify-end">
            <SentBubble text={sent} marker={sentMarker} />
          </div>
        )}
        {thinking && <div className="mb-4"><ExecutionTrail steps={steps} running /></div>}
        {stopped && <p className="mb-4 w-full text-sm text-[#5C5C5C]">已停下</p>}
        {error && <div role="alert" className="mb-4 text-sm text-amber">{error}
          <button className="ml-3 underline" onClick={() => void start(sent || "", lastKind.current, sentMarker)}>重试</button></div>}
      </div>
      {!sent && (
        <div className="mb-3 flex w-full flex-col items-start gap-2.5">
          <p className="px-1 text-[13px] leading-none text-[#8A8A8E]">为你推荐</p>
          <div className="flex flex-col items-start gap-2">
            {CHIPS.map((chip) => {
              const Icon = chip.icon;
              return (
                <button
                  key={chip.kind}
                  type="button"
                  className="inline-flex min-h-10 items-center gap-2 rounded-full border border-[#E6E6E8] bg-white py-2 pl-3 pr-4 text-sm text-ink shadow-[0_1px_2px_rgba(0,0,0,0.04)] hover:border-[#D0D0D2]"
                  onClick={() => void start(chip.text, chip.kind)}
                >
                  <Icon size={16} strokeWidth={2} color={chip.color} aria-hidden />
                  {chip.label}
                </button>
              );
            })}
          </div>
        </div>
      )}
      <Composer
        value={input}
        onChange={setInput}
        onSubmit={(text, marker) => void start(text, undefined, marker)}
        disabled={thinking}
        onStop={() => {
          control.current?.abort();
          control.current = null;
          setStopped(true);
          setThinking(false);
        }}
        onNeedLogin={user ? undefined : needLogin}
        placeholder="输入消息，回车发送"
      />
    </div>
  );
}

function SentBubble({ text, marker }: { text: string; marker: QuickMarker | null }) {
  const marked = splitMarkerLead(text);
  const tag = marked.label ? { label: marked.label, chip: marked.chip || "" } : markerView(marker);
  return (
    <div className="flex max-w-[80%] flex-col items-end gap-1">
      {tag?.label && tag.chip ? (
        <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs ${tag.chip}`}>{tag.label}</span>
      ) : null}
      <div className="rounded-2xl bg-[#F3F3F4] px-4 py-2 text-sm leading-relaxed text-ink">{marked.text}</div>
    </div>
  );
}
