"use client";

import { usePathname } from "next/navigation";

const AUTH_PATHS = new Set(["/login", "/register"]);

export function AppMain({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isAuth = AUTH_PATHS.has(pathname);

  if (isAuth) {
    return <main className="min-h-screen w-full">{children}</main>;
  }

  return (
    <main className="min-h-screen lg:pl-[15.25rem]">
      <div className="w-full px-4 py-6 sm:px-6 lg:px-8 lg:py-7">{children}</div>
    </main>
  );
}
