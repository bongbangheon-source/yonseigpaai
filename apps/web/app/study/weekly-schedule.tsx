import Link from "next/link";

type Meeting = { day: number; start: number; end: number; mode: string; date?: string | null };
export type ScheduleSection = { id: string; course_code: string; name: string; section: string;
  campus?: string; rooms?: string[]; instructor_names?: string[]; meetings?: Meeting[] };

const weekdays = ["월", "화", "수", "목", "금", "토", "일"];
const colors = ["bg-sky-100", "bg-emerald-100", "bg-amber-100", "bg-violet-100", "bg-rose-100"];
const clock = (minute: number) => `${Math.floor(minute / 60)}:${String(minute % 60).padStart(2, "0")}`;

export default function WeeklySchedule({ sections }: { sections: ScheduleSection[] }) {
  const meetings = sections.flatMap((section, index) => (section.meetings ?? [])
    .filter((meeting) => !meeting.date && meeting.mode !== "video_free" && weekdays[meeting.day])
    .map((meeting) => ({ section, index, meeting })));
  if (!meetings.length) return null;
  const dayCount = meetings.some(({ meeting }) => meeting.day >= 5) ? 7 : 5;
  const start = Math.min(...meetings.map(({ meeting }) => Math.floor(meeting.start / 60) * 60));
  const end = Math.max(...meetings.map(({ meeting }) => Math.ceil(meeting.end / 60) * 60));
  const pixelsPerMinute = 1.15;
  const hourHeight = pixelsPerMinute * 60;
  const dayGroups = weekdays.slice(0, dayCount).map((day, number) => ({
    day, lessons: meetings.filter(({ meeting }) => meeting.day === number).sort((a, b) => a.meeting.start - b.meeting.start),
  }));

  function title(section: ScheduleSection, meeting: Meeting) {
    return `${section.course_code}-${section.section} · ${clock(meeting.start)}–${clock(meeting.end)}`;
  }

  return <div aria-label="주간 시간표" className="min-w-0">
    <div className="hidden overflow-x-auto md:block" role="region" aria-label="시간표 격자" tabIndex={0}>
      <div className="grid min-w-[39rem] overflow-hidden rounded-xl border border-slate-200"
        style={{ gridTemplateColumns: `3.25rem repeat(${dayCount}, minmax(0, 1fr))` }}>
        <div className="border-b border-slate-200 bg-slate-50" />
        {dayGroups.map(({ day }) => <h4 key={day} className="border-b border-l border-slate-200 bg-slate-50 p-2 text-center text-sm font-semibold">{day}</h4>)}
        <div className="relative bg-white" style={{ height: (end - start) * pixelsPerMinute }}>
          {Array.from({ length: (end - start) / 60 }, (_, index) => <span key={index} className="absolute pl-1.5 text-xs text-slate-600"
            style={{ top: index * hourHeight }}>{clock(start + index * 60)}</span>)}
        </div>
        {dayGroups.map(({ day, lessons }) => <div key={day} className="relative border-l border-slate-200"
          style={{ background: `repeating-linear-gradient(180deg,#fff 0,#fff ${hourHeight - 1}px,#e2e8f0 ${hourHeight - 1}px,#e2e8f0 ${hourHeight}px)` }}>
          {lessons.map(({ section, index, meeting }) => <Link key={`${section.id}-${meeting.start}-${meeting.end}`}
            href={`/catalogue/${section.course_code}`}
            className={`absolute inset-x-0.5 overflow-auto rounded border border-slate-300 px-1.5 py-0.5 text-xs ${colors[index % colors.length]}`}
            style={{ top: (meeting.start - start) * pixelsPerMinute, height: (meeting.end - meeting.start) * pixelsPerMinute }}>
            <strong>{section.name}</strong><br />{title(section, meeting)}<br />
            {section.rooms?.join(", ") || "강의실 미확인"}
          </Link>)}
        </div>)}
      </div>
    </div>
    <div className="grid gap-3 md:hidden">
      {dayGroups.map(({ day, lessons }) => <div className="rounded-xl border border-slate-200 bg-white p-3" key={day}>
        <h4 className="text-sm font-semibold">{day}요일</h4>
        {lessons.length ? <ol className="mt-2 grid gap-2">
          {lessons.map(({ section, meeting }) => <li key={`${section.id}-${meeting.start}-${meeting.end}`}>
            <Link href={`/catalogue/${section.course_code}`} className="text-sm text-blue-900 underline">
              {section.name} · {title(section, meeting)}</Link>
            <p className="text-xs text-slate-600">{section.instructor_names?.join(", ") || "교수 미확인"} · {section.rooms?.join(", ") || "강의실 미확인"}</p>
          </li>)}
        </ol> : <p className="mt-1 text-sm text-slate-600">정규 시간표 수업 없음</p>}
      </div>)}
    </div>
  </div>;
}
