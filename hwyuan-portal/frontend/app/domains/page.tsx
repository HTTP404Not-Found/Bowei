'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import TenantSetup from '@/components/TenantSetup';
import { Empty, Loading, Notice, PageHead, Section, Status, fmtDate } from '@/components/ui';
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
 * 自訂網域：GET／POST／DELETE /v1/apps/{app_id}/domains、POST …/{id}:verify。
 * 狀態：pending_verification →（TXT 通過）verified →（CNAME＋憑證）active；failed 需刪除後重新新增。
 * CNAME 目標由後端設定（CUSTOM_DOMAIN_CNAME_TARGET），驗證失敗訊息會帶出正確目標。
 */

const STATUS_LABEL: Record<ApiDomainStatus, string> = {
  pending_verification: '等待驗證',
  verified: '擁有權已確認',
  active: '已生效',
  failed: '驗證失敗',
};

const STATUS_TONE: Record<ApiDomainStatus, 'on' | 'busy' | 'warn' | 'down'> = {
  pending_verification: 'warn',
  verified: 'busy',
  active: 'on',
  failed: 'down',
};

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
        setApiError(e instanceof Error ? e.message : '無法載入應用清單。');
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
      setDomains(await fetchAppDomains(id));
      setDomainsState('idle');
    } catch (e) {
      setDomainsError(e instanceof Error ? e.message : '無法載入網域。');
      setDomainsState('error');
    }
  }, []);

  useEffect(() => {
    if (appId) loadDomains(appId);
  }, [appId, loadDomains]);

  async function handleAdd(e?: React.FormEvent) {
    e?.preventDefault();
    const domain = newDomain.trim().toLowerCase().replace(/^https?:\/\//, '').replace(/\/.*$/, '');
    if (!domain || !appId) return;
    setAdding(true);
    setAddError(null);
    setActionMsg(null);
    try {
      const row = await addAppDomain(appId, domain);
      setNewDomain('');
      setActionMsg({ ok: true, text: `已新增 ${row.domain}。照下方步驟設定 DNS，完成後按「驗證」。` });
      await loadDomains(appId);
    } catch (err) {
      setAddError(err instanceof Error ? err.message : '新增失敗。');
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
        text: `${out.domain}：${STATUS_LABEL[out.status] ?? out.status}。${out.detail ?? ''}`,
      });
      await loadDomains(appId);
    } catch (err) {
      setActionMsg({ ok: false, text: err instanceof Error ? err.message : '驗證失敗。' });
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(d: ApiDomain) {
    if (!window.confirm(`確定移除 ${d.domain}？之後要重新新增並驗證。`)) return;
    setBusyId(d.id);
    setActionMsg(null);
    try {
      await deleteAppDomain(appId, d.id);
      setActionMsg({ ok: true, text: `已移除 ${d.domain}。` });
      await loadDomains(appId);
    } catch (err) {
      setActionMsg({ ok: false, text: err instanceof Error ? err.message : '移除失敗。' });
    } finally {
      setBusyId(null);
    }
  }

  const selectedApp = apps.find((a) => a.id === appId);

  return (
    <AppShell>
      <PageHead
        title="自訂網域"
        lead="用自己的網域開啟應用。新增網域後設定兩筆 DNS 紀錄，平台確認擁有權後會自動申請 https 憑證。"
      />

      {source === 'loading' && <Loading />}

      {source === 'unauthorized' && (
        <Empty title="登入後管理自訂網域" action={<Link href="/login" className="btn">登入</Link>}>
          {apiError ?? undefined}
        </Empty>
      )}

      {source === 'no-tenant' && <TenantSetup />}

      {source === 'error' && (
        <Empty
          title="無法載入應用清單"
          action={
            <button type="button" className="btn btn--ghost" onClick={() => window.location.reload()}>
              重試
            </button>
          }
        >
          {apiError}
        </Empty>
      )}

      {source === 'api' && apps.length === 0 && (
        <Empty title="先部署一個應用" action={<Link href="/" className="btn">到商店</Link>}>
          自訂網域要綁定到應用上。
        </Empty>
      )}

      {source === 'api' && apps.length > 0 && (
        <>
          <Section flush>
            <div className="panel">
              <form className="row row--top" onSubmit={handleAdd}>
                <div className="field">
                  <label htmlFor="app">應用</label>
                  <select id="app" value={appId} onChange={(e) => setAppId(e.target.value)}>
                    {apps.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field grow">
                  <label htmlFor="new-domain">網域</label>
                  <input
                    id="new-domain"
                    value={newDomain}
                    onChange={(e) => setNewDomain(e.target.value)}
                    placeholder="www.example.com"
                    autoComplete="off"
                    spellCheck={false}
                  />
                  <span className="field__hint">
                    目前網址：
                    {selectedApp?.subdomain ? <span className="mono">{selectedApp.subdomain}</span> : '這個應用不對外'}
                  </span>
                </div>
                <div className="field">
                  <span className="field__label" aria-hidden="true">&nbsp;</span>
                  <button type="submit" className="btn" disabled={adding || !newDomain.trim()}>
                    {adding ? '新增中…' : '新增網域'}
                  </button>
                </div>
              </form>
            </div>
          </Section>

          {addError && <Notice tone="err">{addError}</Notice>}
          {actionMsg && <Notice tone={actionMsg.ok ? 'ok' : 'err'}>{actionMsg.text}</Notice>}

          <Section title={selectedApp ? `${selectedApp.name} 的網域` : '網域'}>
            {domainsState === 'loading' && <Loading />}
            {domainsState === 'error' && (
              <Notice
                tone="err"
                action={
                  <button type="button" className="btn btn--quiet btn--small" onClick={() => loadDomains(appId)}>
                    重試
                  </button>
                }
              >
                {domainsError}
              </Notice>
            )}
            {domainsState === 'idle' && domains.length === 0 && (
              <Empty title="這個應用還沒有自訂網域">在上方輸入網域，例如 www.example.com。</Empty>
            )}
            {domainsState === 'idle' &&
              domains.map((d) => (
                <article key={d.id} className="section">
                  <div className="section__head">
                    <div className="row">
                      <h3 className="mono">{d.domain}</h3>
                      <Status tone={STATUS_TONE[d.status] ?? 'off'}>{STATUS_LABEL[d.status] ?? d.status}</Status>
                    </div>
                    <div className="row row--tight">
                      {d.status !== 'active' && d.status !== 'failed' && (
                        <button type="button" className="btn btn--small" onClick={() => handleVerify(d)} disabled={busyId === d.id}>
                          {busyId === d.id ? '驗證中…' : '驗證'}
                        </button>
                      )}
                      <button type="button" className="btn btn--small btn--quiet" onClick={() => handleDelete(d)} disabled={busyId === d.id}>
                        移除
                      </button>
                    </div>
                  </div>

                  {d.last_error && <Notice tone="err">{d.last_error}</Notice>}
                  {d.status === 'failed' && <p className="caption muted">驗證失敗後需要移除再重新新增。</p>}

                  {d.status !== 'active' && d.status !== 'failed' && (
                    <ol className="stack--tight">
                      <li>
                        <p>在 DNS 新增一筆 TXT 紀錄，證明網域是你的：</p>
                        <div className="table-scroll">
                          <table className="table">
                            <thead>
                              <tr>
                                <th>類型</th>
                                <th>名稱</th>
                                <th>值</th>
                              </tr>
                            </thead>
                            <tbody>
                              <tr>
                                <td>TXT</td>
                                <td className="mono">_hwyuan-verify.{d.domain}</td>
                                <td className="mono">{d.verification_token}</td>
                              </tr>
                            </tbody>
                          </table>
                        </div>
                      </li>
                      <li>
                        <p>
                          在 DNS 新增一筆 CNAME 紀錄，把 <span className="mono">{d.domain}</span> 指向平台入口：
                        </p>
                        <div className="table-scroll">
                          <table className="table">
                            <thead>
                              <tr>
                                <th>類型</th>
                                <th>名稱</th>
                                <th>值</th>
                              </tr>
                            </thead>
                            <tbody>
                              <tr>
                                <td>CNAME</td>
                                <td className="mono">{d.domain}</td>
                                <td className="mono">{d.cname_target || '（平台入口目標未設定）'}</td>
                              </tr>
                            </tbody>
                          </table>
                        </div>
                      </li>
                      {d.cert_validation_name && (
                        <li>
                          <p>憑證驗證進行中：請在 DNS 新增以下 CNAME（ACM）：</p>
                          <div className="table-scroll">
                            <table className="table">
                              <thead>
                                <tr>
                                  <th>類型</th>
                                  <th>名稱</th>
                                  <th>值</th>
                                </tr>
                              </thead>
                              <tbody>
                                <tr>
                                  <td>CNAME</td>
                                  <td className="mono">{d.cert_validation_name}</td>
                                  <td className="mono">{d.cert_validation_value}</td>
                                </tr>
                              </tbody>
                            </table>
                          </div>
                        </li>
                      )}
                      <li>
                        <p>DNS 生效通常要幾分鐘，設定好後按「驗證」。</p>
                      </li>
                    </ol>
                  )}

                  {(d.txt_verified_at || d.cname_verified_at || d.certificate_ref) && (
                    <p className="caption muted">
                      擁有權確認 {fmtDate(d.txt_verified_at)}
                      <span className="sep" />
                      指向確認 {fmtDate(d.cname_verified_at)}
                      <span className="sep" />
                      憑證{' '}
                      {d.certificate_ref
                        ? d.cert_status === 'ISSUED'
                          ? '已簽發'
                          : '驗證中'
                        : '尚未簽發'}
                    </p>
                  )}
                </article>
              ))}
          </Section>
        </>
      )}
    </AppShell>
  );
}
