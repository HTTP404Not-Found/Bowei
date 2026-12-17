'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import TenantSetup from '@/components/TenantSetup';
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
 * 帳號與資料 `/account`（WORKPKG-BK4，2026-12-17）。
 *
 * 接線（backend/app/routers/account.py）：
 * - GET /v1/tenants/me              租戶自身資料（名稱／namespace／信任等級／配額）
 * - GET /v1/export                  租戶資料匯出（apps／settings／audit／usage／builds；不含任何秘密素材）
 * - GET /v1/tenants/me/audit-logs   租戶自身稽核紀錄（limit 上限 1000）
 *
 * 誠實原則（無 mock）：未登入顯示登入提示、404「租戶尚未建立」顯示 TenantSetup、
 * 其他錯誤如實顯示＋重試；匯出以浏览器原生 Blob 下載 JSON，數值不 fabrication。
 */

type Source = 'loading' | 'unauthorized' | 'no-tenant' | 'error' | 'api';

const TRUST_LABEL: Record<string, string> = {
  new: '新帳號',
  standard: '標準',
  trusted: '可信賴',
};

function fmtTime(iso: string | null): string {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString('zh-TW', { hour12: false });
  } catch {
    return iso;
  }
}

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
      setApiError('未偵測到登入 token');
      setSource('unauthorized');
      return;
    }
    setSource('loading');
    try {
      const t = await fetchMyTenant();
      setTenant(t);
      setSource('api');
    } catch (e) {
      const msg = e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤';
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
      setAuditError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
      setAuditState('error');
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!getAuthToken()) {
        if (cancelled) return;
        setApiError('未偵測到登入 token');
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
        const msg = e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤';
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
        text: `匯出完成：apps ${data.apps.length} 筆、audit ${data.audit_logs.length} 筆、builds ${data.builds.length} 筆（不含任何秘密素材）。`,
      });
    } catch (e) {
      setExportMsg({ ok: false, text: `匯出失敗：${e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤'}` });
    } finally {
      setExporting(false);
    }
  }

  return (
    <AppShell>
      <h1>帳號與資料</h1>
      <p style={{ color: 'var(--muted)', fontSize: 13 }}>
        來源：GET /v1/tenants/me、GET /v1/export、GET /v1/tenants/me/audit-logs（WORKPKG-BK4）。
      </p>

      {source === 'loading' && <p style={{ color: 'var(--muted)' }}>載入帳號資料…</p>}

      {source === 'unauthorized' && (
        <div className="empty">
          <h3>尚未登入</h3>
          <p>登入後即可檢視帳號資料、匯出與稽核紀錄。（{apiError}）</p>
          <Link href="/login" className="btn">前往登入</Link>
        </div>
      )}

      {source === 'no-tenant' && <TenantSetup />}

      {source === 'error' && (
        <div className="empty">
          <h3>無法載入帳號資料</h3>
          <p>{apiError}</p>
          <button type="button" className="btn btn--ghost" onClick={loadTenant}>重試</button>
        </div>
      )}

      {source === 'api' && tenant && (
        <>
          {/* ---------- 帳號資訊 ---------- */}
          <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 16 }}>
            <h2>帳號</h2>
            <dl style={{ display: 'grid', gridTemplateColumns: '140px 1fr', rowGap: 6, fontSize: 14 }}>
              <dt>使用者名稱</dt><dd>{tenant.username}</dd>
              <dt>Namespace</dt><dd style={{ fontFamily: 'monospace' }}>{tenant.namespace}</dd>
              <dt>信任等級</dt><dd>{TRUST_LABEL[tenant.trust_level] ?? tenant.trust_level}</dd>
              <dt>配額</dt>
              <dd>
                應用 {tenant.quota_apps} 個／CPU {tenant.quota_cpu} millicores／記憶體 {tenant.quota_memory_mb} MB
              </dd>
              <dt>建立時間</dt><dd>{fmtTime(tenant.created_at)}</dd>
            </dl>
          </section>

          {/* ---------- 資料匯出 ---------- */}
          <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 16 }}>
            <h2>資料匯出</h2>
            <p style={{ fontSize: 13, color: 'var(--muted)' }}>
              GET /v1/export 彙出租戶自身資料（apps／settings／audit_logs／usage／builds）；
              後端保證不含任何秘密素材（憑證只以 secret_ref 呈現）。下載為 JSON 檔案。
            </p>
            <button type="button" className="btn" onClick={handleExport} disabled={exporting}>
              {exporting ? '匯出中…' : '匯出我的資料（JSON）'}
            </button>
            {exportMsg && (
              <p className={exportMsg.ok ? 'notice notice--ok' : 'notice notice--err'} style={{ fontSize: 13, marginTop: 8 }}>
                {exportMsg.text}
              </p>
            )}
            {exportData && (
              <dl style={{ display: 'grid', gridTemplateColumns: '140px 1fr', rowGap: 4, fontSize: 13, marginTop: 8 }}>
                <dt>本次匯出內容</dt>
                <dd>
                  apps {exportData.apps.length} 筆／settings{' '}
                  {Object.keys(exportData.settings).length} 欄／audit {exportData.audit_logs.length} 筆／
                  builds {exportData.builds.length} 筆／usage{' '}
                  {typeof exportData.usage === 'object' && exportData.usage !== null
                    ? Object.keys(exportData.usage).length
                    : 0}{' '}
                  欄
                </dd>
              </dl>
            )}
          </section>

          {/* ---------- 稽核紀錄 ---------- */}
          <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
            <h2>我的稽核紀錄</h2>
            <p style={{ fontSize: 13, color: 'var(--muted)' }}>
              GET /v1/tenants/me/audit-logs——僅含租戶自身範圍之事件（不含平台內部條目）；limit 上限 1000。
            </p>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 12 }}>
              <label style={{ fontSize: 13 }}>
                顯示筆數：
                {' '}
                <select
                  value={auditLimit}
                  onChange={(e) => {
                    const n = Number(e.target.value);
                    setAuditLimit(n);
                    loadAudit(n);
                  }}
                  style={{ padding: 4 }}
                  aria-label="稽核紀錄顯示筆數"
                >
                  {[20, 50, 100, 200, 500, 1000].map((n) => (
                    <option key={n} value={n}>{n}</option>
                  ))}
                </select>
              </label>
              <button type="button" className="btn btn--ghost btn--small" onClick={() => loadAudit(auditLimit)} disabled={auditState === 'loading'}>
                {auditState === 'loading' ? '載入中…' : '重新整理'}
              </button>
              {auditCount !== null && <span style={{ color: 'var(--muted)', fontSize: 12 }}>共 {auditCount} 筆</span>}
            </div>

            {auditState === 'error' && (
              <div className="empty">
                <h3>無法載入稽核紀錄</h3>
                <p>{auditError}</p>
                <button type="button" className="btn btn--ghost" onClick={() => loadAudit(auditLimit)}>重試</button>
              </div>
            )}

            {auditState === 'idle' && auditLogs.length === 0 && (
              <div className="empty">
                <h3>尚無稽核紀錄</h3>
                <p>部署、刪除、憑證變更等操作會記錄在此。</p>
              </div>
            )}

            {auditState === 'idle' && auditLogs.length > 0 && (
              <div className="table-scroll">
                <table className="table">
                  <thead>
                    <tr>
                      <th>時間</th>
                      <th>操作者</th>
                      <th>動作</th>
                      <th>對象</th>
                    </tr>
                  </thead>
                  <tbody>
                    {auditLogs.map((log) => (
                      <tr key={log.id}>
                        <td style={{ whiteSpace: 'nowrap' }}>{fmtTime(log.created_at)}</td>
                        <td style={{ fontFamily: 'monospace', fontSize: 12 }}>{log.actor}</td>
                        <td style={{ fontFamily: 'monospace', fontSize: 12 }}>{log.action}</td>
                        <td style={{ fontFamily: 'monospace', fontSize: 12 }}>
                          {log.target ?? <span style={{ color: 'var(--muted)' }}>—</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </AppShell>
  );
}