'use client';

import { useEffect, useMemo, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox } from '@/components/AdminStates';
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
 * 節點總覽頁 `/admin/nodes`（任務 1.43c 畫面 3 的節點區；WORKPKG-UA10 第二期拆路由）。
 *
 * - 三可用區欄＋節點卡：GET /v1/admin/nodes（NodeOut 真實數字；用量列、
 *   要求用量列（WORKPKG-W3／UA10-B1：cpu_requested_millicores／
 *   memory_requested_mb，cluster 同步聚合各 pod requests）、容器方塊
 *   （WORKPKG-W3／UA10-B2：點擊載入 GET /v1/admin/nodes/{id}/pods 明細，
 *   依 tenant_id 分色）、封鎖／解除封鎖／排空按鈕
 *   → POST /v1/admin/nodes/{id}:cordon|:uncordon|:drain）。
 * - ASG 表：WORKPKG-W3／UA10-B4 已補 list 端點
 *   GET /v1/admin/autoscaling/groups（進頁即載入全部 ASG）；另保留逐名
 *   查詢＋PATCH 同路徑（調整 min/max/desired，成功後 upsert 列）。
 *   node_ids 與節點清單交叉對照顯示節點名稱＋可用區。
 *
 * **已移除 mock fallback**（UB 審計）：loading／error／empty／data 四態，
 * 不顯示示意資料；錯誤如實顯示＋重試。
 */

type Source = 'loading' | 'api' | 'error';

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
        setApiError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
        setAsgListError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
          error: e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤',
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
      setAsgError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
      setAsgError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
      const parts = [`同步完成：新增 ${s.created}、更新 ${s.updated}、移除 ${s.removed}、在冊 ${s.node_count}`];
      if (!s.usage_available) parts.push('用量不可得（metrics.k8s.io？保留舊值）');
      if (!s.pod_counts_available) parts.push('pod_count 不可得（保留舊值）');
      if (s.requests_available === false) parts.push('requests 加總不可得（pods？保留舊值）');
      if (s.errors.length > 0) parts.push(`錯誤：${s.errors.join('；')}`);
      setSyncMsg(parts.join('；'));
      setReloadTick((t) => t + 1);
    } catch (e) {
      setSyncMsg(`同步失败：${e instanceof ApiError ? `（${e.status}）${e.message}` : '未知错误'}`);
    } finally {
      setSyncBusy(false);
    }
  }

  // ---------- 節點操作（cordon／uncordon／drain，1.54 端點） ----------
  async function runNodeOp(node: ApiNode, op: 'cordon' | 'uncordon' | 'drain') {
    if (op === 'drain' && !window.confirm(`確定要排空節點 ${node.name}？Pod 將被驅逐。`)) return;
    setNodeBusyId(node.id);
    setNodeOpError(null);
    try {
      const fn = op === 'cordon' ? cordonNode : op === 'uncordon' ? uncordonNode : drainNode;
      const updated = await fn(node.id);
      // 就地更新節點狀態，不重載整頁
      setNodes((prev) => prev.map((n) => (n.id === updated.id ? { ...n, ...updated } : n)));
    } catch (e) {
      setNodeOpError(`${node.name} ${op} 失敗：${e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤'}`);
    } finally {
      setNodeBusyId(null);
    }
  }

  return (
    <AdminShell>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <h1>節點總覽：可用區、節點卡與 ASG</h1>
        <span>
          {source === 'api' ? `資料來源：GET /v1/admin/nodes（${nodes.length} 台）` : source === 'error' ? '資料來源：API 錯誤' : '載入中…'}　
          <button onClick={runSync} disabled={syncBusy} title="立即执行一輪 cluster→DB 节点同步（POST /v1/admin/nodes:sync；背景排程器每 60 秒亦自動同步）" data-testid="nodes-sync-button">
            {syncBusy ? '同步中…' : '同步集群'}
          </button>{' '}
          <button onClick={() => setReloadTick((t) => t + 1)} disabled={source === 'loading'} title="重新載入節點清單">
            重新載入
          </button>
        </span>
      </div>

      {syncMsg && (
        <p style={{ fontSize: 13, border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 10 }} data-testid="nodes-sync-msg">
          {syncMsg}
        </p>
      )}

      {source === 'loading' && <LoadingBox text="載入節點清單（GET /v1/admin/nodes）…" />}
      {source === 'error' && (
        <ErrorBox message={apiError ?? '未知錯誤'} onRetry={() => setReloadTick((t) => t + 1)} testId="nodes-error" />
      )}
      {nodeOpError && (
        <p style={{ color: 'var(--ink)', fontSize: 13, border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 10 }} data-testid="node-op-error">
          節點操作失敗：{nodeOpError}
        </p>
      )}
      {source === 'api' && nodes.length === 0 && (
        <EmptyBox
          text="後端 nodes 表為空：GET /v1/admin/nodes 回傳空清單。"
          note="WORKPKG-V3 已補 cluster→DB 同步（背景排程器 NODE_SYNC_ENABLED 每 60 秒一輪；或按右上「同步集群」立即触发 POST /v1/admin/nodes:sync）。若仍為空，請确认 backend pod 的 kubectl 可讀集群（get nodes／top nodes）與 metrics.k8s.io RBAC。本頁如實顯示 API 數字、不以示意值冒充。"
          testId="nodes-empty-banner"
        />
      )}

      {source === 'api' && nodes.length > 0 && (
        <div style={{ display: 'grid', gridTemplateColumns: `repeat(${Math.max(zones.length, 1)}, 1fr)`, gap: 16, marginTop: 16 }}>
          {zones.map((az) => (
            <section key={az} style={{ background: 'var(--ink)', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 16 }}>
              <h2 style={{ marginTop: 0 }}>可用區 {az}</h2>
              {(byZone.get(az) ?? []).map((n) => {
                const cpuPctN = n.cpu_capacity_millicores > 0 ? Math.round(((n.cpu_used_millicores ?? 0) / n.cpu_capacity_millicores) * 100) : 0;
                const memPctN = n.memory_capacity_mb > 0 ? Math.round(((n.memory_used_mb ?? 0) / n.memory_capacity_mb) * 100) : 0;
                const busy = nodeBusyId === n.id;
                // WORKPKG-W3（UA10-B2）：本節點 pod 明細狀態（本地變量利 TS narrowing）
                const podState = podsByNode[n.id];
                return (
                  <div key={n.id} style={{ background: 'var(--ink)', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 12, marginBottom: 8 }} data-testid="node-card">
                    <div style={{ fontSize: 13 }}>
                      {n.name}（{n.instance_type}）
                      {n.status !== 'active' && <span style={{ color: 'var(--ink)' }}>　狀態：{n.status}</span>}
                    </div>
                    <div style={{ color: 'var(--muted)', fontSize: 12 }}>
                      CPU {cpuPctN}%（{(n.cpu_used_millicores ?? 0) / 1000 >= 1 ? `${((n.cpu_used_millicores ?? 0) / 1000).toFixed(1)} / ${(n.cpu_capacity_millicores / 1000).toFixed(0)} vCPU` : `${n.cpu_used_millicores ?? 0} / ${n.cpu_capacity_millicores} millicores`}）
                      　記憶體 {memPctN}%（{((n.memory_used_mb ?? 0) / 1024).toFixed(1)} / {(n.memory_capacity_mb / 1024).toFixed(0)} GiB）
                      （以上為實際用量／容量）
                    </div>
                    {/* WORKPKG-W3（UA10-B1）：DoD「要求與實際用量並列」的要求側——
                        NodeOut.cpu_requested_millicores／memory_requested_mb
                        （cluster 同步聚合各 pod requests；0＝未声明或尚未同步）。 */}
                    <div
                      style={{ color: 'var(--muted)', fontSize: 12 }}
                      title="pod requests 加總（node_sync 聚合各 pod resources.requests；0＝容器未声明 requests 或尚未同步）"
                      data-testid="node-requests"
                    >
                      要求 CPU{' '}
                      {(n.cpu_requested_millicores ?? 0) > 0
                        ? `${(n.cpu_requested_millicores ?? 0) / 1000 >= 1 ? `${((n.cpu_requested_millicores ?? 0) / 1000).toFixed(1)} vCPU` : `${n.cpu_requested_millicores} millicores`}`
                        : '—'}
                      　記憶體{' '}
                      {(n.memory_requested_mb ?? 0) > 0
                        ? `${((n.memory_requested_mb ?? 0) / 1024).toFixed(1)} GiB`
                        : '—'}
                      {(n.cpu_requested_millicores ?? 0) === 0 && (n.memory_requested_mb ?? 0) === 0 && '（無 requests 資料）'}
                    </div>
                    {/* 容器方塊（DoD 畫面 3；WORKPKG-W3／UA10-B2）：點擊載入
                        GET /v1/admin/nodes/{id}/pods 明細（依 tenant_id 分色；
                        null＝平台／系統 pod 如實不著色）。 */}
                    <div
                      style={{ marginTop: 6, display: 'flex', flexWrap: 'wrap', gap: 3, alignItems: 'center', cursor: 'pointer' }}
                      onClick={() => loadPods(n)}
                      title="點擊載入此節點 pod 明細（GET /v1/admin/nodes/{id}/pods；再點收合）。方塊顏色：有 tenant_id 的 pod 依租戶分色，灰色＝平台／系統 pod"
                      data-testid="node-pods-toggle"
                    >
                      <span style={{ fontSize: 12, color: 'var(--muted)', marginRight: 4 }}>容器 {n.pod_count ?? 0}：</span>
                      {podState?.status === 'api'
                        ? podState.pods.map((p) => (
                            <span
                              key={`${p.namespace}/${p.name}`}
                              style={{
                                width: 10, height: 10,
                                background: tenantColor(p.tenant_id),
                                border: '1px solid var(--ink)', borderRadius: 2, display: 'inline-block',
                              }}
                              title={`${p.namespace}/${p.name}（${p.phase}）CPU ${p.cpu_millicores}m／Mem ${p.memory_mb}MB${p.tenant_id ? `　租戶 ${p.tenant_id}` : '　平台／無租戶'}`}
                            />
                          ))
                        : Array.from({ length: Math.min(n.pod_count ?? 0, 30) }).map((_, i) => (
                            <span key={i} style={{ width: 10, height: 10, background: 'var(--rule)', border: '1px solid var(--ink)', borderRadius: 2, display: 'inline-block' }} />
                          ))}
                      {podState?.status === 'api' && podState.pods.length > 30 && (
                        <span style={{ fontSize: 11, color: 'var(--muted)' }}>＋{podState.pods.length - 30}</span>
                      )}
                      {podState?.status !== 'api' && (n.pod_count ?? 0) === 0 && (
                        <span style={{ fontSize: 11, color: 'var(--muted)' }}>無容器（或 cluster 尚未同步）</span>
                      )}
                    </div>
                    {/* WORKPKG-W3（UA10-B2）：pod 明細（點擊容器方塊載入） */}
                    {podState && (
                      <div style={{ marginTop: 4, fontSize: 12 }} data-testid="node-pods-detail">
                        {podState.status === 'loading' && <span style={{ color: 'var(--muted)' }}>載入 pod 明細…</span>}
                        {podState.status === 'error' && (
                          <span>載入失敗：{podState.status === 'error' ? podState.error : ''}</span>
                        )}
                        {podState.status === 'api' && (
                          podState.pods.length === 0 ? (
                            <span style={{ color: 'var(--muted)' }}>此節點無 pod（GET /v1/admin/nodes/{'{id}'}/pods 回空清單）</span>
                          ) : (
                            <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 2 }}>
                              <thead>
                                <tr style={{ textAlign: 'left', color: 'var(--muted)' }}>
                                  <th style={{ padding: '2px 6px' }}>Pod</th>
                                  <th style={{ padding: '2px 6px' }}>Namespace</th>
                                  <th style={{ padding: '2px 6px' }}>Phase</th>
                                  <th style={{ padding: '2px 6px' }}>CPU</th>
                                  <th style={{ padding: '2px 6px' }}>Mem</th>
                                  <th style={{ padding: '2px 6px' }}>租戶</th>
                                </tr>
                              </thead>
                              <tbody>
                                {podState.pods.map((p) => (
                                  <tr key={`${p.namespace}/${p.name}`} style={{ borderTop: '1px solid var(--rule)' }}>
                                    <td style={{ padding: '2px 6px', maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={p.name}>{p.name}</td>
                                    <td style={{ padding: '2px 6px' }}>{p.namespace}</td>
                                    <td style={{ padding: '2px 6px' }}>{p.phase}</td>
                                    <td style={{ padding: '2px 6px' }}>{p.cpu_millicores > 0 ? `${p.cpu_millicores}m` : '—'}</td>
                                    <td style={{ padding: '2px 6px' }}>{p.memory_mb > 0 ? `${p.memory_mb}MB` : '—'}</td>
                                    <td style={{ padding: '2px 6px' }}>
                                      <span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 2, background: tenantColor(p.tenant_id), marginRight: 4, border: '1px solid var(--ink)' }} />
                                      {p.tenant_id ?? p.app_id ?? '—'}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          )
                        )}
                      </div>
                    )}
                    <div style={{ marginTop: 6, display: 'flex', gap: 8 }}>
                      {n.status === 'active' && (
                        <button onClick={() => runNodeOp(n, 'cordon')} disabled={busy} style={{ fontSize: 12 }}>封鎖（cordon）</button>
                      )}
                      {n.status === 'cordoned' && (
                        <button onClick={() => runNodeOp(n, 'uncordon')} disabled={busy} style={{ fontSize: 12 }}>解除封鎖（uncordon）</button>
                      )}
                      {(n.status === 'active' || n.status === 'cordoned') && (
                        <button onClick={() => runNodeOp(n, 'drain')} disabled={busy} style={{ fontSize: 12 }}>排空（drain）</button>
                      )}
                      {busy && <span style={{ color: 'var(--muted)', fontSize: 12 }}>處理中…</span>}
                    </div>
                  </div>
                );
              })}
            </section>
          ))}
        </div>
      )}

      <section style={{ background: 'var(--ink)', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 16, marginTop: 16 }}>
        <h2 style={{ marginTop: 0 }}>ASG 表</h2>
        <p style={{ fontSize: 13 }}>
          ASG 名稱：<input value={asgName} onChange={(e) => setAsgName(e.target.value)} placeholder="例：shared-workers" style={{ width: 160, padding: 4 }} />{' '}
          <button onClick={loadAsg} disabled={asgBusy || !asgName.trim()}>{asgBusy ? '處理中…' : '查詢'}</button>
          {' '}（WORKPKG-W3／UA10-B4：list 端點 GET /v1/admin/autoscaling/groups 已補，進頁即自動載入全部 ASG；查詢／PATCH 保留給精確調整用）
        </p>
        {asgListError && <p style={{ color: 'var(--ink)', fontSize: 13 }} data-testid="asg-list-error">ASG 清單載入失敗：{asgListError}</p>}
        {asgError && <p style={{ color: 'var(--ink)', fontSize: 13 }} data-testid="asg-error">{asgError}</p>}
        {asg && (
          <div style={{ background: 'var(--ink)', border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 12, marginBottom: 12 }}>
            <p style={{ fontSize: 13 }}>
              <strong>{asg.asg_name}</strong>（{asg.instance_type}）　min {asg.min_size} / max {asg.max_size} / desired {asg.desired_size}
              {asg.node_ids.length > 0 && <>　節點：{asg.node_ids.join('、')}</>}
            </p>
            <p style={{ fontSize: 13 }}>
              調整：最少 <input type="number" min={0} value={minSize} onChange={(e) => setMinSize(Number(e.target.value) || 0)} style={{ width: 50 }} />{' '}
              最多 <input type="number" min={1} value={maxSize} onChange={(e) => setMaxSize(Number(e.target.value) || 1)} style={{ width: 50 }} />{' '}
              期望 <input type="number" min={0} value={desiredSize} onChange={(e) => setDesiredSize(Number(e.target.value) || 0)} style={{ width: 50 }} />{' '}
              <button onClick={applyAsg} disabled={asgBusy}>套用（PATCH）</button>
            </p>
            <p style={{ color: 'var(--muted)', fontSize: 12 }}>來源：GET / PATCH /v1/admin/autoscaling/groups/{asg.asg_name}</p>
          </div>
        )}
        {/* ASG 表體：WORKPKG-W3／UA10-B4 list 端點（GET /v1/admin/autoscaling/
            groups）全清單驅動；查詢／PATCH 成功後 upsert 列。node_ids 與節點
            清單交叉對照顯示節點名稱（含可用區 tooltip）。 */}
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--ink)' }}>
              <th style={{ padding: 6 }}>ASG</th><th style={{ padding: 6 }}>最少</th><th style={{ padding: 6 }}>最多</th><th style={{ padding: 6 }}>期望</th><th style={{ padding: 6 }}>節點／可用區</th>
            </tr>
          </thead>
          <tbody>
            {asgRows.map((g) => {
              const memberNodes = g.node_ids
                .map((id) => nodes.find((n) => n.id === id))
                .filter((n): n is ApiNode => Boolean(n));
              const zoneNames = Array.from(new Set(memberNodes.map((n) => n.zone).filter((z): z is string => Boolean(z))));
              const names = memberNodes.map((n) => n.name);
              return (
                <tr key={g.id} style={{ borderBottom: '1px solid var(--ink)' }} data-testid="asg-row">
                  <td style={{ padding: 6 }}>{g.asg_name}</td>
                  <td style={{ padding: 6 }}>{g.min_size}</td>
                  <td style={{ padding: 6 }}>{g.max_size}</td>
                  <td style={{ padding: 6 }}>{g.desired_size}</td>
                  <td
                    style={{ padding: 6, fontSize: 12 }}
                    title={zoneNames.length > 0 ? `可用區：${zoneNames.join('、')}` : 'node_ids 無法對照節點清單（節點可能未同步至 nodes 表）'}
                  >
                    {names.length > 0
                      ? names.join('、')
                      : g.node_ids.length > 0
                        ? `節點 id：${g.node_ids.join('、')}`
                        : '—'}
                  </td>
                </tr>
              );
            })}
            {asgRows.length === 0 && (
              <tr>
                <td colSpan={5} style={{ padding: 6, color: 'var(--muted)', fontSize: 13 }} data-testid="asg-empty-hint">
                  （autoscaling_groups 表無資料——list 端點已補（WORKPKG-W3／UA10-B4），production 目前 0 筆＝誠實空清單，不以示意值冒充；亦可於上方輸入名稱查詢）
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <p style={{ color: 'var(--muted)', fontSize: 13 }}>
          （上表來自 GET /v1/admin/autoscaling/groups（list，WORKPKG-W3 已補）與逐名查詢／PATCH 的真實資料）
        </p>
      </section>
    </AdminShell>
  );
}