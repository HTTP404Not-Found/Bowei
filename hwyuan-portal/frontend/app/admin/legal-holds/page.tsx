'use client';

import { useCallback, useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
import {
  ApiError,
  createLegalHold,
  fetchLegalHolds,
  releaseLegalHold,
  type ApiLegalHold,
} from '@/lib/api';

/**
 * 法律保留頁 `/admin/legal-holds`（WORKPKG-BK1，2026-12-17）。
 *
 * 接線（backend/app/routers/retention.py，全部 require_operator）：
 * - GET    /v1/admin/legal-holds            legal hold 清單（include_released 可切換）。
 * - POST   /v1/admin/legal-holds            設定 hold（案號、tenant／platform 範圍）；生效中暫停自動刪除。
 * - DELETE /v1/admin/legal-holds/{hold_id}  解除 hold；解除後超過保留期的資料於下次 purge 刪除。
 *
 * **無 mock fallback**：空清單顯示空狀態；400（案號重複）／404（租戶不存在）／
 * 409（已解除）如實顯示＋重試。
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
      setState({ kind: 'error', message: e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤' });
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
      setCreateError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
      setReleaseError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setReleaseBusyId(null);
    }
  }

  const activeCount = state.kind === 'ok' ? state.holds.filter((h) => h.active).length : 0;

  return (
    <AdminShell>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <h1>法律保留（Legal Holds）</h1>
        <span>
          <label style={{ fontSize: 13, marginRight: 8 }}>
            <input
              type="checkbox"
              checked={includeReleased}
              onChange={(e) => setIncludeReleased(e.target.checked)}
            />{' '}
            含已解除
          </label>
          <button onClick={() => setReloadTick((t) => t + 1)} disabled={state.kind === 'loading'} title="重新載入">
            重新載入
          </button>
        </span>
      </div>

      {state.kind === 'loading' && <LoadingBox text="載入 legal hold 清單（GET /v1/admin/legal-holds）…" />}
      {state.kind === 'error' && (
        <ErrorBox message={state.message} onRetry={() => setReloadTick((t) => t + 1)} testId="legal-holds-error" />
      )}
      {state.kind === 'ok' &&
        (state.holds.length === 0 ? (
          <EmptyBox
            text="尚無 legal hold（GET /v1/admin/legal-holds 回傳空清單）。"
            note="設定 hold 後，生效中的類別／租戶暫停自動刪除；解除後超過保留期的資料於下次 purge 刪除。"
            testId="legal-holds-empty"
          />
        ) : (
          <>
            <p style={{ fontSize: 13, color: 'var(--muted)' }}>生效中：{activeCount} 筆</p>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--ink)' }}>
                  <th style={{ padding: 6 }}>案號</th>
                  <th style={{ padding: 6 }}>範圍</th>
                  <th style={{ padding: 6 }}>備註</th>
                  <th style={{ padding: 6 }}>建立者</th>
                  <th style={{ padding: 6 }}>建立時間</th>
                  <th style={{ padding: 6 }}>狀態</th>
                  <th style={{ padding: 6 }}>操作</th>
                </tr>
              </thead>
              <tbody>
                {state.holds.map((h) => (
                  <tr key={h.id} style={{ borderBottom: '1px solid var(--ink)' }} data-testid="legal-hold-row">
                    <td style={{ padding: 6 }}>{h.case_number}</td>
                    <td style={{ padding: 6, fontSize: 12 }}>
                      {h.scope_type}
                      {h.tenant_id ? `（${h.tenant_id.slice(0, 8)}…）` : ''}
                    </td>
                    <td style={{ padding: 6, fontSize: 12 }}>{h.note ?? '—'}</td>
                    <td style={{ padding: 6, fontSize: 12 }}>{h.created_by}</td>
                    <td style={{ padding: 6, whiteSpace: 'nowrap', fontSize: 12 }}>{fmtDateTime(h.created_at)}</td>
                    <td style={{ padding: 6, fontSize: 12 }}>
                      {h.active ? '生效中' : `已解除（${fmtDateTime(h.released_at)}）`}
                    </td>
                    <td style={{ padding: 6 }}>
                      {h.active && (
                        <button
                          type="button"
                          onClick={() => release(h.id)}
                          disabled={releaseBusyId === h.id}
                          title="解除 legal hold（DELETE /v1/admin/legal-holds/{id}）"
                        >
                          {releaseBusyId === h.id ? '解除中…' : '解除'}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        ))}
      {releaseError && (
        <p style={{ color: 'var(--muted)', fontSize: 13 }} data-testid="legal-holds-release-error">
          解除失敗：{releaseError}
        </p>
      )}

      <h2 style={{ marginTop: 24 }}>設定 legal hold（POST /v1/admin/legal-holds）</h2>
      <p style={{ color: 'var(--muted)', fontSize: 13 }}>
        案號需唯一（重複回 400）；scope=tenant 時租戶须存在（不存在回 404）。生效中的 hold 暂停自動刪除。
      </p>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <label style={{ fontSize: 13 }}>
          案號＊
          <input value={caseNumber} onChange={(e) => setCaseNumber(e.target.value)} style={{ display: 'block', padding: 4 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          範圍
          <select value={scopeType} onChange={(e) => setScopeType(e.target.value as 'tenant' | 'platform')} style={{ display: 'block', padding: 4 }}>
            <option value="platform">platform（平台級）</option>
            <option value="tenant">tenant（租戶級）</option>
          </select>
        </label>
        {scopeType === 'tenant' && (
          <label style={{ fontSize: 13 }}>
            租戶 ID＊
            <input value={tenantId} onChange={(e) => setTenantId(e.target.value)} style={{ display: 'block', padding: 4 }} />
          </label>
        )}
        <label style={{ fontSize: 13 }}>
          備註
          <input value={note} onChange={(e) => setNote(e.target.value)} style={{ display: 'block', padding: 4, width: 200 }} />
        </label>
        <button
          type="button"
          onClick={submitCreate}
          disabled={createBusy || !caseNumber.trim() || (scopeType === 'tenant' && !tenantId.trim())}
          data-testid="legal-holds-create-btn"
        >
          {createBusy ? '設定中…' : '設定 hold'}
        </button>
      </div>
      {createError && (
        <ErrorBox message={`POST /v1/admin/legal-holds 失敗：${createError}`} testId="legal-holds-create-error" />
      )}
    </AdminShell>
  );
}