/** 未读数：陶土色实心章，侧栏和收件箱标题共用。 */
export function UnreadCount({ count, size = "nav" }: { count: number; size?: "nav" | "title" }) {
  if (!Number.isFinite(count) || count <= 0) return null;
  const text = count > 99 ? "99+" : String(count);
  const box =
    size === "title"
      ? "h-7 min-w-7 px-2 text-[15px]"
      : "h-6 min-w-6 px-1.5 text-[13px]";
  return (
    <span
      className={`inline-flex items-center justify-center rounded-full bg-[#9C3D24] font-semibold tabular-nums leading-none text-white shadow-[0_1px_0_rgba(28,25,23,0.16)] ${box}`}
      aria-label={`${count} 条未读`}
    >
      {text}
    </span>
  );
}
