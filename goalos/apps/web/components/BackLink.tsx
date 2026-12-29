import Link from "next/link";
import { clsx } from "clsx";

export const tactileClass =
  "group inline-flex h-8 items-center justify-center gap-1.5 rounded-md border border-[#DDD8CC] bg-[#FCFBF8] px-3 text-[13px] font-medium text-[#3D3A34] shadow-[0_1px_0_rgba(28,25,23,0.06)] transition hover:border-[#C4BDB0] hover:bg-white active:translate-y-[0.5px]";

export function BackMark() {
  return (
    <svg
      className="h-3.5 w-3.5 transition-transform group-hover:-translate-x-0.5"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      aria-hidden
    >
      <path d="M9.5 3.5 5 8l4.5 4.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function BackLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link href={href} prefetch className={tactileClass}>
      <BackMark />
      {children}
    </Link>
  );
}

export function TactileButton({
  className,
  children,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" className={clsx(tactileClass, className)} {...props}>
      {children}
    </button>
  );
}
