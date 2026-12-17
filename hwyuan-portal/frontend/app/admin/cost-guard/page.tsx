'use client';

import { useCallback, useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtDateTime } from '@/components/AdminStates';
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
 * 成本保護頁 `/admin/cost-guard`（WORKPKG-BK1，2026-12-17）。
 *
 * 接線（backend/app/routers/costguard.py，全部 require_operator）：
 * - GET  /v1/admin/cost-guard                       目前設定（config）＋各租戶保護狀態（records）。
 * - POST /v1/admin/cost-guard/check                 手動檢查（至少一項指標：used_gb／open_ports／month_cost）。
 * - POST /v1/admin/cost-guard/check-from-usage      以 usage_records 本月累計執行檢查。
 * - POST /v1/admin/cost-guard/{tenant_id}/resume    人工／帳務恢復（解除 PAUSE）。
 *
 * **無 mock fallback**：loading／error／empty／data 四態；空 records 顯示空狀態，
 * 不用示意資料冒充。檢查／恢復的回應如實顯示（含後端 400／404 錯誤 detail）。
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
      setCheckError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
      setUsageError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
      setResumeError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setResumeBusyId(null);
    }
  }

  return (
    <AdminShell>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <h1>成本保護</h1>
        <button onClick={() => setReloadTick((t) => t + 1)} disabled={state.kind === 'loading'} title="重新載入">
          重新載入
        </button>
      </div>

      {state.kind === 'loading' && <LoadingBox text="載入成本保護狀態（GET /v1/admin/cost-guard）…" />}
      {state.kind === 'error' && (
        <ErrorBox message={state.message} onRetry={() => setReloadTick((t) => t + 1)} testId="cost-guard-error" />
      )}
      {state.kind === 'ok' && (
        <>
          <h2 style={{ marginTop: 16 }}>目前設定</h2>
          <table style={{ borderCollapse: 'collapse' }} data-testid="cost-guard-config">
            <tbody>
              <tr>
                <td style={{ padding: 4, color: 'var(--muted)' }}>總開關</td>
                <td style={{ padding: 4 }}>{state.data.config.enabled ? 'enabled' : 'disabled'}</td>
              </tr>
              <tr>
                <td style={{ padding: 4, color: 'var(--muted)' }}>每月出網流量上限</td>
                <td style={{ padding: 4 }}>{state.data.config.monthly_egress_limit_gb} GB</td>
              </tr>
              <tr>
                <td style={{ padding: 4, color: 'var(--muted)' }}>開啟連接埠上限</td>
                <td style={{ padding: 4 }}>{state.data.config.max_open_ports}</td>
              </tr>
              <tr>
                <td style={{ padding: 4, color: 'var(--muted)' }}>單月費用上限</td>
                <td style={{ padding: 4 }}>
                  {state.data.config.monthly_cost_threshold} {state.data.config.currency}
                </td>
              </tr>
            </tbody>
          </table>

          <h2 style={{ marginTop: 16 }}>租戶保護狀態</h2>
          {state.data.records.length === 0 ? (
            <EmptyBox
              text="尚無租戶保護狀態（GET /v1/admin/cost-guard 回傳空 records）。"
              note="狀態為 process-local：後端重啟或从未檢查過的租戶不會出現在清單；可用下方「手動檢查」建立。"
              testId="cost-guard-empty"
            />
          ) : (
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--ink)' }}>
                  <th style={{ padding: 6 }}>租戶</th>
                  <th style={{ padding: 6 }}>狀態</th>
                  <th style={{ padding: 6 }}>暫停原因</th>
                  <th style={{ padding: 6 }}>最近決策</th>
                  <th style={{ padding: 6 }}>更新時間</th>
                  <th style={{ padding: 6 }}>操作</th>
                </tr>
              </thead>
              <tbody>
                {state.data.records.map((r) => (
                  <tr key={r.tenant_id} style={{ borderBottom: '1px solid var(--ink)' }} data-testid="cost-guard-row">
                    <td style={{ padding: 6, fontSize: 12 }}>{r.tenant_id.slice(0, 8)}…</td>
                    <td style={{ padding: 6 }}>{r.paused ? '已暫停（PAUSE）' : '正常'}</td>
                    <td style={{ padding: 6, fontSize: 12 }}>{r.pause_reasons.length ? r.pause_reasons.join('；') : '—'}</td>
                    <td style={{ padding: 6, fontSize: 12 }}>{r.last_decision ?? '—'}</td>
                    <td style={{ padding: 6, whiteSpace: 'nowrap', fontSize: 12 }}>{fmtDateTime(r.updated_at)}</td>
                    <td style={{ padding: 6 }}>
                      {r.paused && (
                        <button
                          type="button"
                          onClick={() => resume(r.tenant_id)}
                          disabled={resumeBusyId === r.tenant_id}
                          title="人工／帳務恢復：解除 PAUSE（寫 audit log）"
                        >
                          {resumeBusyId === r.tenant_id ? '恢復中…' : '恢復'}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {resumeError && (
            <p style={{ color: 'var(--muted)', fontSize: 13 }} data-testid="cost-guard-resume-error">
              恢復失敗：{resumeError}
            </p>
          )}
        </>
      )}

      <h2 style={{ marginTop: 24 }}>手動檢查（POST /v1/admin/cost-guard/check）</h2>
      <p style={{ color: 'var(--muted)', fontSize: 13 }}>
        至少提供一項指標；任一項超過上限 → 該租戶 PAUSE 並寫入稽核日誌。租戶不存在回 404。
      </p>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <label style={{ fontSize: 13 }}>
          租戶 ID＊
          <input value={checkTenantId} onChange={(e) => setCheckTenantId(e.target.value)} style={{ display: 'block', padding: 4 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          本月出網流量（GB）
          <input value={checkUsedGb} onChange={(e) => setCheckUsedGb(e.target.value)} inputMode="decimal" style={{ display: 'block', padding: 4, width: 120 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          開啟連接埠數
          <input value={checkOpenPorts} onChange={(e) => setCheckOpenPorts(e.target.value)} inputMode="numeric" style={{ display: 'block', padding: 4, width: 100 }} />
        </label>
        <label style={{ fontSize: 13 }}>
          本月累計費用
          <input value={checkMonthCost} onChange={(e) => setCheckMonthCost(e.target.value)} inputMode="decimal" style={{ display: 'block', padding: 4, width: 120 }} />
        </label>
        <button type="button" onClick={submitCheck} disabled={checkBusy || !checkTenantId.trim()} data-testid="cost-guard-check-btn">
          {checkBusy ? '檢查中…' : '執行檢查'}
        </button>
      </div>
      {checkError && (
        <ErrorBox message={`POST /v1/admin/cost-guard/check 失敗：${checkError}`} testId="cost-guard-check-error" />
      )}
      {checkResult && (
        <div style={{ border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 12, margin: '12px 0' }} data-testid="cost-guard-check-result">
          <p style={{ margin: 0, fontSize: 13 }}>
            <strong>結果：</strong>
            {checkResult.paused ? '已暫停（PAUSE）' : '通過（ALLOW）'}
            {checkResult.reasons.length > 0 && <>　原因：{checkResult.reasons.join('；')}</>}
          </p>
          <ul style={{ fontSize: 12, margin: '6px 0 0', paddingLeft: 18 }}>
            {checkResult.decisions.map((d, i) => (
              <li key={i}>
                {d.check} → {d.action}
                {d.reasons.length > 0 && <>（{d.reasons.join('；')}）</>}
              </li>
            ))}
          </ul>
        </div>
      )}

      <h2 style={{ marginTop: 24 }}>用量檢查（POST /v1/admin/cost-guard/check-from-usage）</h2>
      <p style={{ color: 'var(--muted)', fontSize: 13 }}>
        以計量管線（usage_records）本月累計的出網流量＋費用執行檢查，无需自帶指標。
      </p>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <label style={{ fontSize: 13 }}>
          租戶 ID＊
          <input value={usageTenantId} onChange={(e) => setUsageTenantId(e.target.value)} style={{ display: 'block', padding: 4 }} />
        </label>
        <button type="button" onClick={submitUsageCheck} disabled={usageBusy || !usageTenantId.trim()} data-testid="cost-guard-usage-btn">
          {usageBusy ? '檢查中…' : '以用量檢查'}
        </button>
      </div>
      {usageError && (
        <ErrorBox message={`POST /v1/admin/cost-guard/check-from-usage 失敗：${usageError}`} testId="cost-guard-usage-error" />
      )}
      {usageResult && (
        <div style={{ border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 12, margin: '12px 0' }} data-testid="cost-guard-usage-result">
          <p style={{ margin: 0, fontSize: 13 }}>
            <strong>結果：</strong>
            {usageResult.paused ? '已暫停（PAUSE）' : '通過（ALLOW）'}
            　本月出網 {usageResult.used_gb} GB　累計費用 {usageResult.month_cost} {usageResult.currency}
            　窗口起點 {usageResult.period_start.slice(0, 10)}
          </p>
          {usageResult.reasons.length > 0 && (
            <p style={{ fontSize: 12, margin: '6px 0 0' }}>原因：{usageResult.reasons.join('；')}</p>
          )}
        </div>
      )}
    </AdminShell>
  );
}