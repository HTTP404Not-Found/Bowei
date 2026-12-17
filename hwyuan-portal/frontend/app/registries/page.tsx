'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import TenantSetup from '@/components/TenantSetup';
import { Empty, Loading, Notice, PageHead, Section, Status, fmtDate } from '@/components/ui';
import {
  createRegistry,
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
 * 私有 Registry：清單 GET /v1/registries；新增 POST /v1/registries；刪除 DELETE /v1/registries/{id}；
 * 憑證 GET／PUT／DELETE /v1/registries/{id}/credentials（明文只進 Secrets Manager，API 永不回傳）。
 * 密碼欄送出後立即清空，畫面不顯示任何明文。
 */

type Source = 'loading' | 'unauthorized' | 'no-tenant' | 'error' | 'api';
type CredState = ApiRegistryCredentialStatus | 'loading' | 'error';

function CredentialStatus({ st }: { st: CredState | undefined }) {
  if (st === undefined || st === 'loading') return <span className="caption muted">讀取中…</span>;
  if (st === 'error') return <Status tone="down">讀不到狀態</Status>;
  if (st.revoked) return <Status tone="off">已撤銷</Status>;
  if (st.exists) return <Status tone="on">已設定</Status>;
  return <Status tone="warn">尚未設定</Status>;
}

export default function RegistriesPage() {
  const [registries, setRegistries] = useState<ApiRegistry[]>([]);
  const [source, setSource] = useState<Source>('loading');
  const [apiError, setApiError] = useState<string | null>(null);

  const [credStatus, setCredStatus] = useState<Record<string, CredState>>({});

  // 新增 registry
  const [newName, setNewName] = useState('');
  const [newHost, setNewHost] = useState('');
  const [newUser, setNewUser] = useState('');
  const [newPass, setNewPass] = useState('');
  const [creating, setCreating] = useState(false);

  // 更新憑證
  const [formRegId, setFormRegId] = useState<string | null>(null);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [putting, setPutting] = useState(false);

  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const loadCredStatus = useCallback(async (regId: string) => {
    setCredStatus((s) => ({ ...s, [regId]: 'loading' }));
    try {
      const st = await fetchRegistryCredentials(regId);
      setCredStatus((s) => ({ ...s, [regId]: st }));
    } catch {
      setCredStatus((s) => ({ ...s, [regId]: 'error' }));
    }
  }, []);

  const load = useCallback(async () => {
    if (!getAuthToken()) {
      setSource('unauthorized');
      return;
    }
    setSource('loading');
    try {
      const list = await fetchRegistries();
      setRegistries(list);
      setSource('api');
      list.forEach((r) => void loadCredStatus(r.id));
    } catch (e) {
      setApiError(e instanceof Error ? e.message : '無法載入清單。');
      if (e instanceof ApiError && e.status === 401) setSource('unauthorized');
      else if (e instanceof ApiError && e.status === 404 && e.detail.includes('租戶尚未建立')) setSource('no-tenant');
      else setSource('error');
    }
  }, [loadCredStatus]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    const name = newName.trim();
    const host = newHost.trim().replace(/^https?:\/\//, '').replace(/\/.*$/, '');
    if (!name || !host) return;
    setCreating(true);
    setActionMsg(null);
    try {
      const reg = await createRegistry({ name, registry_host: host });
      let text = `已新增「${reg.name}」。`;
      let ok = true;
      if (newUser.trim() && newPass) {
        try {
          const st = await putRegistryCredentials(reg.id, { username: newUser.trim(), password: newPass });
          setCredStatus((s) => ({ ...s, [reg.id]: st }));
          text = `已新增「${reg.name}」並儲存憑證。`;
        } catch (err) {
          ok = false;
          text = `已新增「${reg.name}」，但憑證沒有存成功：${err instanceof Error ? err.message : '未知原因'}。請在下方重新設定。`;
        }
      }
      setNewName('');
      setNewHost('');
      setNewUser('');
      setNewPass('');
      setActionMsg({ ok, text });
      setRegistries((list) => [...list, reg]);
      if (!(newUser.trim() && newPass)) void loadCredStatus(reg.id);
    } catch (err) {
      setActionMsg({ ok: false, text: err instanceof Error ? `新增失敗：${err.message}` : '新增失敗。' });
    } finally {
      setNewPass('');
      setCreating(false);
    }
  }

  async function handlePut(e: React.FormEvent, regId: string) {
    e.preventDefault();
    if (!username.trim() || !password) return;
    setPutting(true);
    setActionMsg(null);
    try {
      const st = await putRegistryCredentials(regId, { username: username.trim(), password });
      setCredStatus((s) => ({ ...s, [regId]: st }));
      setUsername('');
      setFormRegId(null);
      setActionMsg({ ok: true, text: '已儲存憑證。' });
    } catch (err) {
      setActionMsg({ ok: false, text: err instanceof Error ? `儲存失敗：${err.message}` : '儲存失敗。' });
    } finally {
      setPassword('');
      setPutting(false);
    }
  }

  async function handleRevoke(regId: string) {
    if (!window.confirm('確定撤銷這組憑證？之後部署就拉不到這個 registry 的映像，直到重新設定。')) return;
    setBusyId(regId);
    setActionMsg(null);
    try {
      const st = await deleteRegistryCredentials(regId);
      setCredStatus((s) => ({ ...s, [regId]: st }));
      setActionMsg({ ok: true, text: '已撤銷憑證。' });
    } catch (err) {
      setActionMsg({ ok: false, text: err instanceof Error ? `撤銷失敗：${err.message}` : '撤銷失敗。' });
    } finally {
      setBusyId(null);
    }
  }

  async function handleDeleteRegistry(reg: ApiRegistry) {
    if (!window.confirm(`確定刪除「${reg.name}」（${reg.registry_host}）？無法復原。`)) return;
    setBusyId(reg.id);
    setActionMsg(null);
    try {
      await deleteRegistry(reg.id);
      setRegistries((list) => list.filter((r) => r.id !== reg.id));
      setActionMsg({ ok: true, text: `已刪除「${reg.name}」。` });
    } catch (err) {
      setActionMsg({ ok: false, text: err instanceof Error ? `刪除失敗：${err.message}` : '刪除失敗。' });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <AppShell>
      <PageHead
        title="私有 Registry"
        lead="部署私有映像時，平台用這裡的憑證去拉取。密碼只存在加密的金鑰庫，不會再顯示。"
      />

      {source === 'loading' && <Loading />}
      {source === 'unauthorized' && (
        <Empty title="登入後管理私有 Registry" action={<Link href="/login" className="btn">登入</Link>}>
          {apiError ?? undefined}
        </Empty>
      )}
      {source === 'no-tenant' && <TenantSetup />}
      {source === 'error' && (
        <Empty title="無法載入清單" action={<button type="button" className="btn btn--ghost" onClick={() => void load()}>重試</button>}>
          {apiError}
        </Empty>
      )}

      {source === 'api' && (
        <>
          {actionMsg && <Notice tone={actionMsg.ok ? 'ok' : 'err'}>{actionMsg.text}</Notice>}

          <Section flush title="新增 Registry">
            <form className="panel stack" onSubmit={handleCreate} autoComplete="off">
              <div className="grid-2">
                <div className="field">
                  <label htmlFor="reg-name">名稱</label>
                  <input id="reg-name" value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="公司 Harbor" required />
                </div>
                <div className="field">
                  <label htmlFor="reg-host">Registry 位址</label>
                  <input id="reg-host" value={newHost} onChange={(e) => setNewHost(e.target.value)} placeholder="registry.example.com" spellCheck={false} required />
                </div>
                <div className="field">
                  <label htmlFor="reg-user">帳號</label>
                  <input id="reg-user" value={newUser} onChange={(e) => setNewUser(e.target.value)} autoComplete="off" spellCheck={false} />
                </div>
                <div className="field">
                  <label htmlFor="reg-pass">密碼或存取權杖</label>
                  <input id="reg-pass" type="password" value={newPass} onChange={(e) => setNewPass(e.target.value)} autoComplete="new-password" />
                  <span className="field__hint">可以先不填，之後再設定。</span>
                </div>
              </div>
              <div className="form-actions">
                <button type="submit" className="btn" disabled={creating || !newName.trim() || !newHost.trim()}>
                  {creating ? '新增中…' : '新增'}
                </button>
              </div>
            </form>
          </Section>

          <Section title="已設定的 Registry">
            {registries.length === 0 ? (
              <Empty title="還沒有私有 Registry">公開映像不需要設定；拉取私有映像前才需要在上方新增。</Empty>
            ) : (
              <div className="table-scroll">
                <table className="table">
                  <thead>
                    <tr>
                      <th>名稱</th>
                      <th>位址</th>
                      <th>憑證</th>
                      <th>新增時間</th>
                      <th className="actions">
                        <span className="sr-only">操作</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {registries.map((reg) => {
                      const st = credStatus[reg.id];
                      const hasCred = st && st !== 'loading' && st !== 'error' && st.exists && !st.revoked;
                      return (
                        <tr key={reg.id}>
                          <td className="strong">{reg.name}</td>
                          <td className="mono">{reg.registry_host}</td>
                          <td>
                            <CredentialStatus st={st} />
                            {formRegId === reg.id && (
                              <form className="row row--tight mt" onSubmit={(e) => handlePut(e, reg.id)} autoComplete="off">
                                <input
                                  value={username}
                                  onChange={(e) => setUsername(e.target.value)}
                                  placeholder="帳號"
                                  aria-label={`${reg.name} 的帳號`}
                                  autoComplete="off"
                                />
                                <input
                                  type="password"
                                  value={password}
                                  onChange={(e) => setPassword(e.target.value)}
                                  placeholder="密碼或存取權杖"
                                  aria-label={`${reg.name} 的密碼`}
                                  autoComplete="new-password"
                                />
                                <button type="submit" className="btn btn--small" disabled={putting || !username.trim() || !password}>
                                  {putting ? '儲存中…' : '儲存'}
                                </button>
                              </form>
                            )}
                          </td>
                          <td className="nowrap tnum">{fmtDate(reg.created_at)}</td>
                          <td className="actions">
                            <button
                              type="button"
                              className="linkbtn"
                              onClick={() => {
                                setFormRegId(formRegId === reg.id ? null : reg.id);
                                setUsername('');
                                setPassword('');
                              }}
                            >
                              {formRegId === reg.id ? '取消' : hasCred ? '更新憑證' : '設定憑證'}
                            </button>
                            {hasCred && (
                              <button type="button" className="linkbtn" onClick={() => handleRevoke(reg.id)} disabled={busyId === reg.id}>
                                撤銷憑證
                              </button>
                            )}
                            <button type="button" className="linkbtn linkbtn--danger" onClick={() => handleDeleteRegistry(reg)} disabled={busyId === reg.id}>
                              刪除
                            </button>
                          </td>
                        </tr>
                      );
                    })}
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
