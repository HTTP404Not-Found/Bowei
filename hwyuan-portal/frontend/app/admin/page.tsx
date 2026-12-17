'use client';

import { useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtTime } from '@/components/AdminStates';
import {
  fetchAdminNodes,
  fetchAuditLogs,
  fetchControlPlane,
  rebalance,
  inviteUser,
  ApiError,
  type ApiAuditLog,
  type ApiControlPlane,
  type ApiNode,
  type ApiRebalanceResult,
  type ApiInviteResult,
} from '@/lib/api';
import { openSseStream } from '@/lib/sse';

/**
 * 營運總覽頁 `/admin`（任務 1.43c；WORKPKG-UA10 第二期拆路由，2026-12-17）。
 *
 * 分頁拆分後本頁只留「營運」：KPI（GET /v1/admin/nodes 加總）、控制節點狀態列
 * （WORKPKG-W3／UA10-B5：GET /v1/admin/control-plane 即時真資料，取代先前
 * 靜態示意）、重新平衡面板（POST /v1/admin/rebalance）、事件時間軸
 * （GET /v1/admin/audit-logs＋SSE /v1/admin/events/stream）、邀請使用者
 * （POST /v1/admin/invites）。節點卡／AZ 欄／ASG 表移至 `/admin/nodes`。
 *
 * **已移除 mock fallback**（UB 審計）：只有 loading／error／empty／data 四態，
 * 任何狀態都不顯示示意數字；API 錯誤如實顯示（ErrorBox＋重試）。
 * 認證：所有呼叫經 lib/api.ts request() 自動帶 Authorization（sessionStorage
 * token）；ALB 路徑由 backend v10 驗 x-amzn-oidc-accesstoken 中繼（WORKPKG-TB）。
 *
 * 重新平衡面板：action＝plan／execute／pause／resume＋threshold_percent；
 * 顯示 paused 狀態；execute 的實際搬移結果（moves／moved_nodes，WORKPKG-MF）
 * 逐節點呈現，execute 成功後靜默刷新節點清單。
 */

type Source = 'loading' | 'api' | 'error';

/** SSE 事件 → 時間軸顯示字。 */
function sseToEventText(data: string, event: string): string {
  try {
    const parsed = JSON.parse(data) as {
      type?: string;
      payload?: Record<string, unknown>;
      created_at?: string;
    };
    const payload = parsed.payload ?? {};
    const summary = JSON.stringify(payload);
    return `${parsed.type ?? event}：${summary.length > 120 ? `${summary.slice(0, 120)}…` : summary}`;
  } catch {
    return `${event}：${data}`;
  }
}

export default function AdminPage() {
  const [source, setSource] = useState<Source>('loading');
  const [nodes, setNodes] = useState<ApiNode[]>([]);
  const [events, setEvents] = useState<{ time: string; text: string }[]>([]);
  const [apiError, setApiError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  // 重新平衡面板（POST /v1/admin/rebalance；1.54：action＋threshold_percent）
  const [rebalanceAsg, setRebalanceAsg] = useState('');
  const [rebalanceReason, setRebalanceReason] = useState('');
  const [rebalanceAction, setRebalanceAction] = useState<'plan' | 'execute' | 'pause' | 'resume'>('plan');
  const [rebalanceThreshold, setRebalanceThreshold] = useState('');
  const [rebalanceResult, setRebalanceResult] = useState<ApiRebalanceResult | null>(null);
  const [rebalanceError, setRebalanceError] = useState<string | null>(null);
  const [rebalanceBusy, setRebalanceBusy] = useState(false);
  /** 最近一次回報的暫停狀態（供「暫停自動搬移」按鈕顯示）。 */
  const [rebalancePaused, setRebalancePaused] = useState<boolean | null>(null);

  // SSE 事件串流（1.43d 營運者流）
  const [sseOn, setSseOn] = useState(false);
  const [sseState, setSseState] = useState<'off' | 'connecting' | 'open' | 'error'>('off');

  // 工作包 RP（限定 email 註冊）：邀請使用者表單（POST /v1/admin/invites）
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteBusy, setInviteBusy] = useState(false);
  const [inviteResult, setInviteResult] = useState<ApiInviteResult | null>(null);
  const [inviteError, setInviteError] = useState<string | null>(null);

  // WORKPKG-W3（UA10-B5）：控制節點即時狀態（GET /v1/admin/control-plane）
  const [cp, setCp] = useState<ApiControlPlane | null>(null);
  const [cpSource, setCpSource] = useState<Source>('loading');
  const [cpError, setCpError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        // 節點清單（KPI 來源）；audit logs 為加值資訊，失敗不影響主資料。
        // 無 mock fallback：fetchAdminNodes 失敗即 error 態（如實顯示＋重試）。
        const nodeList = await fetchAdminNodes();
        if (cancelled) return;
        setNodes(nodeList);
        setSource('api');
        setApiError(null);
      } catch (e) {
        if (cancelled) return;
        setApiError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
        setSource('error');
        return;
      }
      try {
        const logs = await fetchAuditLogs(20);
        if (cancelled) return;
        setEvents(
          logs.map((l: ApiAuditLog) => ({
            time: fmtTime(l.created_at),
            text: `${l.actor}：${l.action}${l.target ? `（${l.target}）` : ''}`,
          })),
        );
      } catch {
        /* audit logs 失敗：時間軸維持空（不影響 KPI／rebalance） */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadTick]);

  // WORKPKG-W3（UA10-B5）：控制節點即時狀態（失敗不影響主資料，如實顯示錯誤）
  useEffect(() => {
    let cancelled = false;
    (async () => {
      setCpSource('loading');
      try {
        const data = await fetchControlPlane();
        if (cancelled) return;
        setCp(data);
        setCpSource('api');
        setCpError(null);
      } catch (e) {
        if (cancelled) return;
        setCpError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
        setCpSource('error');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadTick]);

  // ---------- SSE 事件串流（營運者流） ----------
  useEffect(() => {
    if (!sseOn) return;
    setSseState('connecting');
    const close = openSseStream(
      '/v1/admin/events/stream',
      {
        onOpen: () => setSseState('open'),
        onMessage: (msg) => {
          const d = new Date();
          const time = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
          setEvents((prev) => [{ time, text: sseToEventText(msg.data, msg.event) }, ...prev].slice(0, 50));
        },
        onError: () => setSseState('error'),
      },
      { maxRetries: 5 },
    );
    return () => {
      close();
      setSseState('off');
    };
  }, [sseOn]);

  const activeCount = nodes.filter((n) => n.status === 'active').length;
  const totalCpu = nodes.reduce((s, n) => s + n.cpu_capacity_millicores, 0);
  const totalMem = nodes.reduce((s, n) => s + n.memory_capacity_mb, 0);
  const usedCpu = nodes.reduce((s, n) => s + (n.cpu_used_millicores ?? 0), 0);
  const usedMem = nodes.reduce((s, n) => s + (n.memory_used_mb ?? 0), 0);
  const totalPods = nodes.reduce((s, n) => s + (n.pod_count ?? 0), 0);
  const zoneCount = new Set(nodes.map((n) => n.zone ?? 'unknown')).size;
  const cpuPct = totalCpu > 0 ? Math.round((usedCpu / totalCpu) * 100) : 0;
  const memPct = totalMem > 0 ? Math.round((usedMem / totalMem) * 100) : 0;

  /** KPI 卡：一律來自 GET /v1/admin/nodes 真實加總（無示意值）。
   *  error 態顯示「—」；api 態空 list 顯示誠實 0（cluster→DB 同步缺口 UA10-B3）。 */
  const KPIS =
    source === 'api'
      ? nodes.length === 0
        ? [
            { label: '工作節點 0 台', sub: 'GET /v1/admin/nodes 回傳空清單（後端 nodes 表無資料）' },
            { label: '容器（Pod）0 個', sub: 'pod_count 加總為 0（無節點資料）' },
            { label: 'CPU 用量 —', sub: '無節點資料，無法計算' },
            { label: '記憶體用量 —', sub: '無節點資料，無法計算' },
          ]
        : [
            { label: `工作節點 ${nodes.length} 台`, sub: `${activeCount} 台 active　容量 ${(totalCpu / 1000).toFixed(0)} vCPU / ${(totalMem / 1024).toFixed(0)} GiB` },
            { label: `容器（Pod）${totalPods} 個`, sub: `分佈於 ${zoneCount} 個可用區（GET /v1/admin/nodes 加總）` },
            { label: `CPU 用量 ${cpuPct}%`, sub: `已用 ${(usedCpu / 1000).toFixed(1)} / ${(totalCpu / 1000).toFixed(0)} vCPU（實際用量；NodeOut 無要求欄位）` },
            { label: `記憶體用量 ${memPct}%`, sub: `已用 ${(usedMem / 1024).toFixed(1)} / ${(totalMem / 1024).toFixed(0)} GiB（實際用量；NodeOut 無要求欄位）` },
          ]
      : [
          { label: '工作節點 —', sub: source === 'error' ? 'API 錯誤（見下方）' : '載入中…' },
          { label: '容器（Pod）—', sub: source === 'error' ? 'API 錯誤（見下方）' : '載入中…' },
          { label: 'CPU 用量 —', sub: source === 'error' ? 'API 錯誤（見下方）' : '載入中…' },
          { label: '記憶體用量 —', sub: source === 'error' ? 'API 錯誤（見下方）' : '載入中…' },
        ];

  // ---------- 重新平衡（plan／execute／pause／resume＋門檻） ----------
  async function runRebalance(action?: 'plan' | 'execute' | 'pause' | 'resume') {
    const act = action ?? rebalanceAction;
    setRebalanceBusy(true);
    setRebalanceError(null);
    setRebalanceResult(null);
    try {
      const threshold = Number(rebalanceThreshold);
      const out = await rebalance({
        ...(rebalanceAsg.trim() ? { asg_name: rebalanceAsg.trim() } : {}),
        reason: rebalanceReason.trim(),
        action: act,
        ...(rebalanceThreshold.trim() && threshold >= 1 && threshold <= 100
          ? { threshold_percent: Math.round(threshold) }
          : {}),
      });
      setRebalanceResult(out);
      if (typeof out.paused === 'boolean') setRebalancePaused(out.paused);
      if (act === 'execute') {
        // execute 會實際搬移並更新 node.status（WORKPKG-MF）：靜默刷新節點清單。
        fetchAdminNodes()
          .then((list) => setNodes(list))
          .catch(() => {
            /* 刷新失敗不影響已顯示的搬移結果 */
          });
      }
    } catch (e) {
      setRebalanceError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setRebalanceBusy(false);
    }
  }

  /** 「暫停自動搬移／恢復自動搬移」按鈕：直接送 pause 或 resume。 */
  function toggleRebalancePause() {
    void runRebalance(rebalancePaused ? 'resume' : 'pause');
  }

  // ---------- 工作包 RP：邀請使用者（限定 email 註冊） ----------
  async function submitInvite() {
    const email = inviteEmail.trim();
    if (!email) {
      setInviteError('請輸入 email');
      return;
    }
    setInviteBusy(true);
    setInviteError(null);
    setInviteResult(null);
    try {
      const result = await inviteUser(email);
      setInviteResult(result);
      setInviteEmail('');
    } catch (e) {
      setInviteError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setInviteBusy(false);
    }
  }

  return (
    <AdminShell>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <h1>營運總覽</h1>
        <span>
          {source === 'api' ? '資料來源：GET /v1/admin/nodes＋GET /v1/admin/audit-logs' : source === 'error' ? '資料來源：API 錯誤' : '載入中…'}　
          <button
            onClick={toggleRebalancePause}
            disabled={rebalanceBusy || source !== 'api'}
            title={source !== 'api' ? '需後端 API 連線' : 'POST /v1/admin/rebalance（pause／resume）'}
          >
            {rebalancePaused ? '自動搬移已暫停（點擊恢復）' : '暫停自動搬移'}
          </button>
        </span>
      </div>

      {source === 'loading' && <LoadingBox text="載入營運資料（GET /v1/admin/nodes）…" />}
      {source === 'error' && (
        <ErrorBox message={apiError ?? '未知錯誤'} onRetry={() => setReloadTick((t) => t + 1)} testId="ops-error" />
      )}
      {source === 'api' && nodes.length === 0 && (
        <EmptyBox
          text="後端 nodes 表為空：GET /v1/admin/nodes 回傳空清單。"
          note="WORKPKG-V3 已補 cluster→DB 同步（背景排程器 NODE_SYNC_ENABLED 每 60 秒一輪；「節點總覽」分頁亦有「同步集群」按鈕可立即触发）。若仍為 0，請确认 backend pod 的 kubectl 可讀集群與 metrics.k8s.io RBAC。本頁如實顯示 API 數字、不以示意值冒充。"
          testId="nodes-empty-banner"
        />
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 16, margin: '16px 0' }}>
        {KPIS.map((k) => (
          <div key={k.label} style={{ background: 'var(--ink)', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 16 }}>
            <div style={{ fontWeight: 700 }}>{k.label}</div>
            <div style={{ color: 'var(--muted)', fontSize: 13 }}>{k.sub}</div>
          </div>
        ))}
      </div>

      {/* WORKPKG-W3（UA10-B5）：控制節點即時狀態（GET /v1/admin/control-plane）。
          取代先前「靜態示意·無後端端點」佔位；如實顯示（null＝無法判定、
          errors＝各步失敗原因），不以示意值冒充。 */}
      <section style={{ background: 'var(--ink)', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 16 }}>
        <h2 style={{ marginTop: 0 }}>
          控制節點：RKE2 server＋平台元件（不跑租戶容器）
          <span style={{ marginLeft: 10, fontSize: 12, fontWeight: 400, color: 'var(--muted)' }}>
            （GET /v1/admin/control-plane 即時資料）{' '}
            <button onClick={() => setReloadTick((t) => t + 1)} disabled={cpSource === 'loading'} style={{ fontSize: 11 }} data-testid="cp-refresh-button">
              {cpSource === 'loading' ? '載入中…' : '重新整理'}
            </button>
          </span>
        </h2>
        {cpSource === 'loading' && <LoadingBox text="載入控制節點狀態（GET /v1/admin/control-plane）…" />}
        {cpSource === 'error' && (
          <ErrorBox message={cpError ?? '未知錯誤'} onRetry={() => setReloadTick((t) => t + 1)} testId="cp-error" />
        )}
        {cpSource === 'api' && cp && (
          <>
            {cp.nodes.length === 0 ? (
              <p style={{ color: 'var(--muted)', fontSize: 13 }} data-testid="cp-empty">
                （集群無 control-plane 角色節點——kubectl get nodes 如實回報，不以示意值冒充）
              </p>
            ) : (
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }} data-testid="cp-node-table">
                <thead>
                  <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--ink)' }}>
                    <th style={{ padding: 6 }}>節點</th><th style={{ padding: 6 }}>可用區</th>
                    <th style={{ padding: 6 }}>Ready</th><th style={{ padding: 6 }}>API</th>
                    <th style={{ padding: 6 }}>etcd</th><th style={{ padding: 6 }}>資料卷</th>
                    <th style={{ padding: 6 }}>上次 S3 快照</th>
                  </tr>
                </thead>
                <tbody>
                  {cp.nodes.map((n) => (
                    <tr key={n.name} style={{ borderBottom: '1px solid var(--rule)' }}>
                      <td style={{ padding: 6 }}>{n.name}（不可封鎖或排空）</td>
                      <td style={{ padding: 6 }}>{n.zone ?? '—'}</td>
                      <td style={{ padding: 6 }}>{n.ready ? '✓' : '✗'}</td>
                      <td style={{ padding: 6 }} title="kube-apiserver static pod Running；null＝無法判定">{n.api_ok === null ? '—' : n.api_ok ? '✓' : '✗'}</td>
                      <td style={{ padding: 6 }} title="etcd static pod Running；null＝無法判定">{n.etcd_ok === null ? '—' : n.etcd_ok ? '✓' : '✗'}</td>
                      <td style={{ padding: 6 }} title="stats/summary node.fs.capacityBytes（GB）">{n.volume_gb !== null ? `${n.volume_gb} GiB` : '—'}</td>
                      <td style={{ padding: 6 }} title="K8s API 無此資訊（AWS 侧 EBS snapshot），一律 —">—</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {cp.platform_pods.length > 0 && (
              <p style={{ fontSize: 12, color: 'var(--muted)', marginTop: 8 }} data-testid="cp-platform-pods">
                平台元件（kube-system）：{cp.platform_pods.length} 個 pod；
                未 ready {cp.platform_pods.filter((p) => !p.ready).length} 個；
                重啟合計 {cp.platform_pods.reduce((s, p) => s + p.restarts, 0)} 次。
                {cp.platform_pods.filter((p) => !p.ready).length > 0 && (
                  <>未 ready：{cp.platform_pods.filter((p) => !p.ready).slice(0, 10).map((p) => p.name).join('、')}{cp.platform_pods.filter((p) => !p.ready).length > 10 ? '…' : ''}</>
                )}
              </p>
            )}
            {cp.errors.length > 0 && (
              <p style={{ fontSize: 12, color: 'var(--ink)', marginTop: 8 }} data-testid="cp-errors">
                部分查詢失敗（如實回報，对应欄位顯示 —）：{cp.errors.join('；')}
              </p>
            )}
            <p style={{ color: 'var(--muted)', fontSize: 12, marginTop: 8 }}>
              來源：GET /v1/admin/control-plane（WORKPKG-W3／UA10-B5；即時查集群：control-plane 角色節點
              ＋kube-apiserver／etcd static pod 狀態＋stats/summary 磁碟容量；不落 DB）。
              API／etcd 判定為 static pod 健康代理（非 etcdctl .member list，backend 無 etcd 憑證）。
            </p>
          </>
        )}
      </section>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        <section style={{ background: 'var(--ink)', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2 style={{ marginTop: 0 }}>重新平衡面板</h2>
          <p style={{ fontSize: 13 }}>
            ASG（留空＝全部）：<input value={rebalanceAsg} onChange={(e) => setRebalanceAsg(e.target.value)} placeholder="（全部）" style={{ width: 140, padding: 4 }} />{' '}
            原因：<input value={rebalanceReason} onChange={(e) => setRebalanceReason(e.target.value)} placeholder="例：可用區 c 容量不足" style={{ width: 200, padding: 4 }} />{' '}
            動作：
            <select value={rebalanceAction} onChange={(e) => setRebalanceAction(e.target.value as 'plan' | 'execute' | 'pause' | 'resume')} style={{ padding: 4 }}>
              <option value="plan">plan（僅建議）</option>
              <option value="execute">execute（實際執行 cordon→drain 搬移）</option>
              <option value="pause">pause（暫停自動搬移）</option>
              <option value="resume">resume（恢復自動搬移）</option>
            </select>{' '}
            門檻（%）：<input type="number" min={1} max={100} value={rebalanceThreshold} onChange={(e) => setRebalanceThreshold(e.target.value)} placeholder="預設" style={{ width: 60, padding: 4 }} />{' '}
            <button onClick={() => runRebalance()} disabled={rebalanceBusy}>{rebalanceBusy ? '處理中…' : '送出'}</button>
          </p>
          {rebalancePaused !== null && (
            <p style={{ fontSize: 13, color: rebalancePaused ? 'var(--ink)' : 'var(--ok)' }}>
              自動搬移狀態：{rebalancePaused ? '已暫停' : '進行中'}（來源：POST /v1/admin/rebalance 回報）
            </p>
          )}
          {rebalanceError && <p style={{ color: 'var(--ink)', fontSize: 13 }} data-testid="rebalance-error">{rebalanceError}</p>}
          {rebalanceResult && (
            <div style={{ background: 'var(--ink)', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 12 }}>
              <p style={{ fontSize: 13 }}>
                action：{rebalanceResult.action}　candidate 數：{rebalanceResult.candidates.length}　稽核日誌：{rebalanceResult.audit_log_id}
                {typeof rebalanceResult.threshold_percent === 'number' && <>　門檻：{rebalanceResult.threshold_percent}%</>}
                {typeof rebalanceResult.paused === 'boolean' && <>　paused：{rebalanceResult.paused ? '是' : '否'}</>}
              </p>
              {rebalanceResult.candidates.length > 0 && (
                <pre style={{ color: 'var(--rule)', fontSize: 12, overflowX: 'auto' }}>
                  {JSON.stringify(rebalanceResult.candidates, null, 2)}
                </pre>
              )}
              {((rebalanceResult.moves?.length ?? 0) > 0 || (rebalanceResult.moved_nodes?.length ?? 0) > 0) && (
                <div style={{ marginTop: 8 }}>
                  <p style={{ fontSize: 13, margin: '0 0 4px' }}>
                    實際搬移（WORKPKG-MF）：{rebalanceResult.moved_nodes?.length ?? rebalanceResult.moves?.length ?? 0} 個節點
                    {rebalanceResult.moved_nodes && rebalanceResult.moved_nodes.length > 0 && (
                      <>：{rebalanceResult.moved_nodes.join('、')}</>
                    )}
                  </p>
                  {(rebalanceResult.moves ?? []).map((m, i) => (
                    <div
                      key={i}
                      style={{ fontSize: 12, color: m.status === 'failed' ? 'var(--ink)' : 'var(--rule)', padding: '2px 0' }}
                    >
                      {m.node_name}：利用率 {m.utilization_percent}%
                      {m.cordoned ? ' · 已封鎖' : ''}
                      {m.drained ? ' · 已排空' : ''}
                      {m.status ? ` · ${m.status}` : ''}
                      {m.error ? ` · 錯誤：${m.error}` : ''}
                    </div>
                  ))}
                </div>
              )}
              <p style={{ color: 'var(--muted)', fontSize: 12 }}>來源：POST /v1/admin/rebalance（plan 僅建議；execute 經集群執行器實際 cordon→drain，結果含 moves／moved_nodes，WORKPKG-MF）</p>
            </div>
          )}

          <h3 style={{ marginTop: 16 }}>邀請／預建使用者（補充管道）</h3>
          <p style={{ color: 'var(--rule)', fontSize: 13 }}>
            自助註冊已限定 @asia.edu.tw／@live.asia.edu.tw 信箱（Cognito PreSignUp Lambda 域名白名單）。
            此表單為營運者補充管道：POST /v1/admin/invites → Cognito AdminCreateUser，結果記 audit log。
          </p>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <input
              type="email"
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') submitInvite(); }}
              placeholder="new-user@example.com"
              aria-label="邀請 email"
              style={{ flex: '1 1 260px', padding: '8px 10px', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', fontSize: 14 }}
            />
            <button
              onClick={submitInvite}
              disabled={inviteBusy}
              title="POST /v1/admin/invites"
              style={{ padding: '8px 16px', background: 'var(--ink)', color: 'var(--paper)', border: 'none', borderRadius: 'var(--radius)', cursor: inviteBusy ? 'wait' : 'pointer', fontSize: 14 }}
            >
              {inviteBusy ? '邀請中…' : '發送邀請'}
            </button>
          </div>
          {inviteResult && (
            <p style={{ marginTop: 10, fontSize: 13, color: 'var(--ok, #1a7f37)' }} data-testid="invite-result">
              ✓ 已建立帳號：<strong>{inviteResult.email}</strong>（status：{inviteResult.status}；backend：{inviteResult.backend}；sub：{inviteResult.sub.slice(0, 8)}…；audit：{inviteResult.audit_log_id ?? '—'}）。
              首次登入需更改 Cognito 交付的臨時密碼。
            </p>
          )}
          {inviteError && (
            <p style={{ marginTop: 10, fontSize: 13, color: 'var(--ink)' }} data-testid="invite-error">
              邀請失敗：{inviteError}
            </p>
          )}
        </section>

        <section style={{ background: 'var(--ink)', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2 style={{ marginTop: 0 }}>
            事件時間軸
            <button
              onClick={() => setSseOn((v) => !v)}
              style={{ marginLeft: 12, fontSize: 12, padding: '2px 10px', background: sseOn ? 'var(--ok)' : 'var(--ink)', color: 'var(--paper)', border: 'none', borderRadius: 'var(--radius)', cursor: 'pointer' }}
            >
              {sseOn ? '停止即時串流' : '啟用即時串流（SSE）'}
            </button>
            {sseOn && (
              <span style={{ marginLeft: 8, fontSize: 12, color: sseState === 'open' ? 'var(--ok)' : sseState === 'error' ? 'var(--ink)' : 'var(--muted)' }}>
                {sseState === 'open' ? '● 已連線' : sseState === 'connecting' ? '○ 連線中…' : sseState === 'error' ? '● 連線錯誤（自動重連中）' : ''}
              </span>
            )}
          </h2>
          {events.length === 0 && source !== 'loading' && (
            <EmptyBox
              text="尚無事件。"
              note={source === 'error' ? 'API 錯誤（見上方）；無法載入稽核事件。' : '來源：GET /v1/admin/audit-logs（最新 20 筆）；完整清單見「稽核」分頁。'}
              testId="events-empty"
            />
          )}
          {events.map((e, i) => (
            <div key={i} style={{ display: 'flex', gap: 12, padding: '6px 0', borderBottom: '1px solid var(--ink)', fontSize: 14 }}>
              <span style={{ color: 'var(--muted)' }}>{e.time}</span>
              <span style={{ color: 'var(--rule)' }}>{e.text}</span>
            </div>
          ))}
          <p style={{ color: 'var(--muted)', fontSize: 13 }}>
            （來源：GET /v1/admin/audit-logs
            {sseOn ? '；即時事件來自 GET /v1/admin/events/stream（SSE）' : ''}）
          </p>
        </section>
      </div>
    </AdminShell>
  );
}