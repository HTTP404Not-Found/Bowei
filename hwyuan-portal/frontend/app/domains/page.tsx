'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import TenantSetup from '@/components/TenantSetup';
import {
  addAppDomain,
  ApiError,
  deleteAppDomain,
  fetchApps,
  fetchAppDomains,
  getAuthToken,
  verifyAppDomain,
  type ApiApp,
  type ApiDomain,
  type ApiDomainStatus,
} from '@/lib/api';

/**
 * 自訂網域 `/domains`（WORKPKG-BK2，2026-12-17，任務 2.4）。
 *
 * 接線（backend/app/routers/domains.py）：
 * - GET    /v1/apps/{app_id}/domains              列出（依建立時間排序）
 * - POST   /v1/apps/{app_id}/domains              新增＋開始驗證（201；422＝配額、400＝格式／重複）
 * - POST   /v1/apps/{app_id}/domains/{id}:verify  執行 TXT／CNAME 驗證
 * - DELETE /v1/apps/{app_id}/domains/{id}         移除綁定（204）
 *
 * 狀態機（backend/app/services/domains.py）：
 * pending_verification → verified（TXT `_hwyuan-verify.<domain>` 比對 token）
 * → active（CNAME 指平台 ingress＋憑證签发）；任何狀態 → failed（terminal，
 * 需刪除后重新新增才能重試）。
 *
 * 無 mock fallback：未登入顯示登入提示、404「租戶尚未建立」顯示 TenantSetup、
 * 其他錯誤如實顯示＋重試。
 */

const STATUS_LABEL: Record<ApiDomainStatus, string> = {
  pending_verification: '待驗證',
  verified: '已驗證（TXT）',
  active: '已生效',
  failed: '驗證失敗',
};

const STATUS_STYLE: Record<ApiDomainStatus, string> = {
  pending_verification: 'status',
  verified: 'status status--running',
  active: 'status status--running',
  failed: 'status',
};

function fmtTime(iso: string | null): string {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString('zh-TW', { hour12: false });
  } catch {
    return iso;
  }
}

export default function DomainsPage() {
  const [apps, setApps] = useState<ApiApp[]>([]);
  const [source, setSource] = useState<'loading' | 'unauthorized' | 'no-tenant' | 'error' | 'api'>('loading');
  const [apiError, setApiError] = useState<string | null>(null);

  const [appId, setAppId] = useState<string>('');
  const [domains, setDomains] = useState<ApiDomain[]>([]);
  const [domainsState, setDomainsState] = useState<'idle' | 'loading' | 'error'>('idle');
  const [domainsError, setDomainsError] = useState<string | null>(null);

  const [newDomain, setNewDomain] = useState('');
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);

  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (!getAuthToken()) {
      setApiError('未偵測到登入 token');
      setSource('unauthorized');
      return;
    }
    (async () => {
      try {
        const list = await fetchApps();
        if (cancelled) return;
        setApps(list);
        setSource('api');
        if (list.length > 0) setAppId(list[0].id);
      } catch (e) {
        if (cancelled) return;
        const msg = e instanceof ApiError ? e.message : '未知錯誤';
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

  const loadDomains = useCallback(async (id: string) => {
    if (!id) return;
    setDomainsState('loading');
    setDomainsError(null);
    try {
      const list = await fetchAppDomains(id);
      setDomains(list);
      setDomainsState('idle');
    } catch (e) {
      setDomainsError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
      setDomainsState('error');
    }
  }, []);

  useEffect(() => {
    if (appId) loadDomains(appId);
  }, [appId, loadDomains]);

  async function handleAdd() {
    const domain = newDomain.trim().toLowerCase();
    if (!domain || !appId) return;
    setAdding(true);
    setAddError(null);
    setActionMsg(null);
    try {
      const row = await addAppDomain(appId, domain);
      setNewDomain('');
      setActionMsg({ ok: true, text: `已新增 ${row.domain}，請依下方指示設定 DNS 后按「驗證」。` });
      await loadDomains(appId);
    } catch (e) {
      setAddError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setAdding(false);
    }
  }

  async function handleVerify(d: ApiDomain) {
    setBusyId(d.id);
    setActionMsg(null);
    try {
      const out = await verifyAppDomain(appId, d.id);
      setActionMsg({
        ok: out.status !== 'failed',
        text: `驗證 ${out.domain}：${STATUS_LABEL[out.status] ?? out.status}（${out.detail}）`,
      });
      await loadDomains(appId);
    } catch (e) {
      setActionMsg({ ok: false, text: e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤' });
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(d: ApiDomain) {
    if (!window.confirm(`确定移除 ${d.domain}？移除后需重新新增並验证。`)) return;
    setBusyId(d.id);
    setActionMsg(null);
    try {
      await deleteAppDomain(appId, d.id);
      setActionMsg({ ok: true, text: `已移除 ${d.domain}。` });
      await loadDomains(appId);
    } catch (e) {
      setActionMsg({ ok: false, text: e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤' });
    } finally {
      setBusyId(null);
    }
  }

  const selectedApp = apps.find((a) => a.id === appId);

  return (
    <AppShell>
      <div className="pagehead">
        <h1>自訂網域</h1>
        <p className="pagehead__lead">
          來源：GET／POST／DELETE /v1/apps/&#123;app_id&#125;/domains＋POST …:verify（任務 2.4）。
          每个網域綁定一個應用；新增后需完成 TXT 所有权验证與 CNAME 指向平台 ingress。
        </p>
      </div>

      {source === 'loading' && <p style={{ color: 'var(--muted)' }}>載入中…</p>}

      {source === 'unauthorized' && (
        <div className="empty">
          <h3>尚未登入</h3>
          <p>登入後即可管理應用的自訂網域。（{apiError}）</p>
          <Link href="/login" className="btn">前往登入</Link>
        </div>
      )}

      {source === 'no-tenant' && <TenantSetup />}

      {source === 'error' && (
        <div className="empty">
          <h3>無法載入應用清單</h3>
          <p>{apiError}</p>
          <button type="button" className="btn btn--ghost" onClick={() => window.location.reload()}>重試</button>
        </div>
      )}

      {source === 'api' && apps.length === 0 && (
        <div className="empty">
          <h3>尚無應用</h3>
          <p>自訂網域需綁定到一個應用；請先部署應用。</p>
          <Link href="/deploy" className="btn">從商店部署</Link>
        </div>
      )}

      {source === 'api' && apps.length > 0 && (
        <>
          <div style={{ display: 'flex', gap: 12, alignItems: 'center', margin: '12px 0', flexWrap: 'wrap' }}>
            <label style={{ fontSize: 13 }}>
              應用：
              {' '}
              <select
                value={appId}
                onChange={(e) => setAppId(e.target.value)}
                style={{ padding: 4 }}
                aria-label="選擇應用"
              >
                {apps.map((a) => (
                  <option key={a.id} value={a.id}>{a.name}</option>
                ))}
              </select>
            </label>
            {selectedApp && (
              <span style={{ color: 'var(--muted)', fontSize: 12 }}>
                子網域：{selectedApp.subdomain ? `${selectedApp.subdomain}.apps.hwyuan.uk` : '未配置'}
              </span>
            )}
          </div>

          <div style={{ display: 'flex', gap: 8, margin: '12px 0', flexWrap: 'wrap' }}>
            <input
              type="text"
              value={newDomain}
              onChange={(e) => setNewDomain(e.target.value)}
              placeholder="example.com（小寫、不含 http://）"
              aria-label="新網域"
              style={{ padding: 6, minWidth: 280 }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') handleAdd();
              }}
            />
            <button type="button" className="btn btn--small" onClick={handleAdd} disabled={adding || !newDomain.trim()}>
              {adding ? '新增中…' : '新增網域'}
            </button>
          </div>
          {addError && (
            <p className="notice notice--err" style={{ fontSize: 13 }}>新增失敗：{addError}</p>
          )}
          {actionMsg && (
            <p className={actionMsg.ok ? 'notice notice--ok' : 'notice notice--err'} style={{ fontSize: 13 }}>
              {actionMsg.text}
            </p>
          )}

          {domainsState === 'loading' && <p style={{ color: 'var(--muted)' }}>載入網域清單…</p>}
          {domainsState === 'error' && (
            <div className="empty">
              <h3>無法載入網域清單</h3>
              <p>{domainsError}</p>
              <button type="button" className="btn btn--ghost" onClick={() => loadDomains(appId)}>重試</button>
            </div>
          )}

          {domainsState === 'idle' && domains.length === 0 && (
            <div className="empty">
              <h3>此應用尚無自訂網域</h3>
              <p>在上方輸入欄新增網域（如 www.example.com），系统会配發 TXT 验证 token。</p>
            </div>
          )}

          {domainsState === 'idle' && domains.length > 0 && (
            <div className="table-scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th>網域</th>
                    <th>狀態</th>
                    <th>TXT 驗證時間</th>
                    <th>CNAME 驗證時間</th>
                    <th>憑證</th>
                    <th>最近錯誤</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {domains.map((d) => (
                    <tr key={d.id}>
                      <td>
                        <strong>{d.domain}</strong>
                        {d.status !== 'active' && (
                          <details style={{ marginTop: 4 }}>
                            <summary style={{ fontSize: 12, cursor: 'pointer', color: 'var(--muted)' }}>
                              DNS 設定指示
                            </summary>
                            <div style={{ fontSize: 12, marginTop: 4, lineHeight: 1.7 }}>
                              1. TXT 所有权验证：新增 records
                              <br />
                              <code>… 名稱：<code>_hwyuan-verify.{d.domain}</code>，類型：TXT，值：<code>{d.verification_token}</code></code>
                              <br />
                              2. CNAME：把 <code>{d.domain}</code> 指向平台 ingress 目標（见部署文件；
                              未設定時驗證會失敗並显示原因）。
                              <br />
                              3. 設定完成後按「驗證」（TXT 通過→verified；CNAME＋憑證通過→active）。
                            </div>
                          </details>
                        )}
                      </td>
                      <td>
                        <span className={STATUS_STYLE[d.status] ?? 'status'}>
                          {STATUS_LABEL[d.status] ?? d.status}
                        </span>
                      </td>
                      <td>{fmtTime(d.txt_verified_at)}</td>
                      <td>{fmtTime(d.cname_verified_at)}</td>
                      <td style={{ fontSize: 12 }}>{d.certificate_ref ?? '—'}</td>
                      <td style={{ fontSize: 12, maxWidth: 220 }}>{d.last_error ?? '—'}</td>
                      <td style={{ whiteSpace: 'nowrap' }}>
                        <button
                          type="button"
                          className="btn btn--small"
                          onClick={() => handleVerify(d)}
                          disabled={busyId === d.id || d.status === 'active'}
                          title="執行 TXT／CNAME 驗證"
                        >
                          {busyId === d.id ? '處理中…' : '驗證'}
                        </button>{' '}
                        <button
                          type="button"
                          className="btn btn--small btn--ghost"
                          onClick={() => handleDelete(d)}
                          disabled={busyId === d.id}
                        >
                          刪除
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </AppShell>
  );
}