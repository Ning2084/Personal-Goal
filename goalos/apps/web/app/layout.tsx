import { Suspense } from "react";
import type { Metadata } from "next";
import { Familjen_Grotesk } from "next/font/google";
import "./globals.css";
import { Nav } from "@/components/Nav";
import { AppMain } from "@/components/AppMain";
import { AuthProvider } from "@/lib/auth";
import { RequireAuth } from "@/components/RequireAuth";
import { AuthUnauthorizedBridge } from "@/components/AuthUnauthorizedBridge";

declare module "react" {
  interface HTMLAttributes<T> {
    writingsuggestions?: "true" | "false";
  }
}

const sans = Familjen_Grotesk({ subsets: ["latin"], variable: "--font-sans" });

export const metadata: Metadata = {
  title: "GoalOS — 生活任务 Agent",
  description: "五类默认任务：新闻、影视、小说、旅游、饭馆；支持长期对话与细化调整",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN" writingsuggestions="false">
      <body className={`${sans.variable} font-sans antialiased`}>
        <AuthProvider>
          <AuthUnauthorizedBridge />
          <Suspense fallback={null}><Nav /></Suspense>
          <AppMain>
            <RequireAuth>{children}</RequireAuth>
          </AppMain>
        </AuthProvider>
      </body>
    </html>
  );
}
