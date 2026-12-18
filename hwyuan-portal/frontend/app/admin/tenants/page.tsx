'use client';

import { useEffect, useMemo, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
import { KV, Notice, PageHead, Section, Status } from '@/components/ui';
import { fetchTenantList, fetchTenantByUsername, deleteTenant, type ApiAdminTenant } from '@/lib/api';

/**
 * 租戶：清單 GET /v1/admin/tenants；清單裡找不到時可用 GET /v1/tenants/{username} 直接查詢。
 */

type ListState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'ok'; tenants: ApiAdminTenant[] };

const TRUST: Record<string, { label: string; tone: 'on' | 'busy' | 'warn' }> = {
  new: { label: '新帳號', tone: 'warn' },
  standard: { label: '標準', tone: 'busy' },
  trusted: { label: '可信賴', tone: 'on' },
};

export default function AdminTenantsPage() {
  const [listState, setListState] = useState<ListState>({ kind: 'loading' });
  const [reloadTick, setReloadTick] = useState(0);
  const [query, setQuery] = useState('');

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
        if (!cancelled) setListState({ kind: 'error', message: e instanceof Error ? e.message : '發生錯誤。' });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadTick]);

  const visible = useMemo(() => {
    if (listState.kind !== 'ok') return [];
    const q = query.trim().toLowerCase();
    return q ? listState.tenants.filter((t) => `${t.username} ${t.namespace}`.toLowerCase().includes(q)) : listState.tenants;
  }, [listState, query]);

  const [notice, setNotice] = useState<{ tone: 'ok' | 'err'; text: string } | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  async function remove(t: ApiAdminTenant) {
    if (!window.confirm(`確定刪除租戶「${t.username}」？會一併刪除它的所有應用與 Pod、登入帳號和資料，無法復原。`)) return;
    setDeletingId(t.id);
    setNotice(null);
    try {
      const r = await deleteTenant(t.id);
      setNotice({
        tone: r.errors.length ? 'err' : 'ok',
        text: `已刪除「${r.username}」：移除 ${r.apps_removed} 個應用、${r.pods_deleted} 個 Pod${r.errors.length ? `；部分清理失敗：${r.errors.join('；')}` : ''}。`,
      });
      setReloadTick((n) => n + 1);
    } catch (e) {
      setNotice({ tone: 'err', text: e instanceof Error ? e.message : '刪除失敗。' });
    } finally {
      setDeletingId(null);
    }
  }

  async function lookup() {
    const name = query.trim();
    if (!name) return;
    setLookupBusy(true);
    setLookupError(null);
    setLookupResult(null);
    try {
      setLookupResult(await fetchTenantByUsername(name));
    } catch (e) {
      setLookupError(e instanceof Error ? e.message : '查詢失敗。');
    } finally {
      setLookupBusy(false);
    }
  }

  return (
    <AdminShell>
      <PageHead
        title="租戶"
        lead={listState.kind === 'ok' ? `共 ${listState.tenants.length} 個租戶。` : '所有租戶的帳號等級與配額。'}
        actions={
          <button type="button" className="btn btn--quiet" onClick={() => setReloadTick((t) => t + 1)} disabled={listState.kind === 'loading'}>
            重新整理
          </button>
        }
      />

      <div className="row">
        <input
          type="search"
          className="grow"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setLookupResult(null);
            setLookupError(null);
          }}
          placeholder="搜尋帳號名稱或 namespace"
          aria-label="搜尋租戶"
        />
      </div>

      {notice && <Notice tone={notice.tone} testId="tenant-delete-notice">{notice.text}</Notice>}

      <Section flush>
        <div className="mt">
          {listState.kind === 'loading' && <LoadingBox />}
          {listState.kind === 'error' && (
            <ErrorBox message={listState.message} onRetry={() => setReloadTick((t) => t + 1)} testId="tenants-list-error" />
          )}
          {listState.kind === 'ok' && listState.tenants.length === 0 && <EmptyBox text="還沒有租戶" testId="tenants-empty" />}
          {listState.kind === 'ok' && listState.tenants.length > 0 && visible.length === 0 && (
            <div className="empty">
              <h3>清單中沒有「{query}」</h3>
              <button type="button" className="btn btn--ghost" onClick={lookup} disabled={lookupBusy}>
                {lookupBusy ? '查詢中…' : '直接向伺服器查詢'}
              </button>
            </div>
          )}
          {visible.length > 0 && (
            <div className="table-scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th>帳號</th>
                    <th>Namespace</th>
                    <th>等級</th>
                    <th className="num">應用上限</th>
                    <th className="num">CPU 上限</th>
                    <th className="num">記憶體上限</th>
                    <th>建立時間</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((t) => {
                    const tr = TRUST[t.trust_level] ?? { label: t.trust_level, tone: 'busy' as const };
                    return (
                      <tr key={t.id} data-testid="tenant-row">
                        <td className="mono strong">{t.username}</td>
                        <td className="mono">{t.namespace}</td>
                        <td>
                          <Status tone={tr.tone}>{tr.label}</Status>
                        </td>
                        <td className="num">{t.quota_apps}</td>
                        <td className="num">{t.quota_cpu / 1000} vCPU</td>
                        <td className="num">{t.quota_memory_mb} MB</td>
                        <td className="nowrap tnum">{fmtDateTime(t.created_at)}</td>
                        <td>
                          <button type="button" className="btn btn--ghost" onClick={() => remove(t)} disabled={deletingId === t.id} data-testid="tenant-delete">
                            {deletingId === t.id ? '刪除中…' : '刪除'}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {lookupError && <Notice tone="err" testId="tenant-lookup-error">{lookupError}</Notice>}
          {lookupResult && (
            <div className="panel" data-testid="tenant-lookup-result">
              <KV
                rows={[
                  ['帳號', <span key="u" className="mono">{lookupResult.username}</span>],
                  ['Namespace', <span key="n" className="mono">{lookupResult.namespace}</span>],
                  ['等級', TRUST[lookupResult.trust_level]?.label ?? lookupResult.trust_level],
                  ['配額', `${lookupResult.quota_apps} 個應用 · ${lookupResult.quota_cpu / 1000} vCPU · ${lookupResult.quota_memory_mb} MB`],
                  ['建立時間', fmtDateTime(lookupResult.created_at)],
                  ['ID', <span key="i" className="mono">{lookupResult.id}</span>],
                ]}
              />
            </div>
          )}
        </div>
      </Section>
    </AdminShell>
  );
}
