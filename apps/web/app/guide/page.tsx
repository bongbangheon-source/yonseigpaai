import Link from "next/link";

export default function Guide() {
  return <main className="app-container max-w-4xl py-8 md:py-12">
    <div className="app-surface grid gap-6 p-6 md:p-9">
      <h1 className="text-3xl font-bold text-[#142b50]">자료 출처 및 이용 안내</h1>
      <section className="grid gap-2">
        <h2 className="text-xl font-semibold">학사자료</h2>
        <p>서울 경제학부의 지원 학번과 졸업 경로를 기준으로 진단합니다. 학점취득현황은 졸업요건별 충족 상황을, 전체 이수내역은 과목과 성적을 확인하는 자료입니다.</p>
        <p>학생이 검토하고 확정한 기록은 개인 프로필에 저장됩니다. 업로드한 원본은 보관하지 않습니다.</p>
      </section>
      <section className="grid gap-2">
        <h2 className="text-xl font-semibold">공식 개설과 수강신청</h2>
        <p>개설과목과 과거 신청 집계는 연세포탈 공식 관측에 근거합니다. 최신 수강 가능 여부는 신청 전에 공식 편람에서 확인하세요.</p>
        <a className="justify-self-start underline" href="https://portal.yonsei.ac.kr/">연세포탈</a>
      </section>
      <section className="grid gap-2">
        <h2 className="text-xl font-semibold">지원 범위</h2>
        <p>AI 상담은 공식 자료와 계산 도구를 사용하는 BASIC입니다. 실제 생성형 답변, 승인된 강의평 점수, 개인별 배정 성공 확률은 현재 제공하지 않습니다.</p>
      </section>
      <Link href="/study#study-overview" className="justify-self-start font-semibold underline">학사관리로 돌아가기</Link>
    </div>
  </main>;
}
