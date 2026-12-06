export interface SyllabusEvidence<T> {
  page: number;
  y: number;
  value: T;
}

export interface SyllabusObservation {
  source: string;
  source_sha256: string;
  page_count: number;
  term: string | null;
  course_code: string | null;
  section_code: string | null;
  section_candidates: string[];
  identity_locator: { page: number; y: number } | null;
  modified: SyllabusEvidence<string> | null;
  overview: SyllabusEvidence<string>[];
  objectives: SyllabusEvidence<string>[];
  assessment: {
    table: SyllabusEvidence<Record<string, string>> | null;
    body: SyllabusEvidence<Record<string, string>> | null;
    cover_type: SyllabusEvidence<string> | null;
    body_type: SyllabusEvidence<string> | null;
    weights_conflict: string[];
  };
  teamwork_presence: true | null;
  assignments: SyllabusEvidence<{ kind: "team_project" | "assignment_mentioned" }>[];
  prerequisites: SyllabusEvidence<{
    kind: "required" | "recommended" | "stated_prerequisite";
    text: string;
  }>[];
  restrictions: SyllabusEvidence<{
    kind: "prior_course_exclusion" | "video_overlap_disallowed";
    course_code?: string | null;
  }>[];
  exams: SyllabusEvidence<{ kind: string; date_text: string }>[];
  weekly_plan: SyllabusEvidence<{ week: number; start: string; end: string; topic: string | null }>[];
  flags: string[];
  suppressed_blocks: number;
}
