"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { BookOpen, Clapperboard, Map, Newspaper, UtensilsCrossed, type LucideIcon } from "lucide-react";
import { api, notifyGoalsChanged } from "@/lib/api";
import { runChatInBackground } from "@/lib/backgroundChat";
import { useAuth } from "@/lib/auth";
import { Composer } from "@/components/Composer";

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
  const [thinking, setThinking] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const stopRef = useRef(false);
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

  async function start(text: string, kind?: string) {
    if (!user) {
      needLogin();
      return;
    }
    const trimmed = text.trim();
    if (!trimmed) return;
    setSent(trimmed);
    setInput("");
    stopRef.current = false;
    setStopped(false);
    setError(null);
    setThinking(true);
    try {
      const goal = kind
        ? await api.activateLifeGoal(kind, trimmed)
        : await api.createGoal(trimmed, trimmed.slice(0, 24), "learn_tech");
      if (stopRef.current) return;
      notifyGoalsChanged();
      void runChatInBackground(goal.id, trimmed);
      if (alive.current) router.push(`/goals/${goal.id}`);
    } catch (e) {
      if (!alive.current) return;
      setError(String((e as Error).message || e));
      setThinking(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-[calc(100vh-4.5rem)] w-full max-w-3xl flex-col lg:min-h-[calc(100vh-3.5rem)]">
      <div className={sent ? "chat-log flex w-full flex-1 flex-col justify-end pb-4" : "flex flex-1 flex-col items-center justify-center pb-8"}>
        {!sent && <h1 className="text-center text-[28px] font-semibold tracking-tight text-ink">随时可以开始</h1>}
        {sent && (
          <div className="mb-4 flex w-full justify-end">
            <div className="max-w-[80%] rounded-2xl bg-[#F3F3F4] px-4 py-2 text-sm leading-relaxed text-ink">{sent}</div>
          </div>
        )}
        {thinking && (
          <div className="mb-4 w-full text-sm text-[#5C5C5C]">
            <div className="flex items-center gap-3">
              <span className="inline-flex items-center gap-1">
                思考
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-ink" />
              </span>
              <button
                type="button"
                className="text-[#D4552B]"
                onClick={() => {
                  stopRef.current = true;
                  setStopped(true);
                  setThinking(false);
                }}
              >
                停下
              </button>
            </div>
          </div>
        )}
        {stopped && <p className="mb-4 w-full text-sm text-[#5C5C5C]">已停下</p>}
        {error && <p className="mb-4 text-sm text-amber">{error}</p>}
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
        onSubmit={(text) => void start(text)}
        disabled={thinking}
        onNeedLogin={user ? undefined : needLogin}
        placeholder="输入消息，回车发送"
      />
    </div>
  );
}
