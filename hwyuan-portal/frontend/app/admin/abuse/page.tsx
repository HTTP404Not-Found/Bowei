'use client';

import { useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
import { Notice, PageHead, Section, Status } from '@/components/ui';
import {
  fetchAdminAbuseReports,
  resolveAdminAbuseReport,
  checkAbuseAlerts,
  ApiError,
  type ApiAdminAbuseReport,
  type ApiAlertCheck,
} from '@/lib/api';

/**
 * 濫用處理：GET /v1/admin/abuse-reports（status 過濾、limit 1–500）；
 * 結案或駁回 POST /v1/admin/abuse-reports/{id}:resolve（非 open 回 409）；
 * 告警門檻試算 POST /v1/abuse/alerts/check（egress GiB/h；cpu % 需時長）。
 */

type StatusFilter = '' | 'open' | 'resolved' | 'dismissed';

export default function AdminAbusePage() {
  const [reports, setReports] = useState<ApiAdminAbuseReport[]>([]);
  const [status, setStatus] = useState<StatusFilter>('open');
  const [limit, setLimit] = useState('100');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  // 結案操作：忙碌中的檢舉 id＋錯誤（409 等如實顯示）
  const [busyId, setBusyId] = useState<string | null>(null);
  const [opError, setOpError] = useState<string | null>(null);
  /** 每筆檢舉各自的處理備註（選填，≤2000 字元）。 */
  const [notes, setNotes] = useState<Record<string, string>>({});

  // WORKPKG-BK5：告警門檻檢制（POST /v1/abuse/alerts/check）——營運者手動觸發
  const [alertMetric, setAlertMetric] = useState<'egress' | 'cpu'>('egress');
  const [alertValue, setAlertValue] = useState('');
  const [alertDuration, setAlertDuration] = useState('');
  const [alertBusy, setAlertBusy] = useState(false);
  const [alertResult, setAlertResult] = useState<ApiAlertCheck | null>(null);
  const [alertError, setAlertError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const list = await fetchAdminAbuseReports(
          status === '' ? undefined : status,
          Math.min(500, Math.max(1, Number(limit) || 100)),
        );
        if (!cancelled) setReports(list);
      } catch (e) {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : '發生錯誤。');
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [status, limit, reloadTick]);

  async function resolve(report: ApiAdminAbuseReport, decision: 'resolved' | 'dismissed') {
    setBusyId(report.id);
    setOpError(null);
    try {
      const updated = await resolveAdminAbuseReport(report.id, decision, notes[report.id] ?? '');
      // 就地更新該列（status／handled_by／resolved_at），不重載整頁
      setReports((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
    } catch (e) {
      setOpError(
        e instanceof ApiError && e.status === 409
          ? '這筆檢舉已經處理過了，請重新整理。'
          : `${decision === 'resolved' ? '結案' : '駁回'}失敗：${e instanceof Error ? e.message : '請稍後再試'}`,
      );
    } finally {
      setBusyId(null);
    }
  }

  /** WORKPKG-BK5：告警門檻檢制（POST /v1/abuse/alerts/check）。
   *  metric=egress：value＝每小時出網流量（GiB）；metric=cpu：value＝CPU 使用率（%）
   *  且 duration_minutes 必填（後端回 422）。404＝租戶尚未建立；401＝未登入，如實顯示。 */
  async function runAlertCheck() {
    setAlertBusy(true);
    setAlertError(null);
    setAlertResult(null);
    try {
      const value = Number(alertValue);
      if (!Number.isFinite(value)) {
        setAlertError('請輸入數值。');
        return;
      }
      const payload: { metric: 'egress' | 'cpu'; value: number; duration_minutes?: number } = {
        metric: alertMetric,
        value,
      };
      if (alertMetric === 'cpu') {
        const dur = Number(alertDuration);
        if (!Number.isFinite(dur) || dur <= 0) {
          setAlertError('CPU 需要填持續分鐘數。');
          return;
        }
        payload.duration_minutes = dur;
      }
      const out = await checkAbuseAlerts(payload);
      setAlertResult(out);
    } catch (e) {
      setAlertError(e instanceof Error ? e.message : '試算失敗。');
    } finally {
      setAlertBusy(false);
    }
  }

  const FILTERS: { value: StatusFilter; label: string }[] = [
    { value: 'open', label: '待處理' },
    { value: '', label: '全部' },
    { value: 'resolved', label: '已結案' },
    { value: 'dismissed', label: '已駁回' },
  ];
  const STATUS_VIEW: Record<string, { label: string; tone: 'warn' | 'on' | 'off' }> = {
    open: { label: '待處理', tone: 'warn' },
    resolved: { label: '已結案', tone: 'on' },
    dismissed: { label: '已駁回', tone: 'off' },
  };

  return (
    <AdminShell>
      <PageHead
        title="濫用處理"
        lead="使用者從公開表單送來的檢舉。確認屬實就結案並處置，不成立就駁回。"
        actions={
          <button type="button" className="btn btn--quiet" onClick={() => setReloadTick((t) => t + 1)} disabled={loading}>
            重新整理
          </button>
        }
      />

      <div className="row row--between">
        <div className="chips" role="group" aria-label="狀態">
          {FILTERS.map((f) => (
            <button key={f.value || 'all'} type="button" className="chip" aria-pressed={status === f.value} onClick={() => setStatus(f.value)}>
              {f.label}
            </button>
          ))}
        </div>
        <select value={limit} onChange={(e) => setLimit(e.target.value)} aria-label="筆數">
          {['20', '50', '100', '500'].map((n) => (
            <option key={n} value={n}>
              最近 {n} 筆
            </option>
          ))}
        </select>
      </div>

      <div className="mt">
        {loading && <LoadingBox />}
        {error && !loading && <ErrorBox message={error} onRetry={() => setReloadTick((t) => t + 1)} testId="abuse-error" />}
        {opError && <Notice tone="err" testId="abuse-op-error">{opError}</Notice>}
        {!loading && !error && reports.length === 0 && <EmptyBox text="沒有檢舉" testId="abuse-empty" />}
        {!loading &&
          !error &&
          reports.map((r) => {
            const sv = STATUS_VIEW[r.status] ?? { label: r.status, tone: 'off' as const };
            return (
              <article key={r.id} className="section" data-testid="abuse-row">
                <div className="section__head">
                  <div className="row">
                    <Status tone={sv.tone}>{sv.label}</Status>
                    <span className="caption muted num">{fmtDateTime(r.created_at)}</span>
                    {r.target_app_id && (
                      <span className="caption">
                        應用 <span className="mono">{r.target_app_id.slice(0, 8)}</span>
                      </span>
                    )}
                    {r.target_tenant_id && (
                      <span className="caption">
                        租戶 <span className="mono">{r.target_tenant_id.slice(0, 8)}</span>
                      </span>
                    )}
                  </div>
                  <span className="caption muted">{r.reporter ?? '匿名'}</span>
                </div>
                <p className="report__reason">{r.reason}</p>
                {r.status === 'open' ? (
                  <div className="row mt">
                    <input
                      className="grow"
                      value={notes[r.id] ?? ''}
                      onChange={(e) => setNotes((n) => ({ ...n, [r.id]: e.target.value }))}
                      maxLength={2000}
                      placeholder="處理備註（選填）"
                      aria-label="處理備註"
                    />
                    <button type="button" className="btn btn--small" onClick={() => resolve(r, 'resolved')} disabled={busyId === r.id}>
                      結案
                    </button>
                    <button type="button" className="btn btn--small btn--quiet" onClick={() => resolve(r, 'dismissed')} disabled={busyId === r.id}>
                      駁回
                    </button>
                  </div>
                ) : (
                  <p className="caption muted mt">
                    {r.handled_by ? `由 ${r.handled_by} 處理` : '已處理'}
                    {r.resolved_at ? `，${fmtDateTime(r.resolved_at)}` : ''}
                  </p>
                )}
              </article>
            );
          })}
      </div>

      <Section title="告警門檻試算" hint="輸入一個用量數值，看看是否會觸發自動告警。">
        <div className="row row--top">
          <div className="field">
            <label htmlFor="al-metric">指標</label>
            <select id="al-metric" value={alertMetric} onChange={(e) => setAlertMetric(e.target.value as 'egress' | 'cpu')}>
              <option value="egress">對外流量（GiB／小時）</option>
              <option value="cpu">CPU 使用率（%）</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="al-value">數值</label>
            <input id="al-value" type="number" value={alertValue} onChange={(e) => setAlertValue(e.target.value)} placeholder={alertMetric === 'egress' ? 'GiB/h' : '%'} />
          </div>
          {alertMetric === 'cpu' && (
            <div className="field">
              <label htmlFor="al-dur">持續（分鐘）</label>
              <input id="al-dur" type="number" value={alertDuration} onChange={(e) => setAlertDuration(e.target.value)} />
            </div>
          )}
          <div className="field">
            <span className="field__label" aria-hidden="true">&nbsp;</span>
            <button type="button" className="btn btn--ghost" onClick={runAlertCheck} disabled={alertBusy}>
              {alertBusy ? '試算中…' : '試算'}
            </button>
          </div>
        </div>
        <div className="mt">
          {alertError && <Notice tone="err" testId="alert-error">{alertError}</Notice>}
          {alertResult && (
            <Notice tone={alertResult.alerted ? 'warn' : 'ok'} testId="alert-result">
              <p>
                {alertResult.alerted
                  ? `會觸發告警（門檻 ${alertResult.threshold}，數值 ${alertResult.value}）。`
                  : `不會觸發告警${alertResult.threshold != null ? `（門檻 ${alertResult.threshold}）` : ''}。`}
              </p>
              {alertResult.detail && <p className="muted">{alertResult.detail}</p>}
            </Notice>
          )}
        </div>
      </Section>
    </AdminShell>
  );
}
