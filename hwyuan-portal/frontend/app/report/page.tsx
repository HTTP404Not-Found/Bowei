'use client';

import { Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import AppShell from '@/components/AppShell';
import { Notice, PageHead } from '@/components/ui';
import { fetchApps, submitAbuseReport, type ApiApp } from '@/lib/api';

/**
 * 公開檢舉表單：POST /v1/abuse/reports（不需登入）。
 * 登入時可從自己的應用清單挑選；也可以直接填應用網址或 ID。
 */

type FormState = 'idle' | 'sending' | 'done' | 'error';

function ReportForm() {
  const searchParams = useSearchParams();
  const [apps, setApps] = useState<ApiApp[]>([]);
  const [targetAppId, setTargetAppId] = useState<string>(searchParams.get('app') ?? '');
  const [reason, setReason] = useState<string>('');
  const [contact, setContact] = useState<string>('');
  const [state, setState] = useState<FormState>('idle');
  const [reportId, setReportId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchApps()
      .then(setApps)
      .catch(() => setApps([]));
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
      setError(err instanceof Error ? err.message : '送出失敗，請稍後再試。');
      setState('error');
    }
  }

  const ownApp = apps.some((a) => a.id === targetAppId);

  return (
    <AppShell>
      <PageHead
        title="檢舉濫用"
        lead="發現平台上的應用在挖礦、掃描、寄垃圾信或放違法內容？告訴我們。不需要登入。"
      />

      <div className="split">
        {state === 'done' ? (
          <div className="panel stack">
            <h2>已收到你的檢舉</h2>
            <p>
              受理編號 <span className="mono">{reportId}</span>。營運人員會依嚴重程度處理；留了 Email 的話，處理進度會寄給你。
            </p>
            <div className="form-actions">
              <button
                type="button"
                className="btn btn--quiet"
                onClick={() => {
                  setState('idle');
                  setReason('');
                  setContact('');
                  setTargetAppId('');
                  setReportId(null);
                }}
              >
                再填一筆
              </button>
            </div>
          </div>
        ) : (
          <form className="stack" onSubmit={handleSubmit}>
            {apps.length > 0 && (
              <div className="field">
                <label htmlFor="own-app">從我的應用選擇</label>
                <select id="own-app" value={ownApp ? targetAppId : ''} onChange={(e) => setTargetAppId(e.target.value)}>
                  <option value="">不是我的應用</option>
                  {apps.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div className="field">
              <label htmlFor="target">被檢舉的應用 ID</label>
              <input
                id="target"
                className="mono"
                value={targetAppId}
                onChange={(e) => setTargetAppId(e.target.value)}
                placeholder="不知道可以留空，在下方描述網址"
                spellCheck={false}
              />
            </div>
            <div className="field">
              <label htmlFor="reason">發生了什麼</label>
              <textarea
                id="reason"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                required
                maxLength={4000}
                rows={6}
                placeholder="例如：https://xxx.apps.hwyuan.uk 在 12 月 17 日 14:00 左右大量掃描我的伺服器。"
              />
              <span className="field__hint">{reason.length}／4000 字。請盡量附上網址與時間。</span>
            </div>
            <div className="field">
              <label htmlFor="contact">你的 Email（選填）</label>
              <input id="contact" value={contact} onChange={(e) => setContact(e.target.value)} type="email" placeholder="you@example.com" />
            </div>
            {state === 'error' && <Notice tone="err">{error}</Notice>}
            <div className="form-actions">
              <button type="submit" className="btn" disabled={state === 'sending' || reason.trim().length === 0}>
                {state === 'sending' ? '送出中…' : '送出檢舉'}
              </button>
            </div>
          </form>
        )}

        <aside className="panel stack--tight">
          <h3>處理方式</h3>
          <p className="caption muted">確認屬實的應用會被暫停，帳號可能被停用。</p>
          <p className="caption muted">
            緊急或重大的案件，也可以直接寄信到 <a href="mailto:abuse@hwyuan.uk">abuse@hwyuan.uk</a>。
          </p>
        </aside>
      </div>
    </AppShell>
  );
}

export default function ReportPage() {
  return (
    <Suspense fallback={<p className="loading wrap">載入中…</p>}>
      <ReportForm />
    </Suspense>
  );
}
