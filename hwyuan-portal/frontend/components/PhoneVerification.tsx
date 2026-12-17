'use client';

import { useState } from 'react';
import { startPhoneVerification, verifyPhoneCode } from '@/lib/api';
import { Notice } from './ui';

/**
 * 手機驗證：POST /v1/account/verification/phone/start → 輸入驗證碼 → phone/verify。
 * 通過後帳號等級由「新帳號」升為「標準」。delivery 為 mock 時不會真的發送簡訊。
 */
export default function PhoneVerification({ onVerified }: { onVerified?: () => void }) {
  const [phone, setPhone] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [started, setStarted] = useState(false);

  async function handleStart(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const r = await startPhoneVerification(phone.trim());
      setStarted(true);
      const minutes = Math.max(1, Math.round(r.expires_in_seconds / 60));
      setMsg({
        ok: true,
        text:
          r.delivery === 'mock'
            ? `驗證碼已產生，${minutes} 分鐘內有效。展示環境不會真的發送簡訊。`
            : `驗證碼已傳到 ${r.phone}，${minutes} 分鐘內有效。`,
      });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : '無法發送驗證碼。' });
    } finally {
      setBusy(false);
    }
  }

  async function handleVerify(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const r = await verifyPhoneCode(code.trim());
      setMsg({ ok: r.verified, text: r.verified ? '驗證完成，帳號已升級為標準等級。' : '驗證碼不正確。' });
      if (r.verified) {
        setStarted(false);
        onVerified?.();
      }
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : '驗證失敗。' });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack--tight">
      {!started ? (
        <form className="row" onSubmit={handleStart}>
          <input
            type="tel"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="+886912345678"
            aria-label="手機號碼"
            required
            minLength={8}
            maxLength={20}
          />
          <button type="submit" className="btn btn--ghost btn--small" disabled={busy}>
            {busy ? '發送中…' : '取得驗證碼'}
          </button>
        </form>
      ) : (
        <form className="row" onSubmit={handleVerify}>
          <input
            inputMode="numeric"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            placeholder="6 位數驗證碼"
            aria-label="驗證碼"
            required
          />
          <button type="submit" className="btn btn--small" disabled={busy}>
            {busy ? '驗證中…' : '送出'}
          </button>
          <button type="button" className="linkbtn caption" onClick={() => setStarted(false)}>
            換號碼
          </button>
        </form>
      )}
      {msg && <Notice tone={msg.ok ? 'ok' : 'err'}>{msg.text}</Notice>}
    </div>
  );
}
