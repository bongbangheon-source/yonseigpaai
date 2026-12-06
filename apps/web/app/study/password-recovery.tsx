"use client";

import { useState, type FormEvent } from "react";

export default function PasswordRecovery({ onBack }: { onBack: () => void }) {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ message: string; error: boolean } | null>(null);
  const [finished, setFinished] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const password = fields.get("new_password");
    if (sent && password !== fields.get("confirm_new_password")) {
      setNotice({ message: "새 비밀번호 확인이 일치하지 않습니다.", error: true });
      return;
    }
    const payload = sent ? { email, code: fields.get("recovery_code"), password } : { email };
    setBusy(true);
    setNotice(null);
    try {
      const result = await fetch(`/api/v1/password/reset${sent ? "/confirm" : ""}`, {
        method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload), signal: AbortSignal.timeout(18_000),
      });
      if (!result.ok) {
        const error = await result.json() as { code?: string };
        setNotice({ message: error.code === "invalid_recovery_code"
          ? "인증 코드가 올바르지 않거나 만료됐습니다."
          : "비밀번호 재설정 요청을 처리하지 못했습니다. 잠시 후 다시 시도하세요.", error: true });
        return;
      }
      if (sent) {
        const { data } = await result.json() as { data: { sessions_revoked?: boolean } };
        form.reset();
        setFinished(true);
        setNotice({ message: data.sessions_revoked === false
          ? "비밀번호를 바꿨습니다. 이전 기기의 로그인 상태를 확인해 주세요."
          : "비밀번호를 바꿨습니다. 새 비밀번호로 로그인하세요.", error: false });
      } else {
        setSent(true);
        setNotice({ message: "가입한 주소라면 인증 코드가 도착합니다. 받은편지함을 확인하세요.", error: false });
      }
    } catch {
      setNotice({ message: "연결을 확인한 뒤 다시 시도하세요.", error: true });
    } finally {
      setBusy(false);
    }
  }

  return <form method="post" className="domain-panel grid gap-4" aria-label="비밀번호 재설정"
    aria-busy={busy} onSubmit={(event) => { void submit(event); }}>
    <h2 className="text-xl font-bold">비밀번호 재설정</h2>
    {notice && <p role={notice.error ? "alert" : "status"} id="password-recovery-message"
      className={notice.error ? "text-rose-800" : "text-slate-700"}>{notice.message}</p>}
    {!finished && <>
      <label className="grid gap-1">이메일<input name="recovery_email" type="email" autoComplete="username"
        className="min-h-11 rounded-lg border border-slate-400 px-3" value={email}
        onChange={(event) => setEmail(event.target.value)} disabled={busy || sent} required /></label>
      {sent && <>
        <label className="grid gap-1">이메일 인증 코드<input name="recovery_code" type="text" inputMode="numeric"
          autoComplete="one-time-code" pattern="[0-9]{6,10}" maxLength={10} required
          aria-describedby={notice?.error ? "password-recovery-message" : undefined}
          className="min-h-11 rounded-lg border border-slate-400 px-3" /></label>
        <label className="grid gap-1">새 비밀번호<input name="new_password" type="password"
          autoComplete="new-password" minLength={8} maxLength={1024} required
          className="min-h-11 rounded-lg border border-slate-400 px-3" /></label>
        <label className="grid gap-1">새 비밀번호 확인<input name="confirm_new_password" type="password"
          autoComplete="new-password" minLength={8} maxLength={1024} required
          className="min-h-11 rounded-lg border border-slate-400 px-3" /></label>
      </>}
      <button disabled={busy} className="min-h-11 rounded-lg bg-[#142b50] px-4 font-semibold text-white disabled:opacity-50">
        {sent ? "비밀번호 변경" : "인증 코드 보내기"}
      </button>
    </>}
    <button type="button" onClick={onBack} disabled={busy}
      className="min-h-11 justify-self-start font-semibold text-blue-900 underline">로그인으로 돌아가기</button>
  </form>;
}
