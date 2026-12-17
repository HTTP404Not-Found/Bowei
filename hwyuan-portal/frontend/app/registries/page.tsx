'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import TenantSetup from '@/components/TenantSetup';
import {
  deleteRegistry,
  deleteRegistryCredentials,
  fetchRegistries,
  fetchRegistryCredentials,
  getAuthToken,
  putRegistryCredentials,
  ApiError,
  type ApiRegistry,
  type ApiRegistryCredentialStatus,
} from '@/lib/api';

/**
 * 私有 Registry 管理 `/registries`（WORKPKG-BK4，2026-12-17）。
 *
 * 接線（backend/app/routers/registry_credentials.py、registries.py）：
 * - GET    /v1/registries                              私有 registry 清單
 * - GET    /v1/registries/{id}/credentials             憑證狀態（永不回傳明文）
 * - PUT    /v1/registries/{id}/credentials             寫入／更新憑證（明文只存入 Secrets Manager）
 * - DELETE /v1/registries/{id}/credentials             revoke 憑證（冪等；刪除後不能再用）
 * - DELETE /v1/registries/{id}                         刪除 registry（204）
 *
 * 誠實原則（無 mock）：未登入顯示登入提示、404「租戶尚未建立」顯示 TenantSetup、
 * 其他錯誤如實顯示＋重試；憑證只顯示狀態（exists／revoked／secret_ref），
 * 明文欄位送出後即清空，畫面永不顯示任何明文密碼。
 */

type Source = 'loading' | 'unauthorized' | 'no-tenant' | 'error' | 'api';

function fmtTime(iso: string | null): string {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString('zh-TW', { hour12: false });
  } catch {
    return iso;
  }
}

export default function RegistriesPage() {
  const [registries, setRegistries] = useState<ApiRegistry[]>([]);
  const [source, setSource] = useState<Source>('loading');
  const [apiError, setApiError] = useState<string | null>(null);

  // 每條 registry 的憑證狀態（lazy：展開時才 fetch）
  const [credStatus, setCredStatus] = useState<Record<string, ApiRegistryCredentialStatus | 'loading' | 'error'>>({});
  const [credError, setCredError] = useState<Record<string, string>>({});

  // PUT 表單（每條 registry 一組；selectedId 展開哪一條的表單）
  const [formRegId, setFormRegId] = useState<string | null>(null);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [putting, setPutting] = useState(false);

  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = useCallback(async () => {
    if (!getAuthToken()) {
      setApiError('未偵測到登入 token');
      setSource('unauthorized');
      return;
    }
    setSource('loading');
    try {
      const list = await fetchRegistries();
      setRegistries(list);
      setSource('api');
    } catch (e) {
      const msg = e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤';
      setApiError(msg);
      if (e instanceof ApiError && e.status === 401) setSource('unauthorized');
      else if (e instanceof ApiError && e.status === 404 && e.detail.includes('租戶尚未建立')) setSource('no-tenant');
      else setSource('error');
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
        const list = await fetchRegistries();
        if (cancelled) return;
        setRegistries(list);
        setSource('api');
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

  const loadCredStatus = useCallback(async (regId: string) => {
    setCredStatus((s) => ({ ...s, [regId]: 'loading' }));
    setCredError((s) => ({ ...s, [regId]: '' }));
    try {
      const st = await fetchRegistryCredentials(regId);
      setCredStatus((s) => ({ ...s, [regId]: st }));
    } catch (e) {
      setCredStatus((s) => ({ ...s, [regId]: 'error' }));
      setCredError((s) => ({ ...s, [regId]: e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤' }));
    }
  }, []);

  async function handlePut(regId: string) {
    if (!username.trim() || !password) return;
    setPutting(true);
    setActionMsg(null);
    try {
      const st = await putRegistryCredentials(regId, { username: username.trim(), password });
      setCredStatus((s) => ({ ...s, [regId]: st }));
      setUsername('');
      setPassword(''); // 明文送出後即清空，永不驻留画面
      setFormRegId(null);
      setActionMsg({ ok: true, text: `憑證已寫入 Secrets Manager（secret_ref：${st.secret_ref || '—'}）；此頁不再顯示明文。` });
    } catch (e) {
      setActionMsg({ ok: false, text: `寫入憑證失敗：${e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤'}` });
    } finally {
      setPutting(false);
    }
  }

  async function handleRevoke(regId: string) {
    if (!window.confirm('確定 revoke 此 registry 的憑證？刪除後部署拉取將無法使用此憑證（可重新 PUT 新憑證）。')) return;
    setBusyId(regId);
    setActionMsg(null);
    try {
      const st = await deleteRegistryCredentials(regId);
      setCredStatus((s) => ({ ...s, [regId]: st }));
      setActionMsg({ ok: true, text: '憑證已 revoke（Secrets Manager secret 已刪除、secret_ref 已清空）。' });
    } catch (e) {
      setActionMsg({ ok: false, text: `revoke 失敗：${e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤'}` });
    } finally {
      setBusyId(null);
    }
  }

  async function handleDeleteRegistry(reg: ApiRegistry) {
    if (!window.confirm(`確定刪除 registry「${reg.name}」（${reg.registry_host}）？此操作無法撤銷。`)) return;
    setBusyId(reg.id);
    setActionMsg(null);
    try {
      await deleteRegistry(reg.id);
      setRegistries((list) => list.filter((r) => r.id !== reg.id));
      setCredStatus((s) => {
        const next = { ...s };
        delete next[reg.id];
        return next;
      });
      setActionMsg({ ok: true, text: `registry「${reg.name}」已刪除。` });
    } catch (e) {
      setActionMsg({ ok: false, text: `刪除 registry 失敗：${e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤'}` });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <AppShell>
      <h1>私有 Registry</h1>
      <p style={{ color: 'var(--muted)', fontSize: 13 }}>
        來源：GET /v1/registries＋registry 憑證端點（GET／PUT／DELETE /v1/registries/&#123;id&#125;/credentials）。
        憑證明文只存放於 Secrets Manager；本頁僅顯示狀態，永不回傳或顯示明文。
      </p>

      {source === 'loading' && <p style={{ color: 'var(--muted)' }}>載入 registry 清單…</p>}

      {source === 'unauthorized' && (
        <div className="empty">
          <h3>尚未登入</h3>
          <p>登入後即可管理私有 registry 與憑證。（{apiError}）</p>
          <Link href="/login" className="btn">前往登入</Link>
        </div>
      )}

      {source === 'no-tenant' && <TenantSetup />}

      {source === 'error' && (
        <div className="empty">
          <h3>無法載入 registry 清單</h3>
          <p>{apiError}</p>
          <button type="button" className="btn btn--ghost" onClick={load}>重試</button>
        </div>
      )}

      {source === 'api' && registries.length === 0 && (
        <div className="empty">
          <h3>尚無私有 registry</h3>
          <p>部署時若選擇私有映像来源，需先在此建立 registry 並寫入憑證。</p>
        </div>
      )}

      {source === 'api' && registries.length > 0 && (
        <>
          {actionMsg && (
            <p className={actionMsg.ok ? 'notice notice--ok' : 'notice notice--err'} style={{ fontSize: 13 }}>
              {actionMsg.text}
            </p>
          )}
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>名稱</th>
                  <th>Host</th>
                  <th>secret_ref</th>
                  <th>建立時間</th>
                  <th>憑證狀態</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {registries.map((reg) => {
                  const st = credStatus[reg.id];
                  return (
                    <tr key={reg.id}>
                      <td>{reg.name}</td>
                      <td style={{ fontFamily: 'monospace', fontSize: 12 }}>{reg.registry_host}</td>
                      <td style={{ fontFamily: 'monospace', fontSize: 12 }}>
                        {reg.secret_ref || <span style={{ color: 'var(--muted)' }}>（未設定）</span>}
                      </td>
                      <td>{fmtTime(reg.created_at)}</td>
                      <td>
                        {st === undefined && <span style={{ color: 'var(--muted)' }}>—（點「憑證狀態」載入）</span>}
                        {st === 'loading' && <span style={{ color: 'var(--muted)' }}>載入中…</span>}
                        {st === 'error' && <span style={{ color: 'var(--err, #b91c1c)' }}>載入失敗：{credError[reg.id]}</span>}
                        {st && st !== 'loading' && st !== 'error' && (
                          <span>
                            {st.revoked ? (
                              <span className="status">已 revoke</span>
                            ) : st.exists ? (
                              <span className="status status--running">存在</span>
                            ) : (
                              <span style={{ color: 'var(--muted)' }}>不存在</span>
                            )}
                            {st.secret_ref && (
                              <span style={{ color: 'var(--muted)', fontSize: 11, marginLeft: 6, fontFamily: 'monospace' }}>
                                {st.secret_ref}
                              </span>
                            )}
                          </span>
                        )}
                      </td>
                      <td>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          <button
                            type="button"
                            className="btn btn--ghost btn--small"
                            onClick={() => loadCredStatus(reg.id)}
                          >
                            憑證狀態
                          </button>
                          <button
                            type="button"
                            className="btn btn--small"
                            onClick={() => {
                              setFormRegId(formRegId === reg.id ? null : reg.id);
                              loadCredStatus(reg.id);
                            }}
                          >
                            {formRegId === reg.id ? '收合表單' : '寫入憑證'}
                          </button>
                          <button
                            type="button"
                            className="btn btn--small"
                            onClick={() => handleRevoke(reg.id)}
                            disabled={busyId === reg.id}
                          >
                            revoke 憑證
                          </button>
                          <button
                            type="button"
                            className="btn btn--small"
                            style={{ color: 'var(--err, #b91c1c)' }}
                            onClick={() => handleDeleteRegistry(reg)}
                            disabled={busyId === reg.id}
                          >
                            刪除 registry
                          </button>
                        </div>
                        {formRegId === reg.id && (
                          <div style={{ marginTop: 8, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                            <input
                              type="text"
                              value={username}
                              onChange={(e) => setUsername(e.target.value)}
                              placeholder="username"
                              aria-label={`registry ${reg.name} 憑證 username`}
                              autoComplete="off"
                              style={{ padding: 4 }}
                            />
                            <input
                              type="password"
                              value={password}
                              onChange={(e) => setPassword(e.target.value)}
                              placeholder="password（送出後即清空，不顯示）"
                              aria-label={`registry ${reg.name} 憑證 password`}
                              autoComplete="new-password"
                              style={{ padding: 4, minWidth: 220 }}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') handlePut(reg.id);
                              }}
                            />
                            <button
                              type="button"
                              className="btn btn--small"
                              onClick={() => handlePut(reg.id)}
                              disabled={putting || !username.trim() || !password}
                            >
                              {putting ? '寫入中…' : 'PUT 憑證'}
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p style={{ color: 'var(--muted)', fontSize: 12, marginTop: 8 }}>
            注意：DELETE credentials 為 revoke（冪等）——刪除 Secrets Manager secret 並清空 secret_ref，
            之後部署拉取此 registry 會失败，需重新 PUT 新憑證。
          </p>
        </>
      )}
    </AppShell>
  );
}