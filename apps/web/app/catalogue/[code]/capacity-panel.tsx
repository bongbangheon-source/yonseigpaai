"use client";

import { useState } from "react";

type Capacity = { rooms: string[]; room_match: string; physical_state: string; observed_at?: string;
  room_capacity: Record<string, { lower: number | null; upper: number | null }>;
  official_quota?: { total: number; observed_at: string; published_on?: string; stage?: string } | null;
  official_demand: { applicants: number | null; registered: number | null };
  quota_history: { state: string; events: { type: string; after: number; at: string; delta?: number }[];
    observations: { stage: string; total: number; registered?: number | null; observed_at: string }[] };
  conditional_physical_gap?: { gap: [number, number] } | null; availability: string };

const historyLabel: Record<string, string> = {
  INSUFFICIENT_HISTORY: "증원 이력 미확인",
  OBSERVED_QUOTA_INCREASE: "정원 증가 관측",
  OBSERVED_NO_CHANGE_WITHIN_WINDOW: "관측 기간 내 정원 증가 미확인",
  CONFLICTING_HISTORY: "정원 이력 충돌",
};
const interval = (low: number | null, high: number | null) => low === high ? String(low) : `${low}~${high}`;

export default function CapacityPanel({ section }: { section: string }) {
  const [value, setValue] = useState<Capacity | null>(null);
  const [status, setStatus] = useState("idle");
  function load() {
    setStatus("loading");
    fetch(`/api/v1/catalog/sections/${encodeURIComponent(section)}/capacity`)
      .then((response) => {
        if (!response.ok) throw new Error("capacity_unavailable");
        return response.json();
      }).then(({ data }) => { setValue(data); setStatus("loaded"); })
      .catch(() => setStatus("error"));
  }
  return <div className="mt-2 text-sm">
    {!value && <button type="button" onClick={load} disabled={status === "loading"}
      className="text-blue-900 underline">정원과 증원 근거</button>}
    {status === "error" && <p>정원 근거를 불러오지 못했습니다.</p>}
    {value && <dl className="grid gap-1 rounded border border-slate-200 p-2">
      <div><dt className="inline font-medium">공식 수강정원</dt>
        <dd className="inline"> · {value.official_quota ? `${value.official_quota.total}명 · 관측 ${value.official_quota.published_on ?? value.official_quota.observed_at.slice(0, 10)}` : "미확인"}</dd></div>
      <div><dt className="inline font-medium">강의실</dt><dd className="inline"> · {value.rooms.join(", ") || "미확인"}</dd></div>
      {Object.entries(value.room_capacity).map(([room, count]) => <div key={room}>
        <dt className="inline font-medium">{room} 물리 수용 후보</dt>
        <dd className="inline"> · {interval(count.lower, count.upper)}석{value.room_match === "CONFLICT" && " · 관측 충돌"}</dd>
      </div>)}
      <div><dt className="inline font-medium">공식 신청 참여</dt>
        <dd className="inline"> · {value.official_demand.applicants === null ? "미확인" : `${value.official_demand.applicants}명`}</dd></div>
      {value.quota_history.observations.filter((item) => item.stage === "after_uic_first").map((item) => <div key={`${item.observed_at}:${item.total}`}>
        <dt className="inline font-medium">UIC First 종료 후 현인원</dt>
        <dd className="inline"> · {item.registered == null ? "미공개" : `${item.registered}명`} · 기본정원 {item.total}명</dd>
      </div>)}
      <div><dt className="inline font-medium">정원 변경</dt>
        <dd className="inline"> · {value.availability === "cancelled" ? "폐강" : historyLabel[value.quota_history.state]}</dd></div>
      {value.conditional_physical_gap && <div><dt className="inline font-medium">후보 강의실 물리 차이</dt>
        <dd className="inline"> · {interval(...value.conditional_physical_gap.gap)}석</dd></div>}
    </dl>}
  </div>;
}
