"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { api, type LifeGoalKind } from "@/lib/api";
import { ExecutionTrail } from "@/components/ExecutionTrail";
import { createTask, runChatInBackground, type Step } from "@/lib/backgroundChat";
import { HourDateTimeField } from "@/components/HourDateTimeField";
import { LocationField } from "@/components/LocationField";
import { BackMark, tactileClass } from "@/components/BackLink";
import { Button } from "@/components/ui/button";
import {
  buildDescription,
  cadenceLabel,
  collectPreferences,
  FIELD_META,
  invalidRecoCount,
  type FieldMeta,
} from "@/lib/lifeGoalFields";

type FieldValue = string | string[] | number | boolean | undefined;
type FormValues = Record<string, FieldValue>;

const inputClass = "field w-full";

function ChipsField({
  meta,
  value,
  onChange,
}: {
  meta: FieldMeta;
  value: FieldValue;
  onChange: (v: FieldValue) => void;
}) {
  const presets = (meta.options || []).filter((o) => o !== "其他");
  const selected = Array.isArray(value) ? value : [];
  const presetOn = selected.filter((x) => presets.includes(x));
  const custom = selected.filter((x) => !presets.includes(x) && x !== "其他");
  const otherOn = meta.allowOther ? custom.length > 0 || selected.includes("其他") : false;
  const [otherText, setOtherText] = useState(custom.join("、"));

  function emit(nextPresets: string[], nextOther: string, forceOther: boolean) {
    const parts = [...nextPresets];
    const t = nextOther.trim();
    if (forceOther && t) parts.push(t);
    else if (forceOther && !t) parts.push("其他");
    onChange(parts);
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        {presets.map((opt) => {
          const on = presetOn.includes(opt);
          return (
            <button
              key={opt}
              type="button"
              onClick={() => {
                const next = on ? presetOn.filter((x) => x !== opt) : [...presetOn, opt];
                emit(next, otherText, otherOn);
              }}
              className={`choice ${on ? "choice-on" : ""}`}
            >
              {opt}
            </button>
          );
        })}
        {meta.allowOther && (
          <button
            type="button"
            onClick={() => {
              const nextOn = !otherOn;
              emit(presetOn, nextOn ? otherText : "", nextOn);
              if (!nextOn) setOtherText("");
            }}
            className={`choice ${otherOn ? "choice-on" : ""}`}
          >
            其他
          </button>
        )}
      </div>
      {meta.allowOther && otherOn && (
        <input
          className={inputClass}
          placeholder="请输入其他关注主题"
          value={otherText}
          onChange={(e) => {
            const t = e.target.value;
            setOtherText(t);
            emit(presetOn, t, true);
          }}
        />
      )}
    </div>
  );
}

function FieldInput({
  meta,
  value,
  onChange,
  cadenceOptions,
}: {
  meta: FieldMeta;
  value: FieldValue;
  onChange: (v: FieldValue) => void;
  cadenceOptions?: string[];
}) {
  if (meta.key === "cadence" && cadenceOptions?.length) {
    return (
      <select
        className={inputClass}
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange(e.target.value || undefined)}
      >
        <option value="">请选择</option>
        {cadenceOptions.map((c) => (
          <option key={c} value={c}>
            {cadenceLabel(c)}
          </option>
        ))}
      </select>
    );
  }

  if (meta.control === "chips" && meta.options?.length) {
    return (
      <ChipsField meta={meta} value={value} onChange={onChange} />
    );
  }

  if (meta.control === "select" && (meta.optionPairs?.length || meta.options?.length)) {
    const pairs =
      meta.optionPairs ||
      (meta.options || []).map((opt) => ({ value: opt, label: opt }));
    return (
      <select
        className={inputClass}
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange(e.target.value || undefined)}
      >
        <option value="" disabled hidden>
          请选择
        </option>
        {pairs.map((opt) => (
          <option key={opt.value} value={opt.value}>
            {opt.label}
          </option>
        ))}
      </select>
    );
  }

  if (meta.control === "textarea") {
    return (
      <textarea
        className={`${inputClass} min-h-24`}
        placeholder={meta.placeholder}
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  }

  if (meta.control === "number") {
    return (
      <input
        className={inputClass}
        type="number"
        min={meta.min ?? 0}
        max={meta.max}
        placeholder={meta.placeholder}
        value={typeof value === "number" ? value : typeof value === "string" ? value : ""}
        onChange={(e) => {
          const v = e.target.value;
          onChange(v === "" ? undefined : Number(v));
        }}
      />
    );
  }

  if (meta.control === "datetime") {
    return (
      <HourDateTimeField
        value={typeof value === "string" ? value : ""}
        onChange={onChange}
      />
    );
  }

  if (meta.key === "location") {
    return (
      <LocationField
        value={typeof value === "string" ? value : ""}
        placeholder={meta.placeholder}
        onChange={onChange}
      />
    );
  }

  return (
    <input
      className={inputClass}
      type="text"
      placeholder={meta.placeholder}
      value={typeof value === "string" ? value : ""}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

function FieldBlock({
  keys,
  values,
  setValues,
  cadenceOptions,
  required,
}: {
  keys: string[];
  values: FormValues;
  setValues: (fn: (prev: FormValues) => FormValues) => void;
  cadenceOptions?: string[];
  required?: boolean;
}) {
  return (
    <div className="space-y-5">
      {keys.map((key) => {
        const meta = FIELD_META[key] || {
          key,
          label: key,
          control: "text" as const,
        };
        return (
          <label key={key} className="block space-y-2">
            <div className="flex flex-wrap items-baseline gap-2">
              <span className="text-sm font-medium text-ink">
                {meta.label}
                {required ? <span className="text-amber"> *</span> : null}
              </span>
              {meta.hint && <span className="text-xs text-muted">{meta.hint}</span>}
            </div>
            <FieldInput
              meta={meta}
              value={values[key]}
              cadenceOptions={cadenceOptions}
              onChange={(v) => setValues((prev) => ({ ...prev, [key]: v }))}
            />
          </label>
        );
      })}
    </div>
  );
}

function DailyFocusRow({ on, onChange }: { on: boolean; onChange: (next: boolean) => void }) {
  return (
    <label className="flex items-start gap-3 border-t border-line pt-5">
      <input
        type="checkbox"
        className="mt-1 h-4 w-4 accent-[#1F4E3D]"
        checked={on}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>
        <span className="text-sm font-medium text-ink">每天发送任务重点</span>
        <span className="mt-1 block text-xs leading-relaxed text-muted">
          可选。按每周要完成的事，每天发一条新的重点，不重复。这一周超时还没核对就不再发；提前核对完成后，改为发下一周。发到已设置的邮箱。
        </span>
      </span>
    </label>
  );
}

function isFilled(v: FieldValue): boolean {
  if (v === undefined || v === "") return false;
  if (Array.isArray(v)) return v.length > 0;
  return true;
}

export default function CreatePage() {
  const [kinds, setKinds] = useState<LifeGoalKind[]>([]);
  const [selectedKind, setSelectedKind] = useState<string | null>(null);
  const [values, setValues] = useState<FormValues>({});
  const [showOptional, setShowOptional] = useState(false);
  const [busy, setBusy] = useState(false);
  const [steps,setSteps] = useState<Step[]>([]);
  const [error, setError] = useState<string | null>(null);
  const router = useRouter();

  useEffect(() => {
    api
      .listLifeGoalKinds()
      .then(setKinds)
      .catch((e) => setError(String((e as Error).message || e)));
  }, []);

  const selected = useMemo(
    () => kinds.find((k) => k.kind === selectedKind) || null,
    [kinds, selectedKind]
  );

  function openConfig(kind: string) {
    const profile = kinds.find((k) => k.kind === kind);
    setSelectedKind(kind);
    setShowOptional(kind === "novel_reco" || kind === "media_reco");
    setError(null);
    const init: FormValues = {};
    if (profile?.default_cadence) init.cadence = profile.default_cadence;
    if (kind === "news_brief") {
      init.region = "中国";
      init.language = "中文";
    }
    if (kind === "novel_reco" || kind === "media_reco") init.reco_count = 5;
    setValues(init);
  }

  function missingRequired(): string[] {
    if (!selected) return [];
    return selected.required_fields.filter((k) => {
      const v = values[k];
      if (k === "topics" && Array.isArray(v)) {
        const meaningful = v.filter((x) => x && x !== "其他");
        return meaningful.length === 0;
      }
      return !isFilled(v);
    });
  }

  async function onCreate() {
    if (!selected) return;
    const missing = missingRequired();
    if (missing.length) {
      setError(`请填写必填项：${missing.map((k) => FIELD_META[k]?.label || k).join("、")}`);
      return;
    }
    const countError =
      selected.kind === "novel_reco" || selected.kind === "media_reco"
        ? invalidRecoCount(values.reco_count)
        : null;
    if (countError) {
      setError(countError);
      return;
    }
    if (selected.kind === "learn_tech") {
      const weeks = Number(values.week_count);
      if (!Number.isInteger(weeks) || weeks < 2 || weeks > 24) {
        setError("周数请填 2 到 24 的整数。");
        return;
      }
    }
    setBusy(true);
    setError(null);
    try {
      const order = [...selected.required_fields, ...selected.optional_fields];
      const description = buildDescription(selected.title_zh, values, order);
      const preferences = collectPreferences(values, order);
      const life_config = {
        preferences,
        cadence: typeof values.cadence === "string" ? values.cadence : selected.default_cadence,
      };
      setSteps([]);
      const goal = await createTask(description, selected.kind, new AbortController(), setSteps, life_config);
      void runChatInBackground(goal.id, description).catch(() => undefined);
      router.push(`/goals/${goal.id}`);
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  }

  /* —— 列表：一行一个任务 —— */
  if (!selected) {
    return (
      <div className="space-y-8">
        <div className="border-b border-line pb-5">
          <h1 className="page-title">创建任务</h1>
          <p className="page-lead">选择一类任务进入配置。必填和可选项分开填写。</p>
        </div>

        {error && <p className="text-sm text-amber">{error}</p>}

        <div className="space-y-2.5">
          {kinds.map((k) => (
            <button
              key={k.kind}
              type="button"
              onClick={() => openConfig(k.kind)}
              className="group flex w-full items-center gap-4 rounded-card border border-line bg-sheet px-4 py-4 text-left shadow-paper transition hover:bg-white"
            >
              <div className="min-w-0 flex-1">
                <div className="text-[15px] font-medium text-ink">{k.title_zh}</div>
                <div className="mt-1 text-sm text-muted">{k.summary_zh}</div>
              </div>
              <div className="hidden shrink-0 font-mono text-[11px] tabular-nums text-faint sm:block">
                {cadenceLabel(k.default_cadence)}
                <span className="mx-2">/</span>
                {k.tone === "rigorous" ? "严谨" : "体验向"}
              </div>
              <span className="shrink-0 text-sm text-muted transition group-hover:translate-x-0.5 group-hover:text-ink">
                配置 →
              </span>
            </button>
          ))}
          {!kinds.length && !error && (
            <p className="px-5 py-8 text-sm text-muted">正在加载任务类型…</p>
          )}
        </div>
      </div>
    );
  }

  /* —— 配置：必填 + 可选 —— */
  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <button
            type="button"
            className={tactileClass}
            onClick={() => {
              setSelectedKind(null);
              setValues({});
              setError(null);
            }}
          >
            <BackMark />
            返回任务列表
          </button>
          <h1 className="page-title mt-3">{selected.title_zh}</h1>
          <p className="page-lead">{selected.summary_zh}</p>
        </div>
      </div>

      <section className="panel p-6">
        <h2 className="text-sm font-medium text-ink">必要信息</h2>
        <p className="mt-1 text-xs text-muted">创建前填写，用来生成针对性方案。</p>
        <div className="mt-5">
          <FieldBlock
            keys={selected.required_fields}
            values={values}
            setValues={setValues}
            cadenceOptions={selected.cadence_options}
            required
          />
          {selected.kind === "learn_tech" ? (
            <div className="mt-5">
              <DailyFocusRow
                on={values.daily_focus === true}
                onChange={(on) => setValues((prev) => ({ ...prev, daily_focus: on ? true : undefined }))}
              />
            </div>
          ) : null}
        </div>
      </section>

      {selected.kind !== "learn_tech" ? <section className="panel p-6">
        <button
          type="button"
          className="flex w-full items-center justify-between text-left"
          onClick={() => setShowOptional((v) => !v)}
        >
          <div>
            <h2 className="text-sm font-medium text-ink">个性化（可选）</h2>
            <p className="mt-1 text-xs text-muted">之后还能改。现在跳过也可以创建。</p>
          </div>
          <span className="text-sm text-muted">{showOptional ? "收起" : "展开"}</span>
        </button>
        {showOptional && (
          <div className="mt-5 border-t border-line pt-5">
            <FieldBlock
              keys={selected.optional_fields.filter((k) => !selected.required_fields.includes(k))}
              values={values}
              setValues={setValues}
              cadenceOptions={selected.cadence_options}
            />
          </div>
        )}
      </section> : null}

      {error && <p className="text-sm text-amber">{error}</p>}

      <div className="flex flex-wrap gap-3">
        {busy && <ExecutionTrail steps={steps} running/>}
        <Button disabled={busy} onClick={() => void onCreate()}>
          {busy ? "创建中…" : "创建任务"}
        </Button>
        <Button
          variant="outline"
          disabled={busy}
          onClick={() => {
            setSelectedKind(null);
            setValues({});
          }}
        >
          取消
        </Button>
      </div>
    </div>
  );
}
