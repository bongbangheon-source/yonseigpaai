import type { Metadata } from "next";
import type { ReactNode } from "react";
import Link from "next/link";
import { WorkspaceSession } from "./workspace-session";

import "./globals.css";

export const metadata: Metadata = {
  title: "Yonsei AI Planner",
  description: "학사 기록, 졸업요건과 공식 개설과목으로 수강계획을 세우세요.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="ko">
      <body>
        <a className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:bg-white focus:p-3"
          href="#site-content">본문으로 건너뛰기</a>
        <header className="site-top">
          <div className="app-container flex min-h-16 flex-wrap items-center justify-between gap-x-8 gap-y-1 py-2">
            <Link href="/" className="whitespace-nowrap py-2 text-lg font-bold tracking-tight">Yonsei AI Planner</Link>
            <nav aria-label="주 메뉴" className="flex flex-wrap items-center gap-x-6 text-sm font-semibold">
              <Link className="py-3" href="/study">내 학사관리</Link>
              <Link className="py-3" href="/catalogue">강의 탐색</Link>
              <Link className="py-3" href="/study#study-assistant">AI 학사 상담</Link>
            </nav>
          </div>
        </header>
        <div id="site-content" tabIndex={-1}><WorkspaceSession>{children}</WorkspaceSession></div>
        <footer className="app-container flex flex-wrap justify-between gap-2 py-6 text-sm text-slate-600">
          <span>Yonsei AI Planner · 독립 학사관리 도구</span>
          <Link className="underline" href="/guide">자료 출처 및 이용 안내</Link>
        </footer>
      </body>
    </html>
  );
}
