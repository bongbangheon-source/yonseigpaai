import Link from "next/link";

export default function Home() {
  return <main className="app-container grid gap-8 py-8 md:py-14">
    <section className="app-surface grid items-center gap-8 px-6 py-10 md:grid-cols-[1.2fr_0.8fr] md:px-12 md:py-14">
      <div className="grid max-w-2xl justify-items-start gap-5">
        <h1 className="text-[clamp(2.2rem,5vw,4.4rem)] leading-[1.08] font-bold tracking-tight text-[#142b50]">
          내 학사 기록에서<br />다음 학기까지
        </h1>
        <p className="max-w-lg text-base leading-relaxed text-slate-700 md:text-lg">
          취득학점과 졸업요건을 확인하고, 공식 개설과목으로 시간표와 수강신청 전략을 세우세요.
        </p>
        <div className="flex flex-wrap gap-3">
          <Link href="/study" className="workspace-button inline-flex items-center">AI 학사관리 시작</Link>
          <Link href="/catalogue" className="rounded-xl border border-slate-300 px-5 py-3 font-semibold text-[#142b50]">공식 개설과목 조회</Link>
        </div>
      </div>
      <nav aria-label="학사관리 흐름" className="rounded-2xl bg-[#eaf1fc] p-5 sm:p-7">
        <ul className="divide-y divide-[#cddcee] text-[#142b50]">
          {[["학사자료 등록", "records", "학점취득현황과 이수내역 검토"],
            ["졸업 진단", "graduation", "확정 이수와 수강 중 예상 이수 확인"],
            ["시간표와 수강신청", "timetable", "공강·필수과목·신청 유형을 반영"]].map(([title, part, detail]) =>
            <li key={part}><Link className="grid gap-1 rounded-lg py-4 hover:underline" href={`/study#study-${part}`}>
              <strong>{title}</strong><span className="text-sm text-slate-700">{detail}</span>
            </Link></li>)}
        </ul>
      </nav>
    </section>
  </main>;
}
