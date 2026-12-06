"use client";

import { useEffect, useState } from "react";
import { Status } from "./workspace";
import type { SavedFreshmanPlan } from "./freshman-panel";

const resources = [["roadmaps", "졸업 로드맵"], ["timetables", "시간표"], ["first-year-strategy", "신입생 신청 전략"],
  ["mileage-strategy", "마일리지 배분"]] as const;
type Kind = typeof resources[number][0];
type Plan = { id: string; term?: string; name?: string; created_at: string; updated_at?: string; needs_revalidation?: boolean;
  settings?: Record<string, unknown>;
  allocations?: Record<string, number>; rule_version?: string;
  plan?: { credits?: string; planned_credits?: string; validation_status?: string; estimated_graduation_term?: string; term?: { term: string };
    terms?: { term: string; courses: { code: string; title: string }[] }[];
    sections?: { id: string; course_code: string; name: string; section: string }[] } };
type List = { plans: Plan[]; error: boolean };
const planTerm = (item: Plan) => item.term ?? item.plan?.term?.term ?? item.plan?.estimated_graduation_term;
const sameInputs = (first: Plan, second: Plan) => Boolean(first.settings && second.settings
  && planTerm(first) && planTerm(first) === planTerm(second)
  && JSON.stringify(first.settings) === JSON.stringify(second.settings));
const planSummary = (item: Plan) => item.allocations
  ? `${Object.values(item.allocations).reduce((sum, value) => sum + value, 0)}점 배분`
  : item.plan?.credits || item.plan?.planned_credits
    ? `${item.plan.credits ?? item.plan.planned_credits}학점` : "계획 학점 미확인";

export default function SavedPlans({ token, profile, onOpenFreshman }: {
  token: string; profile: string; onOpenFreshman: (plan: SavedFreshmanPlan) => void;
}) {
  const [lists, setLists] = useState<Partial<Record<Kind, List>>>({});
  const [messages, setMessages] = useState<Record<string, string>>({});
  const [running, setRunning] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [kindFilter, setKindFilter] = useState("");
  const [termFilter, setTermFilter] = useState("");
  const [comparison, setComparison] = useState<{ kind: Kind; plans: Plan[] } | null>(null);
  const base = `/api/v1/student/profiles/${profile}`;
  const terms = Array.from(new Set(Object.values(lists).flatMap((list) => list?.plans.map(planTerm) ?? [])
    .filter((term): term is string => Boolean(term)))).sort().reverse();

  useEffect(() => {
    const request = new AbortController();
    async function load(kind: Kind) {
      let list: List;
      try {
        const result = await fetch(`${base}/${kind}`, {
          headers: { Authorization: `Bearer ${token}` }, cache: "no-store",
          signal: AbortSignal.any([request.signal, AbortSignal.timeout(12_000)]),
        });
        if (!result.ok) throw new Error("saved_plans_unavailable");
        const parsed = await result.json() as { data: Plan[] };
        list = { plans: parsed.data, error: false };
      } catch {
        list = { plans: [], error: true };
      }
      if (!request.signal.aborted) setLists((previous) => ({ ...previous, [kind]: list }));
    }
    for (const [kind] of resources) void load(kind);
    return () => request.abort();
  }, [base, refresh, token]);

  async function change(kind: Kind, item: Plan, method: "DELETE" | "POST" | "PATCH") {
    const id = item.id;
    if (method === "DELETE" && !window.confirm("선택한 저장 계획을 삭제할까요?")) return;
    const name = method === "PATCH" ? window.prompt("신입생 계획 이름", item.name)?.trim() : null;
    if (method === "PATCH" && (!name || name.length > 80 || !item.updated_at)) return;
    setRunning(id);
    try {
      const response = await fetch(`${base}/${kind}/${id}${method === "POST" ? "/revalidate" : ""}`, {
        method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, cache: "no-store",
        body: method === "PATCH" ? JSON.stringify({ name, revision: item.updated_at }) : undefined,
      });
      if (!response.ok) throw new Error("saved_plan_action_failed");
      if (method === "DELETE") {
        setLists((previous) => ({ ...previous, [kind]: { error: false,
          plans: (previous[kind]?.plans ?? []).filter((item) => item.id !== id) } }));
        setMessages((previous) => ({ ...previous, general: "선택한 계획을 삭제했습니다." }));
        setComparison(null);
      } else if (method === "PATCH") {
        const { data } = await response.json() as { data: Plan };
        setLists((previous) => ({ ...previous, [kind]: { error: false,
          plans: (previous[kind]?.plans ?? []).map((row) => row.id === id ? data : row) } }));
        setMessages((previous) => ({ ...previous, [id]: "계획 이름을 변경했습니다." }));
      } else {
        const { data } = await response.json() as { data: { status?: string; validation_status?: string;
          needs_revalidation?: boolean; inputs_changed?: boolean; violations?: unknown[] } };
        const status = data.validation_status ?? data.status ?? "";
        const labels: Record<string, string> = { VERIFIED_TIMETABLE: "검증된 시간표", CONDITIONAL_TIMETABLE: "조건부 시간표",
          CONDITIONAL: "조건부 배분", CONDITIONAL_STRATEGY: "조건부 신청 전략", VERIFIED_STRATEGY: "검증한 신청 준비",
          conditional_requirements_met: "계획대로 이수하면 요건 충족",
          requirements_remaining: "미충족 요건 있음", INFEASIBLE: "현재 조건에서 실행 불가" };
        setMessages((previous) => ({ ...previous, [id]: `재검증 결과 · ${labels[status] ?? "확인 필요"}`
          + (data.needs_revalidation || data.inputs_changed ? " · 저장 후 자료 또는 적용 조건이 변경됨" : "") }));
      }
    } catch {
      setMessages((previous) => ({ ...previous, [id]: "요청을 처리하지 못했습니다. 저장 기록을 확인한 뒤 다시 시도하세요." }));
    } finally {
      setRunning("");
    }
  }

  return <section className="domain-panel grid gap-5" aria-label="저장한 학사계획">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-xl font-bold">저장한 계획</h2>
        <button disabled={Boolean(running)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
        onClick={() => { setLists({}); setComparison(null); setRefresh((value) => value + 1); }}>목록 새로고침</button>
    </div>
    <div className="flex flex-wrap gap-4 text-sm">
      <label>계획 종류 <select className="rounded border border-slate-300 px-2 py-1" value={kindFilter}
        onChange={(event) => { setKindFilter(event.target.value); setComparison(null); }}>
        <option value="">전체</option>{resources.map(([key, title]) => <option key={key} value={key}>{title}</option>)}
      </select></label>
      <label>계획 학기 <select className="rounded border border-slate-300 px-2 py-1" value={termFilter}
        onChange={(event) => { setTermFilter(event.target.value); setComparison(null); }}>
        <option value="">전체</option>{terms.map((term) => <option key={term}>{term}</option>)}
      </select></label>
    </div>
    {comparison?.plans.length === 2 && <section aria-label="저장 계획 비교" className="grid grid-cols-2 gap-3 rounded-lg border border-slate-200 p-3 text-sm">
      {comparison.plans.map((item) => <div key={item.id}><strong>{item.name ?? planTerm(item)}</strong>
        <p>{planSummary(item)}</p><p>{item.needs_revalidation ? "재검증 필요" : "저장 시점 결과"}</p></div>)}
    </section>}
    {messages.general && <p role="status">{messages.general}</p>}
    {resources.filter(([kind]) => !kindFilter || kindFilter === kind).map(([kind, title]) => <div key={kind} className="grid gap-3 border-t border-slate-200 pt-4">
      <h3 className="font-semibold">{title}</h3>
      {!lists[kind] ? <p role="status" className="text-sm text-slate-600">목록 조회 중</p> :
        lists[kind].error ? <p role="alert" className="text-sm text-rose-800">목록을 조회하지 못했습니다.</p> :
          !lists[kind].plans.some((item) => !termFilter || planTerm(item) === termFilter)
            ? <p className="text-sm text-slate-600">해당 조건에 저장한 계획이 없습니다.</p> :
            lists[kind].plans.filter((item) => !termFilter || planTerm(item) === termFilter)
              .sort((left, right) => (right.updated_at ?? right.created_at).localeCompare(left.updated_at ?? left.created_at))
              .map((item) => {
              const term = planTerm(item);
              const first = comparison?.plans[0];
              const checked = comparison?.plans.some(({ id }) => id === item.id) ?? false;
              const comparable = lists[kind]?.plans.some((other) => other.id !== item.id && sameInputs(item, other));
              return <article key={item.id} className="grid gap-3 rounded-xl border border-slate-200 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <strong>{term ?? "목표 학기 미확인"}</strong>
                  {item.name && <strong>{item.name}</strong>}
                  <span className="text-sm text-slate-600">{new Intl.DateTimeFormat("ko-KR", {
                    dateStyle: "medium", timeZone: "Asia/Seoul",
                  }).format(new Date(item.created_at))} 저장</span>
                  {item.needs_revalidation && <Status tone="warning">재검증 필요</Status>}
                </div>
                {item.plan?.credits && <p className="text-sm">{item.plan.credits}학점{item.rule_version && ` · 규칙 ${item.rule_version}`}</p>}
                {item.plan?.planned_credits && <p className="text-sm">계획 {item.plan.planned_credits}학점</p>}
                {item.allocations && <p className="text-sm">저장 배분 {Object.values(item.allocations).reduce((sum, value) => sum + value, 0)}점</p>}
                {(item.plan?.sections?.length || item.plan?.terms?.length) ? <details className="text-sm">
                  <summary>저장 계획 열기</summary>
                  <ul className="grid gap-1 pt-2">{item.plan.sections?.map((row) => <li key={row.id}>
                    {row.course_code}-{row.section} {row.name}</li>)}
                    {item.plan.terms?.map((row) => <li key={row.term}>{row.term} · {row.courses.map((course) => course.title).join(", ")}</li>)}
                  </ul>
                </details> : null}
                <div className="flex flex-wrap gap-3 text-sm">
                  {kind === "first-year-strategy" && <>
                    <button className="underline text-blue-800" disabled={Boolean(running)}
                      onClick={() => onOpenFreshman(item as unknown as SavedFreshmanPlan)}>신입생 계획 불러오기</button>
                    <button className="underline text-blue-800" disabled={Boolean(running)}
                      onClick={() => void change(kind, item, "PATCH")}>이름 변경</button>
                  </>}
                  <button className="underline text-blue-800" disabled={Boolean(running)}
                    onClick={() => void change(kind, item, "POST")}>재검증</button>
                  <button className="underline text-rose-800" disabled={Boolean(running)}
                    onClick={() => void change(kind, item, "DELETE")}>삭제</button>
                  {comparable && <label><input type="checkbox" checked={checked}
                    disabled={!checked && Boolean(first && (comparison?.kind !== kind || !sameInputs(first, item) || comparison.plans.length === 2))}
                    onChange={() => setComparison((current) => {
                      const plans = checked ? (current?.plans ?? []).filter((row) => row.id !== item.id)
                        : [...(current?.plans ?? []), item];
                      return plans.length ? { kind, plans } : null;
                    })} /> 비교</label>}
                </div>
                {messages[item.id] && <p role="status" className="text-sm">{messages[item.id]}</p>}
              </article>;
            })}
    </div>)}
  </section>;
}
