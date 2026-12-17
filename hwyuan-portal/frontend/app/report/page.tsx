'use client';

import { Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import AppShell from '@/components/AppShell';
import {
  ApiError,
  fetchApps,
  fetchMyTenant,
  startPhoneVerification,
  verifyPhoneCode,
  submitAbuseReport,
  type ApiApp,
  type ApiTenantMe,
} from '@/lib/api';

/**
 * 公開檢舉表單（任務 1.49／工作包 IM）。
 *
 * - 送達 ``POST /v1/abuse/reports``（後端公開端點，不需登入；
 *   登入時可從自己的應用清單揀選被檢舉對象，或手填 application id）。
 * - 信任分級徽章：``GET /v1/tenants/me`` 的 ``trust_level``
 *   （namespace 信任標簽 ``hwyuan.trust-level`` 的同源显示，1.19a 連動）。
 * - 送出成功後顯示受理編號（report id）與 status=open。
 */

const TRUST_LABEL: Record<ApiTenantMe['trust_level'], { text: string; color: string; bg: string }> = {
  new: { text: '新帳號（new）', color: 'var(--ink)', bg: 'var(--mist)' },
  standard: { text: '標準（standard）', color: 'var(--link-dark)', bg: 'var(--mist)' },
  trusted: { text: '可信（trusted）', color: 'var(--ok)', bg: 'var(--mist)' },
};

type FormState = 'idle' | 'sending' | 'done' | 'error';

/**
 * 2.3（工作包 IZ）手機驗證面板：
 * POST /v1/account/verification/phone/start → 輸入 OTP → phone/verify。
 * skeleton：後端 delivery="mock"，**不真送 SMS**（驗證碼僅存後端測試日誌）。
 * 成功後 TrustLevel 由 new 升 standard。
 */
function PhoneVerificationPanel() {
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
      setMsg({ ok: true, text: `已發起驗證（${r.phone}，${r.expires_in_seconds} 秒內有效；delivery=${r.delivery}，skeleton 不真送 SMS）。` });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof ApiError ? err.message : '發起驗證失敗' });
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
      setMsg({ ok: r.verified, text: r.verified ? '驗證成功：信任分級已升級（new → standard）。' : '驗證未通過。' });
      if (r.verified) setStarted(false);
    } catch (err) {
      setMsg({ ok: false, text: err instanceof ApiError ? err.message : '驗證失敗' });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section style={{ background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 14, marginBottom: 16 }}>
      <h2 style={{ margin: '0 0 6px', fontSize: 15 }}>手機驗證（提升信任分級）</h2>
      {!started ? (
        <form onSubmit={handleStart} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <input
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="+8869xxxxxxxx"
            required
            minLength={8}
            maxLength={20}
            style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 6 }}
          />
          <button type="submit" disabled={busy} style={{ border: 'none', borderRadius: 'var(--radius)', background: 'var(--link)', color: 'var(--paper)', padding: '6px 14px', cursor: 'pointer', fontWeight: 600 }}>
            {busy ? '處理中…' : '取得驗證碼'}
          </button>
        </form>
      ) : (
        <form onSubmit={handleVerify} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <input
            value={code}
            onChange={(e) => setCode(e.target.value)}
            placeholder="6 位數驗證碼"
            required
            style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 6, width: 140 }}
          />
          <button type="submit" disabled={busy} style={{ border: 'none', borderRadius: 'var(--radius)', background: 'var(--ok)', color: 'var(--paper)', padding: '6px 14px', cursor: 'pointer', fontWeight: 600 }}>
            {busy ? '驗證中…' : '送出驗證碼'}
          </button>
        </form>
      )}
      {msg && (
        <p style={{ fontSize: 13, margin: '8px 0 0', color: msg.ok ? 'var(--ok)' : 'var(--ink)' }}>{msg.text}</p>
      )}
    </section>
  );
}

function ReportForm() {
  const searchParams = useSearchParams();
  const [apps, setApps] = useState<ApiApp[]>([]);
  const [tenant, setTenant] = useState<ApiTenantMe | null>(null);
  const [targetAppId, setTargetAppId] = useState<string>(searchParams.get('app') ?? '');
  const [reason, setReason] = useState<string>('');
  const [contact, setContact] = useState<string>('');
  const [state, setState] = useState<FormState>('idle');
  const [reportId, setReportId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // 登入時載入自己的應用清單與信任分級（未登入 401 → 静默跳過，表單仍可用）
  useEffect(() => {
    fetchApps()
      .then(setApps)
      .catch(() => setApps([]));
    fetchMyTenant()
      .then(setTenant)
      .catch(() => setTenant(null));
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setState('sending');
    setError(null);
    try {
      const report = await submitAbuseReport({
        target_app_id: targetAppId.trim() || null,
        reason: reason.trim(),
        reporter_contact: contact.trim() || null,
      });
      setReportId(report.id);
      setState('done');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '送出失敗，請稍後再試');
      setState('error');
    }
  }

  const trust = tenant ? TRUST_LABEL[tenant.trust_level] : null;

  return (
    <AppShell>
      <div style={{ maxWidth: 640 }}>
        <h1 style={{ marginBottom: 4 }}>檢舉濫用</h1>
        <p style={{ color: 'var(--muted)', fontSize: 14, marginTop: 0 }}>
          本表單直接送達後端公開檢舉入口（POST /v1/abuse/reports），不需登入。
          處理紀錄會寫入營運 audit log；重大案件請另附 email 至 abuse@hwyuan.uk。
        </p>

        {trust && (
          <p style={{ fontSize: 13 }}>
            你的信任分級：
            <span
              title={`namespace 標籤 hwyuan.trust-level=${tenant!.trust_level}（GET /v1/tenants/me）`}
              style={{
                color: trust.color,
                background: trust.bg,
                borderRadius: 'var(--radius)',
                padding: '2px 10px',
                marginLeft: 6,
                fontWeight: 600,
              }}
            >
              {trust.text}
            </span>
          </p>
        )}

        {/* 2.3（工作包 IZ）：手機驗證 skeleton UI — 登入時顯示 */}
        {tenant && <PhoneVerificationPanel />}

        {state === 'done' ? (
          <section
            style={{
              background: 'var(--mist)',
              border: '1px solid var(--rule)',
              borderRadius: 'var(--radius)',
              padding: 16,
            }}
          >
            <h2 style={{ marginTop: 0, color: 'var(--ok)' }}>已受理</h2>
            <p style={{ fontSize: 14 }}>
              檢舉编号：<code>{reportId}</code>（status：open）。營運 Team 會依
              P1–P3 時限處理；可在 email 收據追 Progress。
            </p>
            <button
              onClick={() => {
                setState('idle');
                setReason('');
                setContact('');
                setTargetAppId('');
                setReportId(null);
              }}
              style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', padding: '6px 12px', cursor: 'pointer' }}
            >
              填寫另一筆檢舉
            </button>
          </section>
        ) : (
          <form onSubmit={handleSubmit} style={{ display: 'grid', gap: 12 }}>
            <label style={{ display: 'grid', gap: 4, fontSize: 14 }}>
              被檢舉應用（可選）
              <select
                value={targetAppId}
                onChange={(e) => setTargetAppId(e.target.value)}
                style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 8 }}
              >
                <option value="">— 不指定／其他租戶的應用 —</option>
                {apps.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}（{a.image}）
                  </option>
                ))}
              </select>
              <span style={{ color: 'var(--muted)', fontSize: 12 }}>
                清單来自 GET /v1/apps（需登入）；也可在下方直接填 application id。
              </span>
            </label>

            <label style={{ display: 'grid', gap: 4, fontSize: 14 }}>
              Application id（進階，可選）
              <input
                value={targetAppId}
                onChange={(e) => setTargetAppId(e.target.value)}
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 8 }}
              />
            </label>

            <label style={{ display: 'grid', gap: 4, fontSize: 14 }}>
              檢舉理由（必填，最多 4000 字）
              <textarea
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                required
                maxLength={4000}
                rows={5}
                placeholder="請描述濫用行為（挖礦、掃描、Spam、 illegal content 等）与發生時間…"
                style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 8 }}
              />
            </label>

            <label style={{ display: 'grid', gap: 4, fontSize: 14 }}>
              聯絡方式（可選，email）
              <input
                value={contact}
                onChange={(e) => setContact(e.target.value)}
                type="email"
                placeholder="you@example.com"
                style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 8 }}
              />
            </label>

            {state === 'error' && (
              <p style={{ color: 'var(--ink)', background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 10, fontSize: 13 }}>
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={state === 'sending' || reason.trim().length === 0}
              style={{
                justifySelf: 'start',
                border: 'none',
                borderRadius: 'var(--radius)',
                background: state === 'sending' || reason.trim().length === 0 ? 'var(--muted)' : 'var(--link)',
                color: 'var(--paper)',
                padding: '8px 20px',
                cursor: state === 'sending' || reason.trim().length === 0 ? 'not-allowed' : 'pointer',
                fontWeight: 600,
              }}
            >
              {state === 'sending' ? '送出中…' : '送出檢舉'}
            </button>
          </form>
        )}
      </div>
    </AppShell>
  );
}

export default function ReportPage() {
  // Next 15：useSearchParams() 必須包在 Suspense boundary（ prerender 需求）
  return (
    <Suspense fallback={<div style={{ padding: 24 }}>載入中…</div>}>
      <ReportForm />
    </Suspense>
  );
}
