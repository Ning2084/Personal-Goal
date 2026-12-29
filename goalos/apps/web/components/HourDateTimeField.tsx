"use client";

import { useEffect, useState } from "react";

const inputClass = "field";

const HOURS = Array.from({ length: 24 }, (_, h) => String(h).padStart(2, "0"));

/** 只保留日期和小时，分钟一律视为 00。 */
export function splitHourStamp(raw: string): { date: string; hour: string } {
  const m = raw.trim().match(/^(\d{4}-\d{2}-\d{2})[T\s](\d{1,2})/);
  if (!m) return { date: "", hour: "" };
  const hourNum = Number(m[2]);
  if (!Number.isInteger(hourNum) || hourNum < 0 || hourNum > 23) return { date: m[1], hour: "" };
  return { date: m[1], hour: String(hourNum).padStart(2, "0") };
}

export function joinHourStamp(date: string, hour: string): string | undefined {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !/^\d{2}$/.test(hour)) return undefined;
  return `${date} ${hour}:00`;
}

export function HourDateTimeField({
  value,
  onChange,
}: {
  value: string;
  onChange: (v: string | undefined) => void;
}) {
  const parsed = splitHourStamp(value);
  const [date, setDate] = useState(parsed.date);
  const [hour, setHour] = useState(parsed.hour);

  useEffect(() => {
    if (!value) return;
    const next = splitHourStamp(value);
    setDate(next.date);
    setHour(next.hour);
  }, [value]);

  function emit(nextDate: string, nextHour: string) {
    setDate(nextDate);
    setHour(nextHour);
    onChange(joinHourStamp(nextDate, nextHour));
  }
  return (
    <div className="flex gap-2">
      <input
        className="field min-w-0 flex-1"
        type="date"
        value={date}
        onChange={(e) => emit(e.target.value, hour)}
      />
      <select
        className={`${inputClass} w-32 shrink-0`}
        value={hour}
        onChange={(e) => emit(date, e.target.value)}
        aria-label="小时"
      >
        <option value="">小时</option>
        {HOURS.map((h) => (
          <option key={h} value={h}>
            {h}:00
          </option>
        ))}
      </select>
    </div>
  );
}
