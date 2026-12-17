'use client';

import { useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
import { fetchAuditLogs, ApiError, type ApiAuditLog } from '@/lib/api';

/**
 * 稽核頁 `/admin/audit`（WORKPKG-UA10 第二期拆路由，2026-12-17）。
 *
 * - GET /v1/admin/audit-logs（require_operator；limit 預設 100）→ 最新在前。
 * - 欄位：時間、actor、action、target、tenant_id（ApiAuditLog）。
 * - 即時串流在「營運」頁（SSE /v1/admin/events/stream）；本頁為 REST 清單。
 *
 * **無 mock fallback**：loading／error／empty／data 四態；錯誤如實顯示＋重試。
 */

export default function AdminAuditPage() {
  const [logs, setLogs] = useState<ApiAuditLog[]>([]);
  const [limit, setLimit] = useState('100');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const list = await fetchAuditLogs(Math.min(500, Math.max(1, Number(limit) || 100)));
        if (!cancelled) setLogs(list);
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
  }, [limit, reloadTick]);

  return (
    <AdminShell>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <h1>稽核</h1>
        <span>
          limit：
          <select value={limit} onChange={(e) => setLimit(e.target.value)} style={{ padding: 4 }} aria-label="limit">
            <option value="20">20</option>
            <option value="50">50</option>
            <option value="100">100</option>
            <option value="500">500</option>
          </select>{' '}
          <button onClick={() => setReloadTick((t) => t + 1)} disabled={loading} title="重新載入稽核日誌">
            重新載入
          </button>
        </span>
      </div>

      {loading && <LoadingBox text="載入稽核日誌（GET /v1/admin/audit-logs）…" />}
      {error && !loading && (
        <ErrorBox message={error} onRetry={() => setReloadTick((t) => t + 1)} testId="audit-error" />
      )}
      {!loading && !error && logs.length === 0 && (
        <EmptyBox
          text="尚無稽核事件（GET /v1/admin/audit-logs 回傳空清單）。"
          note="營運動作（cordon／drain／ASG 調整／rebalance／邀請／檢舉結案）會寫入 audit log；即時串流見「營運」頁。"
          testId="audit-empty"
        />
      )}

      {!loading && !error && logs.length > 0 && (
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--ink)' }}>
              <th style={{ padding: 6 }}>時間</th>
              <th style={{ padding: 6 }}>actor</th>
              <th style={{ padding: 6 }}>action</th>
              <th style={{ padding: 6 }}>target</th>
              <th style={{ padding: 6 }}>tenant</th>
            </tr>
          </thead>
          <tbody>
            {logs.map((l) => (
              <tr key={l.id} style={{ borderBottom: '1px solid var(--ink)' }} data-testid="audit-row">
                <td style={{ padding: 6, whiteSpace: 'nowrap' }}>{fmtDateTime(l.created_at)}</td>
                <td style={{ padding: 6 }}>{l.actor}</td>
                <td style={{ padding: 6 }}>{l.action}</td>
                <td style={{ padding: 6, fontSize: 12 }}>{l.target ?? '—'}</td>
                <td style={{ padding: 6, fontSize: 12 }}>{l.tenant_id ? `${l.tenant_id.slice(0, 8)}…` : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {!loading && !error && logs.length > 0 && (
        <p style={{ color: 'var(--muted)', fontSize: 13 }}>（來源：GET /v1/admin/audit-logs?limit={limit}，最新在前）</p>
      )}
    </AdminShell>
  );
}