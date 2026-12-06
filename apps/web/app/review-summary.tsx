export const defaultReviewWeights = { rating: 40, grade: 30, teamwork: 20, assignment: 10 };
export type ReviewWeights = typeof defaultReviewWeights;
export const reviewLabels: Record<keyof ReviewWeights, string> = {
  rating: "강의 평점", grade: "학점 관대함", teamwork: "팀플 부담이 적음", assignment: "과제 부담이 적음",
};

export type Evaluation = {
  observed_score: number | null; score: number | null; coverage: number; possible_range: [number, number];
  scope: "course" | "instructor" | "section"; confidence: "UNKNOWN" | "LOW" | "MEDIUM" | "HIGH";
  source?: string; observed_on?: string; instructor: string | null; reasons: string[];
  metrics: Record<keyof ReviewWeights, { score: number | null; mean?: number; state: string; weight: number;
    contribution: number | null; sample_count?: number | null; first_term?: string | null; latest_term?: string | null;
    recency_applied?: boolean; prior?: number | null; prior_strength?: number; raw?: number[] | null }>;
};

const confidence = { UNKNOWN: "미확인", LOW: "낮음", MEDIUM: "보통", HIGH: "높음" };
const levels = { course: "과목", instructor: "과목·교수", section: "분반" };
const sources: Record<string, string> = { reviewed: "검수된 평가", archive_d: "D 보관 화면", archive_i: "I 과거 보관 자료",
  synthetic: "합성 평가" };
const reasonLabels: Record<string, string> = {
  high_rating: "확인된 강의 평점이 높음", high_grade: "과거 학점 관대함 평가가 높음",
  high_teamwork: "과거 팀플 부담 평가가 낮음", high_assignment: "과거 과제 부담 평가가 낮음",
  historical_evidence: "과거 수강 기록 기반", limited_sample: "표본이 적음",
  instructor_not_verified: "현재 교수의 평가 미확인",
};

export function ReviewSummary({ value }: { value?: Evaluation | null }) {
  if (value?.observed_score == null) return <p className="text-sm text-slate-700">사용 가능한 강의 평가 미확인</p>;
  return <details className="text-sm">
    <summary>{value.score == null ? "확인 항목 점수" : "종합 평가"} {value.observed_score.toFixed(1)}점
      {" · "}커버리지 {Math.round(value.coverage * 100)}% · 근거 {confidence[value.confidence]} · {levels[value.scope]} 평가</summary>
    <p>{value.instructor ?? "교수별 평가 미확인"} · 관측 {value.observed_on ?? "시점 미확인"}
      {" · "}{sources[value.source ?? ""] ?? "출처 미확인"}</p>
    {value.score === null && <p>미확인 항목 포함 점수 범위 {value.possible_range.map((point) => point.toFixed(1)).join("–")}</p>}
    <ul className="ml-4 list-disc">{Object.entries(value.metrics).map(([name, metric]) => <li key={name}>
      {reviewLabels[name as keyof ReviewWeights]} · 비중 {Math.round(metric.weight * 100)}% · {
        metric.score == null ? "미확인" : `${metric.score.toFixed(1)}점, 기여 ${metric.contribution?.toFixed(1)}점`}
      {metric.score != null && <> · 표본 {metric.sample_count ?? "미확인"}
        {metric.raw && <> · 원본 {metric.raw.join(" / ")}</>}
        {metric.recency_applied && <> · 최근성 반영 {metric.first_term}–{metric.latest_term}</>}
        {metric.prior != null && <> · 사전 평균 {metric.prior.toFixed(1)} / 강도 {metric.prior_strength}</>}</>}
    </li>)}</ul>
    <p>{value.reasons.map((reason) => reasonLabels[reason] ?? reason).join(" · ")}</p>
    <p>학생의 과거 평가입니다. 실제 성적과 현재 수업 운영은 개인·학기별로 달라질 수 있습니다.</p>
  </details>;
}
