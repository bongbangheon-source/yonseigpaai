"use client";

import { useState } from "react";
import type { RoadmapTimetableLink } from "./timetable-panel";
import WeeklySchedule from "./weekly-schedule";
import type { PlanningValues } from "./planning-preferences";

type Bids = Record<string, number>;
type Request = { settings: Record<string, unknown>; progression_year: number; college: string | null;
  entry: string; strategy: string; available_budget: number | null; locks: Bids; floors: Bids;
  pinned_sections: string[]; constraint_priorities: string[]; compare_legacy: boolean; compare_relaxed_friday: boolean };
type Section = { id: string; course_code: string; name: string; section: string; lab: string;
  meetings?: { day: number; start: number; end: number; date?: string | null; mode: string }[] };
type Allocation = { id: string; course: string; name: string; section: string; lab: string; cap: number; points: number;
  official_quota: number | null; academic_importance: number; scarcity: number; preference: number;
  targets: Record<string, number>; competition: { ratio: number | null; basis: string;
    recent_weighted_competition: number | null; normalized_mean_mileage: number | null;
    competition_trend: string | null; latest_observation_term: string | null;
    section: { term: string } | null; course: { term: string } | null };
  replacements: { section: Section; validation: string }[] };
type Comparison = { allocations: Bids; mileage_used: number; planned_credits: string;
  scenario_scores: Record<string, number>; solver_status: string };
type Result = { target_term: string; input_version: string; validation_status: string; mileage_budget: number | null;
  mileage_used?: number; mileage_remaining?: number; usage_status?: string;
  risk_model_version?: string | null; recovery_uses_mileage?: boolean; credit_shortfall?: string | null;
  missing_required?: { course: string }[];
  allocations: Bids; allocation_details?: Allocation[];
  sections: Record<string, { course: string; name: string; section: string; lab: string; status: string; cap: number | null }>;
  data_coverage: Record<string, number>; eligibility: { historical_window: boolean;
    official_rules: { source_url: string | null; budget: number | null } };
  strategy_comparison?: Record<string, Comparison>; primary_timetable?: { sections: Section[]; credits: string };
  maximum_feasible_usage?: number | null; unavoidable_remaining_mileage?: number | null;
  maximum_usage_bounds?: { lower: number; upper: number }; full_budget_used?: boolean;
  legacy_comparison?: { mileage_used: number | null; planned_credits: string | null };
  relaxed_friday_alternative?: Result;
  violations?: { code: string; cap?: number; id?: string }[]; advanced_availability: { available: boolean } };
type Saved = { id: string; term: string; settings: Request & { saved_policy?: unknown }; allocations: Bids };
type Outcome = "held" | "failed" | "closed" | "submitted" | "";

const styles = { field: "block w-full rounded border border-slate-400 p-1.5 text-sm",
  button: "rounded border border-slate-300 px-3 py-1.5 text-sm text-blue-900 disabled:opacity-50" };
const strategyNames: Record<string, string> = { balanced: "균형형", required: "필수과목 우선형",
  competition: "고경쟁 대응형", credits: "학점 확보 우선형", preference: "선호 우선형", robust: "강건형",
  M8: "기대 학업효용", M9: "추가 점수 효용", M10: "경쟁 분포 강건형",
  M11: "하위 위험 회피형", M12: "배정 후 복구 고려형" };
const issues: Record<string, string> = {
  FIRST_YEAR_STRATEGY_REQUIRED: "1학년 신청 전략을 이용하세요.",
  SEPARATE_WINDOW_UNVERIFIED: "별도 신청 일정과 자격 확인이 필요합니다.",
  STUDENT_SCOPE_UNVERIFIED: "학년, 소속 또는 등록 유형의 적용 범위를 확인하세요.",
  AWAITING_OFFICIAL_CATALOGUE: "해당 학기의 공식 개설자료를 기다리고 있습니다.",
  section_bid_cap_exceeded: "공식 분반 상한을 초과했습니다.",
  mileage_budget_exceeded: "가용 마일리지 총량을 초과했습니다.",
  avoidable_unused_mileage: "조건 내에서 더 배분할 수 있습니다. 재배분을 실행하세요.",
  REBALANCE_REQUIRED: "마일리지 재배분 필요",
  INDETERMINATE: "제한시간 내에 해를 확인하지 못했습니다.",
  NO_FEASIBLE_BID: "현재 시간표와 마일리지 조건을 모두 충족할 수 없습니다.",
  attendance_day_limit: "최대 등교일을 초과했습니다.",
  full_cap_course_limit: "36점 배정은 한 과목에만 가능합니다.",
  bid_lock_or_floor_not_met: "고정점 또는 최소점 조건을 충족하지 못했습니다.",
  locked_bid_below_floor: "고정점이 희망 최소점보다 낮습니다.",
  section_not_available_for_bidding: "분반 상태, 신청 자격 또는 공식 상한을 확인하세요.",
  official_regular_credit_limit: "이 전략에서 적용하는 학점 상한은 18학점입니다.",
  mileage_inputs_changed: "기준 자료가 변경됐습니다. 배분을 다시 계산하세요.",
  candidate_bid_budget_or_locks: "검토한 시간표에서 총량과 고정 조건을 함께 충족할 수 없습니다.",
  duplicate_course: "같은 과목의 여러 분반을 동시에 담을 수 없습니다.",
  credit_limit: "신청 학점 상한을 초과했습니다.",
  required_courses_missing: "필수로 지정한 과목이 빠졌습니다.",
};
const dayNames = ["월", "화", "수", "목", "금", "토", "일"];
const priorities: Record<string, string> = { free_days: "공강", hours: "수업시간", attendance: "등교일",
  instructors: "교수", courses: "희망 과목", gaps: "수업 간 간격" };
const trendNames: Record<string, string> = { increasing: "상승", decreasing: "하락", stable: "안정",
  recent_spike: "최근 급등", recent_drop: "최근 급락", volatile: "변동성 높음" };
const time = (minute: number) => `${Math.floor(minute / 60)}:${String(minute % 60).padStart(2, "0")}`;
const codes = (s: FormDataEntryValue | null) => String(s ?? "").toUpperCase().split(/[\s,]+/).filter(Boolean);
const textFor = (code: string) => issues[code] ?? code;

export default function MileagePanel({ token, profile, roadmap, initialTerm, initialCredits, defaults }: {
  token: string; profile: string; roadmap: RoadmapTimetableLink | null; initialTerm: string; initialCredits: string;
  defaults: PlanningValues;
}) {
  const [request, setRequest] = useState<Request | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [checked, setChecked] = useState<Result | null>(null);
  const [recovery, setRecovery] = useState<Result | null>(null);
  const [points, setPoints] = useState<Bids>({});
  const [locks, setLocks] = useState<Bids>({});
  const [floors, setFloors] = useState<Bids>({});
  const [pinned, setPinned] = useState<string[]>([]);
  const [alternates, setAlternates] = useState<Record<string, string>>({});
  const [outcomes, setOutcomes] = useState<Record<string, Outcome>>({});
  const [saved, setSaved] = useState<Saved[]>([]);
  const [restored, setRestored] = useState<{ saved: Saved; sections: Result["sections"] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const endpoint = `/api/v1/student/profiles/${encodeURIComponent(profile)}/mileage-strategy`;

  async function call<T>(suffix: string, method: string, body?: unknown): Promise<T> {
    const res = await fetch(endpoint + suffix, { method, headers: { Authorization: `Bearer ${token}`,
      "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
    const value = await res.json();
    if (!res.ok) throw new Error(value.code ?? "요청을 처리할 수 없습니다.");
    return value.data;
  }

  async function run(operation: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try { await operation(); } catch (error) {
      setMessage(error instanceof Error ? textFor(error.message) : "요청을 처리할 수 없습니다.");
    } finally { setBusy(false); }
  }

  function submit(form: HTMLFormElement, availability = false) {
    const f = new FormData(form);
    const term = String(f.get("term"));
    const sameTerm = request?.settings.term === term;
    const linked = f.has("roadmap") && roadmap?.term === term;
    const target = Number(f.get("target"));
    const start = f.get("morning") === "hard" ? 720 : 0;
    const end = f.get("evening") === "hard" ? 1080 : 1440;
    const next = { settings: { term, target, minimum: f.has("exact") ? target : Number(f.get("minimum")),
      maximum: f.has("exact") ? target : Number(f.get("maximum")), required: codes(f.get("required")), preferred: codes(f.get("preferred")),
      excluded: codes(f.get("excluded")), free_days: f.getAll("free_days").map(Number),
      preferred_free_days: f.getAll("preferred_free_days").map(Number),
      hours: start || end < 1440 ? { start, end } : null,
      preferred_hours: f.get("morning") === "soft" || f.get("evening") === "soft"
        ? { start: f.get("morning") === "soft" ? 720 : 0, end: f.get("evening") === "soft" ? 1080 : 1440 } : null,
      max_attendance_days: f.get("days") ? Number(f.get("days")) : null,
      minimize_attendance_days: f.has("minimize_attendance"),
      minimize_idle: f.has("minimize_idle"), consecutive: f.get("consecutive") || "neutral",
      minimum_break_minutes: Number(f.get("min_break")), travel_minutes: f.get("travel") ? Number(f.get("travel")) : null,
      campus_only: f.get("campus") || null, preferred_campus: f.get("preferred_campus") || null,
      allow_substitutions: f.has("substitute"),
      preferred_instructors: String(f.get("instructors") ?? "").split(",").map((entry) => entry.trim()).filter(Boolean),
      ...(linked && roadmap?.roadmap_id ? { roadmap_id: roadmap.roadmap_id } :
        linked && roadmap?.draft_roadmap ? { draft_roadmap: roadmap.draft_roadmap } : {}) },
      progression_year: Number(f.get("year")), college: f.has("college") ? "commerce_economics" : null,
      entry: String(f.get("entry")), strategy: String(f.get("strategy")),
      available_budget: f.get("budget") === "" ? null : Number(f.get("budget")),
      constraint_priorities: [...new Set([String(f.get("priority_1") ?? ""), String(f.get("priority_2") ?? "")].filter(Boolean))],
      pinned_sections: sameTerm ? pinned : [],
      compare_legacy: f.has("compare_legacy"), compare_relaxed_friday: f.has("compare_friday"),
      locks: sameTerm ? locks : {}, floors: sameTerm ? floors : {} };
    void run(() => previewRequest(next, availability));
  }

  async function previewRequest(next: Request, availability = false) {
      const value = await call<Result>(availability ? "/availability" : "/preview", "POST", next);
      setRestored(null);
      setChecked(null);
      setRecovery(null);
      setResult(value);
      setPoints(value.allocations);
      setRequest(next);
      setLocks(next.locks);
      setFloors(next.floors);
      setPinned(next.pinned_sections);
      setAlternates({});
      setOutcomes({});
  }

  function updateBid(id: string, field: "lock" | "floor", value: number | null) {
    const setter = field === "lock" ? setLocks : setFloors;
    setter((prior) => {
      const next = { ...prior };
      if (value === null) delete next[id];
      else next[id] = value;
      return next;
    });
    setChecked(null);
  }

  const active = request ? { ...request, locks, floors, pinned_sections: pinned } : null;
  const rows = result?.allocation_details ?? [];
  const use = Object.values(points).reduce((sum, value) => sum + value, 0);
  const demandScale = Math.max(1, ...rows.map((row) => row.competition.recent_weighted_competition ?? 0));
  const out = (wanted: Outcome) => Object.entries(outcomes).filter(([, value]) => value === wanted).map(([id]) => id);

  return <section aria-labelledby="mileage-strategy-title" className="domain-panel grid gap-4">
    <h2 id="mileage-strategy-title" className="text-xl font-semibold">재학생 마일리지 배분</h2>
    <p className="text-sm">BASIC · 공식 배분 한도와 과거 경쟁 자료를 적용합니다. 현재 ADVANCED 성공 확률 자료가 없습니다.</p>
    <details><summary className="cursor-pointer text-blue-900 underline">마일리지 배분 계획 만들기</summary>
      <form className="mt-3 grid gap-3" onSubmit={(event) => { event.preventDefault(); submit(event.currentTarget); }}>
        <div className="grid gap-3 sm:grid-cols-3">
          <label>마일리지 학기<input name="term" className={styles.field} defaultValue={initialTerm} pattern="20[0-9]{2}-[12]" required /></label>
          <label>마일리지 신청 학년<select name="year" className={styles.field} defaultValue="0">
            <option value="0">저장 학년 사용</option>{[1, 2, 3, 4].map((year) =>
              <option key={year} value={year}>{year}학년</option>)}</select></label>
          <label>마일리지 등록 유형<select name="entry" className={styles.field} defaultValue="regular">
            <option value="regular">일반 재학생</option><option value="returning">복학</option>
            <option value="transfer">편입</option><option value="priority">우선 신청</option><option value="unknown">미확인</option>
          </select></label>
          <label>배분 전략 유형<select name="strategy" className={styles.field}>{Object.entries(strategyNames).map(([id, label]) =>
            <option key={id} value={id}>{label}</option>)}</select></label>
          <label>마일리지 목표 학점<input name="target" type="number" className={styles.field} min="0" max="18" defaultValue={initialCredits || "12"} /></label>
          <label>마일리지 최소 학점<input name="minimum" type="number" className={styles.field} min="0" max="18" defaultValue="0" /></label>
          <label>마일리지 최대 학점<input name="maximum" type="number" className={styles.field} min="0" max="18" defaultValue="18" /></label>
          <label>가용 마일리지 직접 지정<input name="budget" type="number" className={styles.field} min="0" max="72" /></label>
          <label>배분 필수 학정번호<input name="required" className={styles.field} placeholder="ECO1101" /></label>
          <label>배분 희망 학정번호<input name="preferred" className={styles.field} /></label>
          <label>배분 제외 학정번호<input name="excluded" className={styles.field} /></label>
          <label>배분 선호 교수<input name="instructors" className={styles.field} /></label>
          <label>배분 캠퍼스<select name="campus" className={styles.field}><option value="">전체</option>
            <option value="sinchon">신촌</option><option value="international">국제</option></select></label>
          <label>배분 희망 캠퍼스<select name="preferred_campus" className={styles.field} defaultValue={defaults.preferred_campus ?? ""}>
            <option value="">무관</option><option value="sinchon">신촌</option><option value="international">국제</option></select></label>
        </div>
        <fieldset className="flex flex-wrap gap-2 text-sm"><legend>필수 공강</legend>
          {dayNames.map((day, index) => <label key={day}><input name="free_days" type="checkbox" value={index}
            defaultChecked={defaults.default_free_days.includes(index)} /> {day}</label>)}
        </fieldset>
        <fieldset className="flex flex-wrap gap-2 text-sm"><legend>선호 공강</legend>
          {dayNames.map((day, index) => <label key={day}><input name="preferred_free_days" type="checkbox" value={index}
            defaultChecked={defaults.default_preferred_free_days.includes(index)} /> {day}</label>)}
        </fieldset>
        <div className="grid gap-3 sm:grid-cols-3">
          {["오전", "야간"].map((label, index) => <label key={label}>{label} 수업<select name={index ? "evening" : "morning"}
            className={styles.field} defaultValue={!index && defaults.default_avoid_morning ? "soft" : ""}><option value="">제한 없음</option><option value="hard">반드시 제외</option>
            <option value="soft">가급적 제외</option></select></label>)}
          <label>최대 등교일<input type="number" name="days" min="1" max="7" className={styles.field} /></label>
          <label>최소 수업 간 휴식 (분)<input type="number" name="min_break" min="0" max="180" className={styles.field} /></label>
          <label>캠퍼스 이동 여유 (분)<input type="number" name="travel" min="1" max="240" className={styles.field} /></label>
          <label>연속 수업 선호<select name="consecutive" className={styles.field}>
            <option value="neutral">미지정</option><option value="prefer">선호</option><option value="avoid">피하기</option>
          </select></label>
          {[1, 2].map((rank) => <label key={rank}>선호 우선순위 {rank}<select name={`priority_${rank}`} className={styles.field}>
            <option value="">미지정</option>{Object.entries(priorities).map(([key, label]) =>
              <option key={key} value={key}>{label}</option>)}</select></label>)}
        </div>
        <label className="text-sm"><input name="exact" type="checkbox" /> 목표 학점 정확히 맞추기</label>
        <label className="text-sm"><input name="minimize_attendance" type="checkbox" /> 가급적 등교일 줄이기</label>
        <label className="text-sm"><input name="minimize_idle" type="checkbox" /> 가급적 빈 교시 줄이기</label>
        <label className="text-sm"><input name="compare_legacy" type="checkbox" /> 기존 시간표 우선 배분과 비교</label>
        <label className="text-sm"><input name="compare_friday" type="checkbox" /> 필수 금요일 공강 완화 시 별도 비교</label>
        <label className="text-sm"><input name="college" type="checkbox" /> 소속 미등록 시 상경대학으로 적용</label>
        <label className="text-sm"><input name="substitute" type="checkbox" /> 공식 대체 과목 허용</label>
        {roadmap && <label className="text-sm"><input name="roadmap" type="checkbox" /> 선택 로드맵 연결</label>}
        <div className="flex flex-wrap gap-2">
          <button className={styles.button} disabled={busy}>마일리지 전략 비교</button>
          <button type="button" className={styles.button} disabled={busy}
            onClick={(event) => { if (event.currentTarget.form?.reportValidity()) submit(event.currentTarget.form, true); }}>
            배분 가능 여부 및 총량 확인</button>
          <button type="button" className={styles.button} disabled={busy}
            onClick={() => void run(async () => setSaved(await call<Saved[]>("", "GET")))}>저장한 배분 조회</button>
        </div>
      </form>
      {message && <p role="status" className="mt-3 text-sm">{message}</p>}
      {result && <div className="mt-3 grid gap-2 text-sm" aria-label="마일리지 배분 결과">
        <p>{textFor(result.validation_status === "CONDITIONAL" ? "조건부 계획" : result.validation_status)}
          {result.eligibility.historical_window && " · 종료 학기 모의 계획"}</p>
        <p>공식 총량 {result.eligibility.official_rules.budget ?? "미확인"}점 · 가용 {result.mileage_budget ?? "미확인"}점
          {rows.length > 0 && <> · 사용 {use}점 · 잔여 {(result.mileage_budget ?? 0) - use}점</>}</p>
        {rows.length > 0 && result.mileage_budget != null && result.mileage_budget > 0 &&
          <progress aria-label="가용 마일리지 대비 현재 입력한 배분량" className="w-full accent-[#245ec1]"
            max={result.mileage_budget} value={Math.min(use, result.mileage_budget)} />}
        <p>조건부 신청 후보 {result.data_coverage.CONDITIONAL ?? 0}개 · 상한 미확인 {result.data_coverage.CAP_UNVERIFIED ?? 0}개</p>
        {result.maximum_usage_bounds && <p>
          {result.full_budget_used ? "가용 마일리지 전량 배분"
            : result.maximum_feasible_usage != null ? `최대 ${result.maximum_feasible_usage}점 · 불가피한 잔여 ${result.unavoidable_remaining_mileage}점`
              : `최대 사용량 미확인 · 확인 범위 ${result.maximum_usage_bounds.lower}~${result.maximum_usage_bounds.upper}점`}
          {" · 학사 목표·시간표 제약 및 조건부 분반 기준"}
        </p>}
        {result.primary_timetable?.sections.length ? <details><summary>추천 시간표</summary>
          <WeeklySchedule sections={result.primary_timetable.sections} />
          <ul className="mt-2 ml-4 list-disc">
          {result.primary_timetable.sections.map((row) => <li key={row.id}>
            {row.course_code}-{row.section}-{row.lab} {row.name}{" "}
            {row.meetings?.filter((meeting) => meeting.mode !== "video_free").map((meeting) =>
              `${meeting.date ?? dayNames[meeting.day]} ${time(meeting.start)}–${time(meeting.end)}`).join(", ")}
          </li>)}</ul></details> : null}
        {result.legacy_comparison && <p>기존 방식 {result.legacy_comparison.planned_credits ?? "미확인"}학점 · {result.legacy_comparison.mileage_used ?? "미확인"}점</p>}
        {result.relaxed_friday_alternative && <details><summary>금요일 공강 완화 비교</summary>
          <p>{result.relaxed_friday_alternative.mileage_used ?? "미확인"}점 · {textFor(result.relaxed_friday_alternative.validation_status)}</p>
          <ul>{result.relaxed_friday_alternative.primary_timetable?.sections.map((row) =>
            <li key={row.id}>{row.course_code}-{row.section}-{row.lab} {row.name}</li>)}</ul>
        </details>}
        {result.eligibility.official_rules.source_url && <a className="underline" href={result.eligibility.official_rules.source_url}>공식 마일리지 규칙</a>}
        {Object.keys(result.sections).length > 0 && <details>
          <summary>분반별 자격과 상한</summary>
          <ul className="ml-4 list-disc">{Object.values(result.sections).map((section, index) =>
            <li key={index}>{section.course}-{section.section}-{section.lab} {section.name} ·{" "}
              {section.status === "CONDITIONAL" ? "조건부" : section.status === "CAP_UNVERIFIED" ? "상한 미확인"
                : section.status === "HELD" ? "확정 입력" : "제외"} · {section.cap ?? "미확인"}점</li>)}</ul>
        </details>}
        {result.violations?.map(({ code, cap }, i) => <p key={`${code}:${i}`}>{textFor(code)} {cap === undefined ? "" : `상한 ${cap}점`}</p>)}
        {rows.map((row) => <article key={row.id} className="grid gap-1 rounded border border-slate-200 p-2">
          <h3 className="font-medium">{row.course}-{row.section}-{row.lab} {row.name}</h3>
          <p>권장 {row.points}점 · 공식 상한 {row.cap}점 · 공식 관측 정원 {row.official_quota ?? "미확인"}명</p>
          <p>과거 신청/정원 {row.competition.ratio?.toFixed(2) ?? "미확인"}
            {row.competition.section ? ` (${row.competition.section.term} 동일 분반 번호)`
              : row.competition.course ? ` (${row.competition.course.term} 과목 집계)` : ""}
            {" · 정책상 기준 "}{row.targets.reference}점 · 학사 중요도 {row.academic_importance}</p>
          <p>최근 가중 신청/정원 {row.competition.recent_weighted_competition?.toFixed(2) ?? "미확인"} ·
            상대 평균 {row.competition.normalized_mean_mileage == null
              ? "미확인" : `${(100 * row.competition.normalized_mean_mileage).toFixed(0)}%`} ·
            추세 {trendNames[row.competition.competition_trend ?? ""] ?? "미확인"} · {row.competition.latest_observation_term ?? "학기 미확인"}</p>
          {row.competition.recent_weighted_competition != null && <meter
            aria-label={`${row.course} 최근 가중 신청/정원`} className="w-full max-w-xs"
            min={0} max={demandScale} value={row.competition.recent_weighted_competition} />}
          <div className="flex flex-wrap gap-3">
            <label>배분점 <input aria-label={`${row.course} 배분점`} type="number" min={1} max={36} step={1}
              className="w-16 rounded border px-1" value={points[row.id] ?? row.points}
              onChange={(event) => {
                const value = Number(event.target.value);
                setPoints({ ...points, [row.id]: value });
                if (locks[row.id] !== undefined) updateBid(row.id, "lock", value);
                setChecked(null);
              }} /></label>
            <label><input aria-label={`${row.course} 배분점 고정`} type="checkbox" checked={locks[row.id] !== undefined}
              onChange={(event) => updateBid(row.id, "lock", event.target.checked ? points[row.id] : null)} /> 고정</label>
            <label><input aria-label={`${row.course} 분반 고정`} type="checkbox" checked={pinned.includes(row.id)}
              onChange={(event) => {
                setPinned(event.target.checked ? [...new Set([...pinned, row.id])] : pinned.filter((id) => id !== row.id));
                setChecked(null);
              }} /> 분반 고정</label>
            <button type="button" className="underline" onClick={() => {
              setPoints({ ...points, [row.id]: row.cap }); updateBid(row.id, "lock", row.cap);
            }}>상한으로 고정</button>
            <label>희망 최소 <input type="number" min={1} max={36} step={1}
              value={floors[row.id] ?? ""} className="w-16 rounded border px-1"
              onChange={(event) => updateBid(row.id, "floor", event.target.value ? Number(event.target.value) : null)} /></label>
            <label>신청 결과 <select value={outcomes[row.id] ?? ""} onChange={(event) => {
              const next = event.target.value as Outcome;
              if (outcomes[row.id] === "held" && next !== "held" && !window.confirm("이 분반의 확보 고정을 해제할까요?")) return;
              setOutcomes({ ...outcomes, [row.id]: next });
            }}>
              <option value="">미입력</option><option value="submitted">신청 완료</option>
              <option value="held">확정</option><option value="failed">실패</option><option value="closed">마감 확인</option></select></label>
          </div>
          {row.replacements.length > 0 && <div className="flex flex-wrap gap-2">
            <label>대체 후보<select className="ml-1 rounded border" value={alternates[row.id] ?? ""}
              onChange={(event) => setAlternates({ ...alternates, [row.id]: event.target.value })}>
              <option value="">선택</option>{row.replacements.map(({ section }) =>
                <option value={section.id} key={section.id}>{section.course_code}-{section.section}-{section.lab}</option>)}</select>
            </label>
            <button className={styles.button} disabled={!active || !alternates[row.id] || busy} onClick={() => {
              if (!active) return;
              const { [row.id]: removedLock, ...nextLocks } = locks;
              const { [row.id]: removedFloor, ...nextFloors } = floors;
              void removedLock; void removedFloor;
              const nextPinned = [...new Set([...pinned.filter((id) => id !== row.id), alternates[row.id]])];
              const next = { ...active, pinned_sections: nextPinned, locks: nextLocks, floors: nextFloors };
              void run(async () => {
                const value = await call<Result>("/preview", "POST", next);
                if (!value.allocation_details?.length) { setChecked(value); return; }
                setPinned(nextPinned); setLocks(nextLocks); setFloors(nextFloors); setChecked(null);
                setResult(value); setPoints(value.allocations); setAlternates({});
              });
            }}>이 분반으로 다시 배분</button>
          </div>}
          <p>조건부 대체 {row.replacements.map(({ section }) => `${section.course_code}-${section.section}-${section.lab}`).join(", ") || "없음"}</p>
        </article>)}
        {active && rows.length > 0 && <div className="flex flex-wrap gap-2">
          <button className={styles.button} disabled={busy} onClick={() => void run(async () => {
            const value = await call<Result>("/preview", "POST", active);
            if (value.allocation_details?.length) { setResult(value); setPoints(value.allocations); setChecked(null); }
            else setChecked(value);
          })}>고정 조건으로 재배분</button>
          <button className={styles.button} disabled={busy} onClick={() => { setLocks({}); setFloors({}); setChecked(null); }}>고정·최소점 해제</button>
          <button className={styles.button} disabled={busy} onClick={() => void run(async () =>
            setChecked(await call<Result>("/validate", "POST", { request: active, allocations: points })))}>배분 검증</button>
          <button className={styles.button} disabled={busy || checked?.validation_status !== "CONDITIONAL"}
            onClick={() => void run(async () => {
              await call("", "POST", { request: active, allocations: points, input_version: checked?.input_version, confirmation: true });
              setSaved(await call<Saved[]>("", "GET"));
              setMessage("마일리지 배분을 저장했습니다.");
            })}>검증한 배분 저장</button>
          <button className={styles.button} disabled={busy || !(out("failed").length || out("closed").length)} onClick={() => void run(async () =>
            setRecovery(await call<Result>("/recover", "POST", { request: active,
              successful_sections: out("held"), failed_sections: out("failed"), closed_sections: out("closed") })))}>실패 후 시간표 복구</button>
        </div>}
        {result.risk_model_version && <p>가상 경쟁 분포 기반 배분 · 개인별 실제 배정 확률 미확인</p>}
        {result.strategy_comparison && <details><summary>전략별 배분과 시나리오 점수</summary>
          {Object.entries(result.strategy_comparison).map(([name, comparison]) => <p key={name}>
            {strategyNames[name]} · {comparison.planned_credits}학점 · {comparison.mileage_used}점 사용 · 낮음/기준/높음{" "}
            {["lower", "reference", "higher"].map((key) => comparison.scenario_scores[key]).join(" / ")} · {comparison.solver_status}
            {" · "}{Object.entries(comparison.allocations).map(([id, bid]) => {
              const section = result.sections[id];
              return `${section.course}-${section.section}-${section.lab} ${bid}점`;
            }).join(", ")}
          </p>)}
        </details>}
      </div>}
      {checked && <div aria-label="마일리지 검증 결과" className="mt-2 text-sm">
        <p>{checked.validation_status === "CONDITIONAL" ? "공식 한도 및 시간표 검증 통과 · 분반 자격 확인 필요" : textFor(checked.validation_status)}</p>
        {checked.violations?.map(({ code, cap }, index) => <p key={`${code}:${index}`}>{textFor(code)} {cap === undefined ? "" : `${cap}점`}</p>)}
      </div>}
      {recovery && <div className="mt-2 text-sm" aria-label="마일리지 복구 결과">
        <p>수강변경 대체 시간표 · 실제 잔여석 미확인</p>
        {recovery.recovery_uses_mileage === false && <p>수강변경 대안에 마일리지를 재배분하지 않습니다.</p>}
        {recovery.credit_shortfall != null && <p>목표까지 {recovery.credit_shortfall}학점</p>}
        {!!recovery.missing_required?.length && <p>미충족 필수과목 {recovery.missing_required.map((row) => row.course).join(", ")}</p>}
        {recovery.primary_timetable?.sections.map((row) => <p key={row.id}>{row.course_code}-{row.section}-{row.lab} {row.name}</p>)}
        {recovery.violations?.map(({ code }, index) => <p key={`${code}:${index}`}>{textFor(code)}</p>)}
      </div>}
      {saved.map((row) => <div key={row.id} className="mt-2 flex flex-wrap items-center gap-2 text-sm">
        <p>{row.term} · {Object.values(row.allocations).reduce((sum, bid) => sum + bid, 0)}점 저장</p>
        <button className={styles.button} disabled={busy} onClick={() => void run(async () => {
          const value = await call<Result & { inputs_changed: boolean }>(`/${row.id}/revalidate`, "POST");
          setRestored({ saved: row, sections: value.sections });
          setMessage(`${value.validation_status === "CONDITIONAL" ? "저장 배분 한도 검증 통과" : textFor(value.validation_status)}
            ${value.inputs_changed ? " · 기준 자료 변경" : ""}`);
        })}>저장 배분 불러오기 및 재검증</button>
        <button className={styles.button} disabled={busy} onClick={() => void run(async () => {
          await call(`/${row.id}`, "DELETE"); setSaved(saved.filter((item) => item.id !== row.id));
          if (restored?.saved.id === row.id) setRestored(null);
        })}>저장 배분 삭제</button>
      </div>)}
      {restored && <section aria-label="불러온 마일리지 배분" className="mt-3 grid gap-2 rounded-lg border p-3 text-sm">
        <h3 className="font-semibold">{restored.saved.term} 저장 조건</h3>
        <p>저장 배분 {Object.values(restored.saved.allocations).reduce((sum, bid) => sum + bid, 0)}점
          {" · "}고정 분반 {Object.keys(restored.saved.settings.locks).length}개
          {" · "}최소 배분 분반 {Object.keys(restored.saved.settings.floors).length}개</p>
        <ul>{Object.entries(restored.saved.allocations).map(([id, points]) => {
          const section = restored.sections[id];
          return <li key={id}>{section ? `${section.course}-${section.section}-${section.lab}` : "현재 조회되지 않는 저장 분반"}
            {" · "}{points}점</li>;
        })}</ul>
        <button className={styles.button} disabled={busy} onClick={() => void run(async () => {
          const settings = { ...restored.saved.settings };
          delete settings.saved_policy;
          await previewRequest(settings);
        })}>저장 조건으로 재배분</button>
      </section>}
    </details>
  </section>;
}
