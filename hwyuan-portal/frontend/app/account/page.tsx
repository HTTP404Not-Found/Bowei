'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import TenantSetup from '@/components/TenantSetup';
import PhoneVerification from '@/components/PhoneVerification';
import { Empty, KV, Loading, Notice, PageHead, Section, fmtDate } from '@/components/ui';
import {
  fetchMyAuditLogs,
  fetchMyExport,
  fetchMyTenant,
  getAuthToken,
  ApiError,
  type ApiAuditLogRow,
  type ApiExportOut,
  type ApiTenantMe,
} from '@/lib/api';

/**
 * 帳號與資料：GET /v1/tenants/me、GET /v1/export（JSON 下載，不含秘密素材）、
 * GET /v1/tenants/me/audit-logs（上限 1000 筆）。
 */

type Source = 'loading' | 'unauthorized' | 'no-tenant' | 'error' | 'api';

const TRUST_LABEL: Record<string, string> = {
  new: '新帳號',
  standard: '標準',
  trusted: '可信賴',
};


export default function AccountPage() {
  const [tenant, setTenant] = useState<ApiTenantMe | null>(null);
  const [source, setSource] = useState<Source>('loading');
  const [apiError, setApiError] = useState<string | null>(null);

  // 匯出
  const [exporting, setExporting] = useState(false);
  const [exportMsg, setExportMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [exportData, setExportData] = useState<ApiExportOut | null>(null);

  // 審計
  const [auditLimit, setAuditLimit] = useState(100);
  const [auditState, setAuditState] = useState<'idle' | 'loading' | 'error'>('idle');
  const [auditError, setAuditError] = useState<string | null>(null);
  const [auditLogs, setAuditLogs] = useState<ApiAuditLogRow[]>([]);
  const [auditCount, setAuditCount] = useState<number | null>(null);

  const loadTenant = useCallback(async () => {
    if (!getAuthToken()) {
      setSource('unauthorized');
      return;
    }
    setSource('loading');
    try {
      const t = await fetchMyTenant();
      setTenant(t);
      setSource('api');
    } catch (e) {
      const msg = e instanceof Error ? e.message : '無法載入帳號資料。';
      setApiError(msg);
      if (e instanceof ApiError && e.status === 401) setSource('unauthorized');
      else if (e instanceof ApiError && e.status === 404 && e.detail.includes('租戶尚未建立')) setSource('no-tenant');
      else setSource('error');
    }
  }, []);

  const loadAudit = useCallback(async (limit: number) => {
    setAuditState('loading');
    setAuditError(null);
    try {
      const res = await fetchMyAuditLogs(limit);
      setAuditLogs(res.logs);
      setAuditCount(res.count);
      setAuditState('idle');
    } catch (e) {
      setAuditError(e instanceof Error ? e.message : '無法載入紀錄。');
      setAuditState('error');
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!getAuthToken()) {
        if (cancelled) return;
        setSource('unauthorized');
        return;
      }
      try {
        const t = await fetchMyTenant();
        if (cancelled) return;
        setTenant(t);
        setSource('api');
        const res = await fetchMyAuditLogs(100);
        if (cancelled) return;
        setAuditLogs(res.logs);
        setAuditCount(res.count);
      } catch (e) {
        if (cancelled) return;
        const msg = e instanceof Error ? e.message : '無法載入帳號資料。';
        setApiError(msg);
        if (e instanceof ApiError && e.status === 401) setSource('unauthorized');
        else if (e instanceof ApiError && e.status === 404 && e.detail.includes('租戶尚未建立')) setSource('no-tenant');
        else setSource('error');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleExport() {
    setExporting(true);
    setExportMsg(null);
    try {
      const data = await fetchMyExport();
      setExportData(data);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `hwyuan-export-${tenant?.username ?? 'tenant'}-${new Date().toISOString().slice(0, 10)}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setExportMsg({
        ok: true,
        text: `已下載：${data.apps.length} 個應用、${data.builds.length} 筆建置、${data.audit_logs.length} 筆操作紀錄。`,
      });
    } catch (e) {
      setExportMsg({ ok: false, text: `匯出失敗：${e instanceof Error ? e.message : '請稍後再試'}` });
    } finally {
      setExporting(false);
    }
  }

  return (
    <AppShell>
      <PageHead title="帳號與資料" lead="你的帳號空間、配額，以及所有操作紀錄。" />

      {source === 'loading' && <Loading />}
      {source === 'unauthorized' && (
        <Empty title="登入後查看帳號資料" action={<Link href="/login" className="btn">登入</Link>}>
          {apiError ?? undefined}
        </Empty>
      )}
      {source === 'no-tenant' && <TenantSetup />}
      {source === 'error' && (
        <Empty title="無法載入帳號資料" action={<button type="button" className="btn btn--ghost" onClick={loadTenant}>重試</button>}>
          {apiError}
        </Empty>
      )}

      {source === 'api' && tenant && (
        <>
          <Section flush>
            <div className="split">
              <KV
                rows={[
                  ['帳號名稱', <span key="u" className="mono">{tenant.username}</span>],
                  ['帳號等級', TRUST_LABEL[tenant.trust_level] ?? tenant.trust_level],
                  ['應用上限', `${tenant.quota_apps} 個`],
                  ['CPU 上限', `${tenant.quota_cpu / 1000} vCPU`],
                  ['記憶體上限', `${tenant.quota_memory_mb} MB`],
                  ['建立時間', fmtDate(tenant.created_at)],
                ]}
              />
              <aside className="panel stack--tight">
                <h3>下載我的資料</h3>
                <p className="caption muted">包含應用設定、用量、建置與操作紀錄，格式為 JSON。不含任何密碼或憑證內容。</p>
                <div className="form-actions">
                  <button type="button" className="btn btn--ghost" onClick={handleExport} disabled={exporting}>
                    {exporting ? '準備中…' : '下載'}
                  </button>
                </div>
                {exportMsg && <Notice tone={exportMsg.ok ? 'ok' : 'err'}>{exportMsg.text}</Notice>}
                {tenant.trust_level === 'new' && (
                  <>
                    <h3 className="mt">驗證手機，升級帳號</h3>
                    <p className="caption muted">新帳號只能使用最小方案。驗證手機後可以選擇更多方案。</p>
                    <PhoneVerification onVerified={loadTenant} />
                  </>
                )}
              </aside>
            </div>
          </Section>

          <Section
            title="操作紀錄"
            hint="部署、刪除、憑證變更等操作都會記錄在這裡。"
            actions={
              <>
                {auditCount !== null && <span className="caption muted">共 {auditCount} 筆</span>}
                <select
                  value={auditLimit}
                  onChange={(e) => {
                    const n = Number(e.target.value);
                    setAuditLimit(n);
                    loadAudit(n);
                  }}
                  aria-label="顯示筆數"
                >
                  {[20, 50, 100, 200, 500, 1000].map((n) => (
                    <option key={n} value={n}>
                      最近 {n} 筆
                    </option>
                  ))}
                </select>
                <button type="button" className="btn btn--quiet btn--small" onClick={() => loadAudit(auditLimit)} disabled={auditState === 'loading'}>
                  重新整理
                </button>
              </>
            }
          >
            {auditState === 'loading' && <Loading />}
            {auditState === 'error' && (
              <Notice tone="err" action={<button type="button" className="btn btn--quiet btn--small" onClick={() => loadAudit(auditLimit)}>重試</button>}>
                {auditError}
              </Notice>
            )}
            {auditState === 'idle' && auditLogs.length === 0 && <Empty title="還沒有操作紀錄" />}
            {auditState === 'idle' && auditLogs.length > 0 && (
              <div className="table-scroll">
                <table className="table">
                  <thead>
                    <tr>
                      <th>時間</th>
                      <th>動作</th>
                      <th>對象</th>
                      <th>操作者</th>
                    </tr>
                  </thead>
                  <tbody>
                    {auditLogs.map((log) => (
                      <tr key={log.id}>
                        <td className="nowrap tnum">{fmtDate(log.created_at)}</td>
                        <td className="mono">{log.action}</td>
                        <td className="mono">{log.target ?? '—'}</td>
                        <td className="mono muted">{log.actor}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Section>
        </>
      )}
    </AppShell>
  );
}
