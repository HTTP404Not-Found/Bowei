'use client';

import { useCallback, useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
import { Notice, PageHead, Section, Stats, Status } from '@/components/ui';
import {
  ApiError,
  fetchCostGuard,
  resumeCostGuard,
  runCostGuardCheck,
  runCostGuardCheckFromUsage,
  type ApiCostGuardCheckOut,
  type ApiCostGuardOut,
  type ApiCostGuardUsageCheckOut,
} from '@/lib/api';

/**
 * 成本保護：設定與各租戶狀態 GET /v1/admin/cost-guard；手動試算 POST …/check；
 * 依本月用量檢查 POST …/check-from-usage；恢復 POST …/{tenant_id}/resume。
 * 狀態保存在後端程序記憶體中，重啟後清空。
 */

type GuardState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'ok'; data: ApiCostGuardOut };

export default function AdminCostGuardPage() {
  const [state, setState] = useState<GuardState>({ kind: 'loading' });
  const [reloadTick, setReloadTick] = useState(0);

  // 手動檢查表單（POST /check）
  const [checkTenantId, setCheckTenantId] = useState('');
  const [checkUsedGb, setCheckUsedGb] = useState('');
  const [checkOpenPorts, setCheckOpenPorts] = useState('');
  const [checkMonthCost, setCheckMonthCost] = useState('');
  const [checkBusy, setCheckBusy] = useState(false);
  const [checkResult, setCheckResult] = useState<ApiCostGuardCheckOut | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);

  // 用量檢查（POST /check-from-usage）
  const [usageTenantId, setUsageTenantId] = useState('');
  const [usageBusy, setUsageBusy] = useState(false);
  const [usageResult, setUsageResult] = useState<ApiCostGuardUsageCheckOut | null>(null);
  const [usageError, setUsageError] = useState<string | null>(null);

  // 恢復（POST /{tenant_id}/resume）
  const [resumeBusyId, setResumeBusyId] = useState<string | null>(null);
  const [resumeError, setResumeError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setState({ kind: 'loading' });
    try {
      const data = await fetchCostGuard();
      setState({ kind: 'ok', data });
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

  async function submitCheck() {
    setCheckBusy(true);
    setCheckError(null);
    setCheckResult(null);
    try {
      const payload: { tenant_id: string; used_gb?: number; open_ports?: number; month_cost?: number } = {
        tenant_id: checkTenantId.trim(),
      };
      if (checkUsedGb.trim() !== '') payload.used_gb = Number(checkUsedGb);
      if (checkOpenPorts.trim() !== '') payload.open_ports = Number(checkOpenPorts);
      if (checkMonthCost.trim() !== '') payload.month_cost = Number(checkMonthCost);
      const result = await runCostGuardCheck(payload);
      setCheckResult(result);
      setReloadTick((t) => t + 1); // 檢查可能改 paused 狀態，重載 records
    } catch (e) {
      setCheckError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setCheckBusy(false);
    }
  }

  async function submitUsageCheck() {
    setUsageBusy(true);
    setUsageError(null);
    setUsageResult(null);
    try {
      const result = await runCostGuardCheckFromUsage(usageTenantId.trim());
      setUsageResult(result);
      setReloadTick((t) => t + 1);
    } catch (e) {
      setUsageError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setUsageBusy(false);
    }
  }

  async function resume(tenantId: string) {
    setResumeBusyId(tenantId);
    setResumeError(null);
    try {
      await resumeCostGuard(tenantId);
      setReloadTick((t) => t + 1);
    } catch (e) {
      setResumeError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setResumeBusyId(null);
    }
  }

  const records = state.kind === 'ok' ? state.data.records : [];
  const pausedCount = records.filter((r) => r.paused).length;

  return (
    <AdminShell>
      <PageHead
        title="成本保護"
        lead="租戶用量超過上限時自動暫停，避免帳單失控。確認後可以手動恢復。"
        actions={
          <button type="button" className="btn btn--quiet" onClick={() => setReloadTick((t) => t + 1)} disabled={state.kind === 'loading'}>
            重新整理
          </button>
        }
      />

      {state.kind === 'loading' && <LoadingBox />}
      {state.kind === 'error' && <ErrorBox message={state.message} onRetry={() => setReloadTick((t) => t + 1)} testId="cost-guard-error" />}
      {state.kind === 'ok' && (
        <>
          <div data-testid="cost-guard-config">
            <Stats
              items={[
                { label: '自動保護', value: state.data.config.enabled ? '開啟' : '關閉' },
                { label: '每月對外流量上限', value: `${state.data.config.monthly_egress_limit_gb} GB` },
                { label: '對外連接埠上限', value: state.data.config.max_open_ports },
                { label: '每月費用上限', value: `${state.data.config.monthly_cost_threshold} ${state.data.config.currency}` },
              ]}
            />
          </div>

          <Section title="租戶狀態" hint={records.length > 0 ? `${records.length} 個租戶已檢查過，其中 ${pausedCount} 個被暫停。` : undefined}>
            {resumeError && <Notice tone="err" testId="cost-guard-resume-error">{resumeError}</Notice>}
            {records.length === 0 ? (
              <EmptyBox text="還沒有檢查紀錄" note="後端重啟後紀錄會清空。可以用下方的檢查建立紀錄。" testId="cost-guard-empty" />
            ) : (
              <div className="table-scroll">
                <table className="table">
                  <thead>
                    <tr>
                      <th>租戶</th>
                      <th>狀態</th>
                      <th>原因</th>
                      <th>最近判定</th>
                      <th>更新時間</th>
                      <th className="actions">
                        <span className="sr-only">操作</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {records.map((r) => (
                      <tr key={r.tenant_id} data-testid="cost-guard-row">
                        <td className="mono" title={r.tenant_id}>
                          {r.tenant_id.slice(0, 8)}
                        </td>
                        <td>{r.paused ? <Status tone="down">已暫停</Status> : <Status tone="on">正常</Status>}</td>
                        <td>{r.pause_reasons.length ? r.pause_reasons.join('；') : '—'}</td>
                        <td className="mono">{r.last_decision ?? '—'}</td>
                        <td className="nowrap tnum">{fmtDateTime(r.updated_at)}</td>
                        <td className="actions">
                          {r.paused && (
                            <button type="button" className="linkbtn" onClick={() => resume(r.tenant_id)} disabled={resumeBusyId === r.tenant_id}>
                              {resumeBusyId === r.tenant_id ? '恢復中…' : '恢復'}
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
        </>
      )}

      <div className="grid-2">
        <Section title="依本月用量檢查" hint="用計費系統記錄的本月流量與費用檢查一個租戶。">
          <div className="row row--top">
            <div className="field grow">
              <label htmlFor="cg-usage-tenant">租戶 ID</label>
              <input id="cg-usage-tenant" className="mono" value={usageTenantId} onChange={(e) => setUsageTenantId(e.target.value)} />
            </div>
            <div className="field">
              <span className="field__label" aria-hidden="true">&nbsp;</span>
              <button type="button" className="btn btn--ghost" onClick={submitUsageCheck} disabled={usageBusy || !usageTenantId.trim()} data-testid="cost-guard-usage-btn">
                {usageBusy ? '檢查中…' : '檢查'}
              </button>
            </div>
          </div>
          <div className="mt">
            {usageError && <ErrorBox message={usageError} testId="cost-guard-usage-error" />}
            {usageResult && (
              <Notice tone={usageResult.paused ? 'err' : 'ok'} testId="cost-guard-usage-result">
                <p>
                  {usageResult.paused ? '超過上限，已暫停。' : '在上限內。'}本月流量 {usageResult.used_gb} GB，費用 {usageResult.month_cost} {usageResult.currency}（自 {usageResult.period_start.slice(0, 10)} 起）。
                </p>
                {usageResult.reasons.length > 0 && <p>{usageResult.reasons.join('；')}</p>}
              </Notice>
            )}
          </div>
        </Section>

        <Section title="手動試算" hint="自己填數值檢查。至少填一項；超過任何一項上限，該租戶就會被暫停。">
          <div className="grid-2">
            <div className="field">
              <label htmlFor="cg-tenant">租戶 ID</label>
              <input id="cg-tenant" className="mono" value={checkTenantId} onChange={(e) => setCheckTenantId(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="cg-gb">本月對外流量（GB）</label>
              <input id="cg-gb" value={checkUsedGb} onChange={(e) => setCheckUsedGb(e.target.value)} inputMode="decimal" />
            </div>
            <div className="field">
              <label htmlFor="cg-ports">對外連接埠數</label>
              <input id="cg-ports" value={checkOpenPorts} onChange={(e) => setCheckOpenPorts(e.target.value)} inputMode="numeric" />
            </div>
            <div className="field">
              <label htmlFor="cg-cost">本月費用</label>
              <input id="cg-cost" value={checkMonthCost} onChange={(e) => setCheckMonthCost(e.target.value)} inputMode="decimal" />
            </div>
          </div>
          <div className="form-actions">
            <button type="button" className="btn btn--danger" onClick={submitCheck} disabled={checkBusy || !checkTenantId.trim()} data-testid="cost-guard-check-btn">
              {checkBusy ? '檢查中…' : '檢查'}
            </button>
          </div>
          <div className="mt">
            {checkError && <ErrorBox message={checkError} testId="cost-guard-check-error" />}
            {checkResult && (
              <Notice tone={checkResult.paused ? 'err' : 'ok'} testId="cost-guard-check-result">
                <p>
                  {checkResult.paused ? '超過上限，已暫停。' : '在上限內。'}
                  {checkResult.reasons.length > 0 && ` ${checkResult.reasons.join('；')}`}
                </p>
                <ul className="caption">
                  {checkResult.decisions.map((d, i) => (
                    <li key={i}>
                      <span className="mono">{d.check}</span>：{d.action}
                      {d.reasons.length > 0 && `（${d.reasons.join('；')}）`}
                    </li>
                  ))}
                </ul>
              </Notice>
            )}
          </div>
        </Section>
      </div>
    </AdminShell>
  );
}
