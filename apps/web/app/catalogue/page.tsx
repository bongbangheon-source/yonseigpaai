"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

type Meeting = {
  day: string;
  start_period: number;
  end_period: number;
  starts_at: string | null;
  ends_at: string | null;
};

type Section = {
  id: string;
  course_code: string;
  name: string;
  term: string;
  campus: "sinchon" | "international";
  section: string;
  lab: string;
  status: string;
  evidence: string;
  credits: number;
  category: string | null;
  instructors: string | null;
  meeting_blocks: Meeting[];
  rooms: string[];
  schedule_state: string;
  syllabus_available: boolean;
  syllabus: { assessment_status: string | null } | null;
  official_quota: number | null;
};

type Catalogue = {
  terms: string[];
  latest_observed_term: string | null;
  registration_status: string;
  items: Section[];
};

const labels = { sinchon: "신촌", international: "국제" };
const pageSize = 40;
const input = "rounded border border-slate-400 px-3 py-2";
const action = "rounded border border-blue-800 px-3 py-2 text-blue-900 disabled:opacity-40";

function timeLabel(row: Section) {
  const times = row.meeting_blocks.map((block) => {
    const periods = block.start_period === block.end_period
      ? `${block.start_period}교시` : `${block.start_period}–${block.end_period}교시`;
    return `${block.day} ${periods}${block.starts_at && block.ends_at ? ` (${block.starts_at}–${block.ends_at})` : ""}`;
  });
  if (row.schedule_state === "online_video") times.unshift("동영상 강의 · 실제 접속 시간 미확인");
  if (row.schedule_state === "partially_unparsed") times.push("일부 시간 미확인");
  return times.join(", ") || "미확인";
}

export default function CataloguePage() {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [data, setData] = useState<Catalogue | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState<Section[]>([]);

  useEffect(() => {
    const abort = new AbortController();
    const params = new URLSearchParams(query);
    params.set("limit", String(pageSize));
    params.set("offset", String(page * pageSize));
    async function load() {
      setLoading(true);
      setError(false);
      try {
        const result = await fetch(`/api/v1/catalog/sections?${params}`, { signal: abort.signal });
        if (!result.ok) throw new Error("catalogue_request_failed");
        const resultData = await result.json() as { data: Catalogue };
        setData(resultData.data);
      } catch {
        if (!abort.signal.aborted) setError(true);
      } finally {
        if (!abort.signal.aborted) setLoading(false);
      }
    }
    void load();
    return () => abort.abort();
  }, [query, page, retry]);

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const params = new URLSearchParams();
    for (const [key, value] of new FormData(event.currentTarget)) {
      if (typeof value === "string" && value.trim()) {
        params.set(key, key === "department" ? value.trim().toUpperCase() : value.trim());
      }
    }
    setPage(0);
    setQuery(params.toString());
  }

  return (
    <main className="app-container space-y-5 py-8">
      <header className="study-topbar flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight">공식 개설과목 조회</h1>
          <p className="text-sm text-slate-700">최신 확보 학기 {data?.latest_observed_term ?? "미확인"} · 수강신청 가능 기간 미확인</p>
        </div>
        <Link className="text-sm font-semibold text-blue-900 underline" href="/study">AI 학사 워크스페이스</Link>
      </header>
      <form className="domain-panel catalogue-filters" onSubmit={search} aria-label="공식 과목 검색">
        <label className="grid gap-1">학기
          <select aria-label="학기" className={input} name="term" defaultValue="">
            <option value="">전체</option>
            {data?.terms.map((term) => <option key={term}>{term}</option>)}
          </select>
        </label>
        <label className="grid gap-1">과목명 또는 학정번호
          <input className={input} name="q" maxLength={80} />
        </label>
        <label className="grid gap-1">교수명
          <input className={input} name="professor" maxLength={80} />
        </label>
        <label className="grid gap-1">학과 코드
          <input className={`${input} w-32`} name="department" pattern="[A-Za-z0-9_\-]{1,32}" maxLength={32} />
        </label>
        <label className="grid gap-1">학점
          <input className={`${input} w-24`} name="credits" type="number" min={0} max={100} step="any" />
        </label>
        <label className="grid gap-1">캠퍼스
          <select aria-label="캠퍼스" className={input} name="campus" defaultValue="">
            <option value="">전체</option>
            <option value="sinchon">신촌</option>
            <option value="international">국제</option>
          </select>
        </label>
        <label className="flex items-center gap-2 py-2">
          <input type="checkbox" name="history" value="true" /> 폐강 이력 포함
        </label>
        <button className="workspace-button" type="submit">검색</button>
      </form>
      {selected.length > 0 && <section className="domain-panel grid gap-3" aria-label="분반 비교">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-bold">분반 비교 · {selected.length}/3</h2>
          <button className="text-sm text-blue-800 underline" type="button" onClick={() => setSelected([])}>선택 지우기</button>
        </div>
        <ul className="grid gap-3 lg:grid-cols-3">{selected.map((row) => <li key={row.id} className="grid gap-2 rounded-xl border border-slate-200 p-4 text-sm">
          <Link href={`/catalogue/${row.course_code}`} className="font-bold text-blue-900 underline">{row.name} · {row.course_code}-{row.section}-{row.lab}</Link>
          <p>{row.term} · {labels[row.campus]} · {row.credits}학점</p>
          <p>{row.instructors || "교수 미확인"} · {timeLabel(row)}</p>
          <p>{row.status === "open" ? "개설" : row.status === "cancelled" ? "폐강" : "확인 필요"}
            {" · "}{row.official_quota === null ? "정원 미확인" : `과거 공식 정원 ${row.official_quota}명`}</p>
          <button type="button" className="justify-self-start text-sm underline" onClick={() => setSelected(selected.filter((item) => item.id !== row.id))}>비교에서 빼기</button>
        </li>)}</ul>
      </section>}
      {loading ? <p role="status">조회 중</p> : error ? <p role="alert">개설과목을 불러오지 못했습니다.
        <button className="ml-2 text-blue-900 underline" onClick={() => setRetry((value) => value + 1)}>다시 조회</button></p>
        : data?.items.length ? (
          <>
            <div className="table-scroll rounded-2xl border border-slate-200 bg-white" tabIndex={0} role="region" aria-label="공식 개설 분반 표">
              <table className="w-full min-w-[690px] border-collapse text-left text-sm">
                <caption className="sr-only">공식 개설 분반</caption>
                <thead className="border-b border-slate-200 bg-slate-50 text-[#142b50]">
                  <tr>{["과목·분반", "학기·캠퍼스", "담당 교수", "시간·강의실", "운영 상태", "강의계획서·정원"]
                    .map((label) => <th key={label} scope="col" className="p-2">{label}</th>)}</tr>
                </thead>
                <tbody>
                  {data.items.map((row) => (
                    <tr key={row.id} className="border-b border-slate-200 align-top">
                      <th scope="row" className="p-2 font-medium">
                        <Link href={`/catalogue/${row.course_code}`} className="font-semibold text-blue-900 underline">{row.name}</Link>
                        <br />{row.course_code}-{row.section}-{row.lab} · {row.credits}학점
                        <br /><span className="text-xs text-slate-600">{row.category || "이수구분 미확인"}</span>
                        <label className="mt-1 flex items-center gap-2 text-xs">
                          <input type="checkbox" checked={selected.some((item) => item.id === row.id)}
                            disabled={selected.length === 3 && !selected.some((item) => item.id === row.id)}
                            aria-label={`${row.course_code}-${row.section}-${row.lab} 비교`}
                            onChange={(event) => setSelected((items) => event.target.checked ? [...items, row] : items.filter((item) => item.id !== row.id))} />
                          비교
                        </label>
                      </th>
                      <td className="p-2">{row.term} · {labels[row.campus]}</td>
                      <td className="p-2">{row.instructors || "미확인"}</td>
                      <td className="p-2">{timeLabel(row)}<br />{row.rooms.join(", ") || "강의실 미확인"}</td>
                      <td className="p-2">
                        {row.status === "open" ? "개설" : row.status === "cancelled" ? "폐강" : "미확인"}
                        {row.evidence !== "verified" && <><br />관측 재검수</>}
                      </td>
                      <td className="p-2">
                        {row.syllabus_available ? (row.syllabus?.assessment_status === "conflict" ? "보유 · 평가 충돌" : "보유") : "미확인"}
                        <br />{row.official_quota === null ? "정원 미확인" : `과거 공식 정원 ${row.official_quota}명`}
                        <br /><Link href={`/catalogue/${row.course_code}#mileage`} className="text-blue-900 underline">과거 마일리지</Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <nav aria-label="결과 페이지" className="flex items-center gap-3">
              <button className={action} disabled={!page} onClick={() => setPage(page - 1)}>이전</button>
              <span>{page + 1}쪽</span>
              <button className={action} disabled={data.items.length < pageSize} onClick={() => setPage(page + 1)}>다음</button>
            </nav>
          </>
        ) : (
          <div className="flex items-center gap-3">
            <p role="status">조건에 맞는 분반이 없습니다.</p>
            {page > 0 && <button className={action} onClick={() => setPage(page - 1)}>이전</button>}
          </div>
        )}
    </main>
  );
}
