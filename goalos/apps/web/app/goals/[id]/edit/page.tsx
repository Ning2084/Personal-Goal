"use client";

import { useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { api, type Goal, type LifeGoalKind } from "@/lib/api";
import { HourDateTimeField } from "@/components/HourDateTimeField";
import { LocationField } from "@/components/LocationField";
import { BackMark, tactileClass } from "@/components/BackLink";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  buildDescription,
  cadenceLabel,
  collectPreferences,
  FIELD_META,
  invalidRecoCount,
  type FieldMeta,
} from "@/lib/lifeGoalFields";
import { statusLabel } from "@/lib/labels";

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
            setOtherText(e.target.value);
            emit(presetOn, e.target.value, true);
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
    return <ChipsField meta={meta} value={value} onChange={onChange} />;
  }
  if (meta.control === "select" && (meta.optionPairs?.length || meta.options?.length)) {
    const pairs =
      meta.optionPairs || (meta.options || []).map((opt) => ({ value: opt, label: opt }));
    return (
      <select
        className={inputClass}
        value={value !== undefined && value !== null ? String(value) : ""}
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
        onChange={(e) => onChange(e.target.value === "" ? undefined : Number(e.target.value))}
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
  if (Array.isArray(v)) return v.filter((x) => x && x !== "其他").length > 0;
  return true;
}

export default function EditGoalPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [goal, setGoal] = useState<Goal | null>(null);
  const [profile, setProfile] = useState<LifeGoalKind | null>(null);
  const [values, setValues] = useState<FormValues>({});
  const [scheduleYmd, setScheduleYmd] = useState("");
  const [showOptional, setShowOptional] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function toYmdDisplay(raw: string | undefined | null): string {
    if (!raw) return "";
    const d = new Date(String(raw));
    if (Number.isNaN(d.getTime())) {
      const m = String(raw).match(/^(\d{4})[.-](\d{1,2})[.-](\d{1,2})/);
      if (m) return `${m[1]}.${Number(m[2])}.${Number(m[3])}`;
      return "";
    }
    return `${d.getFullYear()}.${d.getMonth() + 1}.${d.getDate()}`;
  }

  useEffect(() => {
    if (!params.id) return;
    Promise.all([api.getGoal(params.id), api.listLifeGoalKinds()])
      .then(([g, kinds]) => {
        setGoal(g);
        const p = kinds.find((k) => k.kind === g.kind) || null;
        setProfile(p);
        const prefs = (g.life_config?.preferences || {}) as FormValues;
        const init: FormValues = { ...prefs };
        delete init.inbox_keep;
        if (g.life_config?.cadence && !init.cadence) init.cadence = String(g.life_config.cadence);
        if (g.kind === "learn_tech" && !init.goal_text && typeof init.tech_name === "string") {
          init.goal_text = init.tech_name;
        }
        if (init.daily_focus === "开启" || init.daily_focus === "true") init.daily_focus = true;
        if ((g.kind === "media_reco" || g.kind === "novel_reco") && init.reco_count == null) {
          const hot = Number(init.hot_count);
          const niche = Number(init.niche_count);
          const sum = (Number.isFinite(hot) && hot > 0 ? hot : 0) + (Number.isFinite(niche) && niche > 0 ? niche : 0);
          if (sum > 0) init.reco_count = sum;
        }
        setValues(init);
        const anchor =
          (typeof g.life_config?.schedule_anchor === "string" && g.life_config.schedule_anchor) ||
          g.created_at;
        setScheduleYmd(toYmdDisplay(anchor));
      })
      .catch((e) => setError(String((e as Error).message || e)));
  }, [params.id]);

  const requiredKeys = useMemo(() => profile?.required_fields || [], [profile]);
  const optionalKeys = useMemo(
    () => (profile?.optional_fields || []).filter((k) => !requiredKeys.includes(k)),
    [profile, requiredKeys]
  );

  async function onSave() {
    if (!goal || !profile) return;
    const missing = requiredKeys.filter((k) => !isFilled(values[k]));
    if (missing.length) {
      setError(`请填写必填项：${missing.map((k) => FIELD_META[k]?.label || k).join("、")}`);
      return;
    }
    const countError =
      goal.kind === "novel_reco" || goal.kind === "media_reco" ? invalidRecoCount(values.reco_count) : null;
    if (countError) {
      setError(countError);
      return;
    }
    if (goal.kind === "learn_tech") {
      const weeks = Number(values.week_count);
      if (!Number.isInteger(weeks) || weeks < 2 || weeks > 24) {
        setError("周数请填 2 到 24 的整数。");
        return;
      }
    }
    const ymd = scheduleYmd.trim();
    if (ymd && !/^\d{4}[.-]\d{1,2}[.-]\d{1,2}$/.test(ymd)) {
      setError("周期时间戳格式应为 2026.12.16 或 2026-12-16");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const order = [...requiredKeys, ...optionalKeys];
      const description = buildDescription(profile.title_zh, values, order);
      const preferences: Record<string, unknown> = {
        ...((goal.life_config?.preferences || {}) as Record<string, unknown>),
        ...collectPreferences(values, order),
      };
      if (goal.kind === "learn_tech" && values.daily_focus !== true) delete preferences.daily_focus;
      const keptConfig = { ...(goal.life_config || {}) };
      delete keptConfig.inbox_keep;
      const life_config: Record<string, unknown> = {
        ...keptConfig,
        preferences,
        cadence: typeof values.cadence === "string" ? values.cadence : goal.life_config?.cadence,
      };
      if (ymd) {
        life_config.schedule_anchor = ymd.replace(/-/g, ".");
      }
      await api.updateGoal(goal.id, {
        title: goal.title,
        description,
        life_config,
      });
      router.push(`/goals/${goal.id}`);
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  }

  if (!goal || !profile) {
    return <Card>{error || "加载中…"}</Card>;
  }

  return (
    <div className="space-y-8">
      <div>
        <button type="button" className={tactileClass} onClick={() => router.push(`/goals/${goal.id}`)}>
          <BackMark />
          返回任务
        </button>
        <h1 className="page-title mt-3">编辑任务</h1>
        <p className="page-lead">{profile.title_zh}</p>
      </div>

      <section className="panel p-5">
        <h2 className="text-sm font-medium text-ink">任务状态</h2>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          创建时间和任务状态不在这里改，由启动、暂停等操作更新。周期时间戳可以改，例如 2026.12.16；暂停时也会写成当天。
        </p>
        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <div className="space-y-1">
            <div className="text-sm font-medium text-ink">创建时间</div>
            <div className="rounded-md border border-line bg-paper px-3 py-2.5 text-sm text-muted">
              {goal.created_at ? new Date(goal.created_at).toLocaleString() : "—"}
            </div>
          </div>
          <label className="block space-y-1">
            <span className="text-sm font-medium text-ink">周期时间戳</span>
            <input
              className={inputClass}
              type="text"
              inputMode="numeric"
              placeholder="2026.12.16"
              value={scheduleYmd}
              onChange={(e) => setScheduleYmd(e.target.value)}
            />
          </label>
          <div className="space-y-1 sm:col-span-2">
            <div className="text-sm font-medium text-ink">当前状态</div>
            <div className="rounded-md border border-line bg-paper px-3 py-2.5 text-sm text-muted">
              {statusLabel(goal.status)}
            </div>
          </div>
        </div>
      </section>

      <section className="panel p-6">
        <h2 className="text-sm font-medium text-ink">必要信息</h2>
        <div className="mt-5 space-y-5">
          {requiredKeys.map((key) => {
            const meta = FIELD_META[key] || { key, label: key, control: "text" as const };
            return (
              <label key={key} className="block space-y-2">
                <div className="flex flex-wrap items-baseline gap-2">
                  <span className="text-sm font-medium text-ink">
                    {meta.label}
                    <span className="text-amber"> *</span>
                  </span>
                  {meta.hint ? <span className="text-xs text-muted">{meta.hint}</span> : null}
                </div>
                <FieldInput
                  meta={meta}
                  value={values[key]}
                  cadenceOptions={profile.cadence_options}
                  onChange={(v) => setValues((prev) => ({ ...prev, [key]: v }))}
                />
              </label>
            );
          })}
          {goal.kind === "learn_tech" ? (
            <DailyFocusRow
              on={values.daily_focus === true}
              onChange={(on) => setValues((prev) => ({ ...prev, daily_focus: on ? true : undefined }))}
            />
          ) : null}
        </div>
      </section>

      {goal.kind !== "learn_tech" ? <section className="panel p-6">
        <button
          type="button"
          className="flex w-full items-center justify-between text-left"
          onClick={() => setShowOptional((v) => !v)}
        >
          <h2 className="text-sm font-medium text-ink">个性化（可选）</h2>
          <span className="text-sm text-muted">{showOptional ? "收起" : "展开"}</span>
        </button>
        {showOptional && (
          <div className="mt-5 space-y-5 border-t border-line pt-5">
            {optionalKeys.map((key) => {
              const meta = FIELD_META[key] || { key, label: key, control: "text" as const };
              return (
                <label key={key} className="block space-y-2">
                  <div className="flex flex-wrap items-baseline gap-2">
                    <span className="text-sm font-medium text-ink">{meta.label}</span>
                    {meta.hint ? <span className="text-xs text-muted">{meta.hint}</span> : null}
                  </div>
                  <FieldInput
                    meta={meta}
                    value={values[key]}
                    cadenceOptions={profile.cadence_options}
                    onChange={(v) => setValues((prev) => ({ ...prev, [key]: v }))}
                  />
                </label>
              );
            })}
          </div>
        )}
      </section> : null}

      {error && <p className="text-sm text-amber">{error}</p>}
      <div className="flex gap-3">
        <Button disabled={busy} onClick={() => void onSave()}>
          {busy ? "保存中…" : "保存修改"}
        </Button>
        <Button variant="outline" disabled={busy} onClick={() => router.push(`/goals/${goal.id}`)}>
          取消
        </Button>
      </div>
    </div>
  );
}
