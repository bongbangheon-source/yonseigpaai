export interface CatalogObservation {
  source_sha256: string;
  section_key: string;
  locator: { source: "C01"; sheet: string; row: number };
  raw: Record<string, string>;
  normalized: {
    term: string;
    campus: "sinchon" | "international";
    course_code: string;
    section_code: string;
    lab_code: string;
    name: string;
    credits: string;
    status: "open" | "cancelled" | "unresolved";
    official_quota: null;
    target_years: number[];
    year_policy: "unresolved" | null;
    meetings: ({ day: string; periods: number[] } | { raw: string; status: "unresolved" })[];
    rooms: string[];
    instructors: string;
    language: string;
    delivery: string;
    grading: string;
    category: string;
    department: string;
    uic: ("UIC First" | "UIC Open")[];
  };
}
