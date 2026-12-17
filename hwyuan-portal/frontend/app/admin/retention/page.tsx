'use client';

import { useCallback, useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
import { Notice, PageHead, Section, Status } from '@/components/ui';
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
 * 保留政策：GET /v1/admin/retention；建立或修改 POST /v1/admin/retention/policies（依類別 upsert）；
 * 類別層暫停刪除 PATCH /v1/admin/retention/policies/{category}；
 * 手動清理 POST /v1/admin/retention/purge（預設只試算）；稽核匯出 GET /v1/admin/audit-logs/export（JSON／CSV）。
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
      setState({ kind: 'error', message: e instanceof ApiError ? e.message : '發生錯誤。' });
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
      setCatError(e instanceof ApiError ? e.message : '發生錯誤。');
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
      setPatchError(e instanceof ApiError ? e.message : '發生錯誤。');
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
      setPurgeError(e instanceof ApiError ? e.message : '發生錯誤。');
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
      setExpError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setExpBusy(false);
    }
  }

  return (
    <AdminShell>
      <PageHead
        title="保留政策"
        lead="每類資料保留多久、何時刪除，以及匯出稽核紀錄給外部單位。"
        actions={
          <button type="button" className="btn btn--quiet" onClick={() => setReloadTick((t) => t + 1)} disabled={state.kind === 'loading'}>
            重新整理
          </button>
        }
      />

      <Section flush>
        {state.kind === 'loading' && <LoadingBox />}
        {state.kind === 'error' && <ErrorBox message={state.message} onRetry={() => setReloadTick((t) => t + 1)} testId="retention-error" />}
        {state.kind === 'ok' && state.policies.length === 0 && <EmptyBox text="還沒有保留政策" testId="retention-empty" />}
        {state.kind === 'ok' && state.policies.length > 0 && (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>資料類別</th>
                  <th className="num">保留</th>
                  <th>刪除方式</th>
                  <th>暫停刪除</th>
                  <th>上次清理</th>
                  <th>最後修改</th>
                  <th className="actions">
                    <span className="sr-only">操作</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {state.policies.map((p) => (
                  <tr key={p.id} data-testid="retention-row">
                    <td className="mono strong">{p.category}</td>
                    <td className="num nowrap">{p.retention_days === null ? '永久' : `${p.retention_days} 天`}</td>
                    <td>{p.delete_method === 'purge_job' ? '自動清理' : '手動'}</td>
                    <td>{p.legal_hold ? <Status tone="warn">{p.hold_case ? `案號 ${p.hold_case}` : '暫停中'}</Status> : '—'}</td>
                    <td className="caption">
                      {p.last_purge ? (
                        <>
                          <span className="num">{fmtDateTime(p.last_purge.started_at)}</span>
                          <span className="table__sub">
                            {p.last_purge.dry_run ? '試算' : '已刪除'} {p.last_purge.deleted_rows} 筆
                          </span>
                        </>
                      ) : (
                        '從未清理'
                      )}
                    </td>
                    <td className="caption">
                      <span className="num">{fmtDateTime(p.updated_at)}</span>
                      <span className="table__sub mono">{p.updated_by}</span>
                    </td>
                    <td className="actions">
                      <button
                        type="button"
                        className="linkbtn"
                        onClick={() => {
                          setCatCategory(p.category);
                          setCatDays(p.retention_days === null ? '' : String(p.retention_days));
                          setCatMethod(p.delete_method);
                          setPatchCategory(p.category);
                          setPatchHold(p.legal_hold ? 'off' : 'on');
                          setPurgeCategory(p.category);
                        }}
                      >
                        帶入下方表單
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <div className="grid-2">
        <Section title="修改保留期" hint="類別不存在時會新增。保留天數留空表示永久保留。">
          <div className="grid-2">
            <div className="field">
              <label htmlFor="rp-cat">資料類別</label>
              <input id="rp-cat" className="mono" value={catCategory} onChange={(e) => setCatCategory(e.target.value)} placeholder="audit_logs" />
            </div>
            <div className="field">
              <label htmlFor="rp-days">保留天數</label>
              <input id="rp-days" value={catDays} onChange={(e) => setCatDays(e.target.value)} inputMode="numeric" placeholder="永久" />
            </div>
            <div className="field">
              <label htmlFor="rp-method">刪除方式</label>
              <select id="rp-method" value={catMethod} onChange={(e) => setCatMethod(e.target.value)}>
                <option value="manual">手動</option>
                <option value="purge_job">自動清理</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="rp-note">備註</label>
              <input id="rp-note" value={catNote} onChange={(e) => setCatNote(e.target.value)} />
            </div>
          </div>
          <div className="form-actions">
            <button type="button" className="btn" onClick={submitPolicy} disabled={catBusy || !catCategory.trim()} data-testid="retention-policy-btn">
              {catBusy ? '儲存中…' : '儲存'}
            </button>
          </div>
          {catError && <ErrorBox message={catError} testId="retention-policy-error" />}
        </Section>

        <Section title="暫停某類資料的刪除" hint="整類資料暫停刪除。只針對特定租戶時，請用「法律保留」。">
          <div className="grid-2">
            <div className="field">
              <label htmlFor="rh-cat">資料類別</label>
              <input id="rh-cat" className="mono" value={patchCategory} onChange={(e) => setPatchCategory(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="rh-hold">設定</label>
              <select id="rh-hold" value={patchHold} onChange={(e) => setPatchHold(e.target.value as 'on' | 'off')}>
                <option value="on">暫停刪除</option>
                <option value="off">恢復刪除</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="rh-case">案號（選填）</label>
              <input id="rh-case" value={patchCase} onChange={(e) => setPatchCase(e.target.value)} />
            </div>
          </div>
          <div className="form-actions">
            <button type="button" className="btn btn--ghost" onClick={submitPatch} disabled={patchBusy || !patchCategory.trim()} data-testid="retention-patch-btn">
              {patchBusy ? '套用中…' : '套用'}
            </button>
          </div>
          {patchError && <ErrorBox message={patchError} testId="retention-patch-error" />}
        </Section>
      </div>

      <Section title="手動清理" hint="只有刪除方式為「自動清理」的類別可以在這裡清理。建議先試算，確認筆數再實際刪除。">
        <div className="row row--top">
          <div className="field">
            <label htmlFor="pg-cat">資料類別</label>
            <input id="pg-cat" className="mono" value={purgeCategory} onChange={(e) => setPurgeCategory(e.target.value)} />
          </div>
          <div className="field field--fit">
            <span className="field__label" aria-hidden="true">&nbsp;</span>
            <label className="check">
              <input type="checkbox" checked={purgeDryRun} onChange={(e) => setPurgeDryRun(e.target.checked)} />
              只試算，不刪除
            </label>
          </div>
          <div className="field">
            <span className="field__label" aria-hidden="true">&nbsp;</span>
            <button type="button" className={purgeDryRun ? 'btn btn--ghost' : 'btn btn--danger'} onClick={submitPurge} disabled={purgeBusy} data-testid="retention-purge-btn">
              {purgeBusy ? '執行中…' : purgeDryRun ? '試算' : '刪除'}
            </button>
          </div>
        </div>
        <div className="mt">
          {purgeError && <ErrorBox message={purgeError} testId="retention-purge-error" />}
          {purgeResult && (
            <Notice tone={purgeResult.dry_run ? 'info' : 'warn'} testId="retention-purge-result">
              <p>
                {purgeResult.dry_run ? '試算：' : '已刪除：'}
                <span className="mono">{purgeResult.category}</span> 共 {purgeResult.deleted_rows} 筆早於 {fmtDateTime(purgeResult.cutoff)} 的資料
                {purgeResult.dry_run ? '會被刪除' : ''}。
              </p>
              <p className="muted">
                保留 {purgeResult.policy_retention_days ?? '—'} 天；{purgeResult.held_tenants_excluded} 個租戶因法律保留被排除。
              </p>
            </Notice>
          )}
        </div>
      </Section>

      <Section title="匯出稽核紀錄" hint="依條件匯出，提供給法律程序或外部稽核。預覽最多顯示 50 筆，完整資料請下載 CSV。">
        <div className="grid-3">
          <div className="field">
            <label htmlFor="ex-tenant">租戶 ID</label>
            <input id="ex-tenant" className="mono" value={expTenant} onChange={(e) => setExpTenant(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="ex-action">動作</label>
            <input id="ex-action" className="mono" value={expAction} onChange={(e) => setExpAction(e.target.value)} placeholder="app.create" />
          </div>
          <div className="field">
            <label htmlFor="ex-actor">操作者</label>
            <input id="ex-actor" className="mono" value={expActor} onChange={(e) => setExpActor(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="ex-since">開始日期</label>
            <input id="ex-since" value={expSince} onChange={(e) => setExpSince(e.target.value)} placeholder="2026-01-01" />
          </div>
          <div className="field">
            <label htmlFor="ex-until">結束日期</label>
            <input id="ex-until" value={expUntil} onChange={(e) => setExpUntil(e.target.value)} placeholder="2026-12-31" />
          </div>
        </div>
        <div className="form-actions">
          <button type="button" className="btn btn--ghost" onClick={() => submitExport('json')} disabled={expBusy} data-testid="retention-export-json-btn">
            {expBusy ? '查詢中…' : '預覽'}
          </button>
          <button type="button" className="btn" onClick={() => submitExport('csv')} disabled={expBusy} data-testid="retention-export-csv-btn">
            下載 CSV
          </button>
        </div>
        <div className="mt">
          {expError && <ErrorBox message={expError} testId="retention-export-error" />}
          {expResult && (
            <div data-testid="retention-export-result">
              {expResult.count === 0 ? (
                <EmptyBox text="沒有符合條件的紀錄" testId="retention-export-empty" />
              ) : (
                <>
                  <p className="caption muted">共 {expResult.count} 筆{expResult.count > 50 ? '，以下顯示最新 50 筆' : ''}。</p>
                  <div className="table-scroll">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>時間</th>
                          <th>動作</th>
                          <th>對象</th>
                          <th>操作者</th>
                          <th>內容</th>
                        </tr>
                      </thead>
                      <tbody>
                        {expResult.logs.slice(0, 50).map((l) => (
                          <tr key={l.id} data-testid="export-row">
                            <td className="nowrap tnum">{fmtDateTime(l.created_at)}</td>
                            <td className="mono">{l.action}</td>
                            <td className="mono">{l.target ?? '—'}</td>
                            <td className="mono muted">{l.actor}</td>
                            <td className="mono muted caption">{JSON.stringify(l.detail)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </Section>
    </AdminShell>
  );
}
