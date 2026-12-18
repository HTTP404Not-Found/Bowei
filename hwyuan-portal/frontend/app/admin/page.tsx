'use client';

import { useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox, fmtTime } from '@/components/AdminStates';
import { Notice, PageHead, Section, Stats, Status } from '@/components/ui';
import {
  fetchAdminNodes,
  fetchAuditLogs,
  fetchControlPlane,
  rebalance,
  inviteUser,
  runCleanup,
  ApiError,
  type ApiAuditLog,
  type ApiCleanupResult,
  type ApiControlPlane,
  type ApiNode,
  type ApiRebalanceResult,
  type ApiInviteResult,
} from '@/lib/api';
import { openSseStream } from '@/lib/sse';

/**
 * 營運總覽：節點加總 GET /v1/admin/nodes；控制節點 GET /v1/admin/control-plane；
 * 重新平衡 POST /v1/admin/rebalance（plan／execute／pause／resume＋門檻）；
 * 事件 GET /v1/admin/audit-logs＋SSE /v1/admin/events/stream；邀請 POST /v1/admin/invites；
 * 清理 POST /v1/admin/cleanup（WORKPKG-PN1：先 dry-run 列候選，再執行實刪）。
 * 只有 loading／error／empty／data 四態，不顯示示意數字。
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

/** WORKPKG-PN1：清理原因→中文標籤（未知代碼 fallback 顯示原值）。 */
const CLEANUP_REASON_LABELS: Record<string, string> = {
  failed_pod: 'Failed Pod（>1 小時）',
  succeeded_pod: 'Succeeded Pod（>1 小時）',
  orphan_pod: '孤兒 Pod（owner 不存在）',
  stuck_terminating: '卡 Terminating（>10 分鐘）',
  failed_job: '失敗 Job（>1 小時）',
};

/** WORKPKG-PN1：秒數年齡→人讀（分鐘／小時／天）。 */
function fmtAge(seconds: number): string {
  if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))} 分鐘`;
  if (seconds < 86400) return `${(seconds / 3600).toFixed(1)} 小時`;
  return `${(seconds / 86400).toFixed(1)} 天`;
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

  // WORKPKG-PN1：殭屍／舊 Pod 清理（POST /v1/admin/cleanup；先 dry-run 再執行）
  const [cleanupBusy, setCleanupBusy] = useState(false);
  const [cleanupResult, setCleanupResult] = useState<ApiCleanupResult | null>(null);
  const [cleanupError, setCleanupError] = useState<string | null>(null);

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
        setApiError(e instanceof ApiError ? e.message : '發生錯誤。');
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
        setCpError(e instanceof ApiError ? e.message : '發生錯誤。');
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
  // WORKPKG-QJ1：用戶／系統 pod 分流總數（admin 頁分开統計；總數＝原 pod_count）
  const totalUserPods = nodes.reduce((s, n) => s + (n.pod_count_user ?? 0), 0);
  const totalSystemPods = nodes.reduce((s, n) => s + (n.pod_count_system ?? 0), 0);
  const zoneCount = new Set(nodes.map((n) => n.zone ?? 'unknown')).size;
  const cpuPct = totalCpu > 0 ? Math.round((usedCpu / totalCpu) * 100) : 0;
  const memPct = totalMem > 0 ? Math.round((usedMem / totalMem) * 100) : 0;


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
      setRebalanceError(e instanceof ApiError ? e.message : '發生錯誤。');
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
      setInviteError('請輸入 Email。');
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
      setInviteError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setInviteBusy(false);
    }
  }

  // ---------- WORKPKG-PN1：殭屍／舊 Pod 清理（dry-run → execute） ----------
  /** dry_run=true 只列候選；dry_run=false 實際刪除（預覽後才出現執行按鈕）。 */
  async function runCleanupAction(dryRun: boolean) {
    setCleanupBusy(true);
    setCleanupError(null);
    try {
      const out = await runCleanup(dryRun);
      setCleanupResult(out);
    } catch (e) {
      setCleanupError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setCleanupBusy(false);
    }
  }

  const notReady = cp ? cp.platform_pods.filter((p) => !p.ready) : [];

  return (
    <AdminShell>
      <PageHead
        title="營運總覽"
        lead="叢集容量、控制節點狀態與最近的操作。"
        actions={
          <>
            <button type="button" className="btn btn--quiet" onClick={() => setReloadTick((t) => t + 1)}>
              重新整理
            </button>
            <button type="button" className="btn btn--quiet" onClick={toggleRebalancePause} disabled={rebalanceBusy || source !== 'api'}>
              {rebalancePaused ? '恢復自動搬移' : '暫停自動搬移'}
            </button>
          </>
        }
      />

      {source === 'loading' && <LoadingBox />}
      {source === 'error' && <ErrorBox message={apiError ?? '發生錯誤。'} onRetry={() => setReloadTick((t) => t + 1)} testId="ops-error" />}
      {source === 'api' && nodes.length === 0 && (
        <EmptyBox
          text="還沒有節點資料"
          note="節點同步每 60 秒執行一次，也可以到「節點」頁手動同步。仍為 0 時，請確認後端能讀取叢集與 metrics。"
          testId="nodes-empty-banner"
        />
      )}

      {source === 'api' && nodes.length > 0 && (
        <Stats
          items={[
            { label: '工作節點', value: nodes.length, note: `${activeCount} 台可用 · ${zoneCount} 個可用區` },
            // WORKPKG-QJ1：「容器」卡拆成用戶／系統兩格（總數＝原 pod_count）
            { label: '用戶 Pods', value: totalUserPods, note: '租戶應用' },
            { label: '系統 Pods', value: totalSystemPods, note: '平台元件' },
            { label: 'CPU 使用率', value: `${cpuPct}%`, note: `${(usedCpu / 1000).toFixed(1)}／${(totalCpu / 1000).toFixed(0)} vCPU` },
            { label: '記憶體使用率', value: `${memPct}%`, note: `${(usedMem / 1024).toFixed(1)}／${(totalMem / 1024).toFixed(0)} GiB` },
          ]}
        />
      )}

      <Section title="控制節點" hint="執行 RKE2 server 與平台元件，不跑租戶容器，不可封鎖或排空。">
        {cpSource === 'loading' && <LoadingBox />}
        {cpSource === 'error' && <ErrorBox message={cpError ?? '發生錯誤。'} onRetry={() => setReloadTick((t) => t + 1)} testId="cp-error" />}
        {cpSource === 'api' && cp && (
          <div className="stack">
            {cp.nodes.length === 0 ? (
              <p className="caption muted" data-testid="cp-empty">叢集回報沒有 control-plane 節點。</p>
            ) : (
              <div className="table-scroll">
                <table className="table" data-testid="cp-node-table">
                  <thead>
                    <tr>
                      <th>節點</th>
                      <th>可用區</th>
                      <th>Ready</th>
                      <th>API server</th>
                      <th>etcd</th>
                      <th className="num">磁碟</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cp.nodes.map((n) => (
                      <tr key={n.name}>
                        <td className="mono">{n.name}</td>
                        <td>{n.zone ?? '—'}</td>
                        <td>{n.ready ? <Status tone="on">正常</Status> : <Status tone="down">異常</Status>}</td>
                        <td>{n.api_ok === null ? '—' : n.api_ok ? <Status tone="on">正常</Status> : <Status tone="down">異常</Status>}</td>
                        <td>{n.etcd_ok === null ? '—' : n.etcd_ok ? <Status tone="on">正常</Status> : <Status tone="down">異常</Status>}</td>
                        <td className="num">{n.volume_gb !== null ? `${n.volume_gb} GiB` : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {cp.platform_pods.length > 0 && (
              <p className="caption" data-testid="cp-platform-pods">
                平台元件 {cp.platform_pods.length} 個 Pod
                <span className="sep" />
                {notReady.length === 0 ? <Status tone="on">全部就緒</Status> : <Status tone="down">{notReady.length} 個未就緒</Status>}
                <span className="sep" />
                重啟合計 {cp.platform_pods.reduce((s, p) => s + p.restarts, 0)} 次
              </p>
            )}
            {notReady.length > 0 && (
              <p className="caption mono text-down">
                {notReady.slice(0, 10).map((p) => p.name).join('、')}
                {notReady.length > 10 ? '…' : ''}
              </p>
            )}
            {cp.errors.length > 0 && (
              <Notice tone="warn" testId="cp-errors">
                部分資訊讀不到：{cp.errors.join('；')}
              </Notice>
            )}
          </div>
        )}
      </Section>

      <div className="split">
        <div>
          <Section title="重新平衡" hint="先用「只看建議」確認，再執行實際搬移（封鎖後排空）。">
            <div className="grid-2">
              <div className="field">
                <label htmlFor="rb-asg">Auto Scaling 群組</label>
                <input id="rb-asg" value={rebalanceAsg} onChange={(e) => setRebalanceAsg(e.target.value)} placeholder="留空＝全部" />
              </div>
              <div className="field">
                <label htmlFor="rb-reason">原因</label>
                <input id="rb-reason" value={rebalanceReason} onChange={(e) => setRebalanceReason(e.target.value)} placeholder="可用區 c 容量不足" />
              </div>
              <div className="field">
                <label htmlFor="rb-action">動作</label>
                <select id="rb-action" value={rebalanceAction} onChange={(e) => setRebalanceAction(e.target.value as 'plan' | 'execute' | 'pause' | 'resume')}>
                  <option value="plan">只看建議</option>
                  <option value="execute">實際搬移</option>
                  <option value="pause">暫停自動搬移</option>
                  <option value="resume">恢復自動搬移</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="rb-th">利用率門檻（%）</label>
                <input id="rb-th" type="number" min={1} max={100} value={rebalanceThreshold} onChange={(e) => setRebalanceThreshold(e.target.value)} placeholder="預設" />
              </div>
            </div>
            <div className="form-actions">
              <button type="button" className={rebalanceAction === 'execute' ? 'btn btn--danger' : 'btn'} onClick={() => runRebalance()} disabled={rebalanceBusy}>
                {rebalanceBusy ? '處理中…' : '送出'}
              </button>
              {rebalancePaused !== null && (
                <Status tone={rebalancePaused ? 'warn' : 'on'}>{rebalancePaused ? '自動搬移已暫停' : '自動搬移運作中'}</Status>
              )}
            </div>
            <div className="stack mt">
              {rebalanceError && <Notice tone="err" testId="rebalance-error">{rebalanceError}</Notice>}
              {rebalanceResult && (
                <>
                  <p className="caption">
                    {rebalanceResult.candidates.length} 個候選節點
                    {typeof rebalanceResult.threshold_percent === 'number' && <> · 門檻 {rebalanceResult.threshold_percent}%</>}
                    {typeof rebalanceResult.paused === 'boolean' && <> · {rebalanceResult.paused ? '自動搬移已暫停' : '自動搬移運作中'}</>}
                  </p>
                  {(rebalanceResult.moves ?? []).length > 0 && (
                    <div className="table-scroll">
                      <table className="table">
                        <thead>
                          <tr>
                            <th>節點</th>
                            <th className="num">利用率</th>
                            <th>封鎖</th>
                            <th>排空</th>
                            <th>結果</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(rebalanceResult.moves ?? []).map((m, i) => (
                            <tr key={i}>
                              <td className="mono">{m.node_name}</td>
                              <td className="num">{m.utilization_percent}%</td>
                              <td>{m.cordoned ? '是' : '否'}</td>
                              <td>{m.drained ? '是' : '否'}</td>
                              <td>{m.error ? <Status tone="down">{m.error}</Status> : m.status ?? '—'}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                  {rebalanceResult.candidates.length > 0 && (rebalanceResult.moves ?? []).length === 0 && (
                    <details className="disclosure">
                      <summary>候選節點明細</summary>
                      <pre className="codeblock disclosure__body">{JSON.stringify(rebalanceResult.candidates, null, 2)}</pre>
                    </details>
                  )}
                </>
              )}
            </div>
          </Section>

          <Section title="邀請使用者" hint="學校信箱可以自行註冊；其他人可以在這裡直接建立帳號，對方會收到臨時密碼。">
            <form
              className="row"
              onSubmit={(e) => {
                e.preventDefault();
                void submitInvite();
              }}
            >
              <input
                type="email"
                className="grow"
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="new-user@example.com"
                aria-label="受邀者 Email"
              />
              <button type="submit" className="btn btn--ghost" disabled={inviteBusy}>
                {inviteBusy ? '建立中…' : '建立帳號'}
              </button>
            </form>
            <div className="mt">
              {inviteResult && (
                <Notice tone="ok" testId="invite-result">
                  已建立 {inviteResult.email}。對方第一次登入時需要更改臨時密碼。
                </Notice>
              )}
              {inviteError && <Notice tone="err" testId="invite-error">{inviteError}</Notice>}
            </div>
          </Section>
        </div>

        <Section
          title="殭屍 Pod 清理"
          hint="清理過舊的 Failed／Succeeded Pod（>1 小時）、孤兒 Pod、卡 Terminating（>10 分鐘）的 Pod 與失敗 Job（>1 小時）；系統命名空間不動。先 dry-run 預覽清單，再執行實刪。"
        >
          <div className="form-actions">
            <button
              type="button"
              className="btn"
              onClick={() => runCleanupAction(true)}
              disabled={cleanupBusy}
              data-testid="cleanup-dryrun-btn"
            >
              {cleanupBusy ? '處理中…' : '預覽清理清單'}
            </button>
            {cleanupResult?.dry_run && cleanupResult.candidates.length > 0 && (
              <button
                type="button"
                className="btn btn--danger"
                onClick={() => runCleanupAction(false)}
                disabled={cleanupBusy}
                data-testid="cleanup-execute-btn"
              >
                {cleanupBusy ? '清理中…' : `執行清理（${cleanupResult.candidates.length} 筆）`}
              </button>
            )}
          </div>
          <div className="mt">
            {cleanupError && <Notice tone="err" testId="cleanup-error">{cleanupError}</Notice>}
            {cleanupResult && (
              <>
                <p className="caption" data-testid="cleanup-summary">
                  {cleanupResult.dry_run ? 'Dry-run' : '已執行'} · 候選 {cleanupResult.candidates.length} 筆
                  {cleanupResult.deleted.length > 0 &&
                    ` · 刪除成功 ${cleanupResult.deleted.filter((d) => d.status === 'deleted').length} 筆`}
                </p>
                {cleanupResult.candidates.length === 0 ? (
                  <p className="caption">沒有需要清理的 Pod 或 Job。</p>
                ) : (
                  <div className="table-scroll">
                    <table className="table" data-testid="cleanup-table">
                      <thead>
                        <tr>
                          <th>命名空間</th>
                          <th>名稱</th>
                          <th>原因</th>
                          <th className="num">年齡</th>
                          {!cleanupResult.dry_run && <th>結果</th>}
                        </tr>
                      </thead>
                      <tbody>
                        {cleanupResult.candidates.map((c, i) => {
                          const del = cleanupResult.deleted.find(
                            (d) => d.ns === c.ns && d.name === c.name,
                          );
                          return (
                            <tr key={`${c.ns}/${c.name}/${i}`}>
                              <td className="mono">{c.ns}</td>
                              <td className="mono">{c.name}</td>
                              <td>{CLEANUP_REASON_LABELS[c.reason] ?? c.reason}</td>
                              <td className="num">{fmtAge(c.age)}</td>
                              {!cleanupResult.dry_run && (
                                <td>
                                  {del
                                    ? del.status === 'deleted'
                                      ? <Status tone="on">已刪除</Status>
                                      : <Status tone="down">{del.error ?? '失敗'}</Status>
                                    : '—'}
                                </td>
                              )}
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
                {(cleanupResult.errors ?? []).length > 0 && (
                  <p className="caption" data-testid="cleanup-errors">
                    部分資訊無法讀取（不影響其他候選）：{(cleanupResult.errors ?? []).join('；')}
                  </p>
                )}
              </>
            )}
          </div>
        </Section>

        <Section
          title="最近事件"
          actions={
            <>
              {sseOn && (
                <Status tone={sseState === 'open' ? 'on' : sseState === 'error' ? 'down' : 'busy'}>
                  {sseState === 'open' ? '即時' : sseState === 'error' ? '重新連線中' : '連線中'}
                </Status>
              )}
              <button type="button" className="btn btn--quiet btn--small" onClick={() => setSseOn((v) => !v)}>
                {sseOn ? '停止即時' : '即時更新'}
              </button>
            </>
          }
        >
          {events.length === 0 && source !== 'loading' && <EmptyBox text="還沒有事件" testId="events-empty" />}
          {events.length > 0 && (
            <ol className="timeline">
              {events.map((e, i) => (
                <li key={i}>
                  <span className="timeline__time num">{e.time}</span>
                  <span className="timeline__text">{e.text}</span>
                </li>
              ))}
            </ol>
          )}
        </Section>
      </div>
    </AdminShell>
  );
}
