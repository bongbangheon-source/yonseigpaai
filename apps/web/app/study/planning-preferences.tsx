import type { FormEvent } from "react";

export type PlanningValues = {
  admission_semester: number | null;
  target_term: string | null;
  preferred_credits: string | number | null;
  preferred_campus: "sinchon" | "international" | null;
  default_free_days: number[];
  default_preferred_free_days: number[];
  default_avoid_morning: boolean;
};
export type StoredPreferences = PlanningValues & { revision: string };
export const noPreferences: PlanningValues = {
  admission_semester: null, target_term: null, preferred_credits: null, preferred_campus: null,
  default_free_days: [], default_preferred_free_days: [], default_avoid_morning: false,
};

const days = ["월", "화", "수", "목", "금", "토", "일"];
const inputStyle = "rounded-lg border border-slate-300 bg-white px-3 py-2";

export function PreferenceInputs({ values, simplified = false }: { values: PlanningValues; simplified?: boolean }) {
  return <div className="grid gap-4 sm:grid-cols-2">
    <label className="grid gap-1 text-sm">입학 학기<select name="admission_semester" className={inputStyle}
      defaultValue={values.admission_semester ?? ""}>
      <option value="">미지정</option><option value="1">1학기</option><option value="2">2학기</option>
    </select></label>
    <label className="grid gap-1 text-sm">목표 졸업 학기<input name="target_term" className={inputStyle}
      pattern="20[0-9]{2}-[12]" placeholder="2028-2" defaultValue={values.target_term ?? ""} /></label>
    <label className="grid gap-1 text-sm">희망 학기당 학점<input name="preferred_credits" type="number"
      min="0" max="30" step="0.01" className={inputStyle} defaultValue={values.preferred_credits ?? ""} /></label>
    {!simplified && <>
      <label className="grid gap-1 text-sm">기본 희망 캠퍼스<select name="preferred_campus" className={inputStyle}
        defaultValue={values.preferred_campus ?? ""}>
        <option value="">무관</option><option value="sinchon">신촌</option><option value="international">국제</option>
      </select></label>
      {([["default_free_days", "기본 필수 공강"], ["default_preferred_free_days", "기본 선호 공강"]] as const)
        .map(([name, label]) => <fieldset key={name} className="flex flex-wrap gap-x-3 gap-y-2 text-sm">
          <legend className="font-medium">{label}</legend>
          {days.map((day, index) => <label key={day}><input type="checkbox" name={name} value={index}
            defaultChecked={values[name].includes(index)} /> {day}</label>)}
        </fieldset>)}
      <label className="text-sm"><input type="checkbox" name="default_avoid_morning"
        defaultChecked={values.default_avoid_morning} /> 기본 오전 수업 피하기</label>
    </>}
  </div>;
}

export function readPreferences(values: FormData): PlanningValues {
  const semester = values.get("admission_semester");
  const campus = values.get("preferred_campus");
  return {
    admission_semester: semester ? Number(semester) : null,
    target_term: String(values.get("target_term") ?? "").trim() || null,
    preferred_credits: String(values.get("preferred_credits") ?? "").trim() || null,
    preferred_campus: campus === "sinchon" || campus === "international" ? campus : null,
    default_free_days: values.getAll("default_free_days").map(Number),
    default_preferred_free_days: values.getAll("default_preferred_free_days").map(Number),
    default_avoid_morning: values.has("default_avoid_morning"),
  };
}

export function PreferencesForm({ saved, busy, onSave }: {
  saved: StoredPreferences; busy: boolean; onSave: (values: StoredPreferences) => void;
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSave({ ...readPreferences(new FormData(event.currentTarget)), revision: saved.revision });
  }
  return <form className="grid gap-4 border-t border-slate-200 pt-4" aria-label="영구 수강 선호" onSubmit={submit}>
    <p className="text-sm text-slate-600">저장한 값은 다음 계획의 초기 입력에 적용됩니다.</p>
    <PreferenceInputs values={saved} />
    <button className="justify-self-start rounded-lg bg-[#142b50] px-4 py-2.5 font-semibold text-white disabled:opacity-50"
      disabled={busy}>기본 설정 저장</button>
  </form>;
}
