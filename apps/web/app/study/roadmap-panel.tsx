"use client";

import Link from "next/link";
import { useRef, useState, type FormEvent } from "react";
import { ReviewSummary, type Evaluation, type ReviewWeights } from "../review-summary";
import type { RoadmapSelection, RoadmapTimetableLink } from "./timetable-panel";

type Rule = { id: string; label: string; gap: string | null; projected_gap: string | null;
  current: string; projected: string; target: string; status: string; kind: string; children: Rule[];
  source_locator?: string; evidence_status?: string };
type Slot = { requirement_id: string; label: string; gap: string | null };
type Course = { code: string; title: string; credits: string; offering: string; reason: string;
  review_score?: Evaluation | null;
  area?: string | null;
  registration_eligibility?: { status: string };
  fixed?: boolean;
  required_prerequisites?: string[];
  prerequisite_rules?: { id: string; strength: string; condition: unknown; source: string }[];
  matching_open_terms: number; matching_observed_terms: number; requirements: { id: string; label: string }[] };
type Plan = { id: string; strategy: string; status: string; credits: string; solver_status: string;
  solver_solution_status?: "OPTIMAL" | "FEASIBLE" | null; solver_time_limited?: boolean; selection?: RoadmapSelection;
  tradeoffs: { peak_credits: string; projected_courses: number; limited_evidence_courses: number };
  prerequisite_review?: { issues: { code: string; course?: string; term?: string }[] };
  search_stage?: string; estimated_graduation_term: string | null; unassigned: Slot[]; terms: { term: string; credits: string;
    maximum: string; effective: string; mode: string; courses: Course[] }[] };
type Preview = { status: string; plan_status?: string; reasons: string[];
  request_id?: string; reference_term?: string | null;
  missing_sources?: { kind: string; id: string }[];
  recovery_options?: { action: string; label: string }[];
  current: { assessment: Rule | null };
  totals: { confirmed: string; gpa?: string | null; identified_pending_credits: string; unidentified_pending_credits: string | null;
    expected_if_all_reported_pass: string | null };
  target_feasibility?: { status: string; target_term: string };
  settings: Settings; alternatives: Plan[]; unassigned?: Slot[] };
type Settings = Record<string, unknown> & { terms?: { term: string; cap?: string | null;
  desired?: string | null; minimum?: string | null; mode: string }[] };
type Saved = { id: string; plan: Plan; settings: Settings; needs_revalidation: boolean;
  validation_state?: string; version_number: number; parent_id?: string };
type ConditionEdit = { action: string; target?: string; term?: string; text?: string; status?: string };
type ConditionRow = { target: string; value: string; term?: string; soft: boolean };
type Workspace = { active_roadmap_id: string | null; revision: number; active: Saved | null; versions: Saved[] };
type Turn = { message?: string; changes?: Record<string, unknown> };
type Difference = { course: string; term: string };
type Comparison = { added: Difference[]; removed: Difference[]; moved: { course: string; from: string; to: string }[];
  load_changes: { term: string; before: string; after: string }[];
  before_status: string; after_status: string; before_graduation_term: string | null; after_graduation_term: string | null };
type Refinement = { base: Saved; status: string; request_id: string; preview: Preview | null; comparison: Comparison | null;
  preferences?: { courses: { matched: string[]; unmatched: string[] };
    desired_load: { term: string; desired: string; planned: string; matched: boolean }[];
    matched_interests: string[]; workload_evidence?: string | null };
  conditions: { hard: string[]; soft: string[]; unresolved: string[]; conflicts: string[]; limitations: string[]; operations?: ConditionEdit[] } };
type Check = { status: string; needs_revalidation: boolean; unassigned?: Slot[] };

const input = "rounded border border-slate-400 px-2 py-1";
const button = "rounded border border-blue-900 px-3 py-2 text-blue-900 disabled:opacity-50";
const statuses: Record<string, string> = {
  VERIFIED_PLAN: "검증된 계획", CONDITIONAL_PLAN: "조건부 계획", PARTIAL_PLAN: "부분 계획",
  INFEASIBLE: "지정한 조건에서 목표 충족 불가", INDETERMINATE: "근거 또는 해 확인 필요",
  COMPLETE_REQUIREMENTS_PLAN: "요건 검산 완료", CONDITIONAL_COMPLETE_PLAN: "조건부 요건 충족",
  DATA_UNAVAILABLE: "공식 자료 확인 필요", SOLVER_LIMIT: "계산 한도 내에 확인하지 못함",
  EXECUTION_FAILED: "로드맵 계산 오류", ALREADY_SATISFIED: "추가 과목 이수 불필요",
  DATA_INSUFFICIENT: "공식 근거 확인 필요", SEARCH_INCOMPLETE: "탐색 시간 내에 계획을 확인하지 못함",
  INVALID_INPUT: "서로 충돌하는 입력 조건", ERROR: "로드맵 계산 오류",
  requires_replanning: "재계획 필요", conditional_requirements_met: "계획대로 이수하면 요건 충족",
  requirements_remaining: "미충족 요건이 남아 있음",
};
const reasons: Record<string, string> = {
  unsupported_academic_scope: "이 학번과 졸업 유형의 규칙을 확인할 수 없습니다.",
  minimum_exceeds_term_capacity: "최소 이수학점이 확인된 학기 상한을 넘습니다.",
  minimum_capacity_unverified: "최소 이수학점을 배정할 공식 개설 또는 학기 상한을 확인할 수 없습니다.",
  required_excluded: "필수 희망 과목과 제외 과목이 겹칩니다.",
  no_available_terms: "배정 가능한 정규학기가 없습니다.",
  required_course_or_cap_unverified: "희망 필수 과목의 개설이나 학기 상한을 확인할 수 없습니다.",
  credit_cap_below_remaining_credits: "설정된 학점 상한으로 남은 총학점을 모두 배정하기 어렵습니다.",
  requirements_or_courses_outside_supported_evidence: "일부 교양·타 전공·인증 요건의 과목 근거가 부족합니다.",
  independent_requirements_remaining: "A13 재진단에 미충족 또는 미확인 요건이 남았습니다.",
  personal_registration_limit_unverified: "개인별 상한 또는 향후 학기 상한에 가정이 포함됩니다.",
  no_schedule_with_user_constraints: "선수 순서와 사용자 필수 조건을 만족하는 구성을 찾지 못했습니다.",
  solver_or_independent_check_unresolved: "해 또는 독립 재검증 결과를 확정하지 못했습니다.",
  candidate_analysis_time_limit: "후보 과목 검토 시간이 지나 확인한 범위에서 계획을 생성했습니다.",
  prerequisite_cycle: "선수과목 근거에 순환이 있어 확인이 필요합니다.",
  no_additional_course_required: "현재 확인한 요건에는 추가 과목 배정이 필요하지 않습니다.",
};
const types: Record<string, string> = { earliest: "최단 졸업형", balanced: "학업 부담 균형형", reliable: "개설 안정성 우선형" };
const evidence: Record<string, string> = {
  CONFIRMED: "공식 개설", ARCHIVE_OBSERVED: "공식 공지의 개설 관측", HISTORICALLY_SUPPORTED: "과거 이력 기반 예상", LIMITED_EVIDENCE: "제한적 개설 근거",
};
const termMode: Record<string, string> = { regular: "정규학기", summer: "여름 계절학기", winter: "겨울 계절학기",
  leave: "휴학", exchange: "교환학생" };

function codes(value: FormDataEntryValue | null) {
  return String(value ?? "").trim().toUpperCase().split(/[\s,]+/).filter(Boolean);
}

function termsBetween(first: string, last: string, seasonal: boolean) {
  if (!/^20\d{2}-[12]$/.test(first) || !/^20\d{2}-[12]$/.test(last) || first > last) return [];
  const result = [];
  for (let year = Number(first.slice(0, 4)); year <= Number(last.slice(0, 4)); year += 1) {
    for (const semester of seasonal ? [1, 3, 2, 4] : [1, 2]) {
      const term = `${year}-${semester}`;
      const lower = `${year}-${semester === 3 ? 1 : semester === 4 ? 2 : semester}`;
      const higher = `${year + Number(semester === 4)}-${semester === 3 ? 2 : semester === 4 ? 1 : semester}`;
      if (lower >= first && higher <= last) result.push(term);
    }
  }
  return result;
}

function SlotList({ slots }: { slots: Slot[] }) {
  if (!slots.length) return null;
  return <div><h4 className="font-medium">미배정 요건</h4><ul className="ml-5 list-disc">
    {slots.map((slot) => <li key={slot.requirement_id}>{slot.label} · {slot.gap ?? "확인 필요"}</li>)}
  </ul></div>;
}

function CurrentRules({ rule }: { rule: Rule }) {
  return <li>
    {rule.label} · {rule.status === "unknown" ? "확인 필요" : `확정 ${rule.current} / 기준 ${rule.target}
      · 확정 부족 ${rule.gap} · 이수 가정 부족 ${rule.projected_gap}`}
    {rule.status === "projected" && " · 수강 중 과목 이수 시 충족"}
    {rule.source_locator && <span className="text-sm text-slate-600"> · 근거 {rule.source_locator}</span>}
    {rule.children.length > 0 && <ul className="ml-5 list-disc">
      {rule.children.map((child) => <CurrentRules key={child.id} rule={child} />)}
    </ul>}
  </li>;
}

const conditionLabels: Record<string, string> = {
  clarify_requested_change: "학점, 학기 또는 과목 중 변경할 항목을 알려주세요.",
  identify_fixed_term: "과목을 배치할 학기를 알려주세요.",
  identify_course_action: "과목을 포함, 제외 또는 고정할지 알려주세요.",
  term_outside_existing_scope: "기존 계획의 학기 범위에서 변경할 수 있습니다.",
  seasonal_capacity_and_offerings_need_evidence: "계절학기 개설과 수강 가능 학점은 확인이 필요합니다.",
  future_timing_requires_official_sections: "미래 학기의 시간 조건은 공식 분반에서 다시 확인합니다.",
  workload_requires_authorized_review_evidence: "팀플·과제량은 확인된 자료가 있을 때 평가할 수 있습니다.",
  official_interest_classification_incomplete: "분야 전체를 제외할 공식 과목 분류가 부족합니다. 제외할 학정번호를 알려주세요.",
  ambiguous_negation: "어떤 조건을 적용하거나 해제할지 확인이 필요합니다.",
};

function conditionName(key: string) {
  return ({ cap: "최대학점", minimum: "최소 학점", exact: "정확한 학점", credit_preference: "희망 학점", fixed_terms: "과목·학기 고정",
    required: "필수 과목", excluded: "제외 과목", target_term: "졸업 목표 학기", mode: "재학 상태",
    seasonal_policy: "계절학기", light_final_term: "마지막 학기 부담", interests: "관심 분야",
    excluded_weekdays: "공강", workload: "수강 부담", minimize_changes: "기존 배치 유지",
    desired: "희망 학점", preferred: "선호 과목", preferred_campus: "선호 캠퍼스", campus_only: "캠퍼스 제한",
    earliest_start: "가장 이른 수업", latest_end: "가장 늦은 수업", early_required: "전공 우선 이수",
    early_advanced: "고학년 과목 우선", preferences: "선호", restrictions: "추가 제한", initial_settings: "기본 설정",
  } as Record<string, string>)[key] ?? key;
}

const validationLabels: Record<string, string> = {
  DRAFT: "서버 검증 기록 없음", STALE: "최신 근거 변경", INVALIDATED: "현재 조건으로 채택 불가",
  VALIDATED_COMPLETE: "전체 충족 검산 완료", VALIDATED_CONDITIONAL: "조건부 충족 검산 완료",
  VALIDATED_PARTIAL: "부분 충족 검산 완료",
};

const conditionValues: Record<string, string> = {
  finance: "금융", theory: "경제이론", econometrics: "계량경제", statistics: "통계", data: "데이터 분석",
  programming: "프로그래밍", ai: "인공지능", policy: "정책", international: "국제",
  sinchon: "신촌", allow: "포함 검토", exclude: "제외", leave: "휴학", exchange: "교환학생",
  regular: "정규학기", summer: "여름학기", winter: "겨울학기", less_homework: "과제 적은 과목", less_teamwork: "팀플 적은 과목",
};

function conditionValue(target: string, value: unknown): string {
  if (typeof value === "boolean") return value ? "사용" : "해제";
  if (typeof value === "number") return [Math.floor(value / 60), value % 60]
    .map((unit) => String(unit).padStart(2, "0")).join(":");
  if (Array.isArray(value)) return target === "excluded_weekdays" ? value.map((day) => "월화수목금토"[day] + "요일").join(", ")
    : value.map((item) => conditionValues[String(item)] ?? String(item)).join(", ");
  if (value && typeof value === "object") return Object.entries(value).map(([course, term]) => course + " " + term).join(", ");
  return conditionValues[String(value)] ?? String(value);
}

function conditionsFor(settings: Settings): ConditionRow[] {
  const hard = ["target_term", "required", "excluded", "fixed_terms", "campus_only", "excluded_weekdays",
    "earliest_start", "latest_end", "seasonal_policy"];
  const soft = ["preferred", "preferred_campus", "interests", "workload", "light_final_term",
    "early_required", "early_advanced", "minimize_changes"];
  const result: ConditionRow[] = [...hard, ...soft].flatMap((target) => {
    if (settings[target] == null) return [];
    const value = conditionValue(target, settings[target]);
    return value ? [{ target, value, soft: soft.includes(target) }] : [];
  });
  for (const row of settings.terms ?? []) {
    result.push({ target: "mode", value: conditionValues[row.mode] ?? row.mode, term: row.term, soft: false });
    for (const [target, value] of [["cap", row.cap], ["minimum", row.minimum], ["desired", row.desired]]) {
      if (target && value != null) result.push({ target, value: value + "학점", term: row.term, soft: target === "desired" });
    }
  }
  return result;
}

function DraftConditions({ settings }: { settings: Settings }) {
  const rows = conditionsFor(settings);
  return <details className="rounded border border-slate-300 p-3" open>
    <summary className="cursor-pointer font-semibold">대안에 적용한 조건</summary>
    {([['사용자 필수 조건', false], ['사용자 선호 조건', true]] as const).map(([title, soft]) => <div className="mt-2" key={title}>
      <h4 className="font-semibold">{title}</h4>
      <ul>{rows.filter((row) => row.soft === soft).map((row) => <li key={`${row.term ?? ""}:${row.target}`}>
        {row.term && `${row.term} `}{conditionName(row.target)} · {row.value}
      </li>)}</ul>
    </div>)}
  </details>;
}

function minutes(input: FormDataEntryValue | null) {
  if (!input) return undefined;
  const [hour, minute] = String(input).split(":").map(Number);
  return hour * 60 + minute;
}

function DirectRestrictions({ busy, onChange }: { busy: boolean; onChange: (changes: Record<string, unknown>) => void }) {
  return <form className="grid gap-2 rounded border border-slate-200 p-3" aria-label="수업 제한 직접 편집" onSubmit={(event) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const days = data.getAll("freeDay").map(Number);
    const changes = Object.fromEntries(Object.entries({ campus_only: data.get("campus") || undefined,
      earliest_start: minutes(data.get("from")), latest_end: minutes(data.get("to")),
      excluded_weekdays: days.length ? days : undefined }).filter(([, value]) => value !== undefined));
    if (Object.keys(changes).length) onChange(changes);
  }}>
    <fieldset className="flex flex-wrap gap-x-3 gap-y-2">
      <legend className="font-semibold">필수 공강 교체</legend>
      {Array.from("월화수목금토", (day, index) => <label key={day}>
        <input type="checkbox" name="freeDay" value={index} disabled={busy} /> {day}
      </label>)}
    </fieldset>
    <div className="flex flex-wrap gap-2">
      <label>최초 시작 <input type="time" name="from" className={input} disabled={busy} /></label>
      <label>최종 종료 <input type="time" name="to" className={input} disabled={busy} /></label>
      <label>캠퍼스 제한 <select name="campus" className={input} disabled={busy}>
        <option value="">유지</option><option value="sinchon">신촌</option><option value="international">국제</option>
      </select></label>
    </div>
    <button className={`${button} justify-self-start`} disabled={busy}>수업 제한으로 대안 검산</button>
  </form>;
}

function ActiveConditions({ saved, busy, onEdit }: { saved: Saved; busy: boolean; onEdit: (edit: ConditionEdit) => void }) {
  const rows = conditionsFor(saved.settings);
  return <details className="rounded border border-slate-300 p-3">
    <summary className="cursor-pointer font-semibold">활성 계획 V{saved.version_number}에 적용된 조건</summary>
    {([["필수 조건", false], ["선호 조건", true]] as const).map(([title, soft]) =>
      <div className="my-3" key={title}>
        <h4 className="font-semibold">{title}</h4>
        <ul className="grid gap-1">{rows.filter((row) => row.soft === soft).map((row) =>
          <li className="flex flex-wrap items-center gap-2" key={(row.term ?? "") + row.target}>
            <span>{row.term ? row.term + " " : ""}{conditionName(row.target)} · {row.value}</span>
            {!["target_term", "mode"].includes(row.target) && <button type="button" className={button} disabled={busy}
              aria-label={conditionName(row.target) + " 해제"}
              onClick={() => onEdit({ target: row.target, term: row.term, action: "CLEAR" })}>해제</button>}
          </li>)}</ul>
      </div>)}
    <div className="flex flex-wrap gap-2">
      {([["preferences", "모든 선호 초기화"], ["restrictions", "사용자 제한 초기화"],
        ["initial_settings", "기본 설정으로 다시 계산"]] as const).map(([target, label]) =>
        <button type="button" className={button} key={target} disabled={busy}
          onClick={() => onEdit({ target, action: "RESET" })}>{label}</button>)}
    </div>
  </details>;
}

function PlanDifference({ value }: { value: Comparison }) {
  return <div className="grid gap-1" aria-label="계획 비교">
    <p>{statuses[value.before_status] ?? value.before_status} → {statuses[value.after_status] ?? value.after_status}</p>
    <p>예상 졸업 {value.before_graduation_term ?? "미확인"} → {value.after_graduation_term ?? "미확인"}</p>
    <ul className="ml-5 list-disc">
      {value.added.map((row) => <li key={`add-${row.course}-${row.term}`}>{row.term} {row.course} 추가</li>)}
      {value.removed.map((row) => <li key={`remove-${row.course}-${row.term}`}>{row.term} {row.course} 제외</li>)}
      {value.moved.map((row) => <li key={`move-${row.course}-${row.from}`}>{row.course} {row.from}에서 {row.to}로 이동</li>)}
      {value.load_changes.map((row) => <li key={row.term}>{row.term} {row.before}학점에서 {row.after}학점으로 변경</li>)}
    </ul>
  </div>;
}

export default function RoadmapPanel({ token, profile, route, recognition, includeInProgress, pendingTotal, onTimetable,
  reviewWeights, initialTerm, initialTarget, initialCredits, preferredCampus, onActivePlanChange }: {
  token: string; profile: string; route: string; recognition: unknown; includeInProgress: boolean;
  pendingTotal: string | null;
  reviewWeights: ReviewWeights;
  initialTerm: string; initialTarget: string; initialCredits: string;
  preferredCampus: string | null;
  onTimetable: (link: RoadmapTimetableLink) => void;
  onActivePlanChange: () => void;
}) {
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [refiningId, setRefiningId] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [refinement, setRefinement] = useState<Refinement | null>(null);
  const [savedComparison, setSavedComparison] = useState<Comparison | null>(null);
  const busyRequest = useRef(false);
  const [first, setFirst] = useState(initialTerm);
  const [last, setLast] = useState(initialTarget);
  const [seasonal, setSeasonal] = useState(false);
  const [result, setResult] = useState<Preview | null>(null);
  const [stored, setStored] = useState<Saved[]>([]);
  const [checks, setChecks] = useState<Record<string, Check>>({});
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [activePreview, setActivePreview] = useState<AbortController | null>(null);
  const endpoint = `/api/v1/student/profiles/${profile}/roadmaps`;
  const terms = termsBetween(first, last, seasonal);

  async function call<T>(path: string, method = "GET", body?: unknown, signal?: AbortSignal): Promise<T> {
    const response = await fetch(endpoint + path, { method, headers: {
      Authorization: `Bearer ${token}`, "Content-Type": "application/json",
    }, body: body ? JSON.stringify(body) : undefined, signal });
    if (!response.ok) {
      const failure = await response.json();
      throw new Error(failure.code ?? "roadmap_request_failed");
    }
    return (await response.json()).data;
  }

  async function run(work: () => Promise<void>) {
    if (busyRequest.current) return;
    busyRequest.current = true;
    setBusy(true);
    setStatus("");
    try { await work(); }
    catch (error) {
      setStatus(error instanceof Error && error.message === "roadmap_preview_changed"
        ? "입력 또는 근거가 바뀌었습니다. 로드맵을 다시 생성하세요."
        : error instanceof Error && error.message === "roadmap_selection_changed"
          ? "다른 화면에서 활성 계획이 변경됐습니다. 저장 목록을 다시 조회해 주세요."
        : error instanceof Error && ["roadmap_refresh_before_activation", "roadmap_validation_evidence_changed"].includes(error.message)
          ? "공식 자료 또는 학적이 바뀌었습니다. 현재 자료로 다시 계산해 주세요."
        : error instanceof Error && error.message === "roadmap_search_busy"
          ? "다른 로드맵을 계산 중입니다. 잠시 뒤 다시 시도하세요."
          : error instanceof Error && error.name === "AbortError"
            ? "로드맵 계산을 취소했습니다."
            : error instanceof Error && error.name === "TimeoutError"
              ? "응답 시간이 지났습니다. 현재 조건으로 다시 시도하세요."
              : "로드맵을 처리하지 못했습니다. 접속과 입력 조건을 확인하세요.");
    } finally {
      busyRequest.current = false;
      setBusy(false);
    }
  }

  async function loadWorkspace() {
    const next = await call<Workspace>("/workspace");
    setWorkspace(next);
    setStored(next.versions);
    return next;
  }

  function chooseBase(id: string) {
    setRefiningId(id);
    setTurns([]);
    setRefinement(null);
    setSavedComparison(null);
  }

  function refine(id: string, turn: Turn) {
    const prior = id === refiningId ? turns : [];
    if (id !== refiningId) chooseBase(id);
    void run(async () => {
      const controller = new AbortController();
      setActivePreview(controller);
      setStatus("요청 조건으로 대안을 검산하고 있습니다.");
      try {
        const updated = await call<Refinement>(`/${id}/refine`, "POST", {
          ...turn, prior_turns: prior, request_id: crypto.randomUUID(),
        }, AbortSignal.any([controller.signal, AbortSignal.timeout(25000)]));
        setRefinement(updated);
        if (updated.preview?.alternatives.length) {
          if (prior.length < 8) setTurns([...prior, turn]);
          setStatus("대안 검산이 끝났습니다.");
        } else {
          setStatus("요청 조건을 반영한 새 계획을 확보하지 못했습니다. 기존 계획을 확인할 수 있습니다.");
        }
      } finally {
        setActivePreview(null);
      }
    });
  }

  async function activate(saved: Saved) {
    await run(async () => {
      const state = workspace ?? await loadWorkspace();
      const partial = saved.plan.status === "PARTIAL_PLAN";
      if (!window.confirm(partial ? "부족 요건이 남은 계획을 활성 계획으로 선택하시겠습니까?"
        : `V${saved.version_number} 계획을 활성 계획으로 선택하시겠습니까?`)) return;
      await call(`/${saved.id}/activate`, "POST", {
        confirmation: true, expected_revision: state.revision, expected_plan: state.active_roadmap_id,
        allow_partial: partial,
      });
      onActivePlanChange();
      await loadWorkspace();
      chooseBase(saved.id);
      setStatus(`V${saved.version_number} 계획을 선택했습니다.`);
    });
  }

  function preview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const preferredTerms = String(form.get("preferredTerms") ?? "").trim().toUpperCase().split(/[,\s]+/).filter(Boolean);
    if (preferredTerms.some((item) => !/^[A-Z]{3}\d{4}=20\d{2}-[12]$/.test(item))) {
      setStatus("희망 학기를 학정번호=학기 형식으로 입력하세요.");
      return;
    }
    const campus = String(form.get("campus") ?? "");
    setResult(null);
    void run(async () => {
      setStatus("로드맵을 계산하고 있습니다.");
      const controller = new AbortController();
      setActivePreview(controller);
      try {
        const next = await call<Preview>("/preview", "POST", {
        target_term: last, route: route || null, recognition,
        include_in_progress: includeInProgress, portal_pending_total: pendingTotal,
        review_priority: form.has("reviewPriority"), review_weights: form.has("reviewPriority") ? reviewWeights : null,
        preferred: codes(form.get("preferred")), required: codes(form.get("required")), excluded: codes(form.get("excluded")),
        preferred_campus: campus || null, campus_only: form.has("campusOnly") && campus ? campus : null,
        early_required: form.has("early"), preferred_terms: Object.fromEntries(preferredTerms.map((item) => item.split("="))),
        terms: terms.map((term) => ({
          term, mode: form.get(`mode:${term}`) ?? (term.endsWith("-3") ? "summer" : "winter"),
          cap: form.get(`cap:${term}`) || null, desired: form.get(`desired:${term}`) || null,
          minimum: form.get(`minimum:${term}`) || null,
        })),
        }, AbortSignal.any([controller.signal, AbortSignal.timeout(25000)]));
        setResult({ ...next, request_id: crypto.randomUUID() });
        setStatus("");
      } finally {
        setActivePreview(null);
      }
    });
  }

  async function save(plan: Plan, preview: Preview | null = result, source?: Refinement) {
    if (!preview || !window.confirm("이 로드맵을 저장하시겠습니까?")) return;
    await run(async () => {
      const record = await call<Saved>("", "POST", { confirmation: true, settings: preview.settings, plan_id: plan.id,
        selection: plan.selection, parent_id: source?.base.id, request_id: source?.request_id ?? preview.request_id });
      setStored((rows) => [record, ...rows.filter((item) => item.id !== record.id)]);
      setStatus("로드맵을 저장했습니다.");
    });
  }

  return <section aria-label="개인별 수강 로드맵" className="domain-panel grid gap-4">
    <h2 className="text-xl font-semibold">개인별 수강 로드맵</h2>
    {workspace?.active && <section className="grid gap-2 rounded border border-slate-300 p-3" aria-label="활성 로드맵">
      <h3 className="font-semibold">활성 로드맵 V{workspace.active.version_number}</h3>
      <p>{statuses[workspace.active.plan.status]} · {workspace.active.plan.credits}학점</p>
      <p>예상 졸업 {workspace.active.plan.estimated_graduation_term ?? "미확인"}
        {workspace.active.needs_revalidation && " · 최신 규칙 및 개설 근거 확인 필요"}</p>
      <button className={button} disabled={busy} onClick={() => chooseBase(workspace.active!.id)}>활성 계획 수정</button>
    </section>}
    <form className="grid gap-3" aria-busy={busy} onSubmit={preview}>
      <fieldset disabled={busy} className="grid gap-3">
        <div className="flex flex-wrap gap-3">
          <label>계획 시작 학기 <input className={input} value={first} onChange={(event) => setFirst(event.target.value)}
            pattern="20[0-9]{2}-[12]" placeholder="2027-1" required /></label>
          <label>목표 졸업 학기 <input className={input} value={last} onChange={(event) => setLast(event.target.value)}
            pattern="20[0-9]{2}-[12]" placeholder="2028-2" required /></label>
          <label><input type="checkbox" checked={seasonal} onChange={(event) => setSeasonal(event.target.checked)} /> 계절학기 검토</label>
        </div>
        {terms.length > 0 && terms.length <= 12 && <div className="grid gap-2">
          {terms.map((term) => <fieldset className="flex flex-wrap gap-3" key={term}>
            <legend className="font-medium">{term}</legend>
            {/[12]$/.test(term) ? <label>학기 계획 <select className={input} name={`mode:${term}`}>
              <option value="regular">재학</option><option value="leave">휴학</option><option value="exchange">교환학생</option>
            </select></label> : <span>계절학기 · 개설 근거 확인 필요</span>}
            <label>최대 수강학점 <input className={input} type="number" name={`cap:${term}`} min="0" max="40" step="0.01" /></label>
            {/[12]$/.test(term) && <label>최소 수강학점 <input className={input} type="number"
              name={`minimum:${term}`} min="0" max="40" step="0.01" /></label>}
            <label>희망 수강학점 <input className={input} type="number" name={`desired:${term}`} min="0" max="40" step="0.01" defaultValue={initialCredits} /></label>
          </fieldset>)}
        </div>}
        <div className="grid gap-2 sm:grid-cols-2">
          <label>반드시 수강할 과목 <input className={input} name="required" maxLength={240} /></label>
          <label>가급적 수강할 과목 <input className={input} name="preferred" maxLength={600} /></label>
          <label>제외할 과목 <input className={input} name="excluded" maxLength={600} /></label>
          <label>과목별 희망 학기 <input className={input} name="preferredTerms" placeholder="ECO1103=2027-1" maxLength={600} /></label>
          <label>선호 캠퍼스 <select className={input} name="campus" defaultValue={preferredCampus ?? ""}><option value="">전체</option>
            <option value="sinchon">신촌</option><option value="international">국제</option></select></label>
          <label><input type="checkbox" name="campusOnly" /> 선택 캠퍼스만</label>
          <label><input type="checkbox" defaultChecked name="early" /> 전공필수 조기 이수</label>
          <label><input type="checkbox" name="reviewPriority" /> 검증된 강의 평가 우선</label>
        </div>
        <p className="text-sm">수강중 과목 {includeInProgress ? "포함" : "제외"} · 상한이 확인되지 않은 학기는 입력한 상한으로 계산합니다.</p>
        <button className={button} disabled={!terms.length || terms.length > 12}>로드맵 생성</button>
      </fieldset>
    </form>
    {status && <p role="status">{status}</p>}
    {busy && activePreview && <button type="button" className={button}
      onClick={() => activePreview.abort()}>계산 취소</button>}
    {result && <div aria-label="로드맵 결과" className="grid gap-3">
      <h3 className="text-lg font-semibold">{statuses[result.plan_status ?? result.status] ?? result.status}</h3>
      {result.target_feasibility && <p>목표 {result.target_feasibility.target_term} · {
        statuses[result.target_feasibility.status] ?? result.target_feasibility.status}</p>}
      <p>확정 취득 {result.totals.confirmed}학점
        {result.totals.gpa && <> · GPA {result.totals.gpa}</>}
        {result.reference_term && <> · 개설 근거 {result.reference_term}</>}
        {result.current.assessment?.children.filter((rule) => rule.id === "total").map((rule) =>
          <span key={rule.id}> · 졸업 필요 {rule.target}학점 · 부족 {rule.gap}학점</span>)}</p>
      <p>개별 확인 수강중 {result.totals.identified_pending_credits}학점
        {result.totals.unidentified_pending_credits !== null && <> · 과목 미확인 {result.totals.unidentified_pending_credits}학점
          · 전체 이수 가정 {result.totals.expected_if_all_reported_pass}학점</>}</p>
      {result.current.assessment && <details>
        <summary>현재 졸업요건 충족 현황</summary>
        <ul className="ml-5 list-disc"><CurrentRules rule={result.current.assessment} /></ul>
      </details>}
      <ul className="ml-5 list-disc">{result.reasons.map((reason) => <li key={reason}>{reasons[reason] ?? reason}</li>)}</ul>
      {!!result.missing_sources?.length && <details>
        <summary>확인이 필요한 근거 {result.missing_sources.length}건</summary>
        <ul className="ml-5 list-disc">{result.missing_sources.map(({ kind, id }) =>
          <li key={kind + id}>{({ academic_requirement: "졸업요건",
            course_or_eligibility: "과목 개설 또는 수강 자격", registration_limit: "수강학점 상한",
          } as Record<string, string>)[kind] ?? kind} · {id}</li>)}</ul>
      </details>}
      {!!result.recovery_options?.length && <ul className="ml-5 list-disc">
        {result.recovery_options.map(({ action, label }) => <li key={action}>{label}</li>)}
      </ul>}
      {result.alternatives.map((plan) => <article className="grid gap-2 rounded border border-slate-300 p-3" key={plan.id}>
        <h4 className="font-semibold">{plan.search_stage === "feasibility" ? "최초 충족 기준안" :
          plan.search_stage === "revalidated" ? "저장 계획 재검증" : types[plan.strategy]} · {statuses[plan.status]}</h4>
        <p>추가 {plan.credits}학점 · 예상 졸업 {plan.estimated_graduation_term ?? "미확인"} · 계산 {
          plan.solver_solution_status ?? plan.solver_status}{plan.solver_time_limited && " · 제한 시간 내 결과"}</p>
        <p>학기 최대 {plan.tradeoffs.peak_credits}학점 · 개설 전망 {plan.tradeoffs.projected_courses}과목
          · 제한적 근거 {plan.tradeoffs.limited_evidence_courses}과목</p>
        {plan.terms.map((term) => <details className="ai-plan-term" key={term.term} open>
          <summary><strong>{term.term}</strong> · {termMode[term.mode] ?? "학기 상태 확인 필요"} · 계획 {term.credits}학점 / 상한 {term.effective}학점</summary>
          {term.mode === "regular" && <a className="text-blue-900 underline" href="#study-timetable"
            onClick={() => onTimetable({ term: term.term,
              draft_roadmap: { plan_id: plan.id, settings: result.settings, selection: plan.selection } })}>시간표로 연결</a>}
          {term.courses.length > 0 && <ul className="ml-5 list-disc">{term.courses.map((course) => <li key={course.code}>
            <Link className="text-blue-900 underline" href={`/catalogue/${course.code}`}>{course.code} {course.title}</Link>
            {" · "}{course.credits}학점 · {evidence[course.offering]}{course.fixed && " · 고정"}
            {course.offering !== "CONFIRMED" && ` (${course.matching_open_terms}/${course.matching_observed_terms}학기)`}
            {course.area && " · " + course.area}
            {course.registration_eligibility && " · " + ({
              ELIGIBLE: "과목 수강 자격 확인", CONDITIONAL: "선이수 등 조건부 자격", INELIGIBLE: "수강 자격 불충족",
              UNKNOWN: "수강 자격 확인 필요",
            } as Record<string, string>)[course.registration_eligibility.status]}
            {course.required_prerequisites && course.required_prerequisites.length > 0 &&
              <> · 선수 {course.required_prerequisites.join(", ")}</>}
            {course.prerequisite_rules && course.prerequisite_rules.length > 0 &&
              <> · 근거 {Array.from(new Set(course.prerequisite_rules.map((rule) => rule.source))).join(", ")}</>}
            {plan.prerequisite_review?.issues.some((issue) => issue.code === "conditional_section_prerequisite" &&
              issue.course === course.code && issue.term === term.term) && " · 선수조건 확인 필요"}
            {course.reason === "required_preference" && " · 필수 희망 과목"}
            {course.requirements.length > 0 && <> · {course.requirements.map((rule) => rule.label).join(", ")}</>}
            {course.review_score && <ReviewSummary value={course.review_score} />}
          </li>)}</ul>}
        </details>)}
        <SlotList slots={plan.unassigned} />
        <button className={button} disabled={busy} onClick={() => void save(plan)}>이 대안 저장</button>
      </article>)}
      {!result.alternatives.length && <SlotList slots={result.unassigned ?? []} />}
    </div>}
    {refiningId && <section className="grid gap-3 rounded border border-slate-300 p-3" aria-label="로드맵 개인화">
      <h3 className="font-semibold">계획 수정</h3>
      <form className="grid gap-2" onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const message = String(data.get("change") ?? "").trim();
        if (message) refine(refiningId, { message });
      }}>
        <label className="grid gap-1">원하는 변경 <textarea className={input} name="change" maxLength={600}
          placeholder="매 학기 15학점 정도, 마지막 학기 부담 줄이기" required disabled={busy} /></label>
        <button className={button} disabled={busy || turns.length >= 8}>조건 반영 대안 생성</button>
      </form>
      <div className="flex flex-wrap gap-2">
        {["매 학기 15학점 정도", "마지막 학기 부담 줄이기", "전공과목 먼저", "계절학기 제외",
          "한 학기 일찍 졸업", "기존 계획 최대한 유지"].map((message) =>
          <button key={message} type="button" className={button} disabled={busy || turns.length >= 8}
            onClick={() => refine(refiningId, { message })}>{message}</button>)}
      </div>
      <form className="flex flex-wrap gap-2" onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const course = codes(data.get("course"))[0];
        const term = String(data.get("term"));
        const action = String(data.get("edit"));
        if (!course) return;
        const changes = action === "move" ? { fixed_terms: { [course]: term } }
          : action === "exclude" ? { excluded: [course] } : action === "clear_fixed" ? { clear_fixed: [course] }
          : { required: [course] };
        refine(refiningId, { changes });
      }}>
        <label>학정번호 <input name="course" className={input} pattern="[A-Za-z]{3}[0-9]{4}" required /></label>
        <label>편집 <select name="edit" className={input}>
          <option value="move">이동 또는 고정</option><option value="required">필수 추가</option>
          <option value="exclude">과목 제외</option><option value="clear_fixed">고정 해제</option>
        </select></label>
        <label>학기 <select name="term" className={input}>
          {(stored.find((item) => item.id === refiningId)?.plan.terms ?? []).filter((row) => row.mode === "regular")
            .map((row) => <option key={row.term}>{row.term}</option>)}
        </select></label>
        <button className={button} disabled={busy || turns.length >= 8}>편집 후 검산</button>
      </form>
      <form className="flex flex-wrap gap-2" onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const term = String(data.get("creditTerm") ?? "");
        const desired = String(data.get("desired") ?? "");
        const cap = String(data.get("cap") ?? "");
        const minimum = String(data.get("minimum") ?? "");
        const exact = String(data.get("exact") ?? "");
        const mode = String(data.get("termMode") ?? "");
        const target = String(data.get("revisedTarget") ?? "");
        const seasonalPolicy = String(data.get("revisedSeasonal") ?? "");
        const changes: Record<string, unknown> = {};
        const edits = Object.fromEntries(Object.entries({ desired, cap, minimum, exact, mode }).filter(([, value]) => value));
        if (Object.keys(edits).length && term) changes.terms = { [term]: edits };
        if (target) changes.target_term = target;
        if (seasonalPolicy) changes.seasonal_policy = seasonalPolicy;
        if (Object.keys(changes).length) refine(refiningId, { changes });
      }}>
        <label>변경 학기 <select className={input} name="creditTerm">
          {(stored.find((item) => item.id === refiningId)?.plan.terms ?? []).filter((row) => /[12]$/.test(row.term))
            .map((row) => <option key={row.term}>{row.term}</option>)}
        </select></label>
        {([["desired", "희망 학점"], ["cap", "최대 학점"], ["minimum", "최소 학점"], ["exact", "정확한 학점"]] as const).map(([name, label]) =>
          <label key={name}>{label} <input type="number" className={input} name={name} min="0" max="40" step=".01" /></label>)}
        <label>재학 상태 <select name="termMode" className={input}>
          <option value="">기존 설정</option><option value="regular">재학</option>
          <option value="exchange">교환학생</option><option value="leave">휴학</option>
        </select></label>
        <label>새 목표 학기 <input className={input} name="revisedTarget" pattern="20[0-9]{2}-[12]" /></label>
        <label>계절학기 <select name="revisedSeasonal" className={input}>
          <option value="">기존 설정</option><option value="allow">검토</option><option value="exclude">제외</option>
        </select></label>
        <button className={button} disabled={busy || turns.length >= 8}>학기 조건 적용</button>
      </form>
      <DirectRestrictions busy={busy || turns.length >= 8} onChange={(changes) => refine(refiningId, { changes })} />
      <button type="button" className={button} disabled={busy || !turns.length}
        onClick={() => chooseBase(refiningId)}>누적 변경 초기화</button>
      {turns.length >= 8 && <p>다음 변경을 이어가려면 확인한 대안을 저장하고 그 버전을 선택하세요.</p>}
      {refinement && <div className="grid gap-2">
        <p>{statuses[refinement.status] ?? ({ INPUT_CONFLICT: "조건 충돌", CLARIFICATION_REQUIRED: "요청 확인 필요" } as
          Record<string, string>)[refinement.status] ?? refinement.status}</p>
        {!!refinement.conditions.hard.length && <p>필수 조건 {refinement.conditions.hard.map(conditionName).join(", ")}</p>}
        {!!refinement.conditions.soft.length && <p>선호 조건 {refinement.conditions.soft.map(conditionName).join(", ")}</p>}
        {[...new Set([...refinement.conditions.conflicts, ...refinement.conditions.unresolved, ...refinement.conditions.limitations])]
          .map((item) => <p key={item}>{conditionLabels[item] ?? (item.startsWith("required_excluded:")
            ? item.replace("required_excluded:", "필수와 제외에 함께 지정한 과목 ") : item)}</p>)}
        {!!refinement.conditions.operations?.length && <ul aria-label="해석한 변경 사항">
          {refinement.conditions.operations.map((operation, index) =>
            <li key={index}>{operation.text ?? conditionName(operation.target ?? "")}
              {operation.status === "UNRESOLVED" ? " · 확인 필요" : " · " +
                ({ ADD: "추가", REMOVE: "삭제", SET: "지정", REPLACE: "교체", CLEAR: "해제",
                  RESET: "초기화", KEEP: "유지", UNDO: "최근 변경 취소" } as Record<string, string>)[operation.action]}
              {operation.term ? " · " + operation.term : ""}</li>)}
        </ul>}
        {refinement.preferences && <div aria-label="선호 반영 결과">
          {!!refinement.preferences.courses.matched.length && <p>반영한 선호 과목 {refinement.preferences.courses.matched.join(", ")}</p>}
          {!!refinement.preferences.courses.unmatched.length && <p>배정하지 못한 선호 과목 {refinement.preferences.courses.unmatched.join(", ")}</p>}
          {refinement.preferences.desired_load.filter((row) => !row.matched).map((row) =>
            <p key={row.term}>{row.term} 희망 {row.desired}학점 · 계획 {row.planned}학점</p>)}
        </div>}
        {refinement.comparison && <PlanDifference value={refinement.comparison} />}
        {refinement.preview?.settings && <DraftConditions settings={refinement.preview.settings} />}
        {refinement.preview?.alternatives.map((plan) => <article key={plan.id} className="grid gap-2 rounded border border-slate-300 p-3">
          <h4 className="font-semibold">{statuses[plan.status]} · {plan.credits}학점</h4>
          {plan.terms.filter((row) => row.courses.length > 0).map((row) => <div key={row.term}>
            <p>{row.term} · {row.credits}학점</p>
            <ul>{row.courses.map((course) => <li key={course.code}>
              {course.code} {course.title} · {course.credits}학점 · {evidence[course.offering]}
            </li>)}</ul>
          </div>)}
          <SlotList slots={plan.unassigned} />
          <button className={button} disabled={busy}
            onClick={() => void save(plan, refinement.preview, refinement)}>개인화 대안 저장</button>
        </article>)}
      </div>}
    </section>}
    {workspace?.active && <ActiveConditions saved={workspace.active} busy={busy || turns.length >= 8}
      onEdit={(edit) => refine(workspace.active!.id, { changes: { operations: [edit] } })} />}
    {savedComparison && <PlanDifference value={savedComparison} />}
    <button className={button} disabled={busy} onClick={() => void run(async () => { await loadWorkspace(); })}>
      저장한 로드맵 조회
    </button>
    {stored.map((item) => <div className="grid gap-2 rounded border border-slate-300 p-3" key={item.id}>
      <p>V{item.version_number} · {types[item.plan.strategy]} · {item.plan.credits}학점
        {item.id === workspace?.active_roadmap_id && " · 활성"}
        {item.needs_revalidation && " · 재검증 필요"}</p>
      {item.validation_state && <p>{validationLabels[item.validation_state] ?? item.validation_state}</p>}
      <div className="flex flex-wrap gap-2">
        <button className={button} disabled={busy} onClick={() => chooseBase(item.id)}>이 계획 수정</button>
        {item.id !== workspace?.active_roadmap_id &&
          <button className={button} disabled={busy || item.needs_revalidation}
            onClick={() => void activate(item)}>{workspace?.active ? "이 버전 채택 또는 복원" : "활성 계획으로 선택"}</button>}
        {workspace?.active_roadmap_id && item.id !== workspace.active_roadmap_id &&
          <button className={button} disabled={busy} onClick={() => void run(async () => {
            setSavedComparison(await call<Comparison>(`/${workspace.active_roadmap_id}/compare/${item.id}`));
          })}>활성 계획과 비교</button>}
      </div>
      {checks[item.id] && <p>{statuses[checks[item.id].status] ?? checks[item.id].status}</p>}
      <div className="flex flex-wrap gap-2">
        {item.plan.terms.filter((term) => term.mode === "regular").map((term) =>
          <a key={term.term} className="text-blue-900 underline" href="#study-timetable"
            onClick={() => onTimetable({ term: term.term, roadmap_id: item.id })}>{term.term} 시간표로 연결</a>)}
        <button className={button} disabled={busy} onClick={() => void run(async () => {
          const check = await call<Check>(`/${item.id}/revalidate`, "POST");
          setChecks((previous) => ({ ...previous, [item.id]: check }));
        })}>재검증</button>
        <button className={button} disabled={busy} onClick={() => {
          if (window.confirm("저장한 로드맵을 삭제하시겠습니까?")) void run(async () => {
            await call(`/${item.id}`, "DELETE");
            if (refiningId === item.id) {
              setRefiningId(null);
              setRefinement(null);
            }
            await loadWorkspace();
          });
        }}>삭제</button>
      </div>
    </div>)}
  </section>;
}
