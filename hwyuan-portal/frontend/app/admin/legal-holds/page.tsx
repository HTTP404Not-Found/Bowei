'use client';

import { useCallback, useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
import { Notice, PageHead, Section, Status } from '@/components/ui';
import {
  ApiError,
  createLegalHold,
  fetchLegalHolds,
  releaseLegalHold,
  type ApiLegalHold,
} from '@/lib/api';

/**
 * 法律保留：GET /v1/admin/legal-holds（include_released）；設定 POST；解除 DELETE /{hold_id}。
 * 生效中的保留會暫停自動刪除；解除後，超過保留期的資料在下次清理時刪除。
 * 案號重複 400、租戶不存在 404、已解除 409。
 */

type HoldState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'ok'; holds: ApiLegalHold[] };

export default function AdminLegalHoldsPage() {
  const [includeReleased, setIncludeReleased] = useState(true);
  const [state, setState] = useState<HoldState>({ kind: 'loading' });
  const [reloadTick, setReloadTick] = useState(0);

  // 新增 hold 表單
  const [caseNumber, setCaseNumber] = useState('');
  const [scopeType, setScopeType] = useState<'tenant' | 'platform'>('platform');
  const [tenantId, setTenantId] = useState('');
  const [note, setNote] = useState('');
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  // 解除
  const [releaseBusyId, setReleaseBusyId] = useState<string | null>(null);
  const [releaseError, setReleaseError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setState({ kind: 'loading' });
    try {
      const out = await fetchLegalHolds(includeReleased);
      setState({ kind: 'ok', holds: out.holds });
    } catch (e) {
      setState({ kind: 'error', message: e instanceof ApiError ? e.message : '發生錯誤。' });
    }
  }, [includeReleased]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (cancelled) return;
      await load();
    })();
    return () => {
      cancelled = true;
    };
  }, [load, reloadTick]);

  async function submitCreate() {
    setCreateBusy(true);
    setCreateError(null);
    try {
      await createLegalHold({
        case_number: caseNumber.trim(),
        scope_type: scopeType,
        ...(scopeType === 'tenant' ? { tenant_id: tenantId.trim() } : { tenant_id: null }),
        ...(note.trim() ? { note: note.trim() } : { note: null }),
      });
      setCaseNumber('');
      setTenantId('');
      setNote('');
      setReloadTick((t) => t + 1);
    } catch (e) {
      setCreateError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setCreateBusy(false);
    }
  }

  async function release(holdId: string) {
    setReleaseBusyId(holdId);
    setReleaseError(null);
    try {
      await releaseLegalHold(holdId);
      setReloadTick((t) => t + 1);
    } catch (e) {
      setReleaseError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setReleaseBusyId(null);
    }
  }

  const activeCount = state.kind === 'ok' ? state.holds.filter((h) => h.active).length : 0;

  return (
    <AdminShell>
      <PageHead
        title="法律保留"
        lead="有法律或調查需要時，暫停刪除指定租戶或整個平台的資料。"
        actions={
          <button type="button" className="btn btn--quiet" onClick={() => setReloadTick((t) => t + 1)} disabled={state.kind === 'loading'}>
            重新整理
          </button>
        }
      />

      <Section flush title="新增保留">
        <form
          className="panel"
          onSubmit={(e) => {
            e.preventDefault();
            void submitCreate();
          }}
        >
          <div className="grid-2">
            <div className="field">
              <label htmlFor="lh-case">案號</label>
              <input id="lh-case" value={caseNumber} onChange={(e) => setCaseNumber(e.target.value)} required />
              <span className="field__hint">案號不能重複。</span>
            </div>
            <div className="field">
              <label htmlFor="lh-scope">範圍</label>
              <select id="lh-scope" value={scopeType} onChange={(e) => setScopeType(e.target.value as 'tenant' | 'platform')}>
                <option value="platform">整個平台</option>
                <option value="tenant">單一租戶</option>
              </select>
            </div>
            {scopeType === 'tenant' && (
              <div className="field">
                <label htmlFor="lh-tenant">租戶 ID</label>
                <input id="lh-tenant" className="mono" value={tenantId} onChange={(e) => setTenantId(e.target.value)} required />
              </div>
            )}
            <div className="field">
              <label htmlFor="lh-note">備註</label>
              <input id="lh-note" value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
          </div>
          <div className="form-actions">
            <button
              type="submit"
              className="btn"
              disabled={createBusy || !caseNumber.trim() || (scopeType === 'tenant' && !tenantId.trim())}
              data-testid="legal-holds-create-btn"
            >
              {createBusy ? '設定中…' : '設定保留'}
            </button>
          </div>
          {createError && <ErrorBox message={createError} testId="legal-holds-create-error" />}
        </form>
      </Section>

      <Section
        title="保留清單"
        hint={state.kind === 'ok' && state.holds.length > 0 ? `${activeCount} 筆生效中。` : undefined}
        actions={
          <label className="check caption">
            <input type="checkbox" checked={includeReleased} onChange={(e) => setIncludeReleased(e.target.checked)} />
            顯示已解除
          </label>
        }
      >
        {releaseError && <Notice tone="err" testId="legal-holds-release-error">{releaseError}</Notice>}
        {state.kind === 'loading' && <LoadingBox />}
        {state.kind === 'error' && <ErrorBox message={state.message} onRetry={() => setReloadTick((t) => t + 1)} testId="legal-holds-error" />}
        {state.kind === 'ok' && state.holds.length === 0 && <EmptyBox text="沒有法律保留" testId="legal-holds-empty" />}
        {state.kind === 'ok' && state.holds.length > 0 && (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>案號</th>
                  <th>範圍</th>
                  <th>狀態</th>
                  <th>備註</th>
                  <th>建立</th>
                  <th className="actions">
                    <span className="sr-only">操作</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {state.holds.map((h) => (
                  <tr key={h.id} data-testid="legal-hold-row">
                    <td className="strong">{h.case_number}</td>
                    <td>
                      {h.scope_type === 'platform' ? '整個平台' : '租戶'}
                      {h.tenant_id && (
                        <span className="table__sub mono" title={h.tenant_id}>
                          {h.tenant_id.slice(0, 8)}
                        </span>
                      )}
                    </td>
                    <td>
                      {h.active ? <Status tone="warn">生效中</Status> : <Status tone="off">已解除</Status>}
                      {!h.active && h.released_at && <span className="table__sub num">{fmtDateTime(h.released_at)}</span>}
                    </td>
                    <td>{h.note ?? '—'}</td>
                    <td>
                      <span className="nowrap tnum">{fmtDateTime(h.created_at)}</span>
                      <span className="table__sub mono">{h.created_by}</span>
                    </td>
                    <td className="actions">
                      {h.active && (
                        <button type="button" className="linkbtn" onClick={() => release(h.id)} disabled={releaseBusyId === h.id}>
                          {releaseBusyId === h.id ? '解除中…' : '解除'}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </AdminShell>
  );
}
