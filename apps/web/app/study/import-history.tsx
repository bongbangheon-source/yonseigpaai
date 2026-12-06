"use client";

import { useEffect, useState } from "react";

type ImportRow = {
  id: string;
  file_type: string;
  status: string;
  created_at: string;
  confirmed_at: string | null;
};

type ImportPage = { items: ImportRow[]; has_more: boolean; page_size: number };
const labels: Record<string, string> = {
  pending: "대기", parsed: "검토 전", needs_review: "확인 필요", confirmed: "확정", failed: "처리 실패",
};
const dateTime = new Intl.DateTimeFormat("ko-KR", {
  dateStyle: "short", timeStyle: "short", timeZone: "Asia/Seoul",
});

export default function ImportHistory({ token, profile, revision, current, busy, onRemove }: {
  token: string; profile: string; revision: number; current?: string; busy: boolean; onRemove: (id: string) => void;
}) {
  const [offset, setOffset] = useState(0);
  const [retries, setRetries] = useState(0);
  const [result, setResult] = useState<{ key: string; page: ImportPage | null } | null>(null);
  const key = `${revision}:${offset}:${retries}`;

  useEffect(() => {
    const pending = new AbortController();
    fetch(`/api/v1/imports?profile_id=${encodeURIComponent(profile)}&offset=${offset}`, {
      headers: { Authorization: `Bearer ${token}` }, cache: "no-store",
      signal: AbortSignal.any([pending.signal, AbortSignal.timeout(12_000)]),
    }).then(async (response) => {
      if (!response.ok) throw new Error("import_history_unavailable");
      const { data } = await response.json() as { data: ImportPage };
      if (!pending.signal.aborted) setResult({ key, page: data });
    }).catch(() => {
      if (!pending.signal.aborted) setResult({ key, page: null });
    });
    return () => pending.abort();
  }, [key, offset, token, profile]);

  const latest = result?.key === key ? result : null;
  return <section className="domain-panel grid gap-3" aria-label="학사자료 등록 이력">
    <h2 className="text-xl font-semibold">등록 이력</h2>
    {!latest ? <p role="status">등록 이력을 불러오는 중입니다.</p> : !latest.page ?
      <div role="alert">등록 이력을 불러오지 못했습니다.{" "}
        <button type="button" className="underline" onClick={() => setRetries((value) => value + 1)}>다시 불러오기</button>
      </div> : <>
        {!latest.page.items.length && <p>이 페이지에 등록 이력이 없습니다.</p>}
        <ul className="grid gap-2">
          {latest.page.items.map((item) => <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 py-2">
            <span>{item.file_type.toUpperCase()} · {labels[item.status] ?? "확인 필요"} · 등록 {dateTime.format(new Date(item.created_at))}
              {item.confirmed_at && ` · 확정 ${dateTime.format(new Date(item.confirmed_at))}`}</span>
            {item.id !== current && <button type="button" className="min-h-11 text-rose-800 underline" disabled={busy}
              onClick={() => onRemove(item.id)}>이 기록 삭제</button>}
          </li>)}
        </ul>
        {(offset > 0 || latest.page.has_more) && <nav className="flex gap-3" aria-label="등록 이력 페이지">
          <button type="button" className="min-h-11 underline" disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - (latest.page?.page_size ?? 0)))}>이전</button>
          <button type="button" className="min-h-11 underline" disabled={!latest.page.has_more}
            onClick={() => setOffset(offset + (latest.page?.page_size ?? 0))}>다음</button>
        </nav>}
      </>}
  </section>;
}
