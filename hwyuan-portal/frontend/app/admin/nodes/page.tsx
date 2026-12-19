'use client';

import { useEffect, useMemo, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox } from '@/components/AdminStates';
import { Dialog, Notice, PageHead, Section, Stats, Status } from '@/components/ui';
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



const NODE_STATUS: Record<string, { label: string; tone: 'on' | 'warn' | 'busy' | 'down' | 'off' }> = {
  active: { label: '正常', tone: 'on' },
  cordoned: { label: '暫停接新容器', tone: 'warn' },
  draining: { label: '搬移中', tone: 'busy' },
  drained: { label: '已搬空', tone: 'off' },
  notready: { label: '未就緒', tone: 'down' },
};

/** 一條資源條：主條＝已分配給容器的量（決定新容器排不排得進去），旁邊文字補實際用量。 */
function Meter({ label, pct, reserved, used, total }: { label: string; pct: number; reserved: string; used: string; total: string }) {
  const tone = pct >= 90 ? 'meter__fill--down' : pct >= 75 ? 'meter__fill--warn' : '';
  return (
    <div className="meter">
      <div className="meter__head">
        <span className="strong">{label}</span>
        <span className="num">已分配 {reserved} ／ 共 {total}</span>
      </div>
      <div className="meter__track" role="meter" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={`${label}已分配`}>
        <span className={`meter__fill ${tone}`} style={{ width: `${Math.min(100, pct)}%` }} />
      </div>
      <div className="caption muted">此刻實際在用 {used}</div>
    </div>
  );
}

const PHASE_LABEL: Record<string, string> = {
  Running: '執行中',
  Pending: '等待中',
  Succeeded: '已完成',
  Failed: '失敗',
};

/** 容器明細（對話框）：先分「租戶」「平台」兩類，名稱可完整換行，不再擠成窄欄。 */
function PodList({ pods }: { pods: ApiNodePod[] }) {
  const [filter, setFilter] = useState<'all' | 'tenant' | 'platform'>('all');
  const shown = pods.filter((p) => (filter === 'all' ? true : filter === 'tenant' ? !!p.tenant_id : !p.tenant_id));
  const tenantCount = pods.filter((p) => p.tenant_id).length;
  return (
    <div className="stack">
      <div className="chips" role="group" aria-label="篩選">
        <button type="button" className="chip" aria-pressed={filter === 'all'} onClick={() => setFilter('all')}>
          全部 {pods.length}
        </button>
        <button type="button" className="chip" aria-pressed={filter === 'tenant'} onClick={() => setFilter('tenant')}>
          租戶的 {tenantCount}
        </button>
        <button type="button" className="chip" aria-pressed={filter === 'platform'} onClick={() => setFilter('platform')}>
          平台自己的 {pods.length - tenantCount}
        </button>
      </div>
      {shown.length === 0 ? (
        <p className="muted">沒有符合的容器。</p>
      ) : (
        <ul className="podlist">
          {shown.map((p) => (
            <li key={`${p.namespace}/${p.name}`} className="podlist__item">
              <div className="podlist__name mono">{p.name}</div>
              <div className="podlist__meta caption">
                <span>
                  屬於：<strong>{p.tenant_name ? `租戶 ${p.tenant_name}${p.app_name ? `（應用 ${p.app_name}）` : ''}` : `平台（${p.namespace}）`}</strong>
                </span>
                <span>狀態：{PHASE_LABEL[p.phase] ?? p.phase}</span>
                <span>
                  預留：{p.cpu_millicores > 0 ? `${p.cpu_millicores / 1000} 核` : '未設定'} · {p.memory_mb > 0 ? `${p.memory_mb} MB` : '未設定'}
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function AdminNodesPage() {
  const [source, setSource] = useState<Source>('loading');
  const [nodes, setNodes] = useState<ApiNode[]>([]);
  const [apiError, setApiError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  // 最後一次成功取得節點資料的時間（自動更新與手動重整都會更新）
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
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

  // 容器明細對話框：點「查看容器」才向後端查這台節點上的容器
  const [podNode, setPodNode] = useState<ApiNode | null>(null);
  const [podState, setPodState] = useState<{ status: 'loading' } | { status: 'api'; pods: ApiNodePod[] } | { status: 'error'; error: string } | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const nodeList = await fetchAdminNodes();
        if (cancelled) return;
        setNodes(nodeList);
        setSource('api');
        setApiError(null);
        setUpdatedAt(new Date());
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

  // 每 30 秒靜默更新節點資料：只換資料，不顯示載入中、不動打開的容器視窗；
  // 分頁在背景時不打 API；失敗就保留舊資料（下一輪再試）。
  const podNodeId = podNode?.id ?? null;
  useEffect(() => {
    const t = setInterval(async () => {
      if (typeof document !== 'undefined' && document.hidden) return;
      try {
        const list = await fetchAdminNodes();
        setNodes(list);
        setUpdatedAt(new Date());
        if (podNodeId) {
          const pods = await fetchNodePods(podNodeId);
          setPodState((cur) => (cur && cur.status === 'loading' ? cur : { status: 'api', pods }));
        }
      } catch {
        /* 保留舊資料 */
      }
    }, 30000);
    return () => clearInterval(t);
  }, [podNodeId]);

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

  async function openPods(node: ApiNode) {
    setPodNode(node);
    setPodState({ status: 'loading' });
    try {
      const pods = await fetchNodePods(node.id);
      setPodState({ status: 'api', pods });
    } catch (e) {
      setPodState({ status: 'error', error: e instanceof ApiError ? e.message : '發生錯誤。' });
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
    if (op === 'drain' && !window.confirm(`確定要搬走 ${node.name} 上的所有容器？它們會被移到其他節點重新啟動。`)) return;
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
        lead={`節點就是跑容器的主機（EC2）。這頁告訴你：哪幾台能跑租戶的應用、還有沒有空位、上面跑了什麼。每 30 秒自動更新${updatedAt ? `（最後更新 ${updatedAt.toLocaleTimeString('zh-TW', { hour12: false })}）` : ''}。`}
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
        <>
          <Stats
            items={[
              { label: '節點總數', value: nodes.length, note: `${nodes.filter((n) => n.status === 'active').length} 台可接新容器` },
              {
                label: '能跑租戶應用的節點',
                value: nodes.filter((n) => n.kvm && n.status === 'active').length,
                note: '要有 KVM',
              },
              { label: '租戶容器', value: nodes.reduce((a, n) => a + (n.pod_count_user ?? 0), 0), note: '全叢集合計' },
            ]}
          />

          <div className="panel guide">
            <p className="strong">三件事看懂這頁</p>
            <ol className="guide__steps">
              <li>
                <strong>KVM：</strong>租戶的應用是放在隔離的小虛擬機裡跑，只有標示「支援 KVM」的節點做得到。沒有 KVM 的節點只能跑平台自己的元件，租戶的應用排不上去。
              </li>
              <li>
                <strong>已分配：</strong>每個容器開機時會先「訂位」它需要的 CPU 與記憶體。訂位加起來滿了，就算節點其實很閒，新容器也排不進來。所以看有沒有空位，要看「已分配」。
              </li>
              <li>
                <strong>實際在用：</strong>此刻真的用掉多少，只是參考，不影響能不能排新容器。
              </li>
            </ol>
          </div>

          <div className="nodegrid">
            {nodes.map((n) => {
              const cpuCap = n.cpu_capacity_millicores;
              const memCap = n.memory_capacity_mb;
              const reqCpu = n.cpu_requested_millicores ?? 0;
              const reqMem = n.memory_requested_mb ?? 0;
              const reqCpuPct = cpuCap > 0 ? Math.round((reqCpu / cpuCap) * 100) : 0;
              const reqMemPct = memCap > 0 ? Math.round((reqMem / memCap) * 100) : 0;
              const busy = nodeBusyId === n.id;
              const st = NODE_STATUS[n.status] ?? { label: n.status, tone: 'off' as const };
              const full = reqCpuPct >= 90 || reqMemPct >= 90;
              return (
                <article key={n.id} className="node" data-testid="node-card">
                  <div className="row row--between">
                    <div>
                      <div className="mono strong nodename">{n.name}</div>
                      <div className="caption muted">
                        {n.instance_type || '未知機型'} · {n.zone ?? '未知可用區'}
                      </div>
                    </div>
                    <Status tone={st.tone}>{st.label}</Status>
                  </div>

                  <p className="nodekvm">
                    {n.kvm ? (
                      <Status tone="on">支援 KVM：能跑租戶應用</Status>
                    ) : (
                      <Status tone="off">沒有 KVM：只能跑平台元件</Status>
                    )}
                  </p>

                  <Meter
                    label="CPU"
                    pct={reqCpuPct}
                    reserved={`${(reqCpu / 1000).toFixed(1)} 核`}
                    used={`${((n.cpu_used_millicores ?? 0) / 1000).toFixed(2)} 核`}
                    total={`${(cpuCap / 1000).toFixed(0)} 核`}
                  />
                  <Meter
                    label="記憶體"
                    pct={reqMemPct}
                    reserved={`${(reqMem / 1024).toFixed(1)} GiB`}
                    used={`${((n.memory_used_mb ?? 0) / 1024).toFixed(1)} GiB`}
                    total={`${(memCap / 1024).toFixed(0)} GiB`}
                  />
                  <p className="caption" data-testid="node-requests">
                    {n.status !== 'active'
                      ? '這台目前不接新容器。'
                      : full
                        ? '訂位快滿了：新容器可能排不進來。'
                        : n.kvm
                          ? '還有空位，可以接新的租戶應用。'
                          : '還有空位，但只能放平台元件。'}
                  </p>

                  <div className="row row--between nodeactions">
                    <button type="button" className="btn btn--ghost btn--small" onClick={() => openPods(n)} data-testid="node-pods-toggle">
                      查看這台的容器（{n.pod_count ?? 0}）
                    </button>
                    <div className="row row--tight caption">
                      {n.status === 'active' && (
                        <button type="button" className="linkbtn" title="不再接新容器，原本的繼續跑" onClick={() => runNodeOp(n, 'cordon')} disabled={busy}>
                          暫停接新容器
                        </button>
                      )}
                      {n.status === 'cordoned' && (
                        <button type="button" className="linkbtn" title="恢復接新容器" onClick={() => runNodeOp(n, 'uncordon')} disabled={busy}>
                          恢復接新容器
                        </button>
                      )}
                      {(n.status === 'active' || n.status === 'cordoned') && (
                        <button type="button" className="linkbtn linkbtn--danger" title="把上面的容器全部搬到別台" onClick={() => runNodeOp(n, 'drain')} disabled={busy}>
                          搬走所有容器
                        </button>
                      )}
                      {busy && <span className="muted">處理中…</span>}
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        </>
      )}

      {podNode && (
        <Dialog
          title={`${podNode.name} 上的容器`}
          onClose={() => {
            setPodNode(null);
            setPodState(null);
          }}
        >
          {podState?.status === 'loading' && <p className="muted">載入中…</p>}
          {podState?.status === 'error' && <p className="text-down">{podState.error}</p>}
          {podState?.status === 'api' &&
            (podState.pods.length === 0 ? <p className="muted">這台節點上沒有容器。</p> : <PodList pods={podState.pods} />)}
        </Dialog>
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
