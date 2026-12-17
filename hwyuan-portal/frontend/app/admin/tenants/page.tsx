'use client';

import { useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
import {
  fetchTenantList,
  fetchTenantByUsername,
  ApiError,
  type ApiAdminTenant,
} from '@/lib/api';

/**
 * 租戶頁 `/admin/tenants`（WORKPKG-UA10 第二期拆路由；WORKPKG-V3 接真端點）。
 *
 * 資料來源（WORKPKG-V3，UA10-B6 已補）：
 * - 租戶清單：GET /v1/admin/tenants（require_operator，回傳 TenantOut 清單）。
 *   空清單顯示空狀態；錯誤如實顯示＋重試。無 mock fallback。
 * - 「依 username 查詢」：GET /v1/tenants/{username}（deployed v10 已存在）→
 *   顯示 TenantOut；404 → 如實顯示「租戶不存在」。
 *
 * **無 mock fallback**：所有數字來自 API。
 */

type ListState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string; status: number | null }
  | { kind: 'ok'; tenants: ApiAdminTenant[] };

export default function AdminTenantsPage() {
  const [listState, setListState] = useState<ListState>({ kind: 'loading' });
  const [reloadTick, setReloadTick] = useState(0);

  // 單一租戶查詢（GET /v1/tenants/{username}）
  const [username, setUsername] = useState('');
  const [lookupBusy, setLookupBusy] = useState(false);
  const [lookupResult, setLookupResult] = useState<ApiAdminTenant | null>(null);
  const [lookupError, setLookupError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setListState({ kind: 'loading' });
      try {
        const tenants = await fetchTenantList();
        if (!cancelled) setListState({ kind: 'ok', tenants });
      } catch (e) {
        if (cancelled) return;
        setListState({
          kind: 'error',
          message: e instanceof ApiError ? e.message : '未知錯誤',
          status: e instanceof ApiError ? e.status : null,
        });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadTick]);

  async function lookup() {
    const name = username.trim();
    if (!name) {
      setLookupError('請輸入 username');
      return;
    }
    setLookupBusy(true);
    setLookupError(null);
    setLookupResult(null);
    try {
      const t = await fetchTenantByUsername(name);
      setLookupResult(t);
    } catch (e) {
      setLookupError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setLookupBusy(false);
    }
  }

  return (
    <AdminShell>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <h1>租戶</h1>
        <span>
          <button onClick={() => setReloadTick((t) => t + 1)} disabled={listState.kind === 'loading'} title="重新載入租戶清單">
            重新載入
          </button>
        </span>
      </div>

      <h2 style={{ marginTop: 16 }}>租戶清單</h2>
      {listState.kind === 'loading' && <LoadingBox text="載入租戶清單（GET /v1/admin/tenants）…" />}
      {listState.kind === 'error' && (
        <ErrorBox
          message={`GET /v1/admin/tenants 失敗：${listState.message}${listState.status !== null ? `（HTTP ${listState.status}）` : ''}`}
          onRetry={() => setReloadTick((t) => t + 1)}
          testId="tenants-list-error"
        />
      )}
      {listState.kind === 'ok' &&
        (listState.tenants.length === 0 ? (
          <EmptyBox text="尚無租戶（GET /v1/admin/tenants 回傳空清單）。" testId="tenants-empty" />
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--ink)' }}>
                <th style={{ padding: 6 }}>username</th><th style={{ padding: 6 }}>namespace</th><th style={{ padding: 6 }}>信任等級</th><th style={{ padding: 6 }}>配額（apps/CPU/MEM）</th><th style={{ padding: 6 }}>建立時間</th>
              </tr>
            </thead>
            <tbody>
              {listState.tenants.map((t) => (
                <tr key={t.id} style={{ borderBottom: '1px solid var(--ink)' }} data-testid="tenant-row">
                  <td style={{ padding: 6 }}>{t.username}</td>
                  <td style={{ padding: 6 }}>{t.namespace}</td>
                  <td style={{ padding: 6 }}>{t.trust_level}</td>
                  <td style={{ padding: 6 }}>{t.quota_apps} ／ {t.quota_cpu} ／ {t.quota_memory_mb} MB</td>
                  <td style={{ padding: 6 }}>{fmtDateTime(t.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ))}

      <section style={{ background: 'var(--ink)', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 16, marginTop: 16 }}>
        <h2 style={{ marginTop: 0 }}>依 username 查詢</h2>
        <p style={{ fontSize: 13 }}>
          username：<input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="例：demo" aria-label="租戶 username" style={{ width: 180, padding: 4 }} />{' '}
          <button onClick={lookup} disabled={lookupBusy}>{lookupBusy ? '處理中…' : '查詢'}</button>
          <span style={{ color: 'var(--muted)', marginLeft: 8 }}>（GET /v1/tenants/{'{username}'}；不存在回 404）</span>
        </p>
        {lookupError && <p style={{ color: 'var(--ink)', fontSize: 13 }} data-testid="tenant-lookup-error">{lookupError}</p>}
        {lookupResult && (
          <div data-testid="tenant-lookup-result">
            <p style={{ fontSize: 13 }}>
              <strong>{lookupResult.username}</strong>　namespace：{lookupResult.namespace}　信任等級：{lookupResult.trust_level}
            </p>
            <p style={{ fontSize: 13 }}>
              配額：apps {lookupResult.quota_apps} ／ CPU {lookupResult.quota_cpu} ／ 記憶體 {lookupResult.quota_memory_mb} MB　建立時間：{fmtDateTime(lookupResult.created_at)}
            </p>
            <p style={{ color: 'var(--muted)', fontSize: 12 }}>id：{lookupResult.id}　來源：GET /v1/tenants/{lookupResult.username}</p>
          </div>
        )}
      </section>
    </AdminShell>
  );
}