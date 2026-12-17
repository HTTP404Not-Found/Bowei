'use client';

import { useEffect, useMemo, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
import { PageHead } from '@/components/ui';
import { fetchAuditLogs, type ApiAuditLog } from '@/lib/api';

/**
 * 稽核紀錄：GET /v1/admin/audit-logs（最新在前，上限 500）。即時事件在總覽頁。
 */

export default function AdminAuditPage() {
  const [logs, setLogs] = useState<ApiAuditLog[]>([]);
  const [limit, setLimit] = useState('100');
  const [filter, setFilter] = useState('');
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
        if (!cancelled) setError(e instanceof Error ? e.message : '發生錯誤。');
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [limit, reloadTick]);

  const visible = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return logs;
    return logs.filter((l) => `${l.actor} ${l.action} ${l.target ?? ''} ${l.tenant_id ?? ''}`.toLowerCase().includes(q));
  }, [logs, filter]);

  return (
    <AdminShell>
      <PageHead
        title="稽核紀錄"
        lead="封鎖、排空、群組調整、重新平衡、邀請、檢舉處理等操作都會記錄在這裡。"
        actions={
          <button type="button" className="btn btn--quiet" onClick={() => setReloadTick((t) => t + 1)} disabled={loading}>
            重新整理
          </button>
        }
      />

      <div className="row">
        <input
          type="search"
          className="grow"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="篩選操作者、動作或對象"
          aria-label="篩選稽核紀錄"
        />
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
        {error && !loading && <ErrorBox message={error} onRetry={() => setReloadTick((t) => t + 1)} testId="audit-error" />}
        {!loading && !error && logs.length === 0 && <EmptyBox text="還沒有稽核紀錄" testId="audit-empty" />}
        {!loading && !error && logs.length > 0 && visible.length === 0 && <EmptyBox text={`沒有符合「${filter}」的紀錄`} />}
        {!loading && !error && visible.length > 0 && (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>時間</th>
                  <th>動作</th>
                  <th>對象</th>
                  <th>操作者</th>
                  <th>租戶</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((l) => (
                  <tr key={l.id} data-testid="audit-row">
                    <td className="nowrap tnum">{fmtDateTime(l.created_at)}</td>
                    <td className="mono strong">{l.action}</td>
                    <td className="mono">{l.target ?? '—'}</td>
                    <td className="mono muted">{l.actor}</td>
                    <td className="mono muted" title={l.tenant_id ?? undefined}>
                      {l.tenant_id ? `${l.tenant_id.slice(0, 8)}…` : '平台'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </AdminShell>
  );
}
