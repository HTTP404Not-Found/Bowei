'use client';

import { useEffect, useMemo, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox } from '@/components/AdminStates';
import { Notice, PageHead, Section, Status } from '@/components/ui';
import {
  fetchAdminNodes,
  fetchNodePods,
  fetchAsgs,
  fetchAsg,
  updateAsg,
  cordonNode,
  uncordonNode,
  drainNode,
  syncAdminNodes,
  ApiError,
  type ApiNode,
  type ApiNodePod,
  type ApiAsg,
} from '@/lib/api';

/**
 * 節點：GET /v1/admin/nodes（依可用區分組；用量、requests、容器數）；
 * 容器明細 GET /v1/admin/nodes/{id}/pods；封鎖／解除／排空 POST …:cordon|:uncordon|:drain；
 * 手動同步 POST /v1/admin/nodes:sync；Auto Scaling 群組 GET／PATCH /v1/admin/autoscaling/groups。
 */

type Source = 'loading' | 'api' | 'error';

const OP_LABEL = { cordon: '封鎖', uncordon: '解除封鎖', drain: '排空' } as const;

const NODE_STATUS: Record<string, { label: string; tone: 'on' | 'warn' | 'busy' | 'down' | 'off' }> = {
  active: { label: '可用', tone: 'on' },
  cordoned: { label: '已封鎖', tone: 'warn' },
  draining: { label: '排空中', tone: 'busy' },
  drained: { label: '已排空', tone: 'off' },
  notready: { label: '未就緒', tone: 'down' },
};

function Meter({ label, pct, detail }: { label: string; pct: number; detail: string }) {
  const tone = pct >= 90 ? 'meter__fill--down' : pct >= 75 ? 'meter__fill--warn' : '';
  return (
    <div className="meter">
      <div className="meter__head">
        <span>{label}</span>
        <span className="num">
          {pct}% <span className="muted">· {detail}</span>
        </span>
      </div>
      <div className="meter__track" role="meter" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
        <span className={`meter__fill ${tone}`} style={{ width: `${Math.min(100, pct)}%` }} />
      </div>
    </div>
  );
}

/** WORKPKG-W3（UA10-B2）：per-node pod 明細的載入狀態（按節點 id）。 */
type PodsState =
  | { status: 'loading' }
  | { status: 'api'; pods: ApiNodePod[] }
  | { status: 'error'; error: string };

/** 租戶分色盤（B2：pod 明細依 tenant_id 分色；null＝平台／系統 pod）。 */
const TENANT_COLORS = ['#7fb3d5', '#a9dfbf', '#f5b041', '#d7bde2', '#f1948a', '#76d7c4'];

function tenantColor(tenantId: string | null): string {
  if (!tenantId) return 'var(--rule)';
  let h = 0;
  for (const ch of tenantId) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return TENANT_COLORS[h % TENANT_COLORS.length];
}

export default function AdminNodesPage() {
  const [source, setSource] = useState<Source>('loading');
  const [nodes, setNodes] = useState<ApiNode[]>([]);
  const [apiError, setApiError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  // WORKPKG-V3：手動 cluster→DB 同步（POST /v1/admin/nodes:sync）狀態
  const [syncBusy, setSyncBusy] = useState(false);
  const [syncMsg, setSyncMsg] = useState<string | null>(null);

  // 節點操作（cordon／uncordon／drain）忙碌中的節點 id＋錯誤提示
  const [nodeBusyId, setNodeBusyId] = useState<string | null>(null);
  const [nodeOpError, setNodeOpError] = useState<string | null>(null);

  // ASG 查詢／調整（WORKPKG-W3／UA10-B4：進頁即 fetchAsgs() 全清單；
  // 另保留逐名查詢 GET＋PATCH /v1/admin/autoscaling/groups/{asg}）
  const [asgName, setAsgName] = useState('');
  const [asg, setAsg] = useState<ApiAsg | null>(null);
  /** ASG 表（list 端點全清單＋查詢／PATCH 成功後 upsert）。 */
  const [asgRows, setAsgRows] = useState<ApiAsg[]>([]);
  const [asgListError, setAsgListError] = useState<string | null>(null);
  const [asgError, setAsgError] = useState<string | null>(null);
  const [asgBusy, setAsgBusy] = useState(false);
  const [minSize, setMinSize] = useState(1);
  const [maxSize, setMaxSize] = useState(4);
  const [desiredSize, setDesiredSize] = useState(2);

  // WORKPKG-W3（UA10-B2）：per-node pods 明細（點擊容器方塊載入；按節點 id）
  const [podsByNode, setPodsByNode] = useState<Record<string, PodsState>>({});

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const nodeList = await fetchAdminNodes();
        if (cancelled) return;
        setNodes(nodeList);
        setSource('api');
        setApiError(null);
      } catch (e) {
        if (cancelled) return;
        setApiError(e instanceof ApiError ? e.message : '發生錯誤。');
        setSource('error');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadTick]);

  // WORKPKG-W3（UA10-B4）：進頁載入全部 ASG（GET /v1/admin/autoscaling/groups）
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await fetchAsgs();
        if (cancelled) return;
        setAsgRows(list);
        setAsgListError(null);
      } catch (e) {
        if (cancelled) return;
        setAsgListError(e instanceof ApiError ? e.message : '發生錯誤。');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadTick]);

  // WORKPKG-W3（UA10-B2）：點擊容器方塊→載入該節點 pod 明細（再點收合）
  async function loadPods(node: ApiNode) {
    setPodsByNode((prev) => {
      const cur = prev[node.id];
      if (cur && cur.status !== 'loading') {
        const next = { ...prev };
        delete next[node.id];
        return next;
      }
      return { ...prev, [node.id]: { status: 'loading' } };
    });
    const already = podsByNode[node.id];
    if (already && already.status !== 'loading') return; // 收合，不重查
    try {
      const pods = await fetchNodePods(node.id);
      setPodsByNode((prev) => ({ ...prev, [node.id]: { status: 'api', pods } }));
    } catch (e) {
      setPodsByNode((prev) => ({
        ...prev,
        [node.id]: {
          status: 'error',
          error: e instanceof ApiError ? e.message : '發生錯誤。',
        },
      }));
    }
  }

  /** 依 zone 分組節點（zone→NodeOut 物件）。 */
  const byZone = useMemo(() => {
    const map = new Map<string, ApiNode[]>();
    for (const n of nodes) {
      const z = n.zone ?? 'unknown';
      map.set(z, [...(map.get(z) ?? []), n]);
    }
    return map;
  }, [nodes]);
  const zones = useMemo(() => Array.from(byZone.keys()).sort(), [byZone]);

  /** 查詢／PATCH 成功後把結果 upsert 進 ASG 表。 */
  function upsertAsgRow(g: ApiAsg) {
    setAsgRows((prev) => {
      const i = prev.findIndex((r) => r.id === g.id || r.asg_name === g.asg_name);
      if (i >= 0) {
        const next = [...prev];
        next[i] = g;
        return next;
      }
      return [...prev, g];
    });
  }

  async function loadAsg() {
    setAsgBusy(true);
    setAsgError(null);
    try {
      const g = await fetchAsg(asgName.trim());
      setAsg(g);
      upsertAsgRow(g);
      setMinSize(g.min_size);
      setMaxSize(g.max_size);
      setDesiredSize(g.desired_size);
    } catch (e) {
      setAsg(null);
      setAsgError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setAsgBusy(false);
    }
  }

  async function applyAsg() {
    setAsgBusy(true);
    setAsgError(null);
    try {
      const g = await updateAsg(asgName.trim(), {
        min_size: minSize,
        max_size: maxSize,
        desired_size: desiredSize,
      });
      setAsg(g);
      upsertAsgRow(g);
    } catch (e) {
      setAsgError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setAsgBusy(false);
    }
  }

  // ---------- WORKPKG-V3：手動 cluster→DB 同步（UA10-B3） ----------
  async function runSync() {
    setSyncBusy(true);
    setSyncMsg(null);
    try {
      const s = await syncAdminNodes();
      const parts = [`同步完成：共 ${s.node_count} 台（新增 ${s.created}、更新 ${s.updated}、移除 ${s.removed}）。`];
      if (!s.usage_available) parts.push('讀不到即時用量，沿用上次數值。');
      if (!s.pod_counts_available) parts.push('讀不到容器數，沿用上次數值。');
      if (s.requests_available === false) parts.push('讀不到資源要求量，沿用上次數值。');
      if (s.errors.length > 0) parts.push(`錯誤：${s.errors.join('；')}`);
      setSyncMsg(parts.join(' '));
      setReloadTick((t) => t + 1);
    } catch (e) {
      setSyncMsg(`同步失敗：${e instanceof Error ? e.message : '請稍後再試'}`);
    } finally {
      setSyncBusy(false);
    }
  }

  // ---------- 節點操作（cordon／uncordon／drain，1.54 端點） ----------
  async function runNodeOp(node: ApiNode, op: 'cordon' | 'uncordon' | 'drain') {
    if (op === 'drain' && !window.confirm(`確定要排空 ${node.name}？上面的容器會被移到其他節點。`)) return;
    setNodeBusyId(node.id);
    setNodeOpError(null);
    try {
      const fn = op === 'cordon' ? cordonNode : op === 'uncordon' ? uncordonNode : drainNode;
      const updated = await fn(node.id);
      // 就地更新節點狀態，不重載整頁
      setNodes((prev) => prev.map((n) => (n.id === updated.id ? { ...n, ...updated } : n)));
    } catch (e) {
      setNodeOpError(`${node.name} ${op} 失敗：${e instanceof ApiError ? e.message : '發生錯誤。'}`);
    } finally {
      setNodeBusyId(null);
    }
  }

  return (
    <AdminShell>
      <PageHead
        title="節點"
        lead="每台工作節點（EC2 主機）目前有多忙、還剩多少空間。下面的卡片依可用區分組。"
        actions={
          <>
            <button type="button" className="btn btn--ghost" onClick={runSync} disabled={syncBusy} data-testid="nodes-sync-button">
              {syncBusy ? '同步中…' : '同步叢集'}
            </button>
            <button type="button" className="btn btn--quiet" onClick={() => setReloadTick((t) => t + 1)} disabled={source === 'loading'}>
              重新整理
            </button>
          </>
        }
      />

      {syncMsg && <Notice testId="nodes-sync-msg">{syncMsg}</Notice>}
      {nodeOpError && <Notice tone="err" testId="node-op-error">{nodeOpError}</Notice>}
      <details className="panel guide" open>
        <summary className="strong">這頁怎麼看？</summary>
        <dl className="guide__list">
          <dt>實際使用</dt>
          <dd>節點此刻真的用掉多少 CPU 與記憶體，會隨流量上下跳動。</dd>
          <dt>已預留</dt>
          <dd>
            所有容器「申請」的資源加總（Kubernetes 的 requests）。就算容器閒著沒用，這些資源也已經被占住、不能再分給別人。
            新容器能不能排進來，看的是「已預留」，不是「實際使用」，所以實際使用很低但已預留很高，節點一樣會被視為滿了。
          </dd>
          <dt>容器（Pod）</dt>
          <dd>跑在這台節點上的容器數量。點下去可以看每一個屬於哪個租戶；灰色是平台自己的元件，彩色是租戶的應用。</dd>
          <dt>只有 KVM 節點能跑租戶容器</dt>
          <dd>
            租戶的容器要放進 Kata 虛擬機隔離執行，這需要節點支援 KVM（巢狀虛擬化）。
            沒有 KVM 的節點只能跑平台元件，租戶容器排不上去，所以那些節點即使很空也幫不上租戶。
          </dd>
          <dt>封鎖／排空</dt>
          <dd>「封鎖」＝不再接新容器，原有的繼續跑；「排空」＝把上面的容器搬到別台，之後可以安全維護或關機。</dd>
        </dl>
      </details>

      {source === 'loading' && <LoadingBox />}
      {source === 'error' && <ErrorBox message={apiError ?? '發生錯誤。'} onRetry={() => setReloadTick((t) => t + 1)} testId="nodes-error" />}
      {source === 'api' && nodes.length === 0 && (
        <EmptyBox
          text="還沒有節點資料"
          note="節點每 60 秒自動同步一次，也可以按「同步叢集」立即同步。仍為空時，請確認後端能讀取叢集與 metrics。"
          testId="nodes-empty-banner"
        />
      )}

      {source === 'api' && nodes.length > 0 && (
        <div className="zones">
          {zones.map((az) => (
            <section key={az} className="zone">
              <h2 className="zone__title">
                {az} <span className="muted caption">{(byZone.get(az) ?? []).length} 台</span>
              </h2>
              {(byZone.get(az) ?? []).map((n) => {
                const cpuPctN = n.cpu_capacity_millicores > 0 ? Math.round(((n.cpu_used_millicores ?? 0) / n.cpu_capacity_millicores) * 100) : 0;
                const memPctN = n.memory_capacity_mb > 0 ? Math.round(((n.memory_used_mb ?? 0) / n.memory_capacity_mb) * 100) : 0;
                const busy = nodeBusyId === n.id;
                const podState = podsByNode[n.id];
                const st = NODE_STATUS[n.status] ?? { label: n.status, tone: 'off' as const };
                const reqCpu = n.cpu_requested_millicores ?? 0;
                const reqMem = n.memory_requested_mb ?? 0;
                const reqCpuPct = n.cpu_capacity_millicores > 0 ? Math.round((reqCpu / n.cpu_capacity_millicores) * 100) : 0;
                const reqMemPct = n.memory_capacity_mb > 0 ? Math.round((reqMem / n.memory_capacity_mb) * 100) : 0;
                return (
                  <article key={n.id} className="node" data-testid="node-card">
                    <div className="row row--between">
                      <div className="row row--tight">
                        <span className="mono strong">{n.name}</span>
                        <span className="tag">{n.instance_type}</span>
                      </div>
                      <Status tone={st.tone}>{st.label}</Status>
                    </div>
                    <Meter
                      label="CPU 實際使用"
                      pct={cpuPctN}
                      detail={`${((n.cpu_used_millicores ?? 0) / 1000).toFixed(1)}／${(n.cpu_capacity_millicores / 1000).toFixed(0)} vCPU`}
                    />
                    <Meter
                      label="記憶體實際使用"
                      pct={memPctN}
                      detail={`${((n.memory_used_mb ?? 0) / 1024).toFixed(1)}／${(n.memory_capacity_mb / 1024).toFixed(0)} GiB`}
                    />
                    <Meter
                      label="CPU 已預留"
                      pct={reqCpuPct}
                      detail={`${(reqCpu / 1000).toFixed(1)}／${(n.cpu_capacity_millicores / 1000).toFixed(0)} vCPU`}
                    />
                    <Meter
                      label="記憶體已預留"
                      pct={reqMemPct}
                      detail={`${(reqMem / 1024).toFixed(1)}／${(n.memory_capacity_mb / 1024).toFixed(0)} GiB`}
                    />
                    <p className="caption muted" data-testid="node-requests">
                      {reqCpuPct >= 90 || reqMemPct >= 90
                        ? '預留已接近上限：就算實際用量低，新容器也排不進來。'
                        : cpuPctN >= 90 || memPctN >= 90
                          ? '實際用量偏高，容器可能變慢。'
                          : '還有空間可以排新容器。'}
                    </p>

                    <button type="button" className="pods" onClick={() => loadPods(n)} aria-expanded={!!podState} data-testid="node-pods-toggle">
                      <span className="pods__label">容器 {n.pod_count ?? 0}{n.pod_count_user != null ? `（租戶 ${n.pod_count_user}・平台 ${n.pod_count_system ?? 0}）` : ''}</span>
                      <span className="pods__grid" aria-hidden="true">
                        {podState?.status === 'api'
                          ? podState.pods.slice(0, 40).map((p) => (
                              <span key={`${p.namespace}/${p.name}`} className="pods__cell" style={{ background: tenantColor(p.tenant_id) }} />
                            ))
                          : Array.from({ length: Math.min(n.pod_count ?? 0, 40) }).map((_, i) => <span key={i} className="pods__cell" />)}
                      </span>
                      <span className="pods__hint">{podState ? '收起' : '看明細'}</span>
                    </button>

                    {podState && (
                      <div className="caption" data-testid="node-pods-detail">
                        {podState.status === 'loading' && <span className="muted">載入中…</span>}
                        {podState.status === 'error' && <span className="text-down">{podState.error}</span>}
                        {podState.status === 'api' &&
                          (podState.pods.length === 0 ? (
                            <span className="muted">這個節點上沒有容器。</span>
                          ) : (
                            <div className="table-scroll">
                              <table className="table">
                                <thead>
                                  <tr>
                                    <th>Pod</th>
                                    <th>Namespace</th>
                                    <th>狀態</th>
                                    <th className="num">CPU</th>
                                    <th className="num">記憶體</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {podState.pods.map((p) => (
                                    <tr key={`${p.namespace}/${p.name}`}>
                                      <td className="mono" title={p.tenant_id ? `租戶 ${p.tenant_id}` : '平台元件'}>
                                        <span className="pods__cell pods__cell--inline" style={{ background: tenantColor(p.tenant_id) }} />
                                        {p.name}
                                      </td>
                                      <td className="mono">{p.namespace}</td>
                                      <td>{p.phase}</td>
                                      <td className="num">{p.cpu_millicores > 0 ? `${p.cpu_millicores}m` : '—'}</td>
                                      <td className="num">{p.memory_mb > 0 ? `${p.memory_mb} MB` : '—'}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          ))}
                      </div>
                    )}

                    <div className="row row--tight caption">
                      {n.status === 'active' && (
                        <button type="button" className="linkbtn" onClick={() => runNodeOp(n, 'cordon')} disabled={busy}>
                          封鎖
                        </button>
                      )}
                      {n.status === 'cordoned' && (
                        <button type="button" className="linkbtn" onClick={() => runNodeOp(n, 'uncordon')} disabled={busy}>
                          解除封鎖
                        </button>
                      )}
                      {(n.status === 'active' || n.status === 'cordoned') && (
                        <button type="button" className="linkbtn linkbtn--danger" onClick={() => runNodeOp(n, 'drain')} disabled={busy}>
                          排空
                        </button>
                      )}
                      {busy && <span className="muted">處理中…</span>}
                    </div>
                  </article>
                );
              })}
            </section>
          ))}
        </div>
      )}

      <Section title="自動擴縮群組（節點數量）" hint="控制叢集一共有幾台節點：「最少」是縮到最低會留幾台、「最多」是最多能長到幾台、「期望」是現在要維持幾台。改「期望」會立刻開機或關掉節點，會產生費用。">
        {asgListError && <Notice tone="err" testId="asg-list-error">{asgListError}</Notice>}
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>群組</th>
                <th className="num">最少</th>
                <th className="num">最多</th>
                <th className="num">期望</th>
                <th>目前包含的節點</th>
                <th className="actions">
                  <span className="sr-only">操作</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {asgRows.map((g) => {
                const memberNodes = g.node_ids.map((id) => nodes.find((n) => n.id === id)).filter((n): n is ApiNode => Boolean(n));
                const names = memberNodes.map((n) => n.name);
                return (
                  <tr key={g.id} data-testid="asg-row">
                    <td className="mono strong">{g.asg_name}</td>
                    <td className="num">{g.min_size}</td>
                    <td className="num">{g.max_size}</td>
                    <td className="num">{g.desired_size}</td>
                    <td className="mono caption">{names.length > 0 ? names.join('、') : g.node_ids.length > 0 ? `${g.node_ids.length} 台（未同步）` : '—'}</td>
                    <td className="actions">
                      <button
                        type="button"
                        className="linkbtn"
                        onClick={() => {
                          setAsg(g);
                          setAsgName(g.asg_name);
                          setMinSize(g.min_size);
                          setMaxSize(g.max_size);
                          setDesiredSize(g.desired_size);
                        }}
                      >
                        調整
                      </button>
                    </td>
                  </tr>
                );
              })}
              {asgRows.length === 0 && (
                <tr>
                  <td colSpan={6} className="muted" data-testid="asg-empty-hint">
                    還沒有群組資料。可以在下方輸入名稱查詢。
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="panel mt">
          <div className="row row--top">
            <div className="field">
              <label htmlFor="asg-name">群組名稱</label>
              <input id="asg-name" value={asgName} onChange={(e) => setAsgName(e.target.value)} placeholder="shared-workers" spellCheck={false} />
            </div>
            <div className="field">
              <span className="field__label" aria-hidden="true">&nbsp;</span>
              <button type="button" className="btn btn--quiet" onClick={loadAsg} disabled={asgBusy || !asgName.trim()}>
                查詢
              </button>
            </div>
            {asg && (
              <>
                <div className="field">
                  <label htmlFor="asg-min">最少</label>
                  <input id="asg-min" type="number" min={0} value={minSize} onChange={(e) => setMinSize(Number(e.target.value) || 0)} />
                </div>
                <div className="field">
                  <label htmlFor="asg-max">最多</label>
                  <input id="asg-max" type="number" min={1} value={maxSize} onChange={(e) => setMaxSize(Number(e.target.value) || 1)} />
                </div>
                <div className="field">
                  <label htmlFor="asg-desired">期望</label>
                  <input id="asg-desired" type="number" min={0} value={desiredSize} onChange={(e) => setDesiredSize(Number(e.target.value) || 0)} />
                </div>
                <div className="field">
                  <span className="field__label" aria-hidden="true">&nbsp;</span>
                  <button type="button" className="btn" onClick={applyAsg} disabled={asgBusy}>
                    {asgBusy ? '套用中…' : '套用'}
                  </button>
                </div>
              </>
            )}
          </div>
          {asg && <p className="caption muted mt">{asg.asg_name} · {asg.instance_type}</p>}
          {asgError && (
            <div className="mt">
              <Notice tone="err" testId="asg-error">{asgError}</Notice>
            </div>
          )}
        </div>
      </Section>
    </AdminShell>
  );
}
