"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { defaultReviewWeights, reviewLabels, ReviewSummary, type Evaluation, type ReviewWeights } from "../review-summary";

type Preference = { weights: ReviewWeights; applied_weights: ReviewWeights; presets: Record<string, ReviewWeights> };
type Ranked = { evidence_available: boolean; items: {
  section_id: string; course_code: string; required: boolean; evaluation: Evaluation;
  section: { name: string; section: string; lab: string; instructor_names: string[]; observed_at: string | null;
    campus: string; credits: string };
  operations: { teamwork: boolean | null; teamwork_source: string | null };
}[] };
const presetLabels: Record<string, string> = {
  balanced: "기본 균형형", rating: "평점 우선", grade: "학점 우선", teamwork: "팀플 최소화", assignment: "과제 최소화",
};
const campuses: Record<string, string> = { sinchon: "신촌", international: "국제" };
const button = "rounded border border-blue-900 px-3 py-2 text-blue-900 disabled:opacity-50";

export default function RecommendationPanel({ token, profile, route, recognition, pendingTotal, weights, onWeights, initialTerm }: {
  token: string; profile: string; route: string; recognition: unknown; pendingTotal: string | null;
  weights: ReviewWeights; onWeights: (value: ReviewWeights) => void;
  initialTerm: string;
}) {
  const endpoint = `/api/v1/student/profiles/${profile}/recommendations`;
  const [term, setTerm] = useState(initialTerm);
  const [code, setCode] = useState("");
  const [presets, setPresets] = useState<Record<string, ReviewWeights>>({ balanced: defaultReviewWeights });
  const [result, setResult] = useState<Ranked | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [visibleCount, setVisibleCount] = useState(12);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const total = Object.values(weights).reduce((a, b) => a + b, 0);

  useEffect(() => {
    const request = new AbortController();
    fetch(`${endpoint}/weights`, { headers: { Authorization: `Bearer ${token}` }, signal: request.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("preferences_unavailable");
        const data: Preference = (await response.json()).data;
        if (request.signal.aborted) return;
        onWeights(data.weights);
        setPresets(data.presets);
        setLoaded(true);
      })
      .catch(() => { if (!request.signal.aborted) setLoaded(true); });
    return () => request.abort();
  }, [endpoint, token, onWeights]);

  async function request(path: string, method: string, body: unknown) {
    const response = await fetch(endpoint + path, { method, signal: AbortSignal.timeout(15_000),
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!response.ok) throw new Error("recommendation_request_failed");
    return (await response.json()).data;
  }

  function change(value: ReviewWeights) {
    onWeights(value);
    setMessage("");
    setResult(null);
  }

  async function run(save: boolean) {
    setBusy(true); setMessage("");
    try {
      if (save) {
        await request("/weights", "PUT", weights);
        setMessage("추천 가중치를 저장했습니다.");
      } else {
        const codes = code.trim().toUpperCase().split(/[\s,]+/).filter(Boolean);
        const next = await request("/rank", "POST", { settings: { term, route: route || null, recognition,
          unidentified_pending_credits: pendingTotal }, weights, codes });
        setResult(next);
        setVisibleCount(12);
      }
    } catch {
      setMessage("요청을 처리하지 못했습니다. 학기, 학정번호와 가중치를 확인하세요.");
    } finally { setBusy(false); }
  }

  return <section aria-label="개인 강의 추천" className="domain-panel grid gap-3">
    <h2 className="text-xl font-semibold">개인 강의 추천</h2>
    <fieldset disabled={!loaded || busy} className="grid gap-2 sm:grid-cols-2">
      <legend>추천 가중치</legend>
      {Object.entries(reviewLabels).map(([key, label]) => {
        const name = key as keyof ReviewWeights;
        return <label className="grid gap-1" key={name}>{label}
          <input aria-label={label} type="range" min={0} max={Math.max(100, weights[name])} value={weights[name]}
            onChange={(event) => change({ ...weights, [name]: Number(event.target.value) })} />
          <span>{weights[name]} · 적용 비중 {total ? (weights[name] / total * 100).toFixed(1) : "0"}%</span>
        </label>;
      })}
      <label>선호 프리셋 <select value="" onChange={(event) => change(presets[event.target.value])}>
        <option value="" disabled>직접 설정</option>
        {Object.keys(presets).map((preset) => <option key={preset} value={preset}>{presetLabels[preset]}</option>)}
      </select></label>
      <span>입력 합계 {total}{total === 0 && " · 하나 이상의 가중치가 필요합니다."}</span>
      <button className={button} onClick={() => change(defaultReviewWeights)}>기본값 복원</button>
      <button className={button} disabled={!total} onClick={() => void run(true)}>가중치 저장</button>
    </fieldset>
    <div className="flex flex-wrap gap-3">
      <label>추천 대상 학기 <input className="rounded border px-2 py-1" value={term} disabled={busy}
        onChange={(event) => { setTerm(event.target.value); setResult(null); }} /></label>
      <label>추천 학정번호 <input className="rounded border px-2 py-1" value={code} placeholder="ECO1101" disabled={busy}
        onChange={(event) => { setCode(event.target.value); setResult(null); }} /></label>
      <button className={button} disabled={!loaded || busy || !total || !/^20\d{2}-[12]$/.test(term)}
        onClick={() => void run(false)}>추천 계산</button>
    </div>
    {busy && <p role="status">추천 요청을 처리하는 중입니다.</p>}
    {message && <p role="status">{message}</p>}
    {result && <>
      {!result.evidence_available && <p>서비스에서 사용 가능한 평가 점수가 아직 없습니다. 학사 조건에 맞는 공식 분반을 표시합니다.</p>}
      {!result.items.length && <p>이 학기에 조건을 충족하는 공식 분반을 확인하지 못했습니다.</p>}
      <ol aria-label="추천 분반" className="grid gap-2">
        {result.items.slice(0, visibleCount).map((item) => <li className="border-b border-slate-200 pb-2" key={item.section_id}>
          <Link href={`/catalogue/${item.course_code}`} className="text-blue-900 underline">
            {item.course_code}-{item.section.section}-{item.section.lab} {item.section.name}
          </Link>
          {" · "}{item.section.instructor_names.join(", ") || "교수 미확인"}{item.required && " · 필수"}
          <p className="text-sm text-slate-700">{term} · {campuses[item.section.campus] ?? "캠퍼스 미확인"} · {item.section.credits}학점
            {" · 개설 관측 "}{item.section.observed_at?.slice(0, 10) ?? "미확인"}</p>
          {item.operations.teamwork === true && <p>현재 계획서 팀 프로젝트 · {item.operations.teamwork_source}</p>}
          <ReviewSummary value={item.evaluation} />
        </li>)}
      </ol>
      {result.items.length > visibleCount && <button className={button}
        onClick={() => setVisibleCount((value) => value + 12)}>분반 더 보기</button>}
    </>}
  </section>;
}
