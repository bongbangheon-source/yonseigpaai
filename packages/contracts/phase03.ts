/** Phase 03 shapes for later /v1 endpoints. */
export type EvidenceStatus = "pending" | "verified" | "conflict" | "rejected" | "stale";

export interface SourceRef {
  source_id: string;
  kind: "official" | "portal_snapshot" | "student_review" | "community_claim" | "inferred" | "synthetic";
  status: EvidenceStatus;
  locator?: { page?: number; sheet?: string; cell?: string };
}

export interface ApiEnvelope<T> {
  data: T;
  warnings: string[];
  source_refs: SourceRef[];
  as_of: string;
  rule_version: string | null;
  algorithm_version: string | null;
  request_id: string;
}

export interface ApiError {
  code: string;
  message: string;
  field?: string;
  request_id: string;
}

export interface CourseSection {
  id: string;
  course_id: string;
  campus_id: string;
  term_id: string;
  section_code: string;
  lab_code: string;
  credits: string;
  status: "open" | "cancelled" | "planned";
}

export interface StudentImport {
  id: string;
  profile_id: string;
  parser_version: string;
  status: "pending" | "parsed" | "needs_review" | "confirmed" | "failed";
  confirmed_at: string | null;
}
