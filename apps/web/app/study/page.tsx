"use client";

import { useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from "react";
import Link from "next/link";
import AcademicChatReply, { type ChatResult, type SaveDraft } from "./academic-chat-reply";
import RoadmapPanel from "./roadmap-panel";
import RecommendationPanel from "./recommendation-panel";
import TimetablePanel, { type RoadmapTimetableLink } from "./timetable-panel";
import FreshmanPanel, { type SavedFreshmanPlan } from "./freshman-panel";
import MileagePanel from "./mileage-panel";
import { defaultReviewWeights } from "../review-summary";
import { useWorkspaceSession } from "../workspace-session";
import PasswordRecovery from "./password-recovery";
import ImportHistory from "./import-history";
import CreditHistory from "./credit-history";
import SavedPlans from "./saved-plans";
import { Overview, ProfileSetup, Status, WorkArea, useStudyView,
  type Profile, type Setup } from "./workspace";
import { noPreferences, PreferencesForm, type StoredPreferences } from "./planning-preferences";

type RecordRow = {
  source_row: number; term: string; course_code: string; course_name: string;
  credits: string; grade: string | null; status: string; category: string | null; attempt_no: number | null;
  retake_mode?: "counted" | "exception" | null; previous_grade_finalized?: boolean | null;
};
type Certificate = "rc" | "english";
type Certificates = Partial<Record<Certificate, boolean>>;
type SummaryRow = { area: string; source_row: number; page?: number; table?: number;
  confirmed: string | null; in_progress: string | null; required: string | null; remaining: string | null;
  required_condition?: boolean | null; confirmed_condition?: boolean | null; parse_status?: string;
  source_states?: Record<string, string> };
type Draft = { id: string; status: string; delete_after: string | null; preview: {
  records: RecordRow[]; issues: { source_row: number; code: string }[]; confidence: string; certificates: Certificates;
  portal_term_totals?: { term: string; attempted: string | null; earned: string | null; gpa: string | null }[];
  portal_audit_rows?: SummaryRow[];
} | null };
type Course = { id: string; course_code: string; status: string; term: string; attempt_no?: number;
  course_name?: string; grade: string | null;
  category?: string | null; level?: number | null; area?: string | null; predicted_grade?: string | null;
  retake?: "counted" | "exception"; previous_grade_finalized?: boolean;
  institution?: "yonsei" | "prior_university"; major_overlap?: boolean };
type Snapshot = { cohort: number; courses: Course[]; major_type: string; incomplete_records: number;
  certifications: { certificate_type: string; value: unknown; state: string }[] };
type Credits = { earned: string; in_progress: string; projected_earned: string; gpa: string | null;
  projected_gpa: string | null; warnings: string[]; policy_version: string;
  by_term: Record<string, { listed: string; portal_accounted: string; earned: string; cumulative_earned: string;
    gpa_credits: string; gpa: string | null }> };
type RuleResult = { id: string; label: string; status: string; current: string; target: string; gap: string | null;
  projected: string; source_locator: string; needed_courses: string[]; children: RuleResult[]; evidence_status: string;
  kind: string; in_progress?: string | null };
type AuditBasis = { cohort: number; academic_route: keyof typeof routes | null; record_count: number;
  records_updated_at: string | null; incomplete_student_records: number };
type Comparison = { kind: string; unresolved: number; rows: {
  requirement_id: string; metric: string; status: string; portal: string | null;
  engine: string | null; delta: string | null; cause: string | null;
  evidence_status: string | null; rule_review_required: boolean;
}[] };
type Audit = { status: string; rule_version: string | null; assessment: RuleResult | null; comparison?: Comparison;
  basis?: AuditBasis;
  confirmed_status?: string; projected_status?: string;
  credit_trace?: { id: string; course_code: string; course_name: string | null; term: string; earned: string;
    decision: string; original_category: string | null; normalized_category: string | null;
    category_source?: string;
    rules: { id: string; label: string; source_locator: string; confirmed: string; projected: string;
      unit: string; evidence_status: string; area: string | null }[];
    recognitions: { kind: string; status: string }[] }[];
  printout_comparison?: { rows: { area: string; source_row: number; page: number; table: number;
    fields: Record<string, { state: string; portal: string | null; engine: string | null; delta: string | null; reason: string | null }>
  }[] };
  recognitions?: { kind: string; code: string; target?: string; status: string; credits?: string; applied?: boolean }[];
  additional_economics_elective_credits?: string; additional_statistics_elective_credits?: number };
type PortalMetric = "confirmed" | "projected_increment" | "shortage";
type PortalRow = { requirement_id: string; metric: PortalMetric; value: string; reviewed_cause: string };
type ChatTurn = { question: string; answer: ChatResult };
type CreditGoalResult = { status: "UNVERIFIED_RECORDS" | "UNREACHABLE" | "CONDITIONAL"; required_average: string | null };

const fieldClass = "min-w-0 rounded border border-slate-300 bg-white px-3 py-2";
const buttonClass = "workspace-button";
const cardClass = "domain-panel grid gap-4";
const errors: Record<string, string> = { authentication_required: "인증을 확인할 수 없습니다. 이메일·비밀번호를 확인하거나 다시 로그인하세요.",
  invalid_credentials: "로그인할 수 없습니다. 가입 여부와 비밀번호를 확인하세요.",
  signup_rejected: "가입을 처리할 수 없습니다. 이미 가입했다면 로그인하고, 새 계정이라면 이메일과 비밀번호를 확인하세요.",
  signup_server_restart_required: "실행 중인 API에 회원가입이 아직 반영되지 않았습니다. 로컬 API를 다시 시작하세요.",
  preferences_changed: "다른 화면에서 기본 설정을 변경했습니다. 다시 불러온 뒤 저장하세요.",
  invalid_request: "입력 형식을 확인한 뒤 다시 시도하세요.",
  roadmap_academic_scope_unverified: "이 학사 프로필에 적용할 공식 졸업요건을 확인하지 못했습니다.",
  conversation_request_already_processed: "이미 처리한 상담 요청입니다.",
  conversation_revision_changed: "다른 요청에서 상담 조건이 변경됐습니다. 최신 조건을 확인해 주세요.",
  rate_limited: "요청이 많습니다. 잠시 후 다시 시도하세요.",
  upload_too_large: "파일은 10MB 이하로 선택해 주세요.", file_too_large: "파일은 10MB 이하로 선택해 주세요.",
  unsupported_content_type: "지원 파일 형식을 확인해 주세요.", record_not_found: "현재 프로필에서 항목을 찾을 수 없습니다.",
  profile_already_exists: "프로필이 이미 있습니다. 이전 기록을 확인하려면 다시 로그인하세요.",
  profile_target_before_admission: "목표 졸업 학기를 입학 학년도 이후로 선택해 주세요.",
  invalid_record_or_expired_review: "기록의 학기와 입력값을 확인하세요. 검토 시간이 지났다면 파일을 다시 올려 주세요.",
  import_review_conflict: "검토 자료가 변경되었습니다. 현재 상태를 확인하세요." };
const states = ["completed", "recognized", "registered", "in_progress", "failed", "not_passed",
  "withdrawn", "replaced", "retake_excluded", "unknown"];
const labels: Record<string, string> = { unknown: "미확인", unsupported: "미지원", met: "충족",
  unmet: "부족", projected: "수강중 이수 가정 시 충족" };
const ruleEvidence: Record<string, string> = { VERIFIED: "공식 근거 확인", ADOPTED: "프로젝트 채택",
  PROVISIONAL: "잠정", CONFLICT: "근거 충돌", UNVERIFIED: "근거 미확인" };
const recognitionLabels: Record<string, string> = { course_recognition: "과목인정", credit_recognition: "학점인정",
  cross_recognition: "교차인정", substitution: "대체인정", waiver: "면제" };
const routes = {
  regular_single: ["일반입학 단일전공", "single"], general_transfer: ["일반편입", "transfer"],
  commerce_undecided: ["상경계열 경제학·응용통계", "double"], global_basic_education: ["글로벌기초교육학부", "single"],
  economics_primary_double: ["이중전공 · 경제학 제1전공", "double"],
  economics_secondary_double: ["이중전공 · 경제학 제2전공", "double"],
  degree_transfer: ["학사편입", "transfer"], expected_graduate_double: ["졸업예정자 복수전공", "double"],
  minor: ["부전공", "minor"], advanced_major: ["AI 융합 심화전공", "other"], micro_major: ["마이크로전공", "other"],
} as const;
const crossBusiness = ["BIZ1101", "BIZ3108", "BIZ2119", "ECO1103", "ECO1104"];
const calculusOptions = ["MAT1001", "MAT1002", "MAT1011", "MAT1012", "MAT1016", "MAT1017"];
const causeLabels: Record<string, string> = { parser: "파서", rule: "규칙", unresolved: "원인 미확인" };
const areaLabels: Record<string, string> = { liberal: "교양", liberal_foundation: "교양기초", liberal_areas: "대학교양",
  general_elective: "일반선택", chapel: "채플", major_foundation: "전공기초", major_required: "전공필수",
  major_electives: "전공선택", reported_subtotal: "보고서 소계", total: "전체 졸업학점", major: "전공 소계",
  advanced: "3000·4000단위 이수", writing: "글쓰기", christianity: "기독교의 이해", liberal_area_credits: "필수교양 학점",
  liberal_electives: "선택교양", major_liberal_designated: "제1전공 지정교양", rc_certificate: "RC 이수",
  english_certificate: "영어인증", unmapped: "이수영역 확인 필요" };
const printoutStates: Record<string, string> = { MATCH: "일치", MISMATCH: "불일치", PROVISIONAL: "잠정 일치",
  UNVERIFIED: "확인 필요", NOT_APPLICABLE: "해당 없음" };
const printoutFields: Record<string, string> = { required: "기준", confirmed: "이수", in_progress: "수강중",
  remaining: "잔여", recognized: "인정", substitution_credit: "대체", cross_recognition: "교차",
  portal_shortage: "원본 부족 표기", required_condition: "요건 적용", confirmed_condition: "충족 여부" };
const printoutCellStates: Record<string, string> = { blank: "공란", not_displayed: "미표시",
  not_applicable: "해당 없음", unconfirmed: "미확정", unrecognized: "표기 확인 필요" };
function summaryValue(row: SummaryRow, key: "confirmed" | "required" | "in_progress" | "remaining") {
  return row[key] ?? printoutCellStates[row.source_states?.[key] ?? ""] ?? "미확인";
}
const printoutReasons: Record<string, string> = { missing_pending_history: "비교할 수강중 이력 부족",
  missing_course_classification: "이수 영역 정보 부족", different_credit_scope_or_snapshot: "산입 범위 또는 자료 시점 확인",
  missing_independent_condition: "독립 판정 근거 부족", missing_portal_value: "포탈 값 없음",
  missing_comparable_rule: "대응 규칙 미확인", source_row_requires_review: "원본 행 확인" };
const mime: Record<string, string> = { csv: "text/csv", pdf: "application/pdf", png: "image/png",
  jpg: "image/jpeg", jpeg: "image/jpeg", xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" };
const directUpload = process.env.NEXT_PUBLIC_STUDENT_STORAGE_UPLOAD === "1";
type UploadTarget = { origin: string; publishable_key: string; bucket: string; path: string; object_id: string };
const emptyRow: RecordRow = { source_row: 0, term: "", course_code: "", course_name: "", credits: "",
  grade: null, status: "unknown", category: null, attempt_no: null };

async function call<T>(path: string, token: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const result = await fetch(`/api/v1${path}`, { ...init, headers, cache: "no-store" });
  if (path === "/signup" && result.status === 404) throw new Error("signup_server_restart_required");
  const payload = await result.json();
  if (!result.ok) throw new Error(payload.code ?? "request_failed");
  return payload.data;
}

function post(data: unknown) {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
}

function Requirements({ rule }: { rule: RuleResult }) {
  const unit = ({ total: "학점", category: "학점", level: "학점", recognition: "학점",
    required: "과목", count: "과목", area: "영역" } as Record<string, string>)[rule.kind];
  return <li className="border-l border-slate-200 py-1 pl-3">
    <span className="font-medium">{rule.label}</span> · {labels[rule.status] ?? rule.status}
    {unit && <p className="text-slate-700">기준 {rule.target}{unit}
      {rule.status !== "unknown" && ` · 확정 ${rule.current}${unit} · 수강 중 반영 ${rule.in_progress ?? "미확인"}${unit} · 예상 ${rule.projected}${unit}`}
      {rule.gap !== null && Number(rule.gap) > 0 && ` · 확정 기준 부족 ${rule.gap}${unit}`}</p>}
    <p className="break-words text-sm text-slate-600">{ruleEvidence[rule.evidence_status]} · {rule.source_locator}</p>
    {rule.needed_courses.length > 0 && <p>필요 과목 {rule.needed_courses.join(", ")}</p>}
    {rule.children.length > 0 && <ul>{rule.children.map((child) => <Requirements key={child.id} rule={child} />)}</ul>}
  </li>;
}

function leafRequirements(rule: RuleResult): RuleResult[] {
  return rule.children.length ? rule.children.flatMap(leafRequirements) : [rule];
}

const subscribeToClient = () => () => {};
const clientReady = () => true;
const serverReady = () => false;

function AttachmentThumbnail({ file }: { file: File }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (!["image/png", "image/jpeg"].includes(file.type)) return;
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => {
      const target = canvas.current;
      if (!target) return;
      const scale = Math.min(1, 64 / Math.max(image.width, image.height));
      target.width = Math.max(1, Math.round(image.width * scale));
      target.height = Math.max(1, Math.round(image.height * scale));
      target.getContext("2d")?.drawImage(image, 0, 0, target.width, target.height);
    };
    image.src = url;
    return () => { image.onload = null; URL.revokeObjectURL(url); };
  }, [file]);
  return ["image/png", "image/jpeg"].includes(file.type) ? <canvas ref={canvas} aria-hidden="true" /> : null;
}

export default function StudyDashboard() {
  const ready = useSyncExternalStore(subscribeToClient, clientReady, serverReady);
  const { token, setToken, profile, setProfile, restoring } = useWorkspaceSession();
  const [profiles, setProfiles] = useState<Profile[] | null>(null);
  const [profileError, setProfileError] = useState(false);
  const [profileReload, setProfileReload] = useState(0);
  const [recordRevision, setRecordRevision] = useState(0);
  const [importRevision, setImportRevision] = useState(0);
  const [selectedTerm, setSelectedTerm] = useState("2026-2");
  const [storedPreferences, setStoredPreferences] = useState<StoredPreferences | null>(null);
  const [preferencesError, setPreferencesError] = useState(false);
  const [preferencesReload, setPreferencesReload] = useState(0);
  const defaults = storedPreferences ?? noPreferences;
  const planningReady = storedPreferences !== null || preferencesError;
  const preferredCredits = defaults.preferred_credits == null ? "" : String(defaults.preferred_credits);
  const preferencesVersion = storedPreferences?.revision ?? "";
  const view = useStudyView();
  const utility = ["records", "saved", "settings"].includes(view);
  const chatVisible = view === "assistant" || utility;
  const [attachments, setAttachments] = useState<File[]>([]);
  const [attachmentNotice, setAttachmentNotice] = useState("");
  const [attachmentDrafts, setAttachmentDrafts] = useState<{ name: string; data: Draft }[]>([]);
  const [attachmentTurns, setAttachmentTurns] = useState<{ question: string; summary: string; audit?: Audit }[]>([]);
  const [reviewWeights, setReviewWeights] = useState(defaultReviewWeights);
  const [timetableLink, setTimetableLink] = useState<{ profile: string; link: RoadmapTimetableLink } | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [rows, setRows] = useState<RecordRow[]>([]);
  const [certificates, setCertificates] = useState<Certificates>({});
  const [file, setFile] = useState<File | null>(null);
  const transferring = useRef<AbortController | null>(null);
  const [canCancelUpload, setCanCancelUpload] = useState(false);
  useEffect(() => () => transferring.current?.abort(), []);
  const [credits, setCredits] = useState<Credits | null>(null);
  const [creditGoal, setCreditGoal] = useState<CreditGoalResult | null>(null);
  const [audit, setAudit] = useState<Audit | null>(null);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [predictions, setPredictions] = useState<Record<string, string>>({});
  const [retakes, setRetakes] = useState<Record<string, Partial<Course>>>({});
  const [areas, setAreas] = useState<Record<string, string>>({});
  const [academicRoute, setAcademicRoute] = useState<keyof typeof routes | "">("");
  const [courseFacts, setCourseFacts] = useState<Record<string, Partial<Course>>>({});
  const [otherMajor, setOtherMajor] = useState("");
  const [transferYear, setTransferYear] = useState("");
  const [calculus, setCalculus] = useState("");
  const [mathWaiver, setMathWaiver] = useState("");
  const [businessCross, setBusinessCross] = useState<string[]>([]);
  const [portalKind, setPortalKind] = useState("synthetic");
  const [portalRows, setPortalRows] = useState<PortalRow[]>([]);
  const [printout, setPrintout] = useState<{ draftId: string; rows: SummaryRow[] } | null>(null);
  const [portalHistory, setPortalHistory] = useState<{
    draftId: string; rows: NonNullable<NonNullable<Draft["preview"]>["portal_term_totals"]>;
  } | null>(null);
  const [includeInProgress, setIncludeInProgress] = useState(true);
  const [includeTrace, setIncludeTrace] = useState(false);
  const [question, setQuestion] = useState("");
  const [chatTurns, setChatTurns] = useState<ChatTurn[]>([]);
  const [assistantMode, setAssistantMode] = useState<"BASIC" | "HYBRID_OPENAI" | null>(null);
  const [externalAI, setExternalAI] = useState(false);
  const [chatSession, setChatSession] = useState<{ profile: string; token: string; id: string } | null>(null);
  const sendingChat = useRef(false);
  const chatRequest = useRef<AbortController | null>(null);
  const [chatPending, setChatPending] = useState(false);
  const [savedPlanVersion, setSavedPlanVersion] = useState(0);
  const [savedFreshman, setSavedFreshman] = useState<SavedFreshmanPlan | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  const [signingUp, setSigningUp] = useState(false);
  const [recoveringPassword, setRecoveringPassword] = useState(false);
  const [passwordRecovery, setPasswordRecovery] = useState(false);

  useEffect(() => {
    if (token || restoring) return;
    const pending = new AbortController();
    call<{ password_recovery: boolean }>("/session/features", "", { signal: pending.signal })
      .then((features) => { if (!pending.signal.aborted) setPasswordRecovery(features.password_recovery); })
      .catch(() => {});
    return () => pending.abort();
  }, [token, restoring]);

  useEffect(() => {
    if (!token) return;
    const pending = new AbortController();
    call<Profile[]>("/student/profiles", token, { signal: pending.signal }).then((items) => {
      if (pending.signal.aborted) return;
      setProfiles(items);
      setProfileError(false);
      if (!items.some((item) => item.id === profile)) setProfile(items[0]?.id ?? "");
    }).catch(() => {
      if (!pending.signal.aborted) setProfileError(true);
    });
    return () => pending.abort();
  }, [token, profile, setProfile, profileReload]);

  useEffect(() => {
    if (!token || !profile) return;
    const request = new AbortController();
    call<StoredPreferences>(`/student/profiles/${profile}/planning-preferences`, token, {
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(12_000)]),
    }).then((data) => {
      if (!request.signal.aborted) { setStoredPreferences(data); setPreferencesError(false); }
    }).catch(() => { if (!request.signal.aborted) setPreferencesError(true); });
    return () => request.abort();
  }, [profile, token, preferencesReload]);

  useEffect(() => {
    if (!token || !["assistant", "all"].includes(view)) return;
    const request = new AbortController();
    call<{ configured_mode: "BASIC" | "HYBRID_OPENAI" }>("/agent/status", token, { signal: request.signal })
      .then((status) => { if (!request.signal.aborted) setAssistantMode(status.configured_mode); })
      .catch(() => { if (!request.signal.aborted) setAssistantMode(null); });
    return () => request.abort();
  }, [token, view]);

  const selectedProfile = profiles?.find((item) => item.id === profile);
  const visibleChatTurns = chatSession?.profile === profile && chatSession.token === token ? chatTurns : [];
  const latestAnswer = visibleChatTurns.at(-1)?.answer;
  const roadmapResult = latestAnswer?.result &&
    (latestAnswer.save_draft?.kind === "roadmap" || latestAnswer.intent?.intent?.startsWith("roadmap"))
    ? latestAnswer : null;

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setFailed(false);
    setMessage("");
    try { await work(); } catch (error) {
      setFailed(true);
      setMessage(error instanceof Error && errors[error.message] ?
        errors[error.message] : "요청을 처리하지 못했습니다. 입력을 확인하고 다시 시도하세요.");
    } finally { setBusy(false); }
  }

  function submitCredentials(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const password = values.get("password");
    if (signingUp && password !== values.get("repeat_password")) {
      setFailed(true);
      setMessage("비밀번호 확인이 일치하지 않습니다.");
      return;
    }
    void run(async () => {
      const session = await call<{ access_token: string | null }>(signingUp ? "/signup" : "/session", "", post({
        email: String(values.get("email") ?? "").trim(), password,
      }));
      form.reset();
      setSigningUp(false);
      if (session.access_token) {
        setToken(session.access_token);
      } else {
        setMessage("가입 요청을 접수했습니다. 이메일 인증이 필요한 경우 받은편지함에서 확인한 뒤 로그인하세요.");
      }
    });
  }

  function resetProfile() {
    setAttachments([]);
    setAttachmentNotice("");
    setAttachmentDrafts([]);
    setAttachmentTurns([]);
    setReviewWeights(defaultReviewWeights);
    setDraft(null); setRows([]); setFile(null); setSnapshot(null); setCredits(null); setCreditGoal(null); setAudit(null); setPredictions({});
    setCertificates({});
    setRetakes({}); setAreas({});
    setAcademicRoute(""); setCourseFacts({}); setOtherMajor(""); setTransferYear("");
    setCalculus(""); setMathWaiver(""); setBusinessCross([]);
    setPortalRows([]); setPortalKind("synthetic");
    setPrintout(null); setPortalHistory(null); setIncludeInProgress(true); setIncludeTrace(false);
    setQuestion(""); setChatTurns([]);
    setStoredPreferences(null);
    setPreferencesError(false);
    setTimetableLink(null);
    setSavedFreshman(null);
  }

  function createProfile(input: Setup) {
    void run(async () => {
      const created = await call<Profile>("/student/profiles", token, post(input));
      setProfiles([created]);
      setProfile(created.id);
      setStoredPreferences({ ...input, revision: created.updated_at });
      if (input.major_type === "single") setAcademicRoute("regular_single");
      window.location.hash = "study-records";
      setMessage("프로필을 만들었습니다. 학사자료를 등록할 수 있습니다.");
    });
  }

  function selectFile(candidate: File | undefined) {
    setMessage("");
    setFailed(false);
    if (!candidate) { setFile(null); return; }
    if (candidate.size > 10 * 1024 * 1024 || !mime[candidate.name.split(".").pop()?.toLowerCase() ?? ""]) {
      setFailed(true);
      setMessage("CSV, PDF, XLSX, PNG, JPEG 파일을 10MB 이하로 선택하세요.");
      setFile(null);
      return;
    }
    setFile(candidate);
  }

  function saveChatPlan(draft: SaveDraft) {
    if (!window.confirm("이 미리보기를 현재 학사 프로필에 저장할까요?")) return;
    const { kind, ...selection } = draft;
    const resource = kind === "mileage" ? "mileage-strategy" : kind === "roadmap" ? "roadmaps" : "timetables";
    void run(async () => {
      await call(`/student/profiles/${profile}/${resource}`, token, post({
        ...selection, confirmation: true, ...(kind === "roadmap" ? { request_id: crypto.randomUUID() } : {}),
      }));
      setSavedPlanVersion((value) => value + 1);
      setMessage("미리보기를 저장했습니다.");
    });
  }

  function openAssistant(prompt: string) {
    setQuestion(prompt);
    window.location.hash = "study-assistant";
  }

  function addAttachments(files: File[]) {
    if (busy || !files.length) return;
    const next = [...attachments, ...files];
    if (next.length > 4 || next.reduce((sum, item) => sum + item.size, 0) > 20 * 1024 * 1024 ||
      next.some((item) => !item.size || item.size > 10 * 1024 * 1024 || !mime[item.name.split(".").pop()?.toLowerCase() ?? ""])) {
      setAttachmentNotice("지원 파일을 최대 4개, 개별 10 MiB, 합계 20 MiB까지 첨부할 수 있습니다.");
      return;
    }
    setAttachments(next);
    setAttachmentNotice("");
  }

  async function upload(candidate = file, forceStorage = false) {
    if (!candidate) return;
    const type = mime[candidate.name.split(".").pop()?.toLowerCase() ?? ""];
    if (!type) { setMessage("지원 형식은 CSV, PDF, XLSX, PNG, JPEG입니다."); return; }
    const result = directUpload || forceStorage
      ? await uploadToStorage(candidate, type)
      : await call<Draft>(`/imports?profile_id=${profile}`, token,
          { method: "POST", headers: { "Content-Type": type }, body: candidate });
    if (!result) return;
    showImportDraft(result);
    setImportRevision((value) => value + 1);
    if (result.preview?.portal_term_totals?.length) {
      setPortalHistory({ draftId: result.id, rows: result.preview.portal_term_totals });
    }
    if (result.preview?.portal_audit_rows?.length) {
      setPrintout({ draftId: result.id, rows: result.preview.portal_audit_rows });
      setAudit(null);
    }
    if (!forceStorage) setFile(null);
    setMessage(result.status === "confirmed" ? "이미 확정한 파일입니다." : "검토할 행을 확인하세요.");
    return result;
  }

  function showImportDraft(result: Draft) {
    setDraft(result);
    setRows(result.preview?.records ?? []);
    setCertificates(result.preview?.certificates ?? {});
  }

  async function uploadToStorage(selected: File, type: string) {
    const controller = new AbortController();
    transferring.current = controller;
    setCanCancelUpload(true);
    let cleanup: (() => Promise<Response>) | undefined;
    try {
      const target = await call<UploadTarget>(`/imports/upload-target?profile_id=${profile}`, token,
        { signal: controller.signal });
      const endpoint = `${target.origin}/storage/v1/object/${target.bucket}`;
      const headers = { apikey: target.publishable_key, Authorization: `Bearer ${token}` };
      cleanup = () => fetch(endpoint, {
        ...post({ prefixes: [target.path] }), method: "DELETE", redirect: "error",
        headers: { ...headers, "Content-Type": "application/json" },
      });
      const uploaded = await fetch(`${endpoint}/${target.path}`, {
        method: "POST", body: selected, signal: controller.signal, redirect: "error",
        headers: { ...headers, "Content-Type": type, "x-upsert": "false" },
      });
      if (!uploaded.ok) {
        if (uploaded.status === 401 || uploaded.status === 403) throw new Error("authentication_required");
        if (uploaded.status === 413) throw new Error("file_too_large");
        throw new Error("storage_upload_failed");
      }
      controller.signal.throwIfAborted();
      return await call<Draft>(`/imports/staged?profile_id=${profile}`, token, {
        ...post({ object_id: target.object_id }), signal: controller.signal,
      });
    } catch (error) {
      if (!controller.signal.aborted) throw error;
      setMessage("업로드 작업을 취소했습니다. 이미 생성된 검토본은 등록 이력에서 삭제할 수 있습니다.");
      return null;
    } finally {
      transferring.current = null;
      setCanCancelUpload(false);
      await cleanup?.().catch(() => undefined);
    }
  }

  function edit(index: number, change: Partial<RecordRow>) {
    setRows((items) => items.map((row, position) => position === index ? { ...row, ...change } : row));
  }

  function invalidateAcademicResults() {
    setSnapshot(null);
    setCredits(null);
    setCreditGoal(null);
    setAudit(null);
    setRecordRevision((value) => value + 1);
    setImportRevision((value) => value + 1);
    setSavedPlanVersion((value) => value + 1);
    setTimetableLink(null);
  }

  function removeImport(id: string) {
    if (!window.confirm("이 업로드와 연결된 기록을 삭제할까요?")) return;
    void run(async () => {
      await call(`/imports/${id}`, token, { method: "DELETE" });
      setAttachmentDrafts((items) => items.filter(({ data }) => data.id !== id));
      if (printout?.draftId === id) setPrintout(null);
      if (portalHistory?.draftId === id) setPortalHistory(null);
      if (draft?.id === id) { setDraft(null); setRows([]); setCertificates({}); }
      invalidateAcademicResults();
      setMessage("삭제했습니다.");
    });
  }

  async function diagnose(useExisting = false) {
    const data = useExisting && snapshot && !includeTrace ? snapshot :
      await call<Snapshot>(`/student/snapshot?profile_id=${profile}&include_course_names=${includeTrace}`, token);
    setSnapshot(data);
    const scenarios = data.courses.map((course) => ({ ...course, ...retakes[course.id], ...courseFacts[course.id],
      predicted_grade: predictions[course.id] || null, area: areas[course.id] || null }));
    const attempts = scenarios.map((course) => {
      const attempt: Course = { ...course };
      delete attempt.category;
      delete attempt.course_name;
      delete attempt.level;
      delete attempt.area;
      delete attempt.institution;
      delete attempt.major_overlap;
      return attempt;
    });
    const [creditResult, auditResult] = await Promise.all([
      call<Credits>("/credits/calculate", token, post({ cohort: data.cohort, attempts })),
      call<Audit>("/graduation/audit", token, post({
        cohort: data.cohort, major_type: academicRoute ? routes[academicRoute][1] : "other", courses: scenarios,
        scope: academicRoute ? "yonsei_seoul_economics_general" : null, academic_route: academicRoute || null,
        include_in_progress: includeInProgress,
        include_trace: includeTrace,
        portal_summary: academicRoute ? printout?.rows ?? null : null,
        recognition: { other_major: otherMajor || null, transfer_year: transferYear ? Number(transferYear) : null,
          approved_calculus: calculus || null, approved_math_waiver: mathWaiver.trim().toUpperCase() || null,
          designated_business_cross: businessCross.length ? businessCross : null },
        portal_reference: academicRoute && portalRows.length ? { kind: portalKind,
          rows: portalRows.map((row) => ({ ...row, value: row.value === "" ? null : row.value })) } : null,
      })),
    ]);
    setCredits(creditResult);
    setAudit(auditResult);
  }

  async function diagnoseProfile() {
    setAudit(null);
    const params = new URLSearchParams({ include_in_progress: String(includeInProgress) });
    if (academicRoute) params.set("route", academicRoute);
    const { audit: result, cohort, academic_route, record_count, records_updated_at, incomplete_student_records } = await call<AuditBasis & { audit: Audit }>(
      `/student/profiles/${profile}/roadmaps/current?${params}`, token, { signal: AbortSignal.timeout(12_000) });
    setAudit({ ...result, basis: { cohort, academic_route, record_count, records_updated_at, incomplete_student_records } });
  }

  const recognition = { other_major: otherMajor || null, transfer_year: transferYear ? Number(transferYear) : null,
    approved_calculus: calculus || null, approved_math_waiver: mathWaiver.trim().toUpperCase() || null,
    designated_business_cross: businessCross.length ? businessCross : null };

  return <main data-study-session={token ? "active" : undefined} className="app-container study-shell grid gap-4 py-5 text-slate-900">
    <header className="study-topbar flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-xl font-bold tracking-tight">Yonsei AI Planner</h1>
      {token && <div className="flex flex-wrap items-center gap-2">
        {profile && <nav aria-label="워크스페이스 도구" className="flex flex-wrap gap-3 text-sm">
          <a href="#study-records">학사자료 관리</a>
          <a href="#study-saved">저장한 계획</a>
          <a href="#study-settings">설정</a>
          {view !== "assistant" && <a href="#study-assistant">대화로 돌아가기</a>}
        </nav>}
        <details className="study-account"><summary>계정</summary>
        <label className="inline-flex items-center gap-2 text-sm">학사 프로필 <select className={fieldClass} value={profile} disabled={busy}
          onChange={(event) => { setProfile(event.target.value); resetProfile(); }}>
          {!profiles?.length && <option value="">{profiles === null ? "확인 중" : "등록 프로필 없음"}</option>}
          {profiles?.map((item) => <option key={item.id} value={item.id}>{item.admission_year}학번</option>)}</select></label>
        <button className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm" disabled={busy}
          onClick={() => void run(async () => {
            await call("/session", token, { method: "DELETE" });
            setToken(""); setProfiles(null); setProfile(""); resetProfile();
          })}>로그아웃</button>
        </details>
      </div>}
    </header>
    {message && <p role={failed ? "alert" : "status"} className={`rounded-lg p-3 ${failed ? "bg-rose-50 text-rose-900" : "bg-blue-50 text-blue-900"}`}>{message}</p>}
    {restoring && <p role="status">로그인 상태를 확인하는 중입니다.</p>}
    {!token ? <div className="study-auth">
      <aside className="study-auth-intro">
        <h2 className="text-3xl font-bold leading-tight md:text-5xl">나의 학업을<br />설계하다.</h2>
        <p className="max-w-sm text-sm leading-relaxed text-blue-50">확정한 학사 기록으로 학점을 계산하고, 공식 개설과목과 졸업요건을 수강계획에 반영하세요.</p>
        <Link href="/catalogue" className="justify-self-start text-sm underline">공개 강의 탐색</Link>
      </aside>
      {recoveringPassword ? <PasswordRecovery onBack={() => setRecoveringPassword(false)} /> :
      <form className={cardClass} method="post" onSubmit={submitCredentials} aria-busy={!ready || restoring || busy}>
      <h2 className="text-xl font-bold">{signingUp ? "프로젝트 계정 회원가입" : "프로젝트 계정 로그인"}</h2>
      <label className="grid gap-1">이메일<input className={fieldClass} type="email" name="email" autoComplete="username" maxLength={256} disabled={!ready || restoring} required /></label>
      <label className="grid gap-1">비밀번호<input key={Number(signingUp)} className={fieldClass} type="password" name="password"
        autoComplete={signingUp ? "new-password" : "current-password"} minLength={signingUp ? 8 : undefined}
        maxLength={1024} aria-describedby={signingUp ? "signup-password-hint" : undefined} disabled={!ready || restoring} required /></label>
      {signingUp && <>
        <p id="signup-password-hint" className="text-sm text-slate-600">프로젝트에서 사용할 8자 이상의 비밀번호를 정하세요.</p>
        <label className="grid gap-1">비밀번호 확인<input className={fieldClass} type="password" name="repeat_password"
          autoComplete="new-password" maxLength={1024} required /></label>
      </>}
      <button className={buttonClass} disabled={!ready || restoring || busy}>{signingUp ? (busy ? "가입 중" : "계정 만들기") : (busy ? "로그인 중" : "로그인")}</button>
      <div className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
        <span>{signingUp ? "이미 프로젝트 계정이 있나요?" : "프로젝트 계정이 없나요?"}</span>
        <button type="button" className="font-semibold text-blue-900 underline" disabled={!ready || restoring || busy} onClick={() => {
          setSigningUp((value) => !value);
          setMessage("");
          setFailed(false);
        }}>{signingUp ? "로그인으로 돌아가기" : "회원가입"}</button>
      </div>
      {!signingUp && passwordRecovery && <button type="button" className="justify-self-start text-sm text-blue-900 underline"
        disabled={!ready || restoring || busy} onClick={() => { setMessage(""); setRecoveringPassword(true); }}>비밀번호 재설정</button>}
    </form>}</div> : <>
      {profileError && <div role="alert" className="domain-panel text-rose-800">프로필을 불러오지 못했습니다.
        <button className="ml-2 underline" onClick={() => setProfileReload((value) => value + 1)}>다시 불러오기</button></div>}
      {!profiles && !profileError && <p role="status">학사 프로필을 불러오는 중입니다.</p>}
      {profiles?.length === 0 && <section className="grid gap-3" aria-label="학사 프로필 시작하기">
        <p className="text-sm text-slate-600">학사 프로필을 만든 다음 학사자료를 등록하거나 AI 학사 상담을 시작할 수 있습니다.</p>
        <ProfileSetup busy={busy} onSave={createProfile} />
      </section>}
      <div className="grid min-w-0 gap-4">
      <div className={chatVisible && profile ? "workspace-content workspace-ai" : "workspace-content"}>
      {profile && <>
        <WorkArea name="assistant" view={view} alongside={utility}>
        <form className="domain-panel ai-conversation" aria-label="학사 도우미"
          onDragOver={(event) => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); }}
          onDrop={(event) => { event.preventDefault(); addAttachments(Array.from(event.dataTransfer.files)); }}
          onPaste={(event) => {
            const images = Array.from(event.clipboardData.files).filter((item) => /^image\/(png|jpeg)$/.test(item.type));
            if (images.length) { event.preventDefault(); addAttachments(images); }
          }} onSubmit={(event) => {
          event.preventDefault();
          if ((!question.trim() && !attachments.length) || sendingChat.current) return;
          sendingChat.current = true;
          const controller = new AbortController();
          chatRequest.current = controller;
          void run(async () => {
            setChatPending(true);
            try {
              const prompt = question.trim();
              const submitted = [];
              if (attachments.length) {
                const summaries: string[] = [];
                for (const item of attachments) {
                  if (controller.signal.aborted) return;
                  setAttachmentNotice(`분석 중 · ${item.name}`);
                  const result = await upload(item, true);
                  if (!result) return;
                  submitted.push({ name: item.name, data: result });
                  setAttachmentDrafts((items) => [...items.filter(({ data }) => data.id !== result.id), { name: item.name, data: result }]);
                  setAttachments((items) => items.filter((file) => file !== item));
                  summaries.push(`${item.name} · 수강 기록 ${result.preview?.records.length ?? 0}개`);
                }
                setAttachmentNotice(summaries.join(" / ") + " · GPA, 졸업요건 또는 자료 대조를 질문할 수 있습니다.");
                if (!prompt) return;
              }
              const references = submitted.length ? submitted : attachmentDrafts;
              const usesAttachment = submitted.length > 0 ||
                (references.length > 0 && /첨부|B0[12]|이 자료|이 파일|방금|대조|비교|GPA|평점|졸업.{0,5}진단/i.test(prompt));
              if (usesAttachment && selectedProfile) {
                const records = references.filter(({ data }) => data.preview?.records.length);
                const printouts = references.filter(({ data }) => data.preview?.portal_audit_rows?.length);
                const results: string[] = [];
                let temporaryAudit: Audit | undefined;
                const creditsRequested = /GPA|평점|학점.{0,6}계산/i.test(prompt);
                const auditRequested = /졸업|요건|대조|비교/i.test(prompt);
                const compareRequested = /대조|비교/i.test(prompt);
                if (records.length > 1 || printouts.length > 1) {
                  results.push("수강내역과 학점취득현황을 유형별로 한 파일씩 대조할 수 있습니다.");
                } else {
                  const preview = records[0]?.data.preview;
                  const summary = printouts[0]?.data.preview?.portal_audit_rows;
                  if (preview && creditsRequested) {
                    const attempts = preview.records.map((row, index) => ({
                      id: String(index + 1), term: row.term, course_code: row.course_code, credits: row.credits,
                      grade: row.grade, status: row.status, attempt_no: row.attempt_no,
                      retake: row.retake_mode, previous_grade_finalized: row.previous_grade_finalized,
                    }));
                    const calculated = await call<Credits>("/credits/calculate", token, {
                      ...post({ cohort: selectedProfile.admission_year, attempts }), signal: controller.signal,
                    });
                    results.push(`이 파일만으로 계산한 잠정 GPA ${calculated.gpa ?? "산입 없음"} · 취득 ${calculated.earned}학점`);
                    if (calculated.warnings.length) results.push("산입 규칙 검토 필요");
                  }
                  if (auditRequested) {
                    if (preview && (!compareRequested || summary) && academicRoute) {
                      const courses = preview.records.map((row, index) => ({
                        id: String(index + 1), term: row.term, course_code: row.course_code, credits: row.credits,
                        status: row.status, grade: row.grade, category: row.category, attempt_no: row.attempt_no,
                        retake: row.retake_mode, previous_grade_finalized: row.previous_grade_finalized,
                      }));
                      temporaryAudit = await call<Audit>("/graduation/audit", token, {
                        ...post({ cohort: selectedProfile.admission_year, courses,
                          major_type: routes[academicRoute][1], academic_route: academicRoute,
                          scope: "yonsei_seoul_economics_general", portal_summary: summary ?? null }),
                        signal: controller.signal,
                      });
                    } else {
                      results.push("진단에는 수강내역과 적용 졸업 유형이 필요합니다. 대조하려면 학점취득현황도 첨부해 주세요.");
                    }
                  }
                }
                if (/로드맵/i.test(prompt)) results.push("첨부 자료만 사용하는 로드맵 생성은 지원되지 않습니다. 확정된 학사 기록으로 별도 요청할 수 있습니다.");
                if (!results.length && !temporaryAudit) results.push("첨부에서 확인할 항목을 선택해 주세요. GPA에는 과목별 성적이 필요합니다.");
                setAttachmentTurns((turns) => [...turns.slice(-19), { question: prompt, summary: results.join(" "), audit: temporaryAudit }]);
                setQuestion("");
                return;
              }
              const current = chatSession;
              const reuse = current?.profile === profile && current.token === token;
              const session = reuse ? current : await call<{ id: string }>(
                "/agent/sessions", token, { ...post({ profile_id: profile }), signal: controller.signal });
              setChatSession({ id: session.id, profile, token });
              const consent = assistantMode === "HYBRID_OPENAI" && externalAI;
              const comparePortal = /B0[12]|포[탈털].*(비교|대조)/i.test(question);
              const answer = await call<ChatResult>("/agent/chat", token, {
                ...post({ message: question, profile_id: profile, session_id: session.id, external_ai: consent,
                  request_id: crypto.randomUUID(),
                  ...(comparePortal ? { portal_summary: printout?.rows ?? [],
                    portal_history: portalHistory?.rows ?? [] } : {}),
                }),
                signal: controller.signal,
              });
              setChatTurns((turns) => [...(reuse ? turns.slice(-19) : []), { question, answer }]);
              setQuestion("");
            } catch (error) {
              if (attachments.length) setAttachmentNotice("분석이 중단됐습니다. 남은 첨부를 다시 제출할 수 있습니다.");
              if (!controller.signal.aborted) throw error;
              setMessage("상담 요청을 취소했습니다.");
            } finally {
              chatRequest.current = null;
              setChatPending(false);
              sendingChat.current = false;
            }
          });
        }}>
          <h2 className="text-2xl font-bold tracking-tight">오늘은 어떤 학업을 설계할까요?</h2>
          <div className="flex flex-wrap items-center gap-2">
            {chatPending && <><span role="status" className="text-sm text-slate-600">상담 요청 처리 중</span>
              <button type="button" className="text-sm underline" onClick={() => {
                chatRequest.current?.abort(); transferring.current?.abort();
              }}>
                상담 취소
              </button></>}
          </div>
          {assistantMode === "HYBRID_OPENAI" && <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" checked={externalAI} disabled={busy} onChange={(event) => setExternalAI(event.target.checked)} />
            필요할 때 OpenAI로 요청 유형과 익명화된 조건 신호를 보내는 데 동의합니다.
          </label>}
          {attachmentNotice && <p role="status">{attachmentNotice} <a href="#study-records" className="underline">검토 열기</a></p>}
          {attachmentDrafts.length > 0 && <ul className="chat-files" aria-label="첨부 검토본">
            {attachmentDrafts.map(({ name, data }) => <li key={data.id}>
              <a href="#study-records" className="underline" onClick={() => showImportDraft(data)}>{name} 검토</a>
            </li>)}
          </ul>}
          {attachmentDrafts.length > 0 && <label className="text-sm">첨부 졸업 진단 유형 <select className={fieldClass}
            value={academicRoute} disabled={busy} onChange={(event) => setAcademicRoute(event.target.value as keyof typeof routes | "")}>
            <option value="">적용 유형 선택</option>
            {Object.entries(routes).map(([id, [label]]) => <option key={id} value={id}>{label}</option>)}
          </select></label>}
          {attachmentTurns.length > 0 && <section className="ai-thread grid gap-3" aria-label="첨부 기반 상담" aria-live="polite">
            {attachmentTurns.map((turn, index) => <article key={index} className="grid gap-2 text-sm">
              <p className="ai-user-message">{turn.question}</p>
              <strong>첨부 자료 기준 잠정 결과</strong>
              {turn.summary && <p>{turn.summary}</p>}
              {turn.audit?.assessment && <details open><summary>졸업요건 진단</summary><ul><Requirements rule={turn.audit.assessment} /></ul></details>}
              {turn.audit?.printout_comparison && <details open><summary>학점취득현황 대조</summary>
                <ul>{turn.audit.printout_comparison.rows.map((row, i) => <li key={i}>
                  {areaLabels[row.area] ?? row.area} · {Object.entries(row.fields).map(([key, field]) =>
                    `${printoutFields[key] ?? key} ${printoutStates[field.state] ?? field.state}`).join(" · ")}
                </li>)}</ul>
              </details>}
            </article>)}
            <button type="button" className="justify-self-start underline" disabled={busy}
              onClick={() => { setAttachmentTurns([]); setAttachmentDrafts([]); setAttachmentNotice(""); }}>첨부 상담 지우기</button>
          </section>}
          <div className="ai-composer">
            {!!attachments.length && <ul className="chat-files">{attachments.map((item, index) => <li key={index}>
              <AttachmentThumbnail file={item} />{item.name} <button type="button" disabled={busy} aria-label={`${item.name} 첨부 제거`}
                onClick={() => setAttachments((items) => items.filter((_, position) => position !== index))}>제거</button>
            </li>)}</ul>}
            <label className="chat-attach">+
              <input type="file" aria-label="학사자료 첨부" multiple accept=".pdf,.png,.jpg,.jpeg,.csv,.xlsx"
                disabled={busy} onChange={(event) => {
                  addAttachments(Array.from(event.target.files ?? [])); event.target.value = "";
                }} />
            </label>
            <label className="grid gap-1 text-sm font-semibold">질문
              <input className={fieldClass} value={question} maxLength={1000} placeholder="내 확정 학점과 GPA 알려줘"
                onChange={(event) => setQuestion(event.target.value)} disabled={busy} required={!attachments.length} />
            </label>
            <button className={buttonClass} disabled={busy || (!question.trim() && !attachments.length)}>
              {attachments.length ? "첨부 분석" : "질문하기"}
            </button>
          </div>
          <div aria-label="추천 프롬프트" className="flex flex-wrap gap-2">
            {[["졸업 로드맵", "졸업 로드맵 만들어 줘"], ["시간표", "다음 학기 시간표 짜 줘"],
              ["마일리지 배분", "마일리지 배분해 줘"], ["강의 추천", "학점 잘 주는 강의 추천해 줘"]].map(([title, prompt]) =>
              <button className="rounded-lg border border-slate-300 px-3 py-2 text-sm text-blue-900" type="button"
                key={title} disabled={busy} onClick={() => setQuestion(prompt)}>{title}</button>)}
          </div>
          {!!visibleChatTurns.length && <div className="ai-thread grid gap-4" aria-live="polite">
            {visibleChatTurns.map((turn, index) => <article key={index} className="grid gap-2">
              <p className="ai-user-message">{turn.question}</p>
              {turn.answer === roadmapResult
                ? <div className="grid gap-1 text-sm">
                    {turn.answer.answer && <p>{turn.answer.answer}</p>}
                    <a className="font-semibold text-blue-900 underline" href="#study-plan-result">로드맵 결과 확인</a>
                  </div>
                : <AcademicChatReply answer={turn.answer} onSave={saveChatPlan} busy={busy} />}
            </article>)}
            <button type="button" className="justify-self-start text-sm underline" disabled={busy}
              onClick={() => void run(async () => {
                const current = chatSession;
                if (current && current.profile === profile && current.token === token) {
                  await call<{ deleted: boolean }>(`/agent/sessions/${current.id}`, token, { method: "DELETE" });
                }
                setChatSession(null);
                setExternalAI(false);
                setChatTurns([]);
              })}>새 대화</button>
          </div>}
        </form>
          {view === "assistant" && roadmapResult && <details id="study-plan-result" open className="domain-panel grid gap-3">
            <summary className="font-semibold">졸업 로드맵 결과</summary>
            <div className="mt-3">
              <AcademicChatReply answer={roadmapResult} onSave={saveChatPlan} busy={busy} />
            </div>
          </details>}
        </WorkArea>
        <WorkArea name="overview" view={view} alongside={chatVisible}>
          {selectedProfile && (view === "overview" || chatVisible) &&
            <Overview key={profile} profile={selectedProfile} token={token} term={selectedTerm} compact={chatVisible}
              revision={recordRevision} planRevision={savedPlanVersion} targetTerm={defaults.target_term} />}
        </WorkArea>
        <WorkArea name="records" view={view}>
        <section className={cardClass} aria-label="학사자료 업로드">
          <h2 className="text-xl font-semibold">학사자료 업로드</h2>
          <p className="text-sm text-slate-700">학점취득현황에서 졸업요건을 확인합니다. 전체 이수내역에서 수강과목과 성적을 확인합니다.</p>
          <div className="grid gap-2 rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-4"
            onDragOver={(event) => event.preventDefault()} onDrop={(event) => {
              event.preventDefault();
              if (!busy) selectFile(event.dataTransfer.files[0]);
            }}>
            <label className="grid gap-2">파일 <input key={draft?.id ?? "upload"} className={fieldClass} type="file" accept=".csv,.pdf,.xlsx,.png,.jpg,.jpeg"
              disabled={busy} onChange={(event) => selectFile(event.target.files?.[0])} /></label>
            <p className="text-sm text-slate-600">파일을 끌어 놓거나 선택하세요. CSV, PDF, XLSX, PNG, JPEG · 최대 10MB</p>
            {file && <p className="text-sm font-medium">선택한 형식 {file.name.split(".").pop()?.toUpperCase()} · {Math.ceil(file.size / 1024)} KB</p>}
          </div>
          <p className="text-sm text-slate-600">원본 파일은 분석용으로만 사용합니다. 미확정 검토는 24시간 이내에 확정할 수 있습니다.</p>
          <button className={buttonClass} disabled={!file || busy} onClick={() => void run(async () => { await upload(); })}>{busy ? "처리 중" : "검토본 만들기"}</button>
          {canCancelUpload && <button className={buttonClass} onClick={() => transferring.current?.abort()}>업로드 작업 취소</button>}
        </section>
        {draft && <section className={cardClass} aria-label="추출 검토">
          <h2 className="text-xl font-semibold">추출 결과 검토</h2>
          {draft.preview && <>
            <p>{draft.preview.confidence === "structured" ? "구조화 파싱 완료" : "직접 입력 또는 검토 필요"}</p>
            {draft.preview.issues.map((issue, index) => <p key={index}>{issue.source_row || "문서"} · {issue.code}</p>)}
            {!!draft.preview.portal_term_totals?.length && <div>
              <h3 className="font-medium">포탈 원본의 학기별 집계</h3>
              <ul>{draft.preview.portal_term_totals.map((item, index) => <li key={index}>
                {item.term} · 취득 {item.earned ?? "미확인"} · GPA {item.gpa ?? "미확인"}
              </li>)}</ul>
            </div>}
            {!!draft.preview.portal_audit_rows?.length && <div>
              <h3 className="font-medium">포탈 원본의 학점취득현황</h3>
              <ul>{draft.preview.portal_audit_rows.map((item, index) => <li key={index}>
                {areaLabels[item.area] ?? item.area} · 이수 {summaryValue(item, "confirmed")} / 기준 {summaryValue(item, "required")}
                {" · "}수강 {summaryValue(item, "in_progress")} · 잔여 {summaryValue(item, "remaining")}
                {item.required_condition != null && ` · 적용 ${item.required_condition ? "예" : "아니오"}`}
                {item.confirmed_condition != null && ` · 충족 ${item.confirmed_condition ? "예" : "아니오"}`}
                {item.parse_status === "review_required" && " · 원본 확인 필요"}
              </li>)}</ul>
            </div>}
            {rows.map((row, index) => <fieldset key={index} className="grid gap-2 rounded border border-slate-200 p-3 sm:grid-cols-3">
              <legend>기록 {index + 1}</legend>
              {(["term", "course_code", "course_name", "credits", "grade", "category"] as const).map((key) => <label key={key} className="grid text-sm">
                {{ term: "학기 (2026-2)", course_code: "학정번호", course_name: "과목명", credits: "학점", grade: "성적", category: "이수구분" }[key]}
                <input className={fieldClass} value={row[key] ?? ""} onChange={(event) => edit(index, { [key]: event.target.value })} />
              </label>)}
              <label className="grid text-sm">상태<select className={fieldClass} value={row.status} onChange={(event) => edit(index, { status: event.target.value })}>
                {states.map((state) => <option key={state}>{state}</option>)}</select></label>
              <label className="grid text-sm">수강 회차<input className={fieldClass} type="number" min="1" value={row.attempt_no ?? ""}
                onChange={(event) => {
                  const attempt = event.target.valueAsNumber || null;
                  edit(index, attempt && attempt > 1 ? { attempt_no: attempt } :
                    { attempt_no: attempt, retake_mode: null, previous_grade_finalized: null });
                }} /></label>
              {(row.attempt_no ?? 0) > 1 && <label className="grid text-sm">재수강 유형
                <select className={fieldClass} value={row.retake_mode ?? ""} onChange={(event) => {
                  const mode = event.target.value as "" | "counted" | "exception";
                  edit(index, mode ? { retake_mode: mode } : { retake_mode: null, previous_grade_finalized: null });
                }}><option value="">미확인</option><option value="counted">횟수 산입</option>
                  <option value="exception">횟수 제외</option></select>
              </label>}
              {row.retake_mode && /-[34]$/.test(row.term) && <label className="grid text-sm">이전 성적 확정
                <select className={fieldClass} value={String(row.previous_grade_finalized ?? "")} onChange={(event) => {
                  const value = event.target.value;
                  edit(index, { previous_grade_finalized: value ? value === "true" : null });
                }}><option value="">미확인</option><option value="true">확정</option><option value="false">미확정</option></select>
              </label>}
              <button className="text-left text-rose-800" onClick={() => setRows((items) => items.filter((_, position) => position !== index))}>행 제거</button>
            </fieldset>)}
            <button className={buttonClass} disabled={busy} onClick={() => setRows((items) => [...items, { ...emptyRow }])}>기록 행 추가</button>
            {(["rc", "english"] as const).map((key) => <label key={key} className="grid text-sm">
              {key === "rc" ? "RC 이수" : "영어 인증"} 기록
              <select className={fieldClass} value={String(certificates[key] ?? "")} onChange={(event) => {
                const value = event.target.value;
                setCertificates((previous) => {
                  const next = { ...previous };
                  if (value) next[key] = value === "true";
                  else delete next[key];
                  return next;
                });
              }}>
                <option value="">미확인</option><option value="true">충족 기록</option><option value="false">미충족 기록</option>
              </select>
            </label>)}
            <button className={buttonClass} disabled={!rows.length || busy} onClick={() => void run(async () => {
              await call(`/imports/${draft.id}/confirm`, token, post({ records: rows, certificates }));
              setAttachmentDrafts((items) => items.filter(({ data }) => data.id !== draft.id));
              setDraft({ ...draft, status: "confirmed", preview: null }); setRows([]);
              invalidateAcademicResults();
              setMessage("학사 기록을 확정했습니다.");
            })}>검토 내용 확정</button>
          </>}
          <button className="justify-self-start rounded border border-rose-700 px-3 py-2 text-rose-800" disabled={busy}
            onClick={() => removeImport(draft.id)}>업로드 기록 삭제</button>
        </section>}
        {(view === "records" || view === "all") && <ImportHistory key={profile} token={token} profile={profile}
          revision={importRevision} current={draft?.id} busy={busy} onRemove={removeImport} />}
        </WorkArea>
        <WorkArea name="credits" view={view}>
        <section className={cardClass} aria-label="학점 계산">
          <h2 className="text-xl font-semibold">학점과 평점</h2>
          <label>서울 경제학부 졸업 유형 <select className={fieldClass} value={academicRoute} onChange={(event) => {
            setAcademicRoute(event.target.value as keyof typeof routes | "");
            setOtherMajor(""); setTransferYear(""); setCalculus(""); setMathWaiver("");
            setBusinessCross([]); setPortalRows([]); setAudit(null);
          }}>
            <option value="">학점만 계산</option>
            {Object.entries(routes).map(([key, [label]]) => <option key={key} value={key}>{label}</option>)}
          </select></label>
          {academicRoute && <details className="rounded border border-slate-200 p-3">
            <summary>편입 및 과목 인정 조건</summary>
            <div className="mt-3 grid gap-3">
              {(routes[academicRoute][1] === "double" || ["minor", "degree_transfer"].includes(academicRoute)) &&
                <label>함께 이수하는 전공 <select className={fieldClass} value={otherMajor} onChange={(event) => {
                  setOtherMajor(event.target.value); setBusinessCross([]);
                }}>
                  <option value="">미확인</option><option value="applied_statistics">응용통계학</option>
                  <option value="business">경영학</option><option value="other">기타</option>
                </select></label>}
              {academicRoute === "general_transfer" && <label>편입 학년 <select className={fieldClass}
                value={transferYear} onChange={(event) => setTransferYear(event.target.value)}>
                <option value="">미확인</option><option value="2">2학년</option><option value="3">3학년</option>
              </select></label>}
              <label>학교에서 승인한 미분적분학 인정 과목 <select className={fieldClass} value={calculus}
                onChange={(event) => setCalculus(event.target.value)}>
                <option value="">해당 없음 또는 미확인</option>
                {calculusOptions.map((code) => <option key={code}>{code}</option>)}
              </select></label>
              {["economics_secondary_double", "expected_graduate_double", "degree_transfer"].includes(academicRoute) &&
                <label>학교에서 승인한 경제수학(1) 면제 과목
                  <input className={fieldClass} value={mathWaiver} maxLength={7}
                    onChange={(event) => setMathWaiver(event.target.value)} /></label>}
              {otherMajor === "business" && <fieldset><legend>경제학·경영학 교차인정 선택</legend>
                {crossBusiness.map((code) => <label className="mr-3" key={code}>
                  <input type="checkbox" checked={businessCross.includes(code)} onChange={(event) =>
                    setBusinessCross(event.target.checked ? [...businessCross, code] : businessCross.filter((item) => item !== code))
                  } /> {code}
                </label>)}
              </fieldset>}
              {snapshot?.courses.filter((course) => crossBusiness.includes(course.course_code) ||
                academicRoute === "minor" || academicRoute === "expected_graduate_double").map((course) =>
                <fieldset className="flex flex-wrap gap-3" key={course.id}>
                  <legend>{course.course_code} · {course.term}</legend>
                  <label>이수 기관 <select className={fieldClass} value={courseFacts[course.id]?.institution ?? ""}
                    onChange={(event) => setCourseFacts({ ...courseFacts, [course.id]: { ...courseFacts[course.id],
                      institution: (event.target.value || undefined) as Course["institution"] } })}>
                    <option value="">미확인</option><option value="yonsei">연세대학교</option>
                    <option value="prior_university">전적대학</option>
                  </select></label>
                  {academicRoute === "minor" && <label>본전공과 중복 <select className={fieldClass}
                    value={String(courseFacts[course.id]?.major_overlap ?? "")}
                    onChange={(event) => setCourseFacts({ ...courseFacts, [course.id]: { ...courseFacts[course.id],
                      major_overlap: event.target.value === "" ? undefined : event.target.value === "true" } })}>
                    <option value="">미확인</option><option value="true">중복</option><option value="false">중복 없음</option>
                  </select></label>}
                </fieldset>)}
            </div>
          </details>}
          <label><input type="checkbox" checked={includeInProgress} onChange={(event) => {
            setIncludeInProgress(event.target.checked); setAudit(null);
          }} /> 수강중 과목을 졸업 예상에 포함</label>
          <label><input type="checkbox" checked={includeTrace} onChange={(event) => {
            setIncludeTrace(event.target.checked); setAudit(null);
          }} /> 과목별 학점 산입 근거 보기</label>
          {printout && <p>업로드한 학점취득현황을 이 프로필의 수강 이력과 비교합니다. 같은 학생의 자료인지 확인하세요.</p>}
          <button className={buttonClass} disabled={busy} onClick={() => void run(() => diagnose())}>확정 기록으로 계산</button>
          {snapshot && snapshot.incomplete_records > 0 && <p>필수값이 빠진 기록 {snapshot.incomplete_records}건은 검토가 필요합니다.</p>}
          {snapshot?.certifications.length ? <p>인증 기록 {snapshot.certifications.length}건 · 공식 검증은 별도입니다.</p> : null}
          {snapshot?.courses.filter((course) => ["registered", "in_progress"].includes(course.status)).map((course) =>
            <label key={course.id}>{course.course_code} 예상 성적 <input className={fieldClass} value={predictions[course.id] ?? ""}
              onChange={(event) => setPredictions({ ...predictions, [course.id]: event.target.value })} /></label>)}
          {snapshot?.courses.filter((course) => (course.attempt_no ?? 0) > 1).map((course) =>
            <fieldset className="flex flex-wrap items-center gap-3 rounded border border-slate-200 p-3" key={course.id}>
              <legend>{course.course_code} · {course.term}</legend>
              <label>재수강 처리 <select className={fieldClass} value={retakes[course.id]?.retake ?? ""} onChange={(event) => {
                const value = event.target.value;
                const retake = value === "counted" || value === "exception" ? value : undefined;
                setRetakes({ ...retakes, [course.id]: { ...retakes[course.id], retake } });
              }}>
                <option value="">미확인</option><option value="counted">횟수 사용</option>
                <option value="exception">F/NP/U 예외 사용</option>
              </select></label>
              {/-(3|4)$/.test(course.term) && <label>
                <input type="checkbox" checked={retakes[course.id]?.previous_grade_finalized ?? false}
                  onChange={(event) => setRetakes({ ...retakes, [course.id]: { ...retakes[course.id],
                    previous_grade_finalized: event.target.checked } })} /> 이전 학기 성적 확정
              </label>}
            </fieldset>)}
          {academicRoute && snapshot?.courses.filter((course) => course.category?.startsWith("교양") ||
            ["대학교양", "대교", "필교", "학필", "학선"].includes(course.category ?? "")).map((course) =>
            <label key={course.id}>{course.course_code} 교양 영역 <input className={fieldClass} maxLength={80}
              value={areas[course.id] ?? ""} onChange={(event) => setAreas({ ...areas, [course.id]: event.target.value })} /></label>)}
          {snapshot && <button className={buttonClass} disabled={busy} onClick={() => void run(() => diagnose(true))}>시나리오 가정 적용</button>}
          {credits && <div className="grid gap-3">
            <dl className="study-metrics" aria-label="학점 계산 결과">
              <div><dt>누적 GPA</dt><dd>{credits.gpa ?? "산입 없음"}</dd></div>
              <div><dt>취득학점</dt><dd>{credits.earned}</dd></div>
              <div><dt>수강 중 학점</dt><dd>{credits.in_progress}</dd></div>
              <div><dt>예상 취득학점</dt><dd>{credits.projected_earned}</dd></div>
              <div><dt>예상 GPA</dt><dd>{credits.projected_gpa ?? "가정 미입력"}</dd></div>
            </dl>
            <p className="text-sm text-slate-600">{credits.policy_version}</p>
            <CreditHistory terms={credits.by_term} courses={snapshot?.courses ?? []} />
            {credits.warnings.length > 0 && <p>검토 필요 · {credits.warnings.join(", ")}</p>}
          </div>}
        </section>
        <form className={cardClass} aria-label="목표 GPA 계산" onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          void run(async () => setCreditGoal(await call<CreditGoalResult>("/credits/goal", token, post({
            profile_id: profile, target_gpa: data.get("target_gpa"), additional_credits: data.get("additional_credits"),
          }))));
        }}>
          <h2 className="text-xl font-bold">목표 GPA 계산</h2>
          <p className="text-sm text-slate-600">확정 기록과 앞으로 평점에 산입될 학점을 기준으로 목표에 필요한 평균을 계산합니다.</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="grid gap-1">목표 누적 GPA<input className={fieldClass} name="target_gpa" type="number"
              min="0" max="4.3" step="0.01" required /></label>
            <label className="grid gap-1">추가 평점 산입 학점<input className={fieldClass} name="additional_credits" type="number"
              min="0.5" max="40" step="0.5" required /></label>
          </div>
          <button className={`${buttonClass} justify-self-start`} disabled={busy}>필요 평균 계산</button>
          {creditGoal && <div role="status" className="rounded-lg bg-slate-50 p-3">
            {creditGoal.status === "UNVERIFIED_RECORDS" ? "확정 기록 중 확인이 필요한 항목이 있습니다." :
              `필요 평균 ${creditGoal.required_average} · ${creditGoal.status === "UNREACHABLE" ? "현재 추가 학점으로는 도달 불가" : "입력 조건 기준 예상"}`}
          </div>}
        </form>
        </WorkArea>
        <WorkArea name="graduation" view={view}>
        <section className={cardClass} aria-label="졸업 진단 준비">
          <h2 className="text-xl font-bold">졸업 요건 진단</h2>
          <p>확정한 학사 기록과 이 프로필에 적용되는 학사 기준으로 진단합니다.</p>
          <label><input type="checkbox" checked={includeInProgress} onChange={(event) => {
            setIncludeInProgress(event.target.checked); setAudit(null);
          }} /> 수강 중 과목을 예상에 포함</label>
          <div className="flex flex-wrap items-center gap-4">
            <button className={buttonClass} disabled={busy} onClick={() => void run(diagnoseProfile)}>확정 기록으로 졸업 진단</button>
            <a className="text-blue-800 underline" href="#study-credits">졸업 유형과 가정 편집</a>
            <a className="text-blue-800 underline" href="#study-records">학사자료 등록</a>
          </div>
        </section>
        {audit && <section className={cardClass} aria-label="졸업 진단">
          <h2 className="text-xl font-semibold">졸업요건 진단</h2>
          {audit.basis ? <p>적용 {audit.basis.cohort}학번 · {audit.basis.academic_route
            ? routes[audit.basis.academic_route][0] : "적용 유형 확인 필요"} · 자료 기준 {audit.basis.records_updated_at
              ? new Intl.DateTimeFormat("ko-KR", { dateStyle: "medium", timeZone: "Asia/Seoul" })
                .format(new Date(audit.basis.records_updated_at)) : "확정 갱신일 미확인"}</p> : <p>학점 계산 및 편집 화면의 입력 기준</p>}
          {audit.basis && audit.basis.incomplete_student_records > 0 && <p role="status">자료 확인 필요 · 불완전한 기록 {audit.basis.incomplete_student_records}건</p>}
          {audit.basis?.record_count === 0 ? <p role="status">진단에 사용할 확정 기록이 없습니다. 학사자료를 먼저 등록하세요.</p> : <>
          <div className="flex flex-wrap gap-4 text-sm font-semibold text-blue-800">
            <a href="#study-roadmap" className="underline">부족 요건으로 로드맵 만들기</a>
            <a href="#study-recommendation" className="underline">현재 조건의 추천 과목 확인</a>
            <button type="button" className="underline" onClick={() => openAssistant("내 졸업까지 남은 요건을 설명해 줘")}>졸업요건 상담</button>
          </div>
          <div role="status" className="audit-result-status">
            <Status tone={audit.status === "met" ? "ok" : "warning"}>{labels[audit.status] ?? "판정 확인 필요"}</Status>
            {audit.rule_version && <span className="text-sm text-slate-600">적용 규칙 {audit.rule_version}</span>}
          </div>
          {!audit.assessment && <p>이 학번과 졸업 유형에 적용할 근거가 확인되면 졸업요건을 판정할 수 있습니다.</p>}
          {audit.rule_version?.startsWith("a13-") && <a className="justify-self-start text-blue-800 underline"
            href="https://bce.yonsei.ac.kr/economics/community/under_notice.do?articleNo=444578&amp;mode=view">경제학부 공식 졸업요건 게시물</a>}
          {audit.confirmed_status && <p>확정 {labels[audit.confirmed_status]} · 예상 {labels[audit.projected_status ?? "unknown"]}</p>}
          {audit.credit_trace && <details>
            <summary>과목별 학점 산입 근거</summary>
            <ul>{audit.credit_trace.map((item) => <li key={item.id} className="py-2">
              <p>{item.course_code} {item.course_name} · {item.term} · 취득 {item.earned}학점</p>
              <p>{item.original_category ?? "종별 미확인"} / 적용 {item.normalized_category ?? "종별 미확인"} · {item.decision}</p>
              {item.category_source && <p>종별 근거 {item.category_source}</p>}
              {item.recognitions.map((entry, index) => <p key={index}>
                {recognitionLabels[entry.kind] ?? entry.kind} · {ruleEvidence[entry.status] ?? entry.status}
              </p>)}
              <ul className="pl-4">{item.rules.map((rule) => <li key={rule.id}>
                {rule.label}{rule.area && ` (${rule.area})`} · 확정 {rule.confirmed} / 예상 {rule.projected}
                {rule.unit === "courses" ? "과목" : "학점"} · {ruleEvidence[rule.evidence_status]} · {rule.source_locator}
              </li>)}</ul>
              {!item.rules.length && <p>해당 진단에 산입된 요건 없음</p>}
            </li>)}</ul>
          </details>}
          {audit.printout_comparison && <section aria-label="업로드한 포탈 자료 대조">
            <h3 className="font-semibold">학점취득현황 자동 비교</h3>
            <ul>{audit.printout_comparison.rows.map((row) => <li className="py-1" key={`${row.page}-${row.table}-${row.source_row}`}>
              {areaLabels[row.area] ?? row.area} · {row.page}쪽 {row.source_row}행
              <ul className="pl-4">{Object.entries(row.fields).map(([key, item]) => <li key={key}>
                {printoutFields[key] ?? key} · {printoutStates[item.state]} · 포탈 {item.portal ?? "—"} / 계산 {item.engine ?? "—"}
                {item.delta !== null && ` · 차이 ${item.delta}`}
                {item.reason && printoutReasons[item.reason] && ` · ${printoutReasons[item.reason]}`}
              </li>)}</ul></li>)}</ul>
          </section>}
          {(audit.recognitions?.length ?? 0) > 0 && <ul>{audit.recognitions!.map((item) =>
            <li key={`${item.kind}-${item.code}`}>{item.code}{item.target && ` (${item.target})`} · {recognitionLabels[item.kind]} · {ruleEvidence[item.status]}
              {item.applied === false ? " · 미산입" : item.credits !== undefined && ` · ${item.credits}학점`}</li>)}</ul>}
          {Number(audit.additional_economics_elective_credits) > 0 && <p>경제학 전공선택 추가 {audit.additional_economics_elective_credits}학점</p>}
          {(audit.additional_statistics_elective_credits ?? 0) > 0 && <p>응용통계학 전공선택 추가 {audit.additional_statistics_elective_credits}학점</p>}
          {audit.assessment && <ul><Requirements rule={audit.assessment} /></ul>}
          {audit.assessment && <section className="grid gap-3 border-t border-slate-200 pt-4" aria-label="포탈 수치 비교">
            <h3 className="text-lg font-medium">포탈 수치 비교</h3>
            <label>비교 자료 <select className={fieldClass} value={portalKind} onChange={(event) => setPortalKind(event.target.value)}>
              <option value="synthetic">합성 자료</option><option value="portal_transcribed">포탈에서 직접 옮긴 값</option>
            </select></label>
            {portalRows.map((row, index) => {
              function editPortal(change: Partial<PortalRow>) {
                setPortalRows((items) => items.map((item, position) => position === index ? { ...item, ...change } : item));
              }
              return <fieldset key={index} className="grid gap-2 rounded border border-slate-200 p-3 sm:grid-cols-2">
                <legend>비교 항목 {index + 1}</legend>
                <label>요건 <select className={fieldClass} value={row.requirement_id} onChange={(event) => editPortal({ requirement_id: event.target.value })}>
                  {leafRequirements(audit.assessment!).map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                </select></label>
                <label>수치 종류 <select className={fieldClass} value={row.metric} onChange={(event) => editPortal({ metric: event.target.value as PortalMetric })}>
                  <option value="confirmed">확정</option><option value="projected_increment">수강중 예상 증가분</option><option value="shortage">부족분</option>
                </select></label>
                <label>포탈 값 <input className={fieldClass} type="number" min="0" step="0.01" value={row.value}
                  onChange={(event) => editPortal({ value: event.target.value })} /></label>
                <label>검토한 원인 <select className={fieldClass} value={row.reviewed_cause} onChange={(event) => editPortal({ reviewed_cause: event.target.value })}>
                  <option value="unresolved">미확인</option><option value="parser">파서</option><option value="rule">규칙</option>
                </select></label>
                <button className="justify-self-start text-rose-800" onClick={() => setPortalRows((items) => items.filter((_, position) => position !== index))}>비교 행 제거</button>
              </fieldset>;
            })}
            <button className={buttonClass} disabled={busy || portalRows.length >= 100} onClick={() => {
              const first = leafRequirements(audit.assessment!)[0];
              if (first) setPortalRows([...portalRows, { requirement_id: first.id, metric: "confirmed", value: "", reviewed_cause: "unresolved" }]);
            }}>비교 행 추가</button>
            <button className={buttonClass} disabled={busy || !portalRows.length} onClick={() => void run(() => diagnose(true))}>포탈 수치와 비교</button>
            {audit.comparison && <div>
              <p>미확인 {audit.comparison.unresolved}건 · {audit.comparison.kind === "synthetic" ? "합성 자료" : "사용자 전사값"}</p>
              <ul>{audit.comparison.rows.map((row) => <li key={`${row.requirement_id}-${row.metric}`}>
                {row.requirement_id} · {row.status === "match" ? "일치" : row.status === "difference" ? "차이" : "미확인"}
                {" · "}포탈 {row.portal ?? "미확인"} / 계산 {row.engine ?? "미확인"}
                {row.delta !== null && ` · 차이 ${row.delta}`}
                {row.rule_review_required && row.evidence_status && ` · ${ruleEvidence[row.evidence_status]} · 확인 필요`}
                {row.cause && ` · ${causeLabels[row.cause] ?? row.cause}`}
              </li>)}</ul>
            </div>}
          </section>}
          </>}
        </section>}
        </WorkArea>
        <WorkArea name="recommendation" view={view}>
        <Link href="/catalogue" className="justify-self-start text-sm font-semibold text-blue-900 underline">공식 과목 및 분반 탐색</Link>
        <RecommendationPanel key={`recommendation:${profile}:${selectedTerm}`} token={token} profile={profile} route={academicRoute}
          initialTerm={selectedTerm}
          recognition={recognition} weights={reviewWeights} onWeights={setReviewWeights}
          pendingTotal={printout?.rows.find((row) => row.area === "total")?.in_progress ?? null} />
        </WorkArea>
        <WorkArea name="roadmap" view={view}>
        {!planningReady && <p role="status">로드맵 기본 설정을 불러오는 중입니다.</p>}
        {preferencesError && <p role="status">저장된 설정을 확인하지 못했습니다. 아래 입력값을 확인해 주세요.</p>}
        {planningReady && <RoadmapPanel key={JSON.stringify(["roadmap", profile, selectedTerm, preferencesVersion, recordRevision, academicRoute,
          recognition, includeInProgress, printout?.rows.find((row) => row.area === "total")?.in_progress])} token={token} profile={profile} route={academicRoute}
          initialTerm={selectedTerm} initialTarget={defaults.target_term ?? ""} initialCredits={preferredCredits}
          preferredCampus={defaults.preferred_campus}
          reviewWeights={reviewWeights}
          recognition={recognition}
          includeInProgress={includeInProgress} onTimetable={(link) => setTimetableLink({ profile, link })}
          onActivePlanChange={() => setSavedPlanVersion((version) => version + 1)}
          pendingTotal={printout?.rows.find((row) => row.area === "total")?.in_progress ?? null} />}
        </WorkArea>
        <WorkArea name="timetable" view={view}>
        {!planningReady && <p role="status">시간표 기본 설정을 불러오는 중입니다.</p>}
        {preferencesError && <p role="status">저장된 설정을 확인하지 못했습니다. 아래 입력값을 확인해 주세요.</p>}
        {view === "timetable" && <button className="justify-self-start text-blue-800 underline" type="button"
          onClick={() => openAssistant(`${selectedTerm} 시간표에 적용할 조건을 확인하고 싶어`)}>시간표 조건 상담</button>}
        {planningReady && <TimetablePanel key={`timetable:${profile}:${selectedTerm}:${savedPlanVersion}:${preferencesVersion}`} token={token} profile={profile} route={academicRoute}
          initialTerm={selectedTerm} initialCredits={preferredCredits} defaults={defaults}
          reviewWeights={reviewWeights}
          recognition={recognition}
          pendingTotal={printout?.rows.find((row) => row.area === "total")?.in_progress ?? null}
          roadmap={timetableLink?.profile === profile ? timetableLink.link : null} />}
        </WorkArea>
        <WorkArea name="saved" view={view}>
          {view === "saved" && <SavedPlans key={`${profile}:${savedPlanVersion}`} token={token} profile={profile}
            onOpenFreshman={(plan) => {
              setSavedFreshman(plan);
              window.location.hash = "study-registration";
            }} />}
          {view === "all" && <a className="text-sm text-blue-800 underline" href="#study-saved">저장한 계획 모아 보기</a>}
        </WorkArea>
        <WorkArea name="settings" view={view}>
          <section className={cardClass} aria-label="사용자 설정">
            <h2 className="text-xl font-bold">사용자 설정</h2>
            <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => {
              event.preventDefault();
              const term = String(new FormData(event.currentTarget).get("planning_term"));
              if (/^20\d{2}-[12]$/.test(term)) setSelectedTerm(term);
            }}>
              <label className="grid max-w-xs gap-1">수강계획 기준 학기<input className={fieldClass} name="planning_term"
                defaultValue={selectedTerm} pattern="20[0-9]{2}-[12]" required /></label>
              <button className={buttonClass}>기준 학기 적용</button>
            </form>
            <p className="text-sm text-slate-600">현재 화면의 수강계획 입력에 적용됩니다.</p>
            {storedPreferences && <PreferencesForm key={preferencesVersion} saved={storedPreferences} busy={busy}
              onSave={(data) => void run(async () => {
                const saved = await call<StoredPreferences>(`/student/profiles/${profile}/planning-preferences`, token,
                  { ...post(data), method: "PUT" });
                setStoredPreferences(saved);
                setMessage("기본 설정을 저장했습니다.");
              })} />}
            {(storedPreferences || preferencesError) && <button type="button" className="justify-self-start text-sm text-blue-800 underline"
              onClick={() => setPreferencesReload((value) => value + 1)}>기본 설정 다시 불러오기</button>}
            {preferencesError && <p role="alert">기본 설정을 조회하지 못했습니다.</p>}
            <a className="justify-self-start text-blue-800 underline" href="#study-recommendation">강의 추천 가중치 설정</a>
          </section>
        </WorkArea>
      </>}
      <WorkArea name="registration" view={profile ? view : "all"}>
        <div className="domain-panel grid gap-2">
          <h2 className="text-xl font-bold">수강신청 전략</h2>
          <p className="text-sm text-slate-700">{selectedProfile?.progression_year === 1
            ? "프로필의 신청 학년은 1학년입니다. 신입생·1학년의 공식 적용 범위를 확인하세요."
            : "신입생·1학년은 선착순 전략을, 일반 재학생은 대상 학기의 마일리지 전략을 확인하세요."}</p>
          {profile && <button className="justify-self-start text-sm text-blue-800 underline" type="button"
            onClick={() => openAssistant(`${selectedTerm} 수강신청 전략을 확인하고 싶어`)}>수강신청 상담</button>}
        </div>
        <FreshmanPanel key={`freshman:${profile}:${selectedTerm}:${preferencesVersion}:${savedFreshman?.id ?? ""}`} token={token} profile={profile}
          initialTerm={selectedTerm} initialCredits={preferredCredits} defaults={defaults}
          roadmap={timetableLink?.profile === profile ? timetableLink.link : null} saved={savedFreshman} />
        {profile && <div id="study-mileage"><MileagePanel key={`mileage:${profile}:${selectedTerm}:${savedPlanVersion}:${preferencesVersion}`}
          initialTerm={selectedTerm} initialCredits={Number(preferredCredits) <= 18 ? preferredCredits : ""} defaults={defaults}
          token={token} profile={profile} roadmap={timetableLink?.profile === profile ? timetableLink.link : null} /></div>}
      </WorkArea>
      </div>
      </div>
    </>}
  </main>;
}
