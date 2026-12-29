"use client";

import { useState } from "react";
import { api } from "@/lib/api";

const inputClass = "field w-full";

export function LocationField({
  value,
  onChange,
  placeholder,
}: {
  value: string;
  onChange: (v: string | undefined) => void;
  placeholder?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function locate() {
    setBusy(true);
    setError(null);
    try {
      if (!navigator.geolocation) {
        throw new Error("当前浏览器不支持定位，请直接填写商圈");
      }
      const pos = await new Promise<GeolocationPosition>((resolve, reject) => {
        navigator.geolocation.getCurrentPosition(resolve, reject, {
          enableHighAccuracy: true,
          timeout: 12000,
          maximumAge: 60_000,
        });
      });
      const found = await api.reverseGeocode(pos.coords.latitude, pos.coords.longitude);
      const address = (found.address || "").trim();
      if (!address) throw new Error("没有解析出地址，请直接填写");
      onChange(address);
    } catch (e) {
      const geo = e as GeolocationPositionError;
      if (typeof geo?.code === "number") {
        setError(geo.code === 1 ? "定位权限被拒绝，请允许定位或直接填写" : "定位失败，请直接填写商圈");
      } else {
        setError(String((e as Error).message || e));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <input
          className={inputClass}
          type="text"
          placeholder={placeholder}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
        <button
          type="button"
          className="shrink-0 rounded-md border border-line bg-sheet px-3 py-2.5 text-sm text-ink hover:bg-paper disabled:opacity-60"
          disabled={busy}
          onClick={() => void locate()}
        >
          {busy ? "定位中…" : "定位当前位置"}
        </button>
      </div>
      {error ? <p className="text-xs text-amber">{error}</p> : null}
    </div>
  );
}
