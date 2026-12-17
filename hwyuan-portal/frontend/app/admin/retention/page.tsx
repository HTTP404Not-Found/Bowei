'use client';

import { useCallback, useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
import {
  ApiError,
  exportAuditLogs,
  exportAuditLogsCsv,
  fetchRetention,
  patchRetentionPolicy,
  triggerRetentionPurge,
  upsertRetentionPolicy,
  type ApiAuditExportOut,
  type ApiPurgeOut,
  type ApiRetentionPolicy,
} from '@/lib/api';

/**
 * 保留政策頁 `/admin/retention`（WORKPKG-BK1，2026-12-17）。
 *
 * 接線（backend/app/routers/retention.py，全部 require_operator）：
 * - GET   /v1/admin/retention                 目前保留政策（含最後 purge 資訊）。
 * - POST  /v1/admin/retention/policies        建立／修改政策（依 category upsert，寫 audit_logs）。
 * - PATCH /v1/admin/retention/policies/{cat}  部分修改（含類別層 legal_hold／hold_case）。
 * - POST  /v1/admin/retention/purge           手動 purge（預設 dry_run=true，只回筆數）。
 * - GET   /v1/admin/audit-logs/export         依條件匯出稽核日誌（JSON／CSV 下載）。
 *
 * **無 mock fallback**：空政策顯示空狀態（後端 GET 時會自動建預設政策，
 * 正常情況不會空；空清單如實顯示）。purge 明確區分 dry-run 與實際刪除。
 */

type RetentionState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'ok'; policies: ApiRetentionPolicy[] };

export default function AdminRetentionPage() {
  const [state, setState] = useState<RetentionState>({ kind: 'loading' });
  const [reloadTick, setReloadTick] = useState(0);

  // 政策表單（POST upsert）
  const [catCategory, setCatCategory] = useState('');
  const [catDays, setCatDays] = useState('');
  const [catMethod, setCatMethod] = useState('manual');
  const [catNote, setCatNote] = useState('');
  const [catBusy, setCatBusy] = useState(false);
  const [catError, setCatError] = useState<string | null>(null);

  // 類別層 legal hold（PATCH）
  const [patchCategory, setPatchCategory] = useState('');
  const [patchHold, setPatchHold] = useState<'on' | 'off'>('on');
  const [patchCase, setPatchCase] = useState('');
  const [patchBusy, setPatchBusy] = useState(false);
  const [patchError, setPatchError] = useState<string | null>(null);

  // purge
  const [purgeCategory, setPurgeCategory] = useState('audit_logs');
  const [purgeDryRun, setPurgeDryRun] = useState(true);
  const [purgeBusy, setPurgeBusy] = useState(false);
  const [purgeResult, setPurgeResult] = useState<ApiPurgeOut | null>(null);
  const [purgeError, setPurgeError] = useState<string | null>(null);

  // 稽核匯出
  const [expTenant, setExpTenant] = useState('');
  const [expAction, setExpAction] = useState('');
  const [expActor, setExpActor] = useState('');
  const [expSince, setExpSince] = useState('');
  const [expUntil, setExpUntil] = useState('');
  const [expBusy, setExpBusy] = useState(false);
  const [expResult, setExpResult] = useState<ApiAuditExportOut | null>(null);
  const [expError, setExpError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setState({ kind: 'loading' });
    try {
      const out = await fetchRetention();
      setState({ kind: 'ok', policies: out.policies });
    } catch (e) {
      setState({ kind: 'error', message: e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤' });
    }
  }, []);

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

  async function submitPolicy() {
    setCatBusy(true);
    setCatError(null);
    try {
      const payload: { category: string; retention_days?: number | null; delete_method?: string; note?: string | null } = {
        category: catCategory.trim(),
        delete_method: catMethod,
      };
      if (catDays.trim() !== '') payload.retention_days = Number(catDays);
      if (catNote.trim() !== '') payload.note = catNote.trim();
      await upsertRetentionPolicy(payload);
      setCatCategory('');
      setCatDays('');
      setCatNote('');
      setReloadTick((t) => t + 1);
    } catch (e) {
      setCatError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setCatBusy(false);
    }
  }

  async function submitPatch() {
    setPatchBusy(true);
    setPatchError(null);
    try {
      await patchRetentionPolicy(patchCategory.trim(), {
        legal_hold: patchHold === 'on',
        ...(patchCase.trim() ? { hold_case: patchCase.trim() } : { hold_case: null }),
      });
      setReloadTick((t) => t + 1);
    } catch (e) {
      setPatchError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setPatchBusy(false);
    }
  }

  async function submitPurge() {
    setPurgeBusy(true);
    setPurgeError(null);
    setPurgeResult(null);
    try {
      const result = await triggerRetentionPurge({ category: purgeCategory.trim() || 'audit_logs', dry_run: purgeDryRun });
      setPurgeResult(result);
      setReloadTick((t) => t + 1); // last_purge 更新
    } catch (e) {
      setPurgeError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setPurgeBusy(false);
    }
  }

  function buildExportQuery() {
    return {
      ...(expTenant.trim() ? { tenant_id: expTenant.trim() } : {}),
      ...(expAction.trim() ? { action: expAction.trim() } : {}),
      ...(expActor.trim() ? { actor: expActor.trim() } : {}),
      ...(expSince.trim() ? { since: expSince.trim() } : {}),
      ...(expUntil.trim() ? { until: expUntil.trim() } : {}),
    };
  }

  async function submitExport(format: 'json' | 'csv') {
    setExpBusy(true);
    setExpError(null);
    setExpResult(null);
    try {
      const q = buildExportQuery();
      if (format === 'json') {
        const out = await exportAuditLogs(q);
        setExpResult(out);
      } else {
        const csv = await exportAuditLogsCsv(q);
        const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'audit-logs-export.csv';
        a.click();
        URL.revokeObjectURL(url);
      }
    } catch (e) {
      setExpError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setExpBusy(false);
    }
  }

  return (
    <AdminShell>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <h1>保留政策與稽核匯出</h1>
        <button onClick={() => setReloadTick((t) => t + 1)} disabled={state.kind === 'loading'} title="重新載入">
          重新載入
        </button>
      </div>

      <h2 style={{ marginTop: 16 }}>保留政策（GET /v1/admin/retention）</h2>
      {state.kind === 'loading' && <LoadingBox text="載入保留政策…" />}
      {state.kind === 'error' && (
        <ErrorBox message={state.message} onRetry={() => setReloadTick((t) => t + 1)} testId="retention-error" />
      )}
      {state.kind === 'ok' &&
        (state.policies.length === 0 ? (
          <EmptyBox text="尚無保留政策（GET /v1/admin/retention 回傳空清單）。" testId="retention-empty" />
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--ink)' }}>
                <th style={{ padding: 6 }}>類別</th>
                <th style={{ padding: 6 }}>保留天數</th>
                <th style={{ padding: 6 }}>刪除方式</th>
                <th style={{ padding: 6 }}>legal hold</th>
                <th style={{ padding: 6 }}>最後 purge</th>
                <th style={{ padding: 6 }}>更新</th>
              </tr>
            </thead>
            <tbody>
              {state.policies.map((p) => (
                <tr key={p.id} style={{ borderBottom: '1px solid var(--ink)' }} data-testid="retention-row">
                  <td style={{ padding: 6 }}>{p.category}</td>
                  <td style={{ padding: 6 }}>{p.retention_days === null ? '—（不自動刪除）' : `${p.retention_days} 天`}</td>
                  <td style={{ padding: 6, fontSize: 12 }}>{p.delete_method}</td>
                  <td style={{ padding: 6, fontSize: 12 }}>
                    {p.legal_hold ? `生效中${p.hold_case ? `（案號：${p.hold_case}）` : ''}` : '—'}
                  </td>
                  <td style={{ padding: 6, fontSize: 12 }}>
                    {p.last_purge
                      ? `${fmtDateTime(p.last_purge.started_at)}${p.last_purge.dry_run ? '（dry-run）' : ''}，${p.last_purge.deleted_rows} 筆`
                      : '未曾 purge'}
                  </td>
                  <td style={{ padding: 6, fontSize: 12 }}>
                    {p.updated_by}　{fmtDateTime(p.updated_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ))}

      <h2 style={{ marginTop: 24 }}>建立／修改政策（POST /v1/admin/retention/policies）</h2>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <label style={{ fontSize: 13 }}>
          類別＊（如 audit_logs）
          <input value={catCategory} onChange={(e) => setCatCategory(e.target.value)} style={{ display: 'block', padding: 4 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          保留天數（空＝不自動刪除）
          <input value={catDays} onChange={(e) => setCatDays(e.target.value)} inputMode="numeric" style={{ display: 'block', padding: 4, width: 120 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          刪除方式
          <select value={catMethod} onChange={(e) => setCatMethod(e.target.value)} style={{ display: 'block', padding: 4 }}>
            <option value="manual">manual</option>
            <option value="purge_job">purge_job</option>
          </select>
        </label>
        <label style={{ fontSize: 13 }}>
          備註
          <input value={catNote} onChange={(e) => setCatNote(e.target.value)} style={{ display: 'block', padding: 4, width: 160 }} />
        </label>
        <button type="button" onClick={submitPolicy} disabled={catBusy || !catCategory.trim()} data-testid="retention-policy-btn">
          {catBusy ? '送出中…' : 'Upsert 政策'}
        </button>
      </div>
      {catError && <ErrorBox message={`POST /v1/admin/retention/policies 失敗：${catError}`} testId="retention-policy-error" />}

      <h2 style={{ marginTop: 24 }}>類別層 legal hold（PATCH /v1/admin/retention/policies/&#123;category&#125;）</h2>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <label style={{ fontSize: 13 }}>
          類別＊
          <input value={patchCategory} onChange={(e) => setPatchCategory(e.target.value)} style={{ display: 'block', padding: 4 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          legal hold
          <select value={patchHold} onChange={(e) => setPatchHold(e.target.value as 'on' | 'off')} style={{ display: 'block', padding: 4 }}>
            <option value="on">開啟（暂停自動刪除）</option>
            <option value="off">關閉</option>
          </select>
        </label>
        <label style={{ fontSize: 13 }}>
          案號（選填）
          <input value={patchCase} onChange={(e) => setPatchCase(e.target.value)} style={{ display: 'block', padding: 4, width: 160 }} />
        </label>
        <button type="button" onClick={submitPatch} disabled={patchBusy || !patchCategory.trim()} data-testid="retention-patch-btn">
          {patchBusy ? '送出中…' : '套用'}
        </button>
      </div>
      {patchError && <ErrorBox message={`PATCH /v1/admin/retention/policies 失敗：${patchError}`} testId="retention-patch-error" />}

      <h2 style={{ marginTop: 24 }}>手動 purge（POST /v1/admin/retention/purge）</h2>
      <p style={{ color: 'var(--muted)', fontSize: 13 }}>
        預設 dry-run：只回將刪除的筆數與範圍，不實際刪除。僅 delete_method=purge_job 的類別可由此 purge。
      </p>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <label style={{ fontSize: 13 }}>
          類別
          <input value={purgeCategory} onChange={(e) => setPurgeCategory(e.target.value)} style={{ display: 'block', padding: 4 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          <input type="checkbox" checked={purgeDryRun} onChange={(e) => setPurgeDryRun(e.target.checked)} /> dry-run（只算不刪）
        </label>
        <button type="button" onClick={submitPurge} disabled={purgeBusy} data-testid="retention-purge-btn">
          {purgeBusy ? '執行中…' : '執行 purge'}
        </button>
      </div>
      {purgeError && <ErrorBox message={`POST /v1/admin/retention/purge 失敗：${purgeError}`} testId="retention-purge-error" />}
      {purgeResult && (
        <div style={{ border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 12, margin: '12px 0' }} data-testid="retention-purge-result">
          <p style={{ margin: 0, fontSize: 13 }}>
            <strong>{purgeResult.dry_run ? 'Dry-run 結果' : 'Purge 結果'}：</strong>
            類別 {purgeResult.category}，{purgeResult.deleted_rows} 筆符合刪除條件
            （cutoff {fmtDateTime(purgeResult.cutoff)}，排除 hold 租戶 {purgeResult.held_tenants_excluded} 個，
            保留政策 {purgeResult.policy_retention_days ?? '—'} 天）
          </p>
        </div>
      )}

      <h2 style={{ marginTop: 24 }}>稽核日誌匯出（GET /v1/admin/audit-logs/export）</h2>
      <p style={{ color: 'var(--muted)', fontSize: 13 }}>
        依條件（時間範圍、租戶、action、actor）匯出，供法律程序與外部稽核；CSV 直接下載。
      </p>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <label style={{ fontSize: 13 }}>
          租戶 ID
          <input value={expTenant} onChange={(e) => setExpTenant(e.target.value)} style={{ display: 'block', padding: 4, width: 140 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          action
          <input value={expAction} onChange={(e) => setExpAction(e.target.value)} style={{ display: 'block', padding: 4, width: 140 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          actor
          <input value={expActor} onChange={(e) => setExpActor(e.target.value)} style={{ display: 'block', padding: 4, width: 140 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          since（ISO）
          <input value={expSince} onChange={(e) => setExpSince(e.target.value)} placeholder="2026-01-01" style={{ display: 'block', padding: 4, width: 120 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          until（ISO）
          <input value={expUntil} onChange={(e) => setExpUntil(e.target.value)} placeholder="2026-12-31" style={{ display: 'block', padding: 4, width: 120 }} />
        </label>
        <button type="button" onClick={() => submitExport('json')} disabled={expBusy} data-testid="retention-export-json-btn">
          {expBusy ? '匯出中…' : '匯出 JSON（預覽）'}
        </button>
        <button type="button" onClick={() => submitExport('csv')} disabled={expBusy} data-testid="retention-export-csv-btn">
          下載 CSV
        </button>
      </div>
      {expError && <ErrorBox message={`GET /v1/admin/audit-logs/export 失敗：${expError}`} testId="retention-export-error" />}
      {expResult && (
        <div style={{ marginTop: 12 }} data-testid="retention-export-result">
          <p style={{ fontSize: 13 }}>匯出 {expResult.count} 筆（最新在前）：</p>
          {expResult.count === 0 ? (
            <EmptyBox text="符合條件的稽核日誌為 0 筆。" testId="retention-export-empty" />
          ) : (
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--ink)' }}>
                  <th style={{ padding: 6 }}>時間</th>
                  <th style={{ padding: 6 }}>actor</th>
                  <th style={{ padding: 6 }}>action</th>
                  <th style={{ padding: 6 }}>target</th>
                  <th style={{ padding: 6 }}>detail</th>
                </tr>
              </thead>
              <tbody>
                {expResult.logs.slice(0, 50).map((l) => (
                  <tr key={l.id} style={{ borderBottom: '1px solid var(--ink)' }} data-testid="export-row">
                    <td style={{ padding: 6, whiteSpace: 'nowrap', fontSize: 12 }}>{fmtDateTime(l.created_at)}</td>
                    <td style={{ padding: 6, fontSize: 12 }}>{l.actor}</td>
                    <td style={{ padding: 6, fontSize: 12 }}>{l.action}</td>
                    <td style={{ padding: 6, fontSize: 12 }}>{l.target ?? '—'}</td>
                    <td style={{ padding: 6, fontSize: 11, maxWidth: 320, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {JSON.stringify(l.detail)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {expResult.count > 50 && (
            <p style={{ color: 'var(--muted)', fontSize: 12 }}>（僅預覽前 50 筆；完整匯出請用 CSV 下載）</p>
          )}
        </div>
      )}
    </AdminShell>
  );
}