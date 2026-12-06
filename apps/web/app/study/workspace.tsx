"use client";

import Link from "next/link";
import { useEffect, useRef, useState, useSyncExternalStore, type FormEvent, type ReactNode } from "react";
import { noPreferences, PreferenceInputs, readPreferences, type PlanningValues } from "./planning-preferences";

export const groups = [
  { label: "워크스페이스", items: [["assistant", "AI 학사 상담"]] },
  { label: "학사관리", items: [
    ["overview", "대시보드"], ["credits", "학점 계산기"], ["graduation", "졸업 진단"], ["records", "내 학사정보"],
  ] },
  { label: "수강계획", items: [
    ["roadmap", "졸업 로드맵"], ["recommendation", "강의 탐색 및 추천"], ["timetable", "시간표"], ["registration", "수강신청 전략"],
  ] },
  { label: "개인화", items: [
    ["saved", "저장한 계획"], ["settings", "사용자 설정"],
  ] },
];

const sections = new Map(groups.flatMap((group) => group.items.map(([key, label]) => [key, label] as const)));
export const studyTitle = (view: string) => view === "assistant" ? "AI 학사 워크스페이스" : sections.get(view);
const selectView = () => {
  const section = window.location.hash.slice(1).replace(/^study-/, "");
  return section === "mileage" ? "registration" : sections.has(section) ? section : "assistant";
};
function subscribe(listener: () => void) {
  window.addEventListener("hashchange", listener);
  window.addEventListener("popstate", listener);
  return () => {
    window.removeEventListener("hashchange", listener);
    window.removeEventListener("popstate", listener);
  };
}
export function useStudyView() {
  return useSyncExternalStore(subscribe, selectView, () => "assistant");
}

export function WorkspaceNav({ view }: { view: string }) {
  return <nav className="workspace-nav app-surface grid gap-4 p-3" aria-label="학사관리 메뉴">
    <label className="grid gap-1 text-sm font-semibold min-[941px]:hidden">학사관리 메뉴
      <select className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-slate-800"
        value={view === "all" ? "overview" : view}
        onChange={(event) => { window.location.hash = `study-${event.target.value}`; }}>
        {groups.map(({ label, items }) => <optgroup key={label} label={label}>
          {items.map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </optgroup>)}
      </select>
    </label>
    <div className="hidden gap-4 min-[941px]:grid">{groups.map(({ label, items }) => <div key={label} className="grid gap-1">
      <p className="workspace-nav-heading px-3 pt-1 text-xs font-semibold">{label}</p>
      <ul className="grid grid-cols-2 gap-1 min-[650px]:grid-cols-4 min-[941px]:grid-cols-1">
        {items.map(([key, title]) => <li key={key}>
          <a href={`#study-${key}`} className="text-sm"
            aria-current={view === key ? "location" : undefined}>{title}</a>
        </li>)}
      </ul>
    </div>)}</div>
  </nav>;
}

export function WorkArea({ name, view, children, alongside = false }: {
  name: string; view: string; children: ReactNode; alongside?: boolean;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const drawer = view === name && ["records", "saved", "settings"].includes(name);
  useEffect(() => {
    if (view === name) panel.current?.focus({ preventScroll: true });
  }, [name, view]);

  return <div ref={panel} id={`study-${name}`} tabIndex={-1}
    hidden={!alongside && view !== "all" && view !== name}
    className={drawer ? "study-drawer min-w-0" : "min-w-0 scroll-mt-5"}>
    {drawer && <a href="#study-assistant" className="justify-self-start rounded-lg border px-3 py-2 text-sm">패널 닫기</a>}
    {children}
  </div>;
}

export function Status({ tone = "info", children }: { tone?: "info" | "ok" | "warning" | "error"; children: ReactNode }) {
  return <span className={`state-pill state-${tone}`}>{children}</span>;
}

export type Profile = { id: string; admission_year: number; progression_year: number | null; major_type: string | null;
  updated_at: string; target_term_saved?: boolean };
export type Setup = Pick<Profile, "admission_year" | "progression_year" | "major_type"> & PlanningValues;

export function ProfileSetup({ busy, onSave }: { busy: boolean; onSave: (data: Setup) => void }) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    onSave({ admission_year: Number(data.get("admission_year")), progression_year: Number(data.get("progression_year")),
      major_type: String(data.get("major_type")), ...readPreferences(data) });
  }
  return <form className="domain-panel grid max-w-xl gap-4" aria-label="신규 학사 프로필" onSubmit={submit}>
    <h2 className="text-xl font-bold">학사 프로필 설정</h2>
    <p className="text-sm text-slate-700">연세대학교 서울 경제학부 프로필을 만듭니다. 졸업 진단의 적용 학번과 전공 유형은 계산 화면에서 확인할 수 있습니다.</p>
    <div className="grid gap-4 sm:grid-cols-2">
      <label className="grid gap-1 text-sm">입학 학년도<input className="rounded-lg border border-slate-300 px-3 py-2"
        name="admission_year" type="number" min="2023" max="2100" placeholder="2026" required /></label>
      <label className="grid gap-1 text-sm">신청 학년<select className="rounded-lg border border-slate-300 px-3 py-2" name="progression_year">
        {[1, 2, 3, 4, 5, 6].map((year) => <option key={year} value={year}>{year}학년</option>)}
      </select></label>
      <label className="grid gap-1 text-sm">전공 유형<select className="rounded-lg border border-slate-300 px-3 py-2" name="major_type">
        <option value="single">단일전공</option><option value="double">이중전공</option>
        <option value="minor">부전공</option><option value="transfer">편입</option>
      </select></label>
    </div>
    <PreferenceInputs values={noPreferences} simplified />
    <button className="justify-self-start rounded-xl bg-[#142b50] px-5 py-2.5 font-semibold text-white disabled:opacity-50"
      disabled={busy}>{busy ? "프로필 저장 중" : "프로필 만들기"}</button>
  </form>;
}

type Requirement = { id: string; current: string; target: string; gap: string | null; label: string; status: string;
  children?: Requirement[] };
type Summary = { credits: { earned: string; in_progress: string; gpa: string | null; projected_earned: string };
  audit: { assessment: Requirement | null; status: string };
  record_count: number; major_gpa: { gpa: string | null }; plan_workspace: { active_roadmap_id: string | null };
  incomplete_student_records: number; records_updated_at?: string | null };

const auditStatus: Record<string, string> = {
  met: "확정 기록 기준 충족", unmet: "미충족 요건 있음", projected: "수강 중 과목 이수 시 충족",
  unsupported: "적용 가능한 공식 근거 확인 필요", unknown: "판정 근거 확인 필요",
};

function findRequirement(node: Requirement | null | undefined, id: string): Requirement | undefined {
  if (!node) return undefined;
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const result = findRequirement(child, id);
    if (result) return result;
  }
}

export function Overview({ token, profile, revision, planRevision, term, targetTerm, compact }: {
  token: string; profile: Profile; revision: number; planRevision: number; term: string;
  targetTerm?: string | null; compact?: boolean;
}) {
  const [result, setResult] = useState<{ key: string; summary: Summary | null } | null>(null);
  const [refresh, setRefresh] = useState(0);
  const requestKey = `${profile.id}:${revision}:${planRevision}:${refresh}`;
  useEffect(() => {
    const request = new AbortController();
    fetch(`/api/v1/student/profiles/${profile.id}/roadmaps/current?dashboard=true`, {
      headers: { Authorization: `Bearer ${token}` }, cache: "no-store",
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(12_000)]),
    }).then(async (response) => {
      if (!response.ok) throw new Error("overview_unavailable");
      const { data } = await response.json() as { data: Summary };
      if (!request.signal.aborted) setResult({ key: requestKey, summary: data });
    }).catch(() => { if (!request.signal.aborted) setResult({ key: requestKey, summary: null }); });
    return () => request.abort();
  }, [token, profile.id, requestKey]);
  const current = result?.key === requestKey ? result : null;
  const summary = current?.summary;
  const credits = summary?.record_count ? summary.credits : null;
  const assessment = summary?.audit.assessment;
  const total = findRequirement(assessment, "total");
  const progress = [total, findRequirement(assessment, "major"), findRequirement(assessment, "liberal"),
    findRequirement(assessment, "advanced")]
    .filter((item): item is Requirement => Boolean(item && Number(item.target) > 0));
  return <div className={compact ? "grid gap-3 academic-rail" : "grid gap-5"}>
    <section className="domain-panel grid gap-4" aria-label="현재 학사 현황">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-2xl font-bold text-[#142b50]">현재 학사 현황</h2>
        <Status>{profile.admission_year}학번 · 수강계획 기준 {term}</Status>
      </div>
      {current && !summary ? <div role="alert" className="text-sm text-rose-800">학사 현황을 불러오지 못했습니다.
        <button className="ml-2 underline" onClick={() => setRefresh((value) => value + 1)}>다시 불러오기</button></div> :
        !current && <p role="status" className="text-sm text-slate-600">학사 기록을 불러오는 중입니다.</p>}
      {summary && !credits && <p>등록된 학적이 없습니다. 학사자료를 등록하면 확정 계산값을 확인할 수 있습니다.</p>}
      {credits && <dl className={compact ? "grid grid-cols-2 gap-2" : "grid grid-cols-2 gap-3 md:grid-cols-4"}>
        {[["누적 GPA", credits.gpa], ["전공 GPA", summary?.major_gpa.gpa], ["취득학점", credits.earned],
          ["졸업산입학점", total?.current], ["졸업 기준학점", total?.target], ["졸업 총학점 부족분", total?.gap],
          ["수강 중 학점", credits.in_progress], ["예상 취득학점", credits.projected_earned]].map(([label, value]) =>
          <div key={label} className="rounded-xl bg-slate-50 px-4 py-4">
            <dt className="text-sm text-slate-700">{label}</dt>
            <dd className="data-metric mt-1 break-all text-2xl font-bold text-[#142b50]">{value ?? "미확인"}</dd>
          </div>)}
      </dl>}
      {credits && <p>{auditStatus[summary?.audit.status ?? "unknown"] ?? auditStatus.unknown}</p>}
      {!compact && credits && progress.length > 0 && <div className="grid gap-3 md:grid-cols-2">
        {progress.map((item) => <div key={item.id} className="grid gap-1 text-sm">
          <p><strong>{item.label}</strong> · 확정 {item.current} / {item.target}학점</p>
          <progress className="w-full accent-[#245ec1]" aria-label={item.label}
            value={Math.min(Number(item.current), Number(item.target))} max={Number(item.target)} />
        </div>)}
      </div>}
      {credits && summary && <p>목표 졸업 학기 {targetTerm || "미설정"} · {summary.plan_workspace.active_roadmap_id
        ? <a className="font-semibold text-blue-800 underline" href="#study-roadmap">활성 로드맵 열기</a> : "활성 로드맵 없음"}</p>}
      {credits && summary && <p className="text-sm text-slate-600">자료 기준 {summary.records_updated_at
        ? new Intl.DateTimeFormat("ko-KR", { dateStyle: "medium", timeZone: "Asia/Seoul" }).format(new Date(summary.records_updated_at))
        : "확정 갱신일 미확인"}{summary.incomplete_student_records > 0 && ` · 검토 필요 ${summary.incomplete_student_records}건`}</p>}
    </section>
    {compact ? <section className="domain-panel grid gap-3" aria-label="졸업 요건 요약">
      <h2 className="text-lg font-bold">졸업 진단</h2>
      {credits ? <p>{auditStatus[summary?.audit.status ?? "unknown"] ?? auditStatus.unknown}</p>
        : <p className="text-sm">확정 학사자료를 등록하면 요건별 진단을 볼 수 있습니다.</p>}
      {credits && progress.length > 0 && <details>
        <summary>졸업 요건별 학점</summary>
        <ul className="mt-2 grid gap-2 text-sm">{progress.map((item) => <li key={item.id}>
          <strong>{item.label}</strong> · 확정 {item.current} / {item.target}학점
          {Number(item.gap) > 0 && ` · 부족 ${item.gap}학점`}
        </li>)}</ul>
      </details>}
      <a className="text-sm text-blue-800 underline" href="#study-graduation">졸업 진단 상세</a>
    </section> : <section className="domain-panel grid gap-3" aria-label="다음 할 일">
      <h2 className="text-lg font-bold">다음 할 일</h2>
      <div className="flex flex-wrap gap-x-6 gap-y-3 text-sm font-semibold text-blue-800">
        <a className="underline" href="#study-records">학사자료 등록</a>
        <a className="underline" href="#study-credits">GPA 상세</a>
        <a className="underline" href="#study-graduation">부족 요건 확인</a>
        <a className="underline" href="#study-roadmap">졸업 로드맵</a>
        <a className="underline" href="#study-assistant">AI 학사 상담</a>
        <a className="underline" href="#study-timetable">시간표 만들기</a>
        <a className="underline" href="#study-saved">저장한 계획 조회</a>
        <Link className="underline" href="/catalogue">공식 개설과목 탐색</Link>
      </div>
    </section>}
  </div>;
}
