"use client";

import { useRef, useState, type FormEvent } from "react";
import { ReviewSummary, type Evaluation, type ReviewWeights } from "../review-summary";
import WeeklySchedule from "./weekly-schedule";
import type { PlanningValues } from "./planning-preferences";

export type RoadmapSelection = { ids: string[]; strategy: "earliest" | "balanced" | "reliable" };
export type RoadmapTimetableLink = { term: string; roadmap_id?: string;
  draft_roadmap?: { plan_id: string; settings: unknown; selection?: RoadmapSelection } };
type Scope = { term: string; observed_terms: string[]; state: string; historical_simulation: boolean;
  registration_status: string };
type Meeting = { day: number; start: number; end: number; mode: string; date: string | null };
type Eligibility = { status: string; term: string; phase: string | null; prerequisites: string[];
  missing_inputs: string[]; missing_sources: string[]; official_evidence: { id: string; locator: string; url?: string }[];
  recommended_conditions: string[] };
type Section = { id: string; course_code: string; name: string; campus: string; section: string; lab: string;
  registration_eligibility?: Eligibility | null;
  review_score?: Evaluation | null; official_operations?: { teamwork: boolean | null; teamwork_source: string | null };
  credits: string; status: string; schedule_state: string; delivery_state: string; source: string;
  observed_at: string; rooms: string[]; instructor_names: string[]; meetings: Meeting[]; warnings: string[];
  official_quota: number | null; official_quota_status: string;
  exam_observations: { kind: string; date: string; start: number; end: number | null; source: string }[] };
type BusyWindow = { day: string; start: string; end: string };
type Settings = { term: string; fixed_sections: string[]; unavailable?: { day: number; start: number; end: number }[];
  [key: string]: unknown };
type Choice = { status: string; term: Scope; selected_ids: string[]; sections: Section[]; input_version?: string;
  review_summary?: { observed_credit_weighted_mean: number | null; coverage: number; unscored_courses: number };
  credits: string; major_credits: string; advanced_credits: string; warnings: string[];
  metrics: { attendance_days: number; free_days: number[]; weekly_minutes: number; idle_minutes: number;
    lunch_gap_minutes: number; longest_daily_stay: number; campus_transitions: number;
    earliest: number | null; latest: number | null };
  academic_contributions: { course: string; category: string | null; conditional_credit: string }[];
  missing_required: { code: string; reasons: string[] }[];
  violations: { code: string; sections?: string[]; courses?: string[]; intervals?: [number, number][];
    date?: string; day?: number }[];
  blocking_pairs?: Choice["violations"]; revision: { added: string[]; removed: string[] };
  strategy?: string; solver_status?: string; needs_revalidation?: boolean; revalidation_reasons?: string[];
  replacement_search?: Preview };
type Preview = Choice & { alternatives: Choice[] };
type Saved = { id: string; plan: Choice; settings: Settings; needs_revalidation: boolean; revalidation_reasons: string[] };
type Candidates = { term: Scope; sections: Section[] };

const field = "rounded border border-slate-400 px-2 py-1";
const button = "rounded border border-blue-900 px-3 py-2 text-blue-900 disabled:opacity-50";
const days = ["월", "화", "수", "목", "금", "토", "일"];
const types: Record<string, string> = { graduation: "졸업요건 우선", free_days: "공강 최대화", compact: "시간 효율" };
const states: Record<string, string> = { VERIFIED_TIMETABLE: "확인된 시간표", CONDITIONAL_TIMETABLE: "조건부 시간표",
  PARTIAL_TIMETABLE: "부분 시간표", INFEASIBLE: "조건을 만족하는 시간표 없음", INDETERMINATE: "확인 필요",
  AWAITING_OFFICIAL_CATALOGUE: "공식 개설자료 대기" };
const labels: Record<string, string> = {
  cancelled: "공식 폐강", class_overlap: "수업시간 충돌", exam_overlap: "시험시간 충돌",
  campus_transfer: "캠퍼스 이동시간 부족", campus_transfer_unverified: "캠퍼스 이동시간 확인 필요",
  year_restriction: "공식 신청 학년 조건 미충족", primary_major: "확정 제1전공",
  year: "신청 학기의 진급학년", completed: "확정 선수과목 이수 내역", is_retake: "해당 과목 재수강 여부",
  uic_first: "UIC First 지정 여부", over_term: "초과학기 여부",
  official_year_restriction: "공식 학년 제한", official_section_prerequisites: "분반별 공식 선수과목 범위",
  official_major_and_other_restrictions: "공식 전공·기타 신청 제한",
  building_transfer: "건물 이동시간 부족", user_excluded: "제외 조건", fixed_sections_missing: "고정 분반 누락",
  class_time_unknown: "수업시간 미확인", partial_class_time: "일부 수업시간 미확인",
  teamwork_required: "현재 계획서에 팀 프로젝트 있음", teamwork_unknown: "현재 팀 프로젝트 여부 미확인",
  exam_time_unverified: "시험시간 미확인", exam_location_unverified: "시험 장소 미확인",
  delivery_unverified: "수업 방식 미확인", prerequisites_unverified: "선수과목 정보 미확인",
  evening_slot_applied_from_shared_class_grid: "공용 신촌 교시표를 사용한 야간 시간",
  prerequisite_missing: "공식 선수과목 미이수", official_section_unavailable: "공식 분반 미확인",
  "econ-priority-major": "경제학부 제1전공 조건 미충족", "econ-priority-year": "우선수강 진급학년 조건 미충족",
  "econ-priority-retake": "우선수강 기간 재수강 제외", "econ-priority-uic": "UIC First 지정 분반 우선수강 제외",
  "econ-priority-course-level": "경제학부 우선수강 과목 단위 미충족",
  blocked_day: "필수 공강", credit_limit: "학점 범위 초과 또는 미달", required_courses_missing: "필수 과목 누락",
  unavailable_time: "수강 불가능 시간", lunch_required: "점심시간 충돌", outside_allowed_hours: "허용 시간대 밖",
  nearby_building_transfer_unverified: "가까운 연강의 이동 경로 미확인",
  campus_travel_user_assumption: "캠퍼스 이동시간에 사용자 가정 적용",
  academic_exception_unverified: "개인별 수강학점 예외 미확인", official_cap_unverified: "공식 수강학점 상한 미확인",
  prior_pending_credits_unverified: "이전 학기 수강중 과목의 완료 미확인",
  existing_registration_times_unverified: "기존 수강중 과목 시간표 미확인",
  academic_record_or_rule_unverified: "학적 또는 적용 규칙 확인 필요", a13_scope_or_condition_unverified: "A13 적용 조건 확인 필요",
  official_offerings_changed: "공식 개설 근거 변경", academic_records_changed: "학적 변경",
  academic_rules_changed: "학사 규칙 변경", roadmap_changed: "연결 로드맵 변경",
  linked_roadmap_not_found: "연결 로드맵 확인 필요", roadmap_preview_changed: "로드맵을 다시 생성해 주세요.",
  timetable_inputs_changed: "자료가 변경됐습니다. 시간표를 다시 검증해 주세요.",
  invalid_request: "입력 형식과 학점 범위를 확인해 주세요.",
};

function clock(minute: number | null) {
  return minute === null ? "미확인" : `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;
}

const courseLabel = (section: Section) => `${section.course_code}-${section.section}-${section.lab} ${section.name}`;
const campusLabel = (campus: string) => campus === "sinchon" ? "신촌" : "국제";
const words = (value: FormDataEntryValue | null) => String(value ?? "").trim().split(/[\s,]+/).filter(Boolean);

const registrationPhases: Record<string, string> = {
  general_mileage: "일반 마일리지", freshman_entry: "첫 입학 학기", freshman_separate: "신입생·1학년 별도 신청",
  econ_priority: "경제학부 우선수강", uic_first: "UIC First", registration_change: "수강변경",
  additional: "추가 신청", waitlist: "대기순번", exception: "예외 신청",
};

const eligibilityStates: Record<string, string> = {
  ELIGIBLE: "수강 자격 확인", INELIGIBLE: "수강 불가", UNKNOWN: "수강 자격 추가 확인 필요",
};

function RegistrationEvidence({ value }: { value?: Eligibility | null }) {
  if (!value) return null;
  const missing = [...new Set([...value.missing_inputs, ...value.missing_sources])];
  return <div>
    <p>{eligibilityStates[value.status] ?? value.status} · {value.term}
      {value.phase && ` · ${registrationPhases[value.phase] ?? value.phase}`}</p>
    {value.prerequisites.length > 0 && <p>필수 선수과목 {value.prerequisites.join(", ")}</p>}
    {value.recommended_conditions.length > 0 && <p>계획서에 권장 사항 있음</p>}
    {missing.length > 0 && <p>확인 항목 {missing.map((reason) => labels[reason] ?? reason).join(", ")}</p>}
    {value.official_evidence.map(({id, locator, url}) => <p key={id + locator}>
      {url ? <a className="underline" href={url} target="_blank" rel="noreferrer">{locator}</a> : locator}
    </p>)}
  </div>;
}

function Details({ choice }: { choice: Choice }) {
  const violations = [...choice.violations, ...choice.blocking_pairs ?? []];
  return <div className="grid gap-2">
    <p className="font-semibold">{states[choice.status] ?? choice.status}
      {choice.term.historical_simulation && " · 과거 학기 시뮬레이션"}</p>
    <p>{choice.term.term} · {choice.credits}학점 · 전공 인정 예상 {choice.major_credits}학점
      · 3·4천 단위 {choice.advanced_credits}학점</p>
    {violations.length > 0 && <ul className="ml-5 list-disc">{violations.map((issue, index) => <li key={index}>
      {labels[issue.code] ?? issue.code} {issue.courses?.join(" / ")} {issue.date ?? days[issue.day ?? 7]}
      {issue.intervals?.map(([from, to]) => ` ${clock(from)}–${clock(to)}`).join(" / ")}
    </li>)}</ul>}
    {choice.missing_required.map((item) => <p key={item.code}>{item.code} · {item.reasons.map((reason) => labels[reason] ?? reason).join(", ")}</p>)}
    {choice.warnings.length > 0 && <details><summary>확인 필요 {choice.warnings.length}건</summary>
      <ul className="ml-5 list-disc">{choice.warnings.map((reason) => <li key={reason}>{labels[reason] ?? reason}</li>)}</ul>
    </details>}
    {choice.sections.length > 0 && <details><summary>시험·수업 방식·공식 정원</summary>
      <ul className="ml-5 list-disc">{choice.sections.map((section) => <li key={section.id}>
        {courseLabel(section)} · {section.schedule_state === "online_video" ? "비동기 영상" :
          section.warnings.includes("delivery_unverified") ? "수업 방식 미확인" : section.delivery_state}
        {" · "}{section.official_quota === null ? "공식 정원 미확인" : `공식 과거 관측 정원 ${section.official_quota}명`}
        {section.exam_observations.length ? section.exam_observations.map((exam) => <div key={exam.kind}>
          {exam.kind === "midterm" ? "중간" : "기말"} {exam.date} {clock(exam.start)}–{clock(exam.end)} · {exam.source}
        </div>) : " · 시험 미확인"}
        <RegistrationEvidence value={section.registration_eligibility} />
        {section.official_operations?.teamwork && <p>팀 프로젝트 · {section.official_operations.teamwork_source}</p>}
      </li>)}</ul><p>수강신청 가능성 확인 필요</p>
    </details>}
    {choice.sections.some((item) => item.review_score) && <>
      {choice.review_summary && <p>학점 가중 평가 {choice.review_summary.observed_credit_weighted_mean?.toFixed(1) ?? "미확인"}
        {" · "}커버리지 {Math.round(choice.review_summary.coverage * 100)}% · 평가 미확인 {choice.review_summary.unscored_courses}과목</p>}
      <ul>{choice.sections.map((item) => <li key={item.id}>{courseLabel(item)} <ReviewSummary value={item.review_score} /></li>)}</ul>
    </>}
    {choice.academic_contributions.length > 0 && <details><summary>졸업요건 기여</summary>
      <ul className="ml-5 list-disc">{choice.academic_contributions.map((item) => <li key={item.course}>
        {item.course} · {item.category ?? "이수구분 확인 필요"} · 이수 가정 {item.conditional_credit}학점
      </li>)}</ul>
    </details>}
  </div>;
}

export default function TimetablePanel({ token, profile, route, recognition, pendingTotal, roadmap, reviewWeights,
  initialTerm, initialCredits, defaults }: {
  token: string; profile: string; route: string; recognition?: unknown; pendingTotal: string | null;
  roadmap: RoadmapTimetableLink | null;
  reviewWeights: ReviewWeights;
  initialTerm: string; initialCredits: string;
  defaults: PlanningValues;
}) {
  const [term, setTerm] = useState(initialTerm);
  const [activeRoadmap, setActiveRoadmap] = useState<RoadmapTimetableLink | null>(null);
  const [catalogue, setCatalogue] = useState<Candidates | null>(null);
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<Section[]>([]);
  const [fixed, setFixed] = useState<string[]>([]);
  const [excludedSections, setExcludedSections] = useState<string[]>([]);
  const [checked, setChecked] = useState<{ choice: Choice; settings: Settings } | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [saved, setSaved] = useState<Saved[]>([]);
  const [supersedes, setSupersedes] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [unavailable, setUnavailable] = useState<BusyWindow[]>([]);
  const controls = useRef<HTMLFormElement>(null);
  const endpoint = `/api/v1/student/profiles/${profile}/timetables`;
  const visible = catalogue?.term.term === term ? catalogue.sections.filter((section) =>
    section.status === "open" && [courseLabel(section), ...section.instructor_names].some((value) =>
      value.toLowerCase().includes(search.trim().toLowerCase()))) ?? [] : [];

  async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
    const response = await fetch(endpoint + path, { method, headers: { Authorization: `Bearer ${token}`,
      "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
    if (!response.ok) throw new Error((await response.json()).code ?? "timetable_failed");
    return (await response.json()).data;
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try { await action(); }
    catch (error) { setMessage(error instanceof Error && labels[error.message] || "시간표 요청을 처리하지 못했습니다."); }
    finally { setBusy(false); }
  }

  function switchTerm(value: string) {
    setTerm(value); setPicked([]); setFixed([]); setExcludedSections([]);
    setChecked(null); setPreview(null); setSupersedes(null);
  }

  function readSettings(form: HTMLFormElement): Settings {
    const values = new FormData(form);
    const read = (key: string) => String(values.get(key) ?? "").trim();
    const number = (key: string) => read(key) ? Number(read(key)) : null;
    const courses = (key: string) => words(values.get(key)).map((code) => code.toUpperCase());
    const minute = (str: string) => str.split(":").reduce((total, item) => total * 60 + Number(item), 0);
    function windowOf(from: string, to: string) {
      const start = read(from), end = read(to);
      if (!start && !end) return null;
      if (!start || !end) throw new Error("invalid_request");
      return { start: minute(start), end: minute(end) };
    }
    const windows = unavailable.map(({ day, start, end }) => {
      if (!start || !end) throw new Error("invalid_request");
      return { day: Number(day), start: minute(start), end: minute(end) };
    });
    return { term, route: activeRoadmap ? null : route || null, recognition: activeRoadmap ? null : recognition ?? null,
      roadmap_id: activeRoadmap?.roadmap_id ?? null, draft_roadmap: activeRoadmap?.draft_roadmap ?? null,
      required: courses("required"), preferred: courses("preferred"), excluded: courses("excluded"),
      retake: courses("retake"), fixed_sections: fixed, previous_sections: picked.map((item) => item.id),
      preferred_sections: picked.map((item) => item.id), excluded_sections: excludedSections,
      preferred_instructors: read("instructors").split(",").map((item) => item.trim()).filter(Boolean),
      excluded_instructors: read("excludeInstructors").split(",").map((item) => item.trim()).filter(Boolean),
      minimum: number("minimum") ?? 0, maximum: number("maximum"), target: number("target"),
      major_target: number("major") ?? 0, advanced_target: number("advanced") ?? 0,
      free_days: values.getAll("free").map(Number), preferred_free_days: values.getAll("preferredFree").map(Number),
      unavailable: windows,
      hours: windowOf("start", "end"), preferred_hours: windowOf("preferStart", "preferEnd"),
      lunch: windowOf("lunchStart", "lunchEnd"), lunch_required: values.has("lunchRequired"),
      max_daily_minutes: number("dailyMinutes"), max_daily_courses: number("dailyCourses"),
      travel_minutes: number("travel"), building_minutes: number("building") ?? 0,
      consecutive: read("consecutive"), campus_only: read("campus") || null,
      preferred_campus: read("preferCampus") || null, preferred_mode: read("mode") || null,
      allow_live: !values.has("noLive"), allow_unknown_exams: !values.has("confirmedExams"),
      allow_unverified_schedule: values.has("unknownClass"), allow_substitutions: values.has("substitutes"),
      unidentified_pending_credits: pendingTotal,
      review_priority: values.has("reviewPriority"), review_weights: values.has("reviewPriority") ? reviewWeights : null,
      teamwork_policy: read("teamworkPolicy"),
    };
  }

  function choose(section: Section) {
    const old = picked.find((item) => item.course_code === section.course_code);
    if (old && fixed.includes(old.id)) { setMessage("고정을 해제한 뒤 분반을 교체하세요."); return; }
    setPicked((rows) => [...rows.filter((item) => item.course_code !== section.course_code), section]);
    setChecked(null); setPreview(null);
  }

  function apply(choice: Choice, settings: Settings) {
    setPicked(choice.sections);
    setFixed(settings.fixed_sections);
    setChecked({ choice, settings });
  }

  function restore(settings: Settings) {
    const form = controls.current;
    if (!form) return;
    const text: Record<string, string> = { required: "required", preferred: "preferred", excluded: "excluded",
      retake: "retake", target: "target", minimum: "minimum", maximum: "maximum", major: "major_target",
      advanced: "advanced_target", instructors: "preferred_instructors", excludeInstructors: "excluded_instructors",
      dailyMinutes: "max_daily_minutes", dailyCourses: "max_daily_courses", travel: "travel_minutes",
      building: "building_minutes", consecutive: "consecutive", campus: "campus_only", preferCampus: "preferred_campus",
      mode: "preferred_mode", teamworkPolicy: "teamwork_policy" };
    for (const [name, key] of Object.entries(text)) {
      const element = form.elements.namedItem(name) as HTMLInputElement | HTMLSelectElement;
      element.value = String(settings[key] ?? (name === "teamworkPolicy" ? "any" : ""));
    }
    for (const [start, end, key] of [["start", "end", "hours"], ["preferStart", "preferEnd", "preferred_hours"],
      ["lunchStart", "lunchEnd", "lunch"]]) {
      const time = settings[key] as { start: number; end: number } | null;
      (form.elements.namedItem(start) as HTMLInputElement).value = time ? clock(time.start) : "";
      (form.elements.namedItem(end) as HTMLInputElement).value = time ? clock(time.end) : "";
    }
    const checks: Record<string, boolean> = { lunchRequired: settings.lunch_required === true,
      noLive: settings.allow_live === false, confirmedExams: settings.allow_unknown_exams === false,
      unknownClass: settings.allow_unverified_schedule === true, substitutes: settings.allow_substitutions === true,
      reviewPriority: settings.review_priority === true };
    for (const item of form.querySelectorAll<HTMLInputElement>("input[type=checkbox][name]")) {
      const days = (item.name === "free" ? settings.free_days : settings.preferred_free_days) as number[] | undefined;
      item.checked = checks[item.name] ?? Boolean(days?.includes(Number(item.value)));
    }
    setUnavailable((settings.unavailable ?? []).map(({ day, start, end }) =>
      ({ day: String(day), start: clock(start), end: clock(end) })));
    setExcludedSections((settings.excluded_sections as string[] | undefined) ?? []);
    setActiveRoadmap(settings.roadmap_id || settings.draft_roadmap ? { term: settings.term,
      roadmap_id: settings.roadmap_id as string | undefined,
      draft_roadmap: settings.draft_roadmap as RoadmapTimetableLink["draft_roadmap"] } : null);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    const operation = submitter?.getAttribute("value");
    void run(async () => {
      const settings = readSettings(form);
      if (operation === "validate") {
        const choice = await call<Choice>("/validate", "POST", { settings, section_ids: picked.map((item) => item.id) });
        setPreview(null); setChecked({ choice, settings });
      } else {
        const result = await call<Preview>("/preview", "POST", settings);
        setPreview(result);
        setChecked(result.alternatives.length ? null : { choice: result, settings });
        if (result.alternatives.length) apply({ ...result.alternatives[0], input_version: result.input_version }, settings);
      }
    });
  }

  const campus = (name: string) => <select className={field} name={name}
    defaultValue={name === "preferCampus" ? defaults.preferred_campus ?? "" : ""}><option value="">무관</option>
    <option value="sinchon">신촌</option><option value="international">국제</option></select>;
  const timeRange = (label: string, from: string, to: string) => <fieldset className="grid grid-cols-2 gap-2">
    <legend>{label}</legend><input className={field} aria-label={`${label} 시작`} type="time" name={from}
      defaultValue={from === "preferStart" && defaults.default_avoid_morning ? "12:00" : undefined} />
    <input className={field} aria-label={`${label} 종료`} type="time" name={to}
      defaultValue={to === "preferEnd" && defaults.default_avoid_morning ? "23:59" : undefined} /></fieldset>;
  return <section id="personal-timetable" aria-labelledby="personal-timetable-heading"
    className="domain-panel grid gap-4">
    <h2 id="personal-timetable-heading" className="text-xl font-semibold">개인 시간표</h2>
    {roadmap && <button type="button" disabled={busy} className={button} onClick={() => {
      switchTerm(roadmap.term); setActiveRoadmap(roadmap);
      void run(async () => setCatalogue(await call<Candidates>(`/candidates?term=${roadmap.term}`)));
    }}>{roadmap.term} 연결 로드맵 불러오기</button>}
    {activeRoadmap && <p>로드맵 연동 · {activeRoadmap.term} <button className="text-blue-900 underline" onClick={() => {
      setActiveRoadmap(null); setChecked(null); setPreview(null);
    }}>연결 해제</button></p>}
    <div className="flex flex-wrap items-end gap-2">
      <label>시간표 학기 <input className={field} value={term} list="official-timetable-terms"
        onChange={(event) => { switchTerm(event.target.value); setActiveRoadmap(null); }} /></label>
      <datalist id="official-timetable-terms">{(catalogue?.term.observed_terms ?? []).map((value) =>
        <option value={value} key={value} />)}</datalist>
      <button className={button} disabled={busy || !/^20\d{2}-[12]$/.test(term)} onClick={() =>
        void run(async () => setCatalogue(await call<Candidates>(`/candidates?term=${term}`)))}>공식 분반 조회</button>
    </div>
    {catalogue?.term.term === term && <div className="grid gap-2">
      {catalogue.term.state === "awaiting_official" ? <p>공식 개설자료 대기</p> : <>
        <label>과목·교수 검색 <input className={field} value={search} onChange={(event) => setSearch(event.target.value)} /></label>
        <ul className="grid max-h-56 gap-1 overflow-auto">{visible.map((section) => <li key={section.id} className="flex flex-wrap gap-2">
          <button className={button} disabled={busy || excludedSections.includes(section.id)} onClick={() => choose(section)}>
            {courseLabel(section)} · {section.instructor_names.join(", ") || "교수 미확인"} · {campusLabel(section.campus)}
          </button>
          <button className={button} disabled={busy || fixed.includes(section.id)}
            aria-label={`${section.course_code}-${section.section} 분반 제외`}
            aria-pressed={excludedSections.includes(section.id)} onClick={() => {
              const excluded = excludedSections.includes(section.id);
              setExcludedSections((ids) => excluded ? ids.filter((id) => id !== section.id) : [...ids, section.id]);
              if (!excluded) setPicked((rows) => rows.filter((row) => row.id !== section.id));
              setChecked(null); setPreview(null);
            }}>{excludedSections.includes(section.id) ? "제외 해제" : "제외"}</button>
        </li>)}</ul>
      </>}
    </div>}
    <form ref={controls} className="grid gap-3" onSubmit={submit} onChange={() => { setChecked(null); setPreview(null); }}>
      <div className="grid gap-2 sm:grid-cols-3">
        <label>필수 과목 <input className={field} name="required" placeholder="ECO1101" /></label>
          <label>희망 학점 <input className={field} name="target" type="number" min="0" max="40" step="0.5" defaultValue={initialCredits} /></label>
        <label>최대 학점 <input className={field} name="maximum" type="number" min="0" max="40" step="0.5" /></label>
      </div>
      <details>
        <summary>수업 시간·학점·선호 조건</summary>
        <div className="grid gap-2 pt-2 sm:grid-cols-2">
          {([["minimum", "최소 학점"], ["major", "희망 전공 학점"], ["advanced", "희망 3·4천 단위 학점"],
            ["dailyCourses", "하루 최대 과목 수"], ["dailyMinutes", "하루 최대 수업 분"],
            ["travel", "캠퍼스 이동 분"], ["building", "건물 이동 분"]] as const).map(([name, label]) =>
            <label key={name}>{label} <input className={field} name={name} type="number" min="0"
              step={["minimum", "major", "advanced"].includes(name) ? "0.5" : "1"} /></label>)}
          {([["preferred", "희망 과목"], ["excluded", "제외 과목"], ["retake", "재수강 과목"],
            ["instructors", "선호 교수"], ["excludeInstructors", "제외 교수"]] as const).map(([name, label]) =>
            <label key={name}>{label} <input className={field} name={name} /></label>)}
          <label>필수 캠퍼스 {campus("campus")}</label><label>선호 캠퍼스 {campus("preferCampus")}</label>
          <label>선호 수업 방식 <select className={field} name="mode"><option value="">무관</option>
            <option value="campus">대면</option><option value="online">온라인</option></select></label>
          <label>연강 <select className={field} name="consecutive"><option value="neutral">무관</option>
            <option value="prefer">선호</option><option value="avoid">회피</option></select></label>
          <label>팀 프로젝트 조건 <select className={field} name="teamworkPolicy"><option value="any">무관</option>
            <option value="exclude_confirmed">계획서에서 확인된 팀 프로젝트 제외</option>
            <option value="verified_none">팀 프로젝트 없음이 확인된 분반만</option></select></label>
          {timeRange("허용 시간", "start", "end")}{timeRange("선호 시간", "preferStart", "preferEnd")}
          {timeRange("점심시간", "lunchStart", "lunchEnd")}
          <fieldset className="grid gap-2 sm:col-span-2"><legend>수강 불가 시간</legend>
            {unavailable.map((window, index) => <div className="flex flex-wrap gap-2" key={index}>
              <select className={field} aria-label={`제외 요일 ${index + 1}`} value={window.day}
                onChange={(event) => setUnavailable((rows) => rows.map((row, i) => i === index ? { ...row, day: event.target.value } : row))}>
                {days.map((day, i) => <option key={day} value={i}>{day}</option>)}</select>
              {(["start", "end"] as const).map((key) => <input key={key} type="time" value={window[key]} className={field}
                aria-label={`제외 시각 ${index + 1} ${key === "start" ? "시작" : "종료"}`}
                onChange={(event) => setUnavailable((rows) => rows.map((row, i) =>
                  i === index ? { ...row, [key]: event.target.value } : row))} />)}
              <button type="button" className={button} onClick={() => {
                setUnavailable((rows) => rows.filter((_, i) => i !== index)); setChecked(null); setPreview(null);
              }}>시간 삭제</button>
            </div>)}
            <button type="button" className={button} disabled={unavailable.length === 40} onClick={() => {
              setUnavailable((rows) => [...rows, { day: "0", start: "", end: "" }]); setChecked(null); setPreview(null);
            }}>시간 추가</button>
          </fieldset>
          {([["free", "필수 공강 요일"], ["preferredFree", "선호 공강 요일"]] as const).map(([name, title]) =>
            <fieldset key={name} className="flex gap-2"><legend>{title}</legend>{days.map((day, index) =>
              <label key={day}><input type="checkbox" name={name} value={index}
                defaultChecked={(name === "free" ? defaults.default_free_days : defaults.default_preferred_free_days).includes(index)} /> {day}</label>)}</fieldset>)}
          {([["lunchRequired", "점심시간 필수"], ["noLive", "실시간 온라인 제외"], ["confirmedExams", "시험시간 확인된 분반만"],
            ["unknownClass", "미확인 수업시간 허용"], ["substitutes", "확인된 대체과목 허용"],
            ["reviewPriority", "검증된 강의 평가 우선"]] as const).map(([name, label]) =>
            <label key={name}><input name={name} type="checkbox" /> {label}</label>)}
        </div>
      </details>
      {!!picked.length && <ul className="grid gap-1">{picked.map((section) => <li key={section.id} className="flex flex-wrap items-center gap-2">
        <span>{courseLabel(section)}</span>
        <label><input type="checkbox" checked={fixed.includes(section.id)}
          onChange={(event) => setFixed((ids) => event.target.checked ? [...ids, section.id] : ids.filter((id) => id !== section.id))} />
          {" "}고정</label>
        <button type="button" disabled={fixed.includes(section.id) || busy} className={button} onClick={() => {
          setPicked((items) => items.filter((row) => row.id !== section.id)); setChecked(null); setPreview(null);
        }}>빼기</button>
      </li>)}</ul>}
      <div className="flex gap-2">
        <button className={button} value="preview" disabled={busy}>{picked.length ? "재최적화" : "시간표 생성"}</button>
        <button className={button} value="validate" disabled={busy || !picked.length}>선택 분반 검증</button>
      </div>
    </form>
    {preview?.alternatives.map((item) => <button type="button" className={button} key={item.strategy} disabled={busy}
      onClick={() => checked && apply({ ...item, input_version: preview.input_version }, checked.settings)}>
      {types[item.strategy ?? ""]} · {item.credits}학점 · 등교 {item.metrics.attendance_days}일
      · 공강 {item.metrics.idle_minutes}분 · {item.solver_status}
    </button>)}
    {checked && <>
      <Details choice={checked.choice} />
      <WeeklySchedule sections={checked.choice.sections} />
      {!!checked.choice.sections.length && <p>주 {checked.choice.metrics.weekly_minutes}분 · 공강 요일 {
        checked.choice.metrics.free_days.map((day) => days[day]).join(", ")}
        · {clock(checked.choice.metrics.earliest)}–{clock(checked.choice.metrics.latest)}
        · 캠퍼스 이동 {checked.choice.metrics.campus_transitions}회</p>}
      {checked.choice.input_version && picked.length > 0 &&
        ["VERIFIED_TIMETABLE", "CONDITIONAL_TIMETABLE"].includes(checked.choice.status) &&
        <button className={button} disabled={busy} onClick={() => {
          if (window.confirm("선택한 분반을 개인 시간표로 저장하시겠습니까?")) void run(async () => {
            const item = await call<Saved>("", "POST", { confirmation: true, settings: checked.settings,
              input_version: checked.choice.input_version, section_ids: picked.map((section) => section.id), supersedes_id: supersedes });
            setSaved((rows) => [item, ...rows]); setMessage("시간표를 저장했습니다.");
          });
        }}>선택 시간표 저장</button>}
    </>}
    {busy && <p role="status">처리 중</p>}{message && <p role="status">{message}</p>}
    <button className={button} disabled={busy} onClick={() => void run(async () => setSaved(await call<Saved[]>("")))}>저장 시간표 조회</button>
    {saved.map((item) => <article key={item.id} className="grid gap-2 rounded border border-slate-300 p-3">
      <p>{item.plan.term.term} · {item.plan.credits}학점 {item.needs_revalidation && "· 재검증 필요"}</p>
      {item.needs_revalidation && <p>{item.revalidation_reasons.map((reason) => labels[reason] ?? reason).join(", ")}</p>}
      <div className="flex flex-wrap gap-2">
        <button className={button} disabled={busy} onClick={() => {
          switchTerm(item.settings.term); restore(item.settings);
          apply(item.plan, item.settings); setSupersedes(item.id);
        }}>저장 분반 불러오기</button>
        <button className={button} disabled={busy} onClick={() => void run(async () => {
          const check = await call<Choice>(`/${item.id}/revalidate`, "POST");
          if (!check.sections) { setMessage(states[check.status]); return; }
          switchTerm(item.settings.term); restore(item.settings); apply(check, item.settings); setSupersedes(item.id);
          if (check.replacement_search) setPreview(check.replacement_search);
        })}>시간표 재검증</button>
        <button className={button} disabled={busy} onClick={() => {
          if (window.confirm("선택한 저장 시간표를 삭제하시겠습니까?")) void run(async () => {
            await call(`/${item.id}`, "DELETE"); setSaved((rows) => rows.filter((row) => row.id !== item.id));
          });
        }}>시간표 삭제</button>
      </div>
    </article>)}
  </section>;
}
