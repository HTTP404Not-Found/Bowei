'use client';

import { useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
import {
  fetchAdminAbuseReports,
  resolveAdminAbuseReport,
  // WORKPKG-BK5：dead 函式接回 UI（告警門檻檢制）
  checkAbuseAlerts,
  ApiError,
  type ApiAdminAbuseReport,
  type ApiAlertCheck,
} from '@/lib/api';

/**
 * 濫用處理頁 `/admin/abuse`（WORKPKG-UA10 第二期拆路由，2026-12-17）。
 *
 * - 清單：GET /v1/admin/abuse-reports（require_operator；status 過濾
 *   open／resolved／dismissed，limit 1–500）→ AdminAbuseReportOut。
 * - 結案：POST /v1/admin/abuse-reports/{id}:resolve（status＝resolved／
 *   dismissed；note 選填）。非 open 檢舉回 409「檢舉已處理」→ 如實顯示。
 *
 * **無 mock fallback**：loading／error／empty／data 四態；錯誤如實顯示＋重試。
 */

type StatusFilter = '' | 'open' | 'resolved' | 'dismissed';

export default function AdminAbusePage() {
  const [reports, setReports] = useState<ApiAdminAbuseReport[]>([]);
  const [status, setStatus] = useState<StatusFilter>('');
  const [limit, setLimit] = useState('100');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  // 結案操作：忙碌中的檢舉 id＋錯誤（409 等如實顯示）
  const [busyId, setBusyId] = useState<string | null>(null);
  const [opError, setOpError] = useState<string | null>(null);
  /** 結案備註（選填，套用到下一次結案動作；≤2000 字元）。 */
  const [note, setNote] = useState('');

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
        setError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
      const updated = await resolveAdminAbuseReport(report.id, decision, note);
      // 就地更新該列（status／handled_by／resolved_at），不重載整頁
      setReports((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
    } catch (e) {
      setOpError(
        `檢舉 ${report.id.slice(0, 8)}… ${decision === 'resolved' ? '結案' : '駁回'} 失敗：${
          e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤'
        }`,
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
        setAlertError('請輸入有效的數值');
        return;
      }
      const payload: { metric: 'egress' | 'cpu'; value: number; duration_minutes?: number } = {
        metric: alertMetric,
        value,
      };
      if (alertMetric === 'cpu') {
        const dur = Number(alertDuration);
        if (!Number.isFinite(dur) || dur <= 0) {
          setAlertError('metric=cpu 時 duration_minutes 必填且需大於 0');
          return;
        }
        payload.duration_minutes = dur;
      }
      const out = await checkAbuseAlerts(payload);
      setAlertResult(out);
    } catch (e) {
      setAlertError(
        e instanceof ApiError
          ? e.status === 401
            ? '401 未登入或 token 失效'
            : e.status === 404
              ? '404 租戶尚未建立'
              : `（${e.status}）${e.message}`
          : '未知錯誤',
      );
    } finally {
      setAlertBusy(false);
    }
  }

  return (
    <AdminShell>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <h1>濫用處理</h1>
        <span>
          狀態過濾：
          <select value={status} onChange={(e) => setStatus(e.target.value as StatusFilter)} style={{ padding: 4 }} aria-label="檢舉狀態過濾">
            <option value="">全部</option>
            <option value="open">open（待處理）</option>
            <option value="resolved">resolved（已結案）</option>
            <option value="dismissed">dismissed（已駁回）</option>
          </select>{' '}
           limit：
          <select value={limit} onChange={(e) => setLimit(e.target.value)} style={{ padding: 4 }} aria-label="limit">
            <option value="20">20</option>
            <option value="50">50</option>
            <option value="100">100</option>
            <option value="500">500</option>
          </select>{' '}
          <button onClick={() => setReloadTick((t) => t + 1)} disabled={loading} title="重新載入檢舉清單">
            重新載入
          </button>
        </span>
      </div>

      {/* WORKPKG-BK5：告警門檻檢制（POST /v1/abuse/alerts/check；需 Bearer，404＝租戶尚未建立） */}
      <details style={{ margin: '12px 0', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: '8px 12px' }}>
        <summary style={{ fontSize: 13, cursor: 'pointer' }}>告警門檻檢制（egress／cpu）</summary>
        <p style={{ fontSize: 13, marginTop: 8 }}>
          指標：
          <select value={alertMetric} onChange={(e) => setAlertMetric(e.target.value as 'egress' | 'cpu')} style={{ padding: 4, marginLeft: 6 }} aria-label="告警指標">
            <option value="egress">egress（每小時出網流量，GiB）</option>
            <option value="cpu">cpu（使用率，%）</option>
          </select>{' '}
          數值：
          <input type="number" value={alertValue} onChange={(e) => setAlertValue(e.target.value)} style={{ width: 100, padding: 4, marginLeft: 6 }} aria-label="告警數值" placeholder={alertMetric === 'egress' ? 'GiB/h' : '%'} />{' '}
          {alertMetric === 'cpu' && (
            <>
              時長（分鐘）：
              <input type="number" value={alertDuration} onChange={(e) => setAlertDuration(e.target.value)} style={{ width: 80, padding: 4, marginLeft: 6 }} aria-label="CPU 時長分鐘" placeholder="必填" />{' '}
            </>
          )}
          <button onClick={runAlertCheck} disabled={alertBusy} style={{ marginLeft: 8 }}>
            {alertBusy ? '檢制中…' : '執行檢制'}
          </button>
        </p>
        {alertError && (
          <p style={{ fontSize: 13, color: 'var(--ink)', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 8 }} data-testid="alert-error">
            告警檢制失敗：{alertError}
          </p>
        )}
        {alertResult && (
          <div style={{ fontSize: 13, marginTop: 6 }} data-testid="alert-result">
            {alertResult.alerted ? (
              <p style={{ color: 'var(--ink)', fontWeight: 600, margin: '0 0 4px' }}>
                ⚠ 已觸發告警門檻：{alertResult.alert_type}（threshold {alertResult.threshold}，value {alertResult.value}）
              </p>
            ) : (
              <p style={{ color: 'var(--ok)', margin: '0 0 4px' }}>✓ 未達告警門檻（value {alertResult.value}{alertResult.threshold != null ? `／門檻 ${alertResult.threshold}` : ''}）</p>
            )}
            <p style={{ color: 'var(--muted)', margin: 0 }}>{alertResult.detail}</p>
          </div>
        )}
      </details>

      {loading && <LoadingBox text="載入檢舉清單（GET /v1/admin/abuse-reports）…" />}
      {error && !loading && (
        <ErrorBox message={error} onRetry={() => setReloadTick((t) => t + 1)} testId="abuse-error" />
      )}
      {opError && (
        <p style={{ color: 'var(--ink)', fontSize: 13, border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 10 }} data-testid="abuse-op-error">
          {opError}
        </p>
      )}
      {!loading && !error && reports.length === 0 && (
        <EmptyBox
          text="尚無檢舉（GET /v1/admin/abuse-reports 回傳空清單）。"
          note="租戶端投訴入口為公開端點 POST /v1/abuse/reports；此頁為營運者檢視與結案（require_operator）。"
          testId="abuse-empty"
        />
      )}

      {!loading && !error && reports.length > 0 && (
        <>
          <p style={{ fontSize: 13 }}>
            結案備註（選填，套用到下一次的「結案／駁回」動作，≤2000 字元）：
            <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} aria-label="結案備註" style={{ width: 320, padding: 4, marginLeft: 6 }} />
          </p>
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--ink)' }}>
                <th style={{ padding: 6 }}>時間</th>
                <th style={{ padding: 6 }}>檢舉人</th>
                <th style={{ padding: 6 }}>對象</th>
                <th style={{ padding: 6 }}>理由</th>
                <th style={{ padding: 6 }}>狀態</th>
                <th style={{ padding: 6 }}>處理紀錄</th>
                <th style={{ padding: 6 }}>動作</th>
              </tr>
            </thead>
            <tbody>
              {reports.map((r) => (
                <tr key={r.id} style={{ borderBottom: '1px solid var(--ink)' }} data-testid="abuse-row">
                  <td style={{ padding: 6, whiteSpace: 'nowrap' }}>{fmtDateTime(r.created_at)}</td>
                  <td style={{ padding: 6 }}>{r.reporter ?? '—'}</td>
                  <td style={{ padding: 6, fontSize: 12 }}>
                    {r.target_tenant_id ? `租戶：${r.target_tenant_id.slice(0, 8)}…` : ''}
                    {r.target_app_id ? `${r.target_tenant_id ? '　' : ''}應用：${r.target_app_id.slice(0, 8)}…` : ''}
                    {!r.target_tenant_id && !r.target_app_id ? '—' : ''}
                  </td>
                  <td style={{ padding: 6, maxWidth: 280, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={r.reason}>
                    {r.reason}
                  </td>
                  <td style={{ padding: 6 }}>{r.status}</td>
                  <td style={{ padding: 6, fontSize: 12 }}>
                    {r.handled_by ? `${r.handled_by}${r.resolved_at ? `（${fmtDateTime(r.resolved_at)}）` : ''}` : '—'}
                  </td>
                  <td style={{ padding: 6, whiteSpace: 'nowrap' }}>
                    {r.status === 'open' ? (
                      <>
                        <button onClick={() => resolve(r, 'resolved')} disabled={busyId === r.id} style={{ fontSize: 12, marginRight: 6 }}>
                          結案（resolved）
                        </button>
                        <button onClick={() => resolve(r, 'dismissed')} disabled={busyId === r.id} style={{ fontSize: 12 }}>
                          駁回（dismissed）
                        </button>
                        {busyId === r.id && <span style={{ color: 'var(--muted)', fontSize: 12, marginLeft: 6 }}>處理中…</span>}
                      </>
                    ) : (
                      <span style={{ color: 'var(--muted)', fontSize: 12 }}>已處理</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p style={{ color: 'var(--muted)', fontSize: 13 }}>
            （來源：GET /v1/admin/abuse-reports；結案：POST /v1/admin/abuse-reports/&#123;id&#125;:resolve——非 open 檢舉回 409 如實顯示）
          </p>
        </>
      )}
    </AdminShell>
  );
}