"use client";

import { useState } from "react";
import type { RoadmapTimetableLink } from "./timetable-panel";
import type { PlanningValues } from "./planning-preferences";

type Section = { id: string; course_code: string; name: string; section: string; lab: string; campus: string;
  instructor_names?: string[]; meeting_blocks?: { day: string; starts_at: string | null; ends_at: string | null }[] };
type Action = { section: Section; order: number; priority_group: number; eligibility: string; status: string; stage: string;
  priority_components: { required: number; academic: number; history: number | null };
  competition: { ratio: number | null; basis: string; section?: { term: string } | null; course?: { term: string } | null };
  capacity: { official_quota?: { total: number; stage: string } | null } | null; fallback: string;
  alternatives: { kind: string; section: Section; credits: string }[] };
type Plan = { sections: Section[]; credits: string; status: string };
type Result = { strategy_id: string; target_term: string; enrollment_stage: string; validation_status: string;
  historical_window?: boolean; planned_credits: string | null;
  target_credits?: string | null; strategy_type?: string;
  secured_credits?: string; remaining_target_credits?: string | null;
  dynamic_search?: { candidate_limit: number; plans: string[][] } | null;
  ordered_registration_actions: Action[]; primary_timetable: Plan | null; alternatives: Plan[];
  eligibility: (Section & { status: string })[]; scenarios: Record<string, string[]>;
  policy_order_comparison?: Record<string, string[]>;
  policy: { source_url: string | null; stages: { id: string; starts_at: string; ends_at: string }[];
    adjustment_notice?: { source_url: string } }; uncertainty?: string[];
  diagnostics?: { missing_required: { course: string }[]; search_issues?: string[] } };
type ManualStatus = "SUCCESS" | "FAILED" | "SKIPPED" | "ALTERNATIVE_SELECTED" | "AUTOMATIC" | "CLOSED";
type Request = { settings: {
  term: string; minimum: number; target: number; maximum: number; required: string[]; preferred: string[]; excluded: string[];
  allow_substitutions: boolean; free_days: number[]; preferred_free_days: number[];
  campus_only: FormDataEntryValue | null; preferred_campus: FormDataEntryValue | null;
  preferred_instructors: string[]; hours: { start: number; end: number } | null;
  preferred_hours: { start: number; end: number } | null; unidentified_pending_credits: number | null;
  previous_sections: string[]; preferred_sections: string[]; excluded_sections: string[];
  roadmap_id?: string; draft_roadmap?: RoadmapTimetableLink["draft_roadmap"];
}; progression_year: number; entry: FormDataEntryValue | null; admission_year: number | null;
  programme: FormDataEntryValue; admission_semester: number | null; stage: FormDataEntryValue | null;
  strategy: string; successful_sections: string[]; failed_sections: string[]; automatic_sections: string[]; closed_sections?: string[];
};
export type SavedFreshmanPlan = { id: string; name: string; updated_at: string; settings: Request; plan: Result };

const labels: Record<string, string> = { balanced: "균형형", required: "필수과목 우선형", timetable: "희망 시간표 유지형",
  competition: "과거 경쟁 우선형", scarcity: "대체 어려움 우선형", preference: "개인 선호 우선형",
  VERIFIED_STRATEGY: "검증된 준비 계획", CONDITIONAL_STRATEGY: "조건부 전략", AWAITING_OFFICIAL_CATALOGUE: "공식 개설자료 대기",
  POLICY_UNVERIFIED: "공식 신청 규정 미확인", SEPARATE_REGISTRATION_REQUIRED: "별도 신청 유형 확인 필요",
  PROGRESSION_UNVERIFIED: "진급학년 확인 필요", INFEASIBLE: "현재 조건으로 시간표 없음",
  INDETERMINATE: "조건 충족 판단 보류", PARTIAL_TIMETABLE: "필수 조건 일부 미충족",
  SUCCESS: "신청 성공", FAILED: "신청 실패", CLOSED: "마감 확인", SKIPPED: "건너뜀", ALTERNATIVE_SELECTED: "대체 분반 선호",
  AUTOMATIC: "자동 배정 확인", NOT_STARTED: "미신청", MANUAL_CHECK_REQUIRED: "신청 자격 확인 필요" };
const field = "mt-1 block w-full rounded border border-slate-400 px-2 py-1";
const comparisonLabels: Record<string, string> = { F0: labels.balanced, F1: labels.required, F2: labels.competition,
  F3: labels.scarcity, F4: labels.timetable, F5: labels.preference, F6: "학사 손실 우선형", F7: "경쟁 불확실성 우선형",
  F8: "학업 손실 최소화", F9: "실패 후 동적 재계산", F10: "시간표·순서 공동 탐색", F11: "경쟁 변동 대응" };
const submit = "rounded bg-blue-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50";
const codes = (value: FormDataEntryValue | null) => String(value ?? "").toUpperCase().split(/[\s,]+/).filter(Boolean);
const title = (row: Section) => `${row.course_code}-${row.section}-${row.lab} ${row.name}`;

function Schedule({ value }: { value: Plan }) {
  return <ul className="ml-5 list-disc text-sm">{value.sections.map((row) => <li key={row.id}>
    {title(row)} · {row.campus === "sinchon" ? "신촌" : "국제"} · {row.meeting_blocks?.map((block) =>
      `${block.day} ${block.starts_at ?? "미확인"}–${block.ends_at ?? "미확인"}`).join(", ") || "정규 시간 미표시"}
  </li>)}</ul>;
}

export default function FreshmanPanel({ token, profile, roadmap, initialTerm, initialCredits, defaults, saved }: {
  token: string; profile: string; roadmap: RoadmapTimetableLink | null; initialTerm: string; initialCredits: string;
  defaults: PlanningValues; saved: SavedFreshmanPlan | null;
}) {
  const [result, setResult] = useState<Result | null>(saved?.plan ?? null);
  const [previewInput, setPreviewInput] = useState<Request | null>(saved?.settings ?? null);
  const [name, setName] = useState(saved ? `${saved.name} 수정안`.slice(0, 80) : "");
  const [message, setMessage] = useState("");
  const [actions, setActions] = useState<Record<string, ManualStatus>>(() => Object.fromEntries([
    ...(saved?.settings.successful_sections ?? []).map((id) => [id, "SUCCESS"] as const),
    ...(saved?.settings.failed_sections ?? []).map((id) => [id, "FAILED"] as const),
    ...(saved?.settings.closed_sections ?? []).map((id) => [id, "CLOSED"] as const),
    ...(saved?.settings.automatic_sections ?? []).map((id) => [id, "AUTOMATIC"] as const),
    ...(saved?.settings.settings.excluded_sections ?? []).map((id) => [id, "SKIPPED"] as const),
    ...(saved?.settings.settings.preferred_sections ?? []).map((id) => [id, "ALTERNATIVE_SELECTED"] as const),
  ]));
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [heldChoice, setHeldChoice] = useState("");
  const initial = saved?.settings.settings;

  function mark(id: string, status: ManualStatus | "") {
    if ((actions[id] === "SUCCESS" || actions[id] === "AUTOMATIC") && actions[id] !== status &&
        !window.confirm("이 분반의 확보 상태를 해제할까요? 다음 재계산에서 고정이 해제됩니다.")) return;
    setActions((current) => {
      const copy = { ...current };
      if (status) copy[id] = status;
      else delete copy[id];
      return copy;
    });
  }

  async function run(form: HTMLFormElement) {
    const values = new FormData(form);
    const term = String(values.get("term"));
    const type = String(values.get("strategy"));
    const linked = roadmap ?? (initial?.roadmap_id || initial?.draft_roadmap ? {
      term: initial.term, roadmap_id: initial.roadmap_id, draft_roadmap: initial.draft_roadmap,
    } : null);
    const useRoadmap = values.has("roadmap") && linked?.term === term;
    const sameTerm = result?.target_term === term;
    const ids = (...statuses: ManualStatus[]) => Object.entries(sameTerm ? actions : {})
      .filter(([, status]) => statuses.includes(status)).map(([id]) => id);
    const previous = sameTerm ? result.primary_timetable?.sections.map((section) => section.id) ?? [] : [];
    const settings = { term, minimum: Number(values.get("minimum")), target: Number(values.get("target")),
      maximum: Number(values.get("maximum")), required: codes(values.get("required")), preferred: codes(values.get("preferred")),
      excluded: codes(values.get("excluded")), allow_substitutions: values.has("substitute"),
      free_days: values.getAll("free_days").map(Number), campus_only: values.get("campus") || null,
      preferred_free_days: values.getAll("preferred_free_days").map(Number),
      preferred_campus: values.get("preferred_campus") || null,
      preferred_instructors: String(values.get("professor") ?? "").split(",").map((name) => name.trim()).filter(Boolean),
      hours: values.has("afternoon") ? { start: 720, end: 1440 } : null,
      preferred_hours: values.has("prefer_pm") ? { start: 720, end: 1440 } : null,
      unidentified_pending_credits: values.get("reserved") ? Number(values.get("reserved")) : null,
      previous_sections: previous, preferred_sections: ids("ALTERNATIVE_SELECTED"),
      excluded_sections: ids("SKIPPED"),
      ...(useRoadmap && linked?.roadmap_id ? { roadmap_id: linked.roadmap_id } :
        useRoadmap && linked?.draft_roadmap ? { draft_roadmap: linked.draft_roadmap } : {}) };
    const request: Request = { settings, progression_year: Number(values.get("year")), entry: values.get("entry"),
      admission_year: !profile ? Number(values.get("cohort")) : null, programme: values.get("programme") || "economics",
      admission_semester: values.get("admission_semester") ? Number(values.get("admission_semester")) : null,
      stage: values.get("stage"), strategy: type, successful_sections: ids("SUCCESS"),
      failed_sections: ids("FAILED"), automatic_sections: ids("AUTOMATIC"), closed_sections: ids("CLOSED") };
    setError("");
    setMessage("");
    setPending(true);
    try {
      const path = profile ? `/student/profiles/${encodeURIComponent(profile)}` : "/student";
      const response = await fetch(`/api/v1${path}/first-year-strategy/preview`, { method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify(request) });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.code ?? "request_failed");
      if (!sameTerm) { setActions({}); setHeldChoice(""); }
      setResult(payload.data);
      setPreviewInput(request);
    } catch (cause) {
      setError(cause instanceof Error && cause.message === "first_entry_term_mismatch" ?
        "입학 첫 학기와 신청 대상 학기를 확인해 주세요." : "신청 조건과 학점 범위를 확인해 주세요.");
    } finally {
      setPending(false);
    }
  }

  async function savePlan() {
    if (!profile || !result || !previewInput || !name.trim() || !window.confirm("이 신청 계획 미리보기를 저장할까요?")) return;
    setPending(true);
    setMessage("");
    setError("");
    try {
      const response = await fetch(`/api/v1/student/profiles/${encodeURIComponent(profile)}/first-year-strategy`, {
        method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({ name, strategy_id: result.strategy_id, settings: previewInput, confirmation: true }),
      });
      if (!response.ok) throw new Error(response.status === 409 ? "changed" : "failed");
      setMessage("신입생 신청 계획을 저장했습니다.");
    } catch (cause) {
      setError(cause instanceof Error && cause.message === "changed" ?
        "공식 자료 또는 계획 입력이 변경됐습니다. 신청 순서를 다시 계산하세요." : "신입생 계획을 저장하지 못했습니다.");
    } finally {
      setPending(false);
    }
  }

  return <section id="freshman-strategy" aria-labelledby="freshman-title" className="domain-panel grid gap-4">
    <h2 id="freshman-title" className="text-xl font-semibold">신입생·1학년 수강신청 전략</h2>
    <p className="text-sm">기본 모드 · 실제 정원과 수강 조건을 확인하는 신청 순서 미리보기</p>
    {saved && <p className="text-sm">저장한 계획 · {saved.name} · 현재 기준으로 다시 계산할 수 있습니다.</p>}
    <details open={saved ? true : undefined}><summary className="cursor-pointer text-blue-900 underline">신청 전략 만들기</summary>
      <form className="mt-3 grid gap-3" onSubmit={(event) => { event.preventDefault(); void run(event.currentTarget); }}>
        <div className="grid gap-3 sm:grid-cols-3">
          <label>전략 대상 학기<input className={field} name="term" defaultValue={initial?.term ?? initialTerm} pattern="20[0-9]{2}-[12]" required /></label>
          <label>신청 진급학년<select className={field} name="year" defaultValue={saved?.settings.progression_year ?? "1"}><option value="1">1학년</option>
            <option value="2">2학년 이상</option><option value="0">미확인</option></select></label>
          <label>입학·등록 유형<select className={field} name="entry" defaultValue={String(saved?.settings.entry ?? (profile ? "continuing" : "first_entry"))}>
            <option value="first_entry">입학 첫 학기</option><option value="continuing">1학년 계속 재학</option>
            <option value="returning">1학년 복학</option><option value="transfer">편입</option></select></label>
          {!profile && <><label>입학 연도<input name="cohort" className={field} type="number" min="2023" max="2099" defaultValue="2026" required /></label>
            <label>학부 및 계열<select className={field} name="programme"><option value="economics">경제학</option>
              <option value="commerce">상경계열</option></select></label></>}
          <label>입학 학기<select className={field} name="admission_semester"
            defaultValue={saved?.settings.admission_semester ?? defaults.admission_semester ?? ""}><option value="">미입력</option>
            <option value="1">1학기</option><option value="2">2학기</option></select></label>
          <label>신청 단계<select className={field} name="stage" defaultValue={String(saved?.settings.stage ?? "freshman_window")}><option value="freshman_window">신입생·1학년 신청</option>
            <option value="adjustment">수강변경</option></select></label>
          <label>신청 전략 유형<select name="strategy" className={field} defaultValue={saved?.settings.strategy}>{Object.keys(labels).slice(0, 6).map((key) =>
            <option key={key} value={key}>{labels[key]}</option>)}{Object.entries(comparisonLabels).filter(([key]) => Number(key.slice(1)) >= 6)
            .map(([key, label]) => <option key={key} value={key}>{key} · {label}</option>)}</select></label>
          <label>전략 최소 학점<input name="minimum" className={field} type="number" min="0" max="30" step="0.5" defaultValue={initial?.minimum ?? 0} /></label>
          <label>전략 희망 학점<input name="target" className={field} type="number" min="0" max="30" step="0.5" defaultValue={initial?.target ?? (initialCredits || "12")} /></label>
          <label>전략 최대 학점<input name="maximum" className={field} type="number" min="0" max="30" step="0.5" defaultValue={initial?.maximum ?? 18} /></label>
          <label>분반 미확인 확보 학점<input name="reserved" className={field} type="number" min="0" max="30" step="0.5" defaultValue={initial?.unidentified_pending_credits ?? ""} /></label>
          <label>전략 필수 학정번호<input name="required" className={field} placeholder="ECO1101" defaultValue={initial?.required.join(" ")} /></label>
          <label>전략 희망 학정번호<input name="preferred" className={field} placeholder="ECO1103" defaultValue={initial?.preferred.join(" ")} /></label>
          <label>전략 제외 학정번호<input name="excluded" className={field} defaultValue={initial?.excluded.join(" ")} /></label>
          <label>전략 선호 교수<input name="professor" className={field} defaultValue={initial?.preferred_instructors.join(", ")} /></label>
          <label>전략 캠퍼스<select name="campus" className={field} defaultValue={String(initial?.campus_only ?? "")}><option value="">전체</option>
            <option value="sinchon">신촌</option><option value="international">국제</option></select></label>
          <label>전략 희망 캠퍼스<select name="preferred_campus" className={field}
            defaultValue={String(initial?.preferred_campus ?? defaults.preferred_campus ?? "")}>
            <option value="">무관</option><option value="sinchon">신촌</option><option value="international">국제</option></select></label>
        </div>
        <fieldset className="flex flex-wrap gap-2"><legend>전략 공강</legend>{["월", "화", "수", "목", "금", "토", "일"].map((day, index) =>
          <label key={day}><input type="checkbox" name="free_days" value={index}
            defaultChecked={(initial?.free_days ?? defaults.default_free_days).includes(index)} /> {day}요일</label>)}</fieldset>
        <fieldset className="flex flex-wrap gap-2"><legend>전략 선호 공강</legend>{["월", "화", "수", "목", "금", "토", "일"].map((day, index) =>
          <label key={day}><input type="checkbox" name="preferred_free_days" value={index}
            defaultChecked={(initial?.preferred_free_days ?? defaults.default_preferred_free_days).includes(index)} /> {day}요일</label>)}</fieldset>
        <div className="flex flex-wrap gap-3">
          <label><input name="substitute" type="checkbox" defaultChecked={initial?.allow_substitutions} /> 공식 대체 과목 허용</label>
          <label><input name="afternoon" type="checkbox" defaultChecked={initial?.hours?.start === 720} /> 오전 수업 제외</label>
          <label><input name="prefer_pm" type="checkbox"
            defaultChecked={initial ? initial.preferred_hours?.start === 720 : defaults.default_avoid_morning} /> 오후 수업 선호</label>
          {(roadmap || initial?.roadmap_id || initial?.draft_roadmap) && <label>
            <input name="roadmap" type="checkbox" defaultChecked={Boolean(initial?.roadmap_id || initial?.draft_roadmap)} /> 연결한 로드맵 적용</label>}
        </div>
        <button className={`${submit} justify-self-start`} type="submit" disabled={pending}>
          {result ? "신청 순서 다시 계산" : "신청 순서 계산"}</button>
      </form>
    </details>
    {pending && <p role="status">공식 분반과 시간표를 검증 중입니다.</p>}
    {error && <p role="alert">{error}</p>}
    {message && <p role="status">{message}</p>}
    {result && <>
      <p role="status">{labels[result.validation_status] ?? result.validation_status}
        {result.historical_window && " · 신청 기간 종료 · 과거 자료로 검토"}
        {result.planned_credits !== null && ` · 계획 ${result.planned_credits}학점`}
        {result.target_credits && ` · 희망 ${result.target_credits}학점`}
        {result.secured_credits != null && ` · 확보 ${result.secured_credits}학점`}
        {result.remaining_target_credits != null && ` · 목표까지 ${result.remaining_target_credits}학점`}</p>
      {result.policy.source_url && <p><a href={result.policy.source_url} className="text-blue-900 underline">공식 신청 일정</a>
        {result.policy.adjustment_notice && <> · <a href={result.policy.adjustment_notice.source_url}
          className="text-blue-900 underline">학부대학 증원 안내</a></>}</p>}
      {result.policy.stages.filter((stage) => stage.id === result.enrollment_stage).map((stage) => <p key={stage.id} className="text-sm">
        {stage.starts_at.slice(0, 16).replace("T", " ")} ~ {stage.ends_at.slice(0, 16).replace("T", " ")} KST
      </p>)}
      <p className="text-sm">신입생 전용 정원과 실제 신청 성공 확률은 확인되지 않았습니다.</p>
      {result.dynamic_search && <p className="text-sm">
        {comparisonLabels[result.strategy_type ?? ""]} · 검산한 시간표 {result.dynamic_search.plans.length}개
      </p>}
      {result.diagnostics?.missing_required?.length ? <p>미충족 필수 과목 {result.diagnostics.missing_required.map((item) => item.course).join(", ")}</p> : null}
      {result.ordered_registration_actions.length > 0 && <ol className="grid gap-3" aria-label="권장 신청 순서">
        {result.ordered_registration_actions.map((action) => <li key={action.section.id} className="grid gap-1 rounded border border-slate-200 p-3">
          <p className="font-semibold">{action.order}번 · {title(action.section)} · {action.section.instructor_names?.join(", ") || "교수 미확인"}</p>
          <p className="text-sm">{labels[action.status]} · {action.stage === "adjustment" ? "수강변경" : "1학년 신청"}
            {` · 학사 근거 ${action.priority_components.academic} · 검증한 대체 ${action.alternatives.length}개`}
            {action.capacity?.official_quota && ` · 관측 정원 ${action.capacity.official_quota.total}명`}</p>
          <p className="text-sm">{action.competition.ratio !== null ?
            `과거 마일리지 신청 정원비 ${action.competition.ratio.toFixed(2)}배 · ${action.competition.section?.term ?? action.competition.course?.term}` :
            "과거 경쟁 근거 미확인"}</p>
          <label>신청 상태 {action.order}번 <select value={actions[action.section.id] ?? ""} onChange={(event) =>
            mark(action.section.id, event.target.value as ManualStatus | "")}>
            <option value="">{labels[action.status]}</option>{["SUCCESS", "FAILED", "CLOSED", "SKIPPED"].map((value) =>
              <option key={value} value={value}>{labels[value]}</option>)}</select></label>
          {action.alternatives.map(({ section, kind }) => <button key={section.id} type="button" className="justify-self-start text-blue-900 underline"
            onClick={() => { mark(action.section.id, "SKIPPED"); mark(section.id, "ALTERNATIVE_SELECTED"); }}>
            {kind === "same_course" ? "대체 분반" : "졸업요건 대체"} · {title(section)}</button>)}
          {action.alternatives.length === 0 && <p className="text-sm">확인된 대체 없음 · 공식 대기순번·수강변경 확인</p>}
        </li>)}
      </ol>}
      {result.primary_timetable && <details><summary>검증한 시간표와 대안</summary>
        <Schedule value={result.primary_timetable} />{result.alternatives.map((plan) =>
          <Schedule key={plan.sections.map((row) => row.id).join(",")} value={plan} />)}</details>}
      {Object.keys(result.policy_order_comparison ?? result.scenarios).length > 0 && <details>
        <summary>전략별 순서 비교</summary>
        <p className="text-sm">같은 시간표에서 신청 순서를 비교합니다. 분반별 실제 마감과 신청 자격은 공식 편람에서 확인하세요.</p>
        <ul className="ml-5 list-disc text-sm">
        {Object.entries(result.policy_order_comparison ?? result.scenarios).map(([key, order]) => <li key={key}>{comparisonLabels[key] ?? labels[key]} · {order.map((id) =>
          result.ordered_registration_actions.find((row) => row.section.id === id)?.section.course_code).join(" → ")}</li>)}
      </ul></details>}
      {result.eligibility.length > 0 && <div className="flex flex-wrap items-center gap-2 text-sm">
        <label>자동 배정 확인 분반 <select value={heldChoice} onChange={(event) => setHeldChoice(event.target.value)}>
          <option value="">분반 선택</option>{result.eligibility.filter((row) => row.status !== "INELIGIBLE").map((row) =>
            <option key={row.id} value={row.id}>{title(row)}</option>)}</select></label>
        <button type="button" className="text-blue-900 underline" disabled={!heldChoice} onClick={() => mark(heldChoice, "AUTOMATIC")}>자동 배정 고정</button>
      </div>}
      {Object.keys(actions).length > 0 && <ul className="ml-5 list-disc text-sm" aria-label="입력한 신청 결과">
        {Object.entries(actions).map(([id, status]) => <li key={id}>{result.eligibility.find((row) => row.id === id)?.name ?? id} · {labels[status]}
          {" · "}<button type="button" className="text-blue-900 underline" onClick={() => mark(id, "")}>상태 지우기</button></li>)}
      </ul>}
      {profile && previewInput && result.primary_timetable &&
        ["VERIFIED_STRATEGY", "CONDITIONAL_STRATEGY"].includes(result.validation_status) && <div className="flex flex-wrap items-end gap-3">
        <label>신청 계획 이름<input className={field} value={name} maxLength={80} onChange={(event) => setName(event.target.value)} /></label>
        <button type="button" className={submit} disabled={pending || !name.trim()} onClick={() => void savePlan()}>신입생 계획 저장</button>
        <p className="w-full text-xs text-slate-600">신청 상태를 바꿨다면 다시 계산한 뒤 수정안을 별도로 저장하세요.</p>
      </div>}
    </>}
  </section>;
}
