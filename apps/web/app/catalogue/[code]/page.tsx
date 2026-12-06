"use client";

import Link from "next/link";
import CapacityPanel from "./capacity-panel";
import MileagePanel from "./mileage-panel";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ReviewSummary, type Evaluation } from "../../review-summary";

type Course = { course_code: string; name_ko: string; name_en: string | null; credits: number | null;
  first_term: string | null; last_term: string | null };
type Section = { id: string; term: string; campus: string; section: string; lab: string; status: string;
  instructors: string | null; syllabus_available: boolean; rooms: string[];
  meeting_blocks: { day: string; starts_at: string | null; ends_at: string | null }[];
  observed_at: string | null; source: string | null };
type Reviews = { course: Evaluation; sections: { section_id: string; evaluation: Evaluation;
  operations: { teamwork: boolean | null; teamwork_source: string | null; grading_conflict: boolean } }[] };

export default function CourseDetail() {
  const { code } = useParams<{ code: string }>();
  const [data, setData] = useState<{ course: Course; items: Section[] } | null>(null);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [reviews, setReviews] = useState<Reviews | null>(null);
  const term = data?.course.last_term;
  useEffect(() => {
    const request = new AbortController();
    fetch(`/api/v1/catalog/courses/${encodeURIComponent(code)}`, { signal: request.signal })
      .then((response) => {
        if (!response.ok) throw new Error("catalogue_request_failed");
        return response.json();
      })
      .then((response) => { if (!request.signal.aborted) { setData(response.data); setFailed(false); } })
      .catch(() => { if (!request.signal.aborted) setFailed(true); });
    return () => request.abort();
  }, [code, retry]);
  useEffect(() => {
    if (!term) return;
    const request = new AbortController();
    fetch(`/api/v1/catalog/courses/${encodeURIComponent(code)}/reviews?term=${term}`, { signal: request.signal })
      .then((response) => response.ok ? response.json() : { data: null })
      .then((response) => { if (!request.signal.aborted) setReviews(response.data); })
      .catch(() => { if (!request.signal.aborted) setReviews(null); });
    return () => request.abort();
  }, [code, term]);

  return <main className="app-container space-y-5 py-8">
    <Link href="/catalogue" className="text-blue-900 underline">공식 개설과목 조회</Link>
    {data ? <>
      <header className="domain-panel grid gap-2">
      <h1 className="text-3xl font-bold text-[#142b50]">{data.course.course_code} {data.course.name_ko}</h1>
      {data.course.name_en && <p>{data.course.name_en}</p>}
      <p>{data.course.credits === null ? "학점 미확인" : `${data.course.credits}학점`}
        {" · "}{data.course.first_term ?? "최초 학기 미확인"} – {data.course.last_term ?? "최근 학기 미확인"}</p>
      </header>
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.65fr)]">
      <aside className="grid gap-4">
        <section className="domain-panel grid gap-2">
          <h2 className="text-lg font-semibold">강의 평가</h2>
          <ReviewSummary value={reviews?.course} />
        </section>
        <div className="app-surface p-4"><MileagePanel key={code} code={code} /></div>
      </aside>
      <section className="domain-panel grid gap-3">
      <h2 className="text-lg font-semibold">공식 분반 이력</h2>
      <ul className="space-y-2">{data.items.map((row) => {
        const review = reviews?.sections.find((item) => item.section_id === row.id);
        return <li className="border-b border-slate-200 pb-2" key={row.id}>
        <span className="font-semibold">{row.term} · {row.campus === "sinchon" ? "신촌" : "국제"} · {row.section}-{row.lab}</span>
        {" · "}{row.status === "open" ? "개설" : row.status === "cancelled" ? "폐강" : "확인 필요"}
        {" · "}{row.instructors || "교수 미확인"} · 계획서 {row.syllabus_available ? "보유" : "미확인"}
        <p className="text-sm text-slate-600">{row.meeting_blocks.map((meeting) => meeting.starts_at && meeting.ends_at
          ? `${meeting.day} ${meeting.starts_at}–${meeting.ends_at}` : `${meeting.day} 시간 미확인`).join(", ") || "수업시간 미확인"}
          {" · "}{row.rooms.join(", ") || "강의실 미확인"}</p>
        <CapacityPanel section={row.id} />
        {review && <ReviewSummary value={review.evaluation} />}
        {review?.operations.teamwork && <p>계획서 팀 프로젝트 · {review.operations.teamwork_source}</p>}
        {review?.operations.grading_conflict && <p>계획서의 평가 방식 확인 필요</p>}
      </li>; })}</ul>
      </section></div>
    </> : <p role={failed ? "alert" : "status"}>{failed ? "과목 정보를 불러오지 못했습니다." : "과목 조회 중"}
      {failed && <button className="ml-2 text-blue-900 underline" onClick={() => { setFailed(false); setRetry((value) => value + 1); }}>다시 조회</button>}</p>}
  </main>;
}
