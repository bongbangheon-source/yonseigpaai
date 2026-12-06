import Link from "next/link";
import { Status } from "./workspace";
import WeeklySchedule, { type ScheduleSection } from "./weekly-schedule";

type Citation = { id: string; title: string; locator: string; fact: string; source_url?: string | null;
  metadata: { term?: string; cohort?: number; first?: number; last?: number }; status: string };
type Credit = { earned?: string; gpa?: string | null; status?: string; rule_version?: string };
type Requirement = { id: string; label: string; gap?: string | null; children?: Requirement[] };
type Diagnostic = { assessment?: Requirement };
type Section = { name?: string; term?: string; section?: string; lab?: string; instructor_names?: string[];
  registration_eligibility?: { status: string } | null };
type Item = { id?: string; course_code?: string; code?: string; title?: string; name?: string; term?: string;
  credits?: string; status?: string; offering?: string;
  section?: string | Section; lab?: string; instructor_names?: string[]; campus?: string;
  meetings?: ScheduleSection["meetings"]; rooms?: string[];
  interest_evidence?: { topics: string[] } | null;
  academic_contribution?: { major_credit_candidate?: number; recognized_requirements?: Record<string, number> };
  registration_eligibility?: { status: string } | null };
type Preview = { credits?: string | number; sections?: Item[]; terms?: { term: string; credits?: string; courses: Item[] }[];
  unassigned?: { requirement_id: string; label: string; gap?: string | null }[];
  strategy?: string; status?: string; tradeoffs?: { peak_credits: string | number; remaining_requirements?: number;
    projected_courses: number; limited_evidence_courses: number } };
type Course = { course: { course_code: string; name_ko: string; credits?: number };
  sections: { id: string; term: string; section: string; instructor_names: string[] }[] };
type TermCredit = { earned: string; portal_accounted: string; gpa: string | null };
type ConditionSummary = { target_term?: string; required?: string[]; excluded?: string[]; excluded_weekdays?: number[] };
type Result = Credit & { audit?: Diagnostic; credits?: Credit; cohort?: number; items?: Item[];
  term?: string | null; scope?: string; incomplete_records?: number;
  by_term?: Record<string, TermCredit>; computed?: Credit & { by_term?: Record<string, TermCredit> };
  preview?: { alternatives?: Preview[] }; plan?: Preview; conditions?: ConditionSummary; settings?: ConditionSummary;
  comparison_summary?: { added: number; removed: number; moved: number };
  history_comparison?: { term: string; fields: Record<string, { state: string }> }[];
  summary_comparison?: { rows: { area: string; fields: Record<string, { state: string }> }[] };
  sections?: Item[] | Record<string, { course: string; status: string; cap: number | null }>;
  alternatives?: Preview[]; primary_timetable?: Preview; fallback_timetables?: Preview[];
  ordered_registration_actions?: { order: number; section: Item }[];
  allocation_details?: { id: string; course: string; section: string; points: number; cap: number }[];
  mileage_budget?: number; allocated_mileage?: number; maximum_feasible_usage?: number | null;
  unavoidable_remaining_mileage?: number | null };
export type SaveDraft = ({ kind: "mileage"; request: unknown; allocations: Record<string, number>; input_version: string } |
  { kind: "timetable"; settings: unknown; section_ids: string[]; input_version: string } |
  { kind: "roadmap"; settings: unknown; selection: unknown; plan_id: string; parent_id?: string | null });
export type ChatResult = { status: string; answer?: string; model_mode?: string; citations?: Citation[];
  uncertainties?: string[]; context?: Record<string, unknown>; intent?: { intent?: string }; result?: Result | Course[];
  save_draft?: SaveDraft | null; components?: ChatResult[]; workflow_status?: string;
  provider?: { mode?: string; status: string; fallback?: boolean; route?: string };
  planning_outcome?: { plan_status: string; generated: boolean; partial_alternative_available?: boolean;
    missing_inputs: string[]; missing_sources: string[] } | null;
  condition_scope?: { timetable_term: string };
  state_changes?: { field: string; operation: string }[];
  trace?: { tasks: { id: string; tool: string; status: string; duration_ms: number }[] } };

function sourceLink(value: string | null | undefined) {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && (url.hostname === "yonsei.ac.kr" || url.hostname.endsWith(".yonsei.ac.kr"))
      ? url.href : undefined;
  } catch { return undefined; }
}

const messages: Record<string, string> = {
  confirmation_required: "저장에는 별도 확인이 필요합니다.",
  insufficient_records: "확정 학사 기록이 부족합니다.",
  scope_unverified: "해당 졸업요건의 적용 범위를 확인해야 합니다.",
  blocked: "권한이나 규정을 우회하는 요청은 처리할 수 없습니다.",
  profile_required: "학사 프로필을 선택해 주세요.",
};
const workflowLabels: Record<string, string> = {
  COMPLETE: "답변 완료", PARTIAL: "확인 범위 내 답변", NEEDS_CLARIFICATION: "입력 확인 필요",
  AWAITING_OFFICIAL_CATALOGUE: "공식 개설자료 대기", INFEASIBLE: "조건을 만족할 수 없음", BLOCKED: "현재 사용 불가",
  ERROR: "계산 결과 확인 필요",
};
const enrollmentScope: Record<string, string> = { current: "수강 중인 과목", requested_term: "신청한 과목", completed: "이수한 과목" };
const enrollmentStatus: Record<string, string> = { registered: "신청", in_progress: "수강 중", completed: "이수",
  recognized: "인정", failed: "낙제", not_passed: "미통과" };
const planLabels: Record<string, string> = {
  COMPLETE: "계획 검증 완료", CONDITIONAL: "조건부 계획 생성", NEEDS_INFORMATION: "추가 정보 필요",
  INFEASIBLE: "조건을 만족하는 계획 없음", DATA_UNAVAILABLE: "공식 자료 확인 필요", FAILED: "계산 검증 실패",
};
const missingLabels: Record<string, string> = {
  official_term_catalogue: "대상 학기 공식 개설 자료",
  official_section_prerequisites: "분반별 공식 선수과목",
  official_major_and_other_restrictions: "분반별 전공 및 기타 신청 제한",
  official_year_restriction: "분반별 적용 학년",
  official_section_mileage_cap: "해당 학기 필수 신청 분반의 공식 마일리지 상한",
  actual_allocation_result: "실제 선발·배정 기록",
  applicable_academic_evidence: "계획에 적용 가능한 학사 근거",
  prerequisite_or_degree_rule_evidence: "미확인 선수과목 또는 졸업요건",
  progression_year_for_term: "대상 학기의 신청 학년",
  confirmed_prerequisite_completion: "선수과목 확정 이수 여부",
  target_graduation_term: "목표 졸업 학기",
  academic_profile: "학사 프로필",
  registration_scope: "신청 학기와 신청 대상",
};
const modelLabels: Record<string, string> = {
  BASIC: "BASIC · 공식 학사 도구", LLM_DISABLED: "BASIC · 생성형 모델 미사용",
  HYBRID_OPENAI: "HYBRID · OpenAI 해석과 공식 학사 도구",
};
const conditionLabels: Record<string, string> = {
  term: "학기", target_term: "졸업 목표 학기", target: "목표 학점", minimum: "최소 학점", maximum: "최대 학점",
  free_days: "공강", mileage_soft_days: "선호 공강", morning: "오전 제한", evening: "야간 제한",
  mileage_soft_morning: "오전 선호", mileage_soft_evening: "야간 선호", campus: "캠퍼스",
  required: "필수 과목", excluded: "제외 과목", preferred_courses: "선호 과목",
  mileage_locks: "고정 마일리지", mileage_floors: "최소 마일리지",
};
const operationLabels: Record<string, string> = { add: "추가", remove: "해제", replace: "변경" };

const days = ["월", "화", "수", "목", "금", "토", "일"];

function freeDays(value: unknown) {
  return Array.isArray(value) ? value.map((day) => days[Number(day)]).filter(Boolean).join("·") : "";
}

function PlanConditions({ state }: { state: Record<string, unknown> }) {
  const hardDays = freeDays(state.free_days);
  const softDays = freeDays(state.mileage_soft_days);
  const courses = Array.isArray(state.required) ? state.required.join(", ") : "";
  const hard = [hardDays && `${hardDays}요일 공강`, state.morning && "오전 제외", state.evening && "야간 제외",
    state.campus === "sinchon" && "신촌", state.campus === "international" && "국제캠퍼스", courses && `필수 ${courses}`]
    .filter(Boolean).join(" · ");
  const soft = [softDays && `${softDays}요일 공강`, state.mileage_soft_morning && "오전 피하기",
    state.mileage_soft_evening && "야간 피하기"].filter(Boolean).join(" · ");
  if (!hard && !soft && typeof state.target !== "number") return null;
  return <dl className="grid gap-1 rounded border border-slate-200 p-3" aria-label="적용한 시간표 조건">
    {typeof state.target === "number" && <div><dt className="inline font-medium">목표 학점 </dt><dd className="inline">{state.target}</dd></div>}
    {hard && <div><dt className="inline font-medium">필수 조건 </dt><dd className="inline">{hard}</dd></div>}
    {soft && <div><dt className="inline font-medium">선호 조건 </dt><dd className="inline">{soft}</dd></div>}
  </dl>;
}

function EnrollmentRecords({ result }: { result: Result }) {
  const scope = enrollmentScope[result.scope ?? ""];
  const items = result.items ?? [];
  return <section aria-label="학적 조회 결과" className="grid gap-2">
    <h4 className="font-semibold">{scope} · {result.term || "등록 기록 전체"} · {items.length}과목</h4>
    {(result.incomplete_records ?? 0) > 0 && <p>필수 정보가 빠진 기록 {result.incomplete_records}건을 확인해 주세요.</p>}
    {items.length === 0 ? <p>등록한 학적에서 이 범위에 해당하는 과목을 찾지 못했습니다.</p> :
      <ul className="list-disc pl-5">{items.map((item, index) => <li key={`${item.course_code}:${item.term}:${index}`}>
        {item.course_code} {item.title} · {item.term} · {item.credits}학점 · {enrollmentStatus[item.status ?? ""] ?? "상태 확인 필요"}
      </li>)}</ul>}
  </section>;
}

const offeringLabels: Record<string, string> = {
  CONFIRMED: "공식 개설", ARCHIVE_OBSERVED: "공식 공지의 개설 관측",
  HISTORICALLY_SUPPORTED: "과거 개설 기반 예상", LIMITED_EVIDENCE: "개설 근거 제한",
};
const strategyLabels: Record<string, string> = {
  earliest: "최단 졸업형", balanced: "학업 부담 균형형", reliable: "개설 안정성 우선형",
};

function RemainingRequirements({ nodes }: { nodes: Requirement[] }) {
  return <ul className="grid gap-1 pl-4">
    {nodes.map((node) => <li key={node.id}>
      {node.label}{Number(node.gap) > 0 && ` · 부족 ${node.gap}`}
      {!!node.children?.length && <RemainingRequirements nodes={node.children} />}
    </li>)}
  </ul>;
}

function remainingRequirements(nodes: Requirement[]): Requirement[] {
  return nodes.flatMap((node) => {
    const children = remainingRequirements(node.children ?? []);
    return Number(node.gap) > 0 || children.length ? [{ ...node, children }] : [];
  });
}

function RoadmapTerms({ terms }: { terms: NonNullable<Preview["terms"]> }) {
  return <div className="ai-plan-terms" aria-label="학기별 로드맵">
    {terms.map(({ term, credits, courses }) => <details className="ai-plan-term" key={term} open>
      <summary><strong>{term}</strong>{credits != null && <span> · {credits}학점</span>}</summary>
      {courses.length ? <ul className="mt-2 grid gap-2">
        {courses.map((course, index) => <li key={`${course.code ?? course.course_code}:${index}`}>
          <strong>{[course.code ?? course.course_code, course.title ?? course.name].filter(Boolean).join(" ")}</strong>
          {course.credits != null && <span> · {course.credits}학점</span>}
          {course.offering && <p className="text-slate-600">{offeringLabels[course.offering] ?? "개설 근거 확인 필요"}</p>}
        </li>)}
      </ul> : <p className="mt-2 text-slate-600">배정 과목 없음</p>}
    </details>)}
  </div>;
}

export default function AcademicChatReply({ answer, onSave, busy = false, nested = false }: {
  answer: ChatResult; onSave?: (draft: SaveDraft) => void; busy?: boolean; nested?: boolean;
}) {
  const result = Array.isArray(answer.result) ? undefined : answer.result;
  const alternatives = result?.preview?.alternatives ?? result?.alternatives;
  const preview = result?.primary_timetable ?? result?.plan ?? alternatives?.[0];
  const terms = result?.by_term ?? result?.computed?.by_term;
  const conditions = result?.conditions ?? result?.settings;
  const comparison = result?.comparison_summary;
  const timetableSections = Array.isArray(result?.sections) ? result.sections : result?.primary_timetable?.sections ?? [];
  const items = result?.items ?? (timetableSections.length ? timetableSections : preview?.sections ?? []);
  const schedule = timetableSections.flatMap((row) =>
    row.id && row.course_code && row.name && typeof row.section === "string"
      ? [{ ...row, id: row.id, course_code: row.course_code, name: row.name, section: row.section }] : []);
  const credit = result?.credits ?? result;
  const creditDetails = [result?.cohort != null && result.credits && `${result.cohort}학번`,
    credit?.earned != null && `취득 ${credit.earned}학점`,
    credit?.gpa !== undefined && `GPA ${credit.gpa ?? "산입 없음"}`].filter(Boolean);
  const gaps = remainingRequirements(result?.audit?.assessment?.children ?? []);
  const enrollment = result?.scope && enrollmentScope[result.scope] ? result : null;
  return <div className="grid gap-2 text-sm">
    {!nested && answer.workflow_status && workflowLabels[answer.workflow_status] && <p>
      <Status tone={answer.workflow_status === "COMPLETE" ? "ok" : "warning"}>{workflowLabels[answer.workflow_status]}</Status>
    </p>}
    {!nested && answer.model_mode && modelLabels[answer.model_mode] && <p className="text-slate-500">
      {modelLabels[answer.model_mode]}
      {answer.provider?.fallback && " · 모델 처리 일부를 기본 방식으로 완료했습니다."}
    </p>}
    {answer.answer && <p>{answer.answer}</p>}
    {answer.planning_outcome && <section aria-label="학업 계획 검증">
      <p><Status tone={answer.planning_outcome.plan_status === "COMPLETE" ? "ok" : "warning"}>
        {planLabels[answer.planning_outcome.plan_status]}
      </Status></p>
      {answer.planning_outcome.partial_alternative_available && <p>목표 미충족 상태입니다. 가능한 범위의 로드맵을 아래에 표시했습니다.</p>}
      {answer.planning_outcome.missing_inputs.length > 0 && <p>확인할 정보 · {
        answer.planning_outcome.missing_inputs.map((key) => missingLabels[key] ?? key).join(", ")
      }</p>}
      {answer.planning_outcome.missing_sources.length > 0 && <p>미확인 근거 · {
        answer.planning_outcome.missing_sources.map((key) => missingLabels[key] ?? key).join(", ")
      }</p>}
    </section>}
    {answer.condition_scope && <p>요일과 시간 조건은 {answer.condition_scope.timetable_term} 분반 시간표에 적용합니다.</p>}
    {!!answer.state_changes?.length && <p>
      변경한 조건 · {answer.state_changes.map(({ field, operation }) =>
        `${conditionLabels[field] ?? field} ${operationLabels[operation] ?? operation}`).join(", ")}
    </p>}
    {answer.context && typeof answer.context.action === "string" && <PlanConditions state={answer.context} />}
    {!!creditDetails.length && (answer.status === "ok" || result?.credits) && <p>{creditDetails.join(" · ")}</p>}
    {answer.status === "adopted" && result && <p>졸업 진단 · {result.status} · {result.rule_version}</p>}
    {messages[answer.status] && <p>{messages[answer.status]}</p>}
    {terms && <table className="w-full text-left">
      <caption>학기별 학점과 GPA</caption>
      <thead><tr><th>학기</th><th>계상 학점</th><th>취득</th><th>GPA</th></tr></thead>
      <tbody>{Object.entries(terms).map(([term, row]) => <tr key={term}>
        <th scope="row">{term}</th><td>{row.portal_accounted}</td><td>{row.earned}</td><td>{row.gpa ?? "미산입"}</td>
      </tr>)}</tbody>
    </table>}
    {answer.intent?.intent === "major_credit" && <p>전공 분류 기준 독립 GPA {result?.gpa ?? "확인 필요"}</p>}
    {conditions && <dl aria-label="저장된 로드맵 조건" className="grid gap-1">
      {conditions.target_term && <div><dt className="inline">목표 졸업 학기 </dt><dd className="inline">{conditions.target_term}</dd></div>}
      {!!conditions.required?.length && <div><dt className="inline">필수 과목 </dt><dd className="inline">{conditions.required.join(", ")}</dd></div>}
      {!!conditions.excluded?.length && <div><dt className="inline">제외 과목 </dt><dd className="inline">{conditions.excluded.join(", ")}</dd></div>}
      {!!conditions.excluded_weekdays?.length && <div><dt className="inline">공강 </dt><dd className="inline">{freeDays(conditions.excluded_weekdays)}요일</dd></div>}
    </dl>}
    {!!result?.history_comparison?.length && <ul aria-label="B02 학기별 대조">
      {result.history_comparison.map((row, index) =>
        <li key={row.term + index}>{row.term} · {Object.values(row.fields).filter((field) => field.state === "MATCH").length}/3 일치</li>)}
    </ul>}
    {result?.summary_comparison && <p>B01 확인한 항목 {result.summary_comparison.rows.flatMap((row) =>
      Object.values(row.fields)).filter((field) => field.state === "MATCH").length}건 일치</p>}
    {comparison && <p>활성 계획 대비 추가 {comparison.added} · 제외 {comparison.removed} · 이동 {comparison.moved}</p>}
    {!!gaps.length && <details open>
      <summary>부족 요건</summary>
      <RemainingRequirements nodes={gaps} />
    </details>}
    {answer.intent?.intent === "course" && Array.isArray(answer.result) && <ul className="grid gap-2">
      {answer.result.map((item) => <li key={item.course.course_code}>
        <Link className="text-blue-800 underline" href={`/catalogue/${item.course.course_code}`}>
          {item.course.course_code} {item.course.name_ko}</Link>
        {item.course.credits != null && <span> · {item.course.credits}학점</span>}
        {!!item.sections.length && <details>
          <summary>개설 분반 {item.sections.length}개</summary>
          <ul>{item.sections.map((section) => <li key={section.id}>
            {section.term} {section.section} {section.instructor_names.join(", ")}
          </li>)}</ul>
        </details>}
      </li>)}
    </ul>}
    {enrollment && <EnrollmentRecords result={enrollment} />}
    {!!preview?.terms?.length && <RoadmapTerms terms={preview.terms} />}
    {!!preview?.unassigned?.length && <details>
      <summary>계획에 배정하지 못한 요건</summary>
      <ul>{preview.unassigned.map((row) => <li key={row.requirement_id}>
        {row.label}{row.gap != null && ` · 부족 ${row.gap}`}
      </li>)}</ul>
    </details>}
    {schedule.length > 0 && <WeeklySchedule sections={schedule} />}
    {!enrollment && items.length > 0 && <ul className="grid gap-1">
      {items.map((item, index) => {
        const section = typeof item.section === "object" ? item.section : undefined;
        const sectionNumber = typeof item.section === "string" ? item.section : section?.section;
        return <li key={(item.course_code ?? item.code ?? "") + index}>
          {[item.course_code ?? item.code, item.title ?? item.name ?? section?.name,
            item.term ?? section?.term, sectionNumber, item.lab ?? section?.lab,
            (item.instructor_names ?? section?.instructor_names)?.join(", "),
            item.interest_evidence && "관심 분야 공식 근거", item.academic_contribution?.major_credit_candidate
              ? "전공 후보 " + item.academic_contribution.major_credit_candidate + "학점" : undefined].filter(Boolean).join(" · ")}
        </li>;
      })}
    </ul>}
    {result?.ordered_registration_actions?.length ? <ol className="list-decimal pl-5" aria-label="신청 순서">
      {result.ordered_registration_actions.map(({ order, section }) => <li key={order}>
        {section.course_code} {section.name} · {typeof section.section === "string" ? section.section : section.section?.section}</li>)}</ol> : null}
    {result?.allocation_details?.length ? <div className="grid gap-2 rounded border border-slate-200 p-3">
      <p><strong>배분 {result.allocated_mileage}점 / 가용 {result.mileage_budget}점</strong>
        {result.unavoidable_remaining_mileage != null && ` · 제약상 잔여 ${result.unavoidable_remaining_mileage}점`}</p>
      <ul className="grid gap-1" aria-label="분반별 마일리지">
        {result.allocation_details.map((item) => <li key={item.id}>
          {item.course}-{item.section} · {item.points}점 · 상한 {item.cap}점</li>)}
      </ul>
    </div> : null}
    {result?.fallback_timetables?.length ? <details>
      <summary>대체 시간표 {result.fallback_timetables.length}개</summary>
      <ul>{result.fallback_timetables.map((plan, index) => <li key={index}>
        {plan.credits}학점 · {plan.sections?.map((section) => `${section.course_code}-${section.section}`).join(", ")}
      </li>)}</ul>
    </details> : null}
    {answer.provider?.route === "HYBRID_ACCEPTED" && <p>OpenAI 해석을 검증하고 공식 계산 도구에 반영했습니다.</p>}
    {answer.provider?.route === "HYBRID_CONFIRMED" && <p>OpenAI 해석과 기본 해석이 일치했습니다.</p>}
    {!!alternatives?.length && <details>
      <summary>로드맵 대안 비교 ({alternatives.length}개)</summary>
      <ul className="mt-2 grid gap-2">{alternatives.map((plan, index) => <li key={index}>
        <details className="ai-plan-term">
          <summary>{(plan.strategy && strategyLabels[plan.strategy]) ?? `대안 ${index + 1}`}
            {plan.credits != null && ` · ${plan.credits}학점`}</summary>
          {plan.tradeoffs && <p className="my-2">학기당 최고 {plan.tradeoffs.peak_credits}학점
            {plan.tradeoffs.remaining_requirements != null && ` · 남은 요건 ${plan.tradeoffs.remaining_requirements}개`}
            {" · "}예상 과목 {plan.tradeoffs.projected_courses}개 · 개설 근거 제한 {plan.tradeoffs.limited_evidence_courses}개</p>}
          {!!plan.terms?.length && <RoadmapTerms terms={plan.terms} />}
        </details>
      </li>)}</ul>
    </details>}
    {answer.components?.map((component, index) => <section key={index} className="rounded border border-slate-200 p-3">
      <AcademicChatReply answer={component} onSave={onSave} busy={busy} nested />
    </section>)}
    {onSave && answer.save_draft && <button type="button" className="text-left text-blue-800 underline"
      disabled={busy} onClick={() => { if (answer.save_draft) onSave(answer.save_draft); }}>
      이 미리보기 저장
    </button>}
    {(answer.intent?.intent?.startsWith("roadmap") || answer.save_draft?.kind === "roadmap") &&
      <a href="#study-roadmap" className="text-blue-800 underline">로드맵에서 선택 및 복원</a>}
    {answer.intent?.intent === "timetable" && <a href="#study-timetable" className="text-blue-800 underline">시간표 화면에서 분반 확인</a>}
    {answer.intent?.intent === "mileage_strategy" && <a href="#study-mileage" className="text-blue-800 underline">
      마일리지 저장 목록과 재검증
    </a>}
    {answer.uncertainties?.map((item) => <p key={item} className="text-slate-600">{item}</p>)}
    {!!answer.citations?.length && <ul className="grid gap-2" aria-label="답변 근거">
      {answer.citations.map((item, index) => {
        const href = sourceLink(item.source_url);
        return <li key={`${item.id}-${index}`} className="rounded border border-slate-200 p-2">
          {href ? <a className="text-blue-800 underline" href={href}>{item.title}</a> : <p>{item.title}</p>}
          {item.fact && !answer.answer?.includes(item.fact) && <p>{item.fact}</p>}
          <p className="text-slate-600">{item.locator}
            {item.metadata?.term && ` · ${item.metadata.term}`}
            {item.metadata?.cohort && ` · ${item.metadata.cohort}학번`}
            {item.metadata?.first && item.metadata.last && !item.metadata.cohort &&
              (item.metadata.first === item.metadata.last ? ` · ${item.metadata.first}학번` :
                ` · ${item.metadata.first}~${item.metadata.last}학번`)}
            {item.status === "CONFLICT" && " · 공식 표기 충돌"}
            {item.status === "UNVERIFIED" && " · 확인 필요"}</p>
        </li>;
      })}
    </ul>}
    {answer.trace?.tasks.length ? <details><summary>실행한 학사 도구</summary>
      <ol className="list-decimal pl-5">{answer.trace.tasks.map((step) => <li key={step.id}>
        {step.tool} · {step.status} · {step.duration_ms}ms
      </li>)}</ol>
    </details> : null}
  </div>;
}
