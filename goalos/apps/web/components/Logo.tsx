import { clsx } from "clsx";

/** 首页标题旁的标记：完整的 GoalOS，用正文同一套字体，不再套等宽字和细边框。 */
export function Logo({ className }: { className?: string }) {
  return (
    <span
      role="img"
      aria-label="GoalOS"
      className={clsx(
        "inline-flex h-10 shrink-0 items-center rounded-[10px] bg-[#1F4E3D] px-3.5 font-sans text-[16px] font-semibold leading-none tracking-[-0.03em] text-[#F4F1EA]",
        className,
      )}
    >
      GoalOS
    </span>
  );
}
