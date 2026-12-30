"use client";

export function DeleteConfirm({
  title,
  body,
  busy = false,
  onCancel,
  onConfirm,
}: {
  title: string;
  body: string;
  busy?: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/25 px-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-[0_16px_48px_rgba(0,0,0,0.18)]">
        <h2 className="text-lg font-medium text-ink">{title}</h2>
        <p className="mt-2 text-sm leading-6 text-[#5C5C5C]">{body}</p>
        <div className="mt-6 flex justify-end gap-2">
          <button
            type="button"
            className="rounded-full px-4 py-2 text-sm text-[#5C5C5C] hover:bg-[#F3F3F4]"
            onClick={onCancel}
          >
            取消
          </button>
          <button
            type="button"
            disabled={busy}
            className="rounded-full bg-[#1C1C1C] px-4 py-2 text-sm text-white disabled:opacity-40"
            onClick={onConfirm}
          >
            删除
          </button>
        </div>
      </div>
    </div>
  );
}
