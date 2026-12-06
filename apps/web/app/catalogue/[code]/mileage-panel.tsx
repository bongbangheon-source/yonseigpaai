"use client";

import { useId, useState } from "react";

type Observation = {
  quota: number | null;
  major_quota: number | null;
  grade_quotas: (number | null)[];
  applicants: number | null;
  aggregate_suppressed: boolean;
  application_min: number | null;
  application_max: number | null;
  application_mean: number | null;
  per_course_cap: number | null;
  observed_at: string;
};
type Item = {
  section_id: string;
  section_key: string;
  status: string;
  term: string;
  campus: string;
  observation: Observation | null;
  observation_status: string;
  metrics: { application_ratio: number | null; excess_applicants: number | null };
  level: number;
  cutoff: number | null;
  source_url: string | null;
};

const count = (value: number | null, unit: string) => value === null ? "미확인" : `${value}${unit}`;
const date = new Intl.DateTimeFormat("ko-KR", { dateStyle: "medium", timeZone: "Asia/Seoul" });

export default function MileagePanel({ code }: { code: string }) {
  const heading = useId();
  const [items, setItems] = useState<Item[] | null>(null);
  const [status, setStatus] = useState("idle");
  const [term, setTerm] = useState("");
  const [section, setSection] = useState("");
  const sections = items?.filter((item) => item.term === term) ?? [];
  const row = sections.find((item) => item.section_id === section);
  const evidence = row?.observation;

  function selectTerm(value: string, all: Item[]) {
    setTerm(value);
    const options = all.filter((item) => item.term === value);
    setSection((options.find((item) => item.level > 0) ?? options[0])?.section_id ?? "");
  }

  async function load() {
    setStatus("loading");
    try {
      const response = await fetch(`/api/v1/catalog/courses/${encodeURIComponent(code)}/mileage`);
      if (!response.ok) throw new Error("mileage_unavailable");
      const { data } = await response.json() as { data: { items: Item[] } };
      setItems(data.items);
      selectTerm((data.items.find((item) => item.level > 0) ?? data.items[0])?.term ?? "", data.items);
      setStatus("loaded");
    } catch {
      setStatus("error");
    }
  }

  return <section id="mileage" aria-labelledby={heading} className="scroll-mt-4 space-y-2">
    <h2 id={heading} className="text-lg font-semibold">과거 마일리지 경쟁</h2>
    {items === null && <button type="button" onClick={load} disabled={status === "loading"}
      className="text-blue-900 underline">공식 마일리지 이력 보기</button>}
    {status === "error" && <p role="status">공식 마일리지 이력을 불러오지 못했습니다.</p>}
    {items?.length === 0 && <p>공식 분반 이력이 없습니다.</p>}
    {items && items.length > 0 && <div className="flex flex-wrap gap-3">
      <div><label htmlFor={`${heading}-term`}>학기</label>{" "}<select id={`${heading}-term`} className="rounded border p-1" value={term}
        onChange={(event) => selectTerm(event.target.value, items)}>
        {[...new Set(items.map((item) => item.term))].map((value) => <option key={value}>{value}</option>)}
      </select></div>
      <div><label htmlFor={`${heading}-section`}>분반</label>{" "}<select id={`${heading}-section`}
        className="rounded border p-1" value={section} onChange={(event) => setSection(event.target.value)}>
        {sections.map((item) => <option key={item.section_id} value={item.section_id}>
          {item.campus === "sinchon" ? "신촌" : "국제"} {item.section_key}{item.status === "cancelled" ? " 폐강" : ""}
        </option>)}
      </select></div>
    </div>}
    {row && (evidence ? <div className="space-y-2 rounded border border-slate-200 p-3 text-sm">
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        <dt>공식 수강정원</dt><dd>{count(evidence.quota, "명")}</dd>
        <dt>전공자 정원</dt><dd>{count(evidence.major_quota, "명")}</dd>
        <dt>학년별 정원</dt><dd>{evidence.grade_quotas.some((value) => value !== null)
          ? evidence.grade_quotas.map((value, index) => `${index + 1} ${count(value, "명")}`).join(" · ") : "미확인"}</dd>
        <dt>공식 신청 참여</dt><dd>{evidence.aggregate_suppressed ? "소수 집계 비공개" : count(evidence.applicants, "명")}</dd>
        <dt>신청 정원비</dt><dd>{row.metrics.application_ratio === null ? "미확인" : `${row.metrics.application_ratio.toFixed(2)}배`}</dd>
        <dt>신청 마일리지</dt><dd>평균 {count(evidence.application_mean, "점")} · 최저 {count(evidence.application_min, "점")} · 최고 {count(evidence.application_max, "점")}</dd>
        <dt>최대 허용 마일리지</dt><dd>{count(evidence.per_course_cap, "점")}</dd>
        <dt>실제 선발 하한</dt><dd>{count(row.cutoff, "점")}</dd>
        <dt>점수별 배정 분포</dt><dd>미확인</dd>
        <dt>자료 수준</dt><dd>LEVEL {row.level} · {row.level === 1 ? "경쟁 규모 확인" : "자료 부족"}</dd>
      </dl>
      <p>{row.source_url && <a href={row.source_url} className="text-blue-900 underline">연세포탈 공식 집계</a>}
        {" · "}관측 {date.format(new Date(evidence.observed_at))}</p>
    </div> : <p>{row.status === "cancelled" ? "폐강 분반입니다." : row.observation_status === "conflict"
      ? "동일 시점의 공식 관측이 충돌합니다." : "이 분반의 공식 마일리지 관측이 없습니다."}</p>)}
  </section>;
}
