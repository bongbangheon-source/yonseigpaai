type TermCredit = {
  listed: string; portal_accounted: string; earned: string; cumulative_earned: string;
  gpa: string | null; gpa_credits: string;
};

type CourseGrade = {
  id: string; course_code: string; course_name?: string; term: string; grade: string | null; status: string;
};

const seasons: Record<string, number> = { "1": 0, "3": 1, "2": 2, "4": 3 };

function termOrder(term: string) {
  const [year, semester] = term.split("-");
  return Number(year) * 4 + (seasons[semester] ?? 4);
}

export default function CreditHistory({ terms, courses }: { terms: Record<string, TermCredit>; courses: CourseGrade[] }) {
  const rows = Object.entries(terms).sort(([a], [b]) => termOrder(a) - termOrder(b));
  if (!rows.length) return <p className="text-sm text-slate-600">확정된 학기 기록이 없습니다.</p>;
  const earnedScale = Math.max(1, ...rows.map(([, item]) => Number(item.cumulative_earned)));
  const byTerm = new Map<string, CourseGrade[]>();
  for (const course of courses) {
    const group = byTerm.get(course.term);
    if (group) group.push(course);
    else byTerm.set(course.term, [course]);
  }

  return <div className="grid gap-4 sm:col-span-2">
    <section aria-label="학기별 학점과 평점 변화" className="grid gap-3">
      <h3 className="font-semibold">학기별 학점과 평점 변화</h3>
      <ul className="grid gap-2">
        {rows.map(([term, item]) => <li key={term} className="grid gap-2 rounded-lg bg-slate-50 p-3 sm:grid-cols-[6rem_1fr_1fr]">
          <strong>{term}</strong>
          <div className="grid gap-1 text-sm">
            <span>GPA {item.gpa ?? "산입 없음"}</span>
            {item.gpa !== null && <meter className="w-full" aria-label={`${term} GPA`} min={0} max={4.3} value={Number(item.gpa)} />}
          </div>
          <div className="grid gap-1 text-sm">
            <span>누적 취득 {item.cumulative_earned}학점</span>
            <meter className="w-full" aria-label={`${term} 누적 취득학점`} min={0} max={earnedScale} value={Number(item.cumulative_earned)} />
          </div>
        </li>)}
      </ul>
    </section>
    {rows.map(([term, item]) => <details key={term} className="rounded-lg border border-slate-200 p-3">
      <summary className="font-medium">{term} · 산입 신청 {item.portal_accounted}학점 · 취득 {item.earned}학점</summary>
      <p className="mt-2 text-sm">기록 {item.listed}학점 · 평점 산입 {item.gpa_credits}학점</p>
      <ul className="mt-2 grid gap-1 text-sm">
        {byTerm.get(term)?.map((course) => <li key={course.id}>
          {course.course_code}{course.course_name && ` · ${course.course_name}`} · {["registered", "in_progress"].includes(course.status)
            ? "수강 중" : course.grade ?? "확정 성적 없음"}
        </li>)}
      </ul>
    </details>)}
  </div>;
}
