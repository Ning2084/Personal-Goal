import { clsx } from "clsx";

export function Logo({
  mark = 36,
  className,
  wordClassName,
}: {
  mark?: number;
  className?: string;
  wordClassName?: string;
  tone?: "ink" | "light";
}) {
  return (
    <span className={clsx("inline-flex items-center gap-3 text-ink", className)} role="img" aria-label="GoalOS">
      <svg width={mark} height={mark} viewBox="0 0 40 40" aria-hidden="true">
        <rect x="0.75" y="0.75" width="38.5" height="38.5" fill="#FCFBF8" stroke="#1F1E1A" strokeWidth="1.5" />
        <path d="M12 11.5h16" fill="none" stroke="#1F1E1A" strokeWidth="1.5" />
        <path d="M12 20h10" fill="none" stroke="#1F1E1A" strokeWidth="1.5" />
        <path d="M12 28.5h16" fill="none" stroke="#1F1E1A" strokeWidth="1.5" />
        <circle cx="27.5" cy="20" r="3.25" fill="none" stroke="#1F1E1A" strokeWidth="1.5" />
      </svg>
      <span className={clsx("font-mono text-[13px] font-medium tracking-[0.18em]", wordClassName)}>GOALOS</span>
    </span>
  );
}
