'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useParams, useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import AppState from '@/components/AppState';
import UsageCurve from '@/components/UsageCurve';
import { LogViewer, TerminalPanel, type TermLine } from '@/components/Console';
import PortEditor from '@/components/PortEditor';
import { AppUrl, Empty, KV, Loading, Notice, PageHead, Section, Stats, Status, fmtDate } from '@/components/ui';
import { openSseStream, type SseMessage } from '@/lib/sse';
import { eventTypeLabel, eventDetailText } from '@/lib/event-message';
import {
  formatPortLabel,
  portsToSpecs,
  selectPrimaryPort,
  validatePortSpecs,
  type PortSpec,
} from '@/lib/port-policy';
import {
  fetchApp,
  previewAppChange,
  updateApp,
  deleteApp,
  fetchUsageSummary,
  fetchAppMetrics,
  fetchQuotaLimits,
  fetchAppLogs,
  attachApp,
  fetchAppEvents,
  restartApp,
  runJob,
  listAppPods,
  deleteAppPod,
  wsUrl,
  formatDollars,
  ApiError,
  type ApiApp,
  type ApiUsageApp,
  type ApiAppMetricsOut,
  type PreviewOut,
  type QuotaCheck,
  type PlanLimits,
  type ApiAppPod,
  fetchAppPorts,
  type ApiAppPortsStatus,
  fetchPlans,
} from '@/lib/api';

/**
 * 應用詳情：
 * - 概覽：GET /v1/apps/{id}；本月用量 GET /v1/usage/summary?app_id=；重啟 POST :restart；一次性工作 POST :run-job
 * - 擴縮與資源：POST :preview 看費用與配額，PATCH /v1/apps/{id} 套用；自動擴縮與自動搬移同樣經 PATCH
 * - 用量：GET /v1/apps/{id}/metrics?days=（計費週期聚合，不是即時指標）
 * - 日誌與終端：WS /v1/apps/{id}/logs、/terminal；REST 快照 GET /logs；attach POST /attach
 * - 事件與設定：SSE GET /v1/events/stream；刪除 DELETE /v1/apps/{id}
 */

const TABS = [
  { key: 'overview', label: '概覽' },
  { key: 'scaling', label: '擴縮與資源' },
  { key: 'metrics', label: '用量' },
  { key: 'logs', label: '日誌與終端' },
  { key: 'settings', label: '事件與設定' },
];

const MODE_LABEL: Record<string, string> = {
  service: '常駐服務',
  job: '一次性工作',
  interactive: '互動式',
};

const RESOURCE_LABEL: Record<string, string> = {
  replicas: '副本數',
  apps: '應用數',
  cpu: 'CPU',
  cpu_millicores: 'CPU（millicores）',
  memory: '記憶體',
  memory_mb: '記憶體（MiB）',
  storage: '儲存空間',
};

const JOB_PHASE: Record<string, string> = {
  Succeeded: '已完成',
  Failed: '失敗',
  Running: '執行中',
  Pending: '等待中',
};

/** 自動擴縮與自動搬移設定（PATCH /v1/apps/{id}：autoscaling、rebalance）。 */
function AutoScalingPanel({
  runOptions,
  onSave,
}: {
  runOptions?: ApiApp['run_options'];
  onSave?: (patch: { autoscaling: { enabled: boolean; min_replicas?: number; max_replicas?: number }; rebalance: boolean }) => Promise<void>;
}) {
  const auto = runOptions?.autoscaling;
  const rebalance = runOptions?.rebalance;
  const [enabled, setEnabled] = useState(!!auto?.enabled);
  const [minReplicas, setMinReplicas] = useState(auto?.min_replicas ?? 1);
  const [maxReplicas, setMaxReplicas] = useState(auto?.max_replicas ?? 20);
  const [allowRebalance, setAllowRebalance] = useState(
    typeof rebalance === 'boolean' ? rebalance : !!rebalance?.allowed,
  );
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);

  async function handleSave() {
    if (!onSave) return;
    setSaving(true);
    setError(null);
    setOk(null);
    try {
      await onSave({
        autoscaling: { enabled, min_replicas: minReplicas, max_replicas: maxReplicas },
        rebalance: allowRebalance,
      });
      setOk('已儲存自動調整設定。');
    } catch (e) {
      setError(e instanceof Error ? e.message : '儲存失敗，請稍後再試。');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="stack">
      <label className="check">
        <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
        依流量自動增減副本
      </label>
      {enabled && (
        <div className="grid-3">
          <div className="field">
            <label htmlFor="hpa-min">最少副本</label>
            <input id="hpa-min" type="number" min={1} max={20} value={minReplicas} onChange={(e) => setMinReplicas(Number(e.target.value) || 1)} />
          </div>
          <div className="field">
            <label htmlFor="hpa-max">最多副本</label>
            <input id="hpa-max" type="number" min={1} max={20} value={maxReplicas} onChange={(e) => setMaxReplicas(Number(e.target.value) || 20)} />
          </div>
          {auto?.target_utilization != null && (
            <div className="field">
              <span className="field__label">CPU 目標使用率</span>
              <span>{auto.target_utilization}%</span>
            </div>
          )}
        </div>
      )}
      <label className="check">
        <input type="checkbox" checked={allowRebalance} onChange={(e) => setAllowRebalance(e.target.checked)} />
        允許平台在節點維護時自動搬移副本
      </label>
      <div className="form-actions">
        <button type="button" className="btn btn--ghost" onClick={handleSave} disabled={saving || !onSave}>
          {saving ? '儲存中…' : '儲存自動調整設定'}
        </button>
      </div>
      {ok && <Notice tone="ok">{ok}</Notice>}
      {error && (
        <Notice tone="err">
          {error}
          {enabled && /HPA/.test(error) ? ' 開啟自動擴縮時不能手動改副本數，請先關閉。' : ''}
        </Notice>
      )}
    </div>
  );
}

/** WORKPKG-QH1：埠編輯狀態簽名（忽略 name——PortEditor 不允許改 name；供 dirty 偵測）。 */
function portSig(list: PortSpec[], primaryPort: number | null): string {
  return JSON.stringify([list.map((s) => [s.container_port, s.protocol, s.expose]), primaryPort]);
}

/** WORKPKG-QH1：運行中應用的連接埠編輯（scaling 分頁「連接埠」區）。
 *  - 重用 PortEditor：與 DeployWizard 同一組驗證規則（HTTP 主埠候選、SSH 不可為
 *    主埠／HTTP、對外埠配額 maxExternalPorts、每列對外網址＋複製——PA4 命名：
 *    主埠 <subdomain>、其他 <port>-<subdomain>）。
 *  - 初值由 app.run_options.ports 轉成 PortSpec[]（兼容舊 int[] 格式；
 *    primary_port 缺失時回落 selectPrimaryPort，與後端 resolve_primary_port 同語意）。
 *  - 儲存 → PATCH /v1/apps/{id} run_options.ports：後端 validate_ports（422 附
 *    欄位路徑）→ AuditLog diff → app.updated 事件 → Argo sync 生效；成功後
 *    re-fetch app＋重取生效狀態。未改動或有驗證錯誤時 button disabled。
 *  - 生效狀態讀 GET /v1/apps/{id}/ports（kubectl 唯讀；失敗 graceful 降級，不擋編輯）。
 *  - 注意：後端 PATCH 對 run_options 係整包覆寫（只收 schema 欄位），故必须把
 *    env／volumes／command／stdin／tty／args 一併帶回，否則會被重設為預設值；
 *    schema 外的鍵（plan 等）會因整覆而遺失——見 docs/WORKPKG-QH1.md「已知限制」。 */
function PortsPanel({ app, onSaved }: { app: ApiApp; onSaved: () => Promise<void> }) {
  const ro = app.run_options;
  const roPorts = ro?.ports ?? [];
  const serverPrimary =
    typeof ro?.primary_port === 'number' && Number.isFinite(ro.primary_port)
      ? ro.primary_port
      : selectPrimaryPort(roPorts.map((p) => (typeof p === 'number' ? p : { port: p.container_port })));
  const serverSpecs = portsToSpecs(roPorts, serverPrimary);
  const serverSig = portSig(serverSpecs, serverPrimary);

  const [specs, setSpecs] = useState<PortSpec[]>(serverSpecs);
  const [primaryPort, setPrimaryPort] = useState<number | null>(serverPrimary);
  const [lastServerSig, setLastServerSig] = useState(serverSig);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);

  // 生效狀態（GET /v1/apps/{id}/ports）：app.updated_at 變動（儲存／重載後）重新拉；
  // statusTick 供手動「重新整理」。
  const [status, setStatus] = useState<ApiAppPortsStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [statusTick, setStatusTick] = useState(0);
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const s = await fetchAppPorts(app.id);
        if (!cancelled) {
          setStatus(s);
          setStatusError(null);
        }
      } catch (e) {
        if (!cancelled) setStatusError(e instanceof Error ? e.message : '讀取失敗。');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [app.id, app.updated_at, statusTick]);

  // 伺服器端埠設定變動（儲存成功／重載）→ 同步編輯狀態，避免留著舊本地值。
  useEffect(() => {
    if (serverSig !== lastServerSig) {
      setLastServerSig(serverSig);
      setSpecs(serverSpecs);
      setPrimaryPort(serverPrimary);
    }
  }, [serverSig, lastServerSig, serverSpecs, serverPrimary]);

  // 对外埠配額（ApiPlan.max_external_ports）：後端 validate_ports 用同序解析
  // （run_options.plan → tenant plan → shared-mini 回落）；前端由 /v1/plans（公開
  // 端點、無需 token）抓取，僅供顯示與預擋——最終以後端 422 為準。
  const [maxExternalPorts, setMaxExternalPorts] = useState<number | null>(null);
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await fetchPlans();
        if (cancelled) return;
        const pid = typeof app.run_options?.plan === 'string' ? (app.run_options.plan as string) : null;
        const plan =
          (pid ? list.plans.find((p) => p.id === pid) : undefined) ??
          list.plans.find((p) => p.id === 'shared-mini') ??
          null;
        setMaxExternalPorts(plan?.max_external_ports ?? null);
      } catch {
        if (!cancelled) setMaxExternalPorts(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [app.id]);

  const dirty = portSig(specs, primaryPort) !== serverSig;
  const issues = validatePortSpecs(specs, primaryPort, { maxExternalPorts });
  const effective = status?.effective;
  const svcPorts = effective?.service?.ports ?? [];
  const ingRoutes = effective?.ingress_route?.routes ?? [];

  async function handleSave() {
    setSaving(true);
    setError(null);
    setOk(null);
    try {
      await updateApp(app.id, {
        run_options: {
          ports: specs,
          // 後端整包覆寫 run_options（schema 欄位）：把現有 env／volumes／command／
          // stdin／tty／args 一併帶回，否則會被重設為預設值（QH1）。
          env: ro?.env ?? {},
          volumes: ro?.volumes ?? [],
          command: ro?.command ?? null,
          stdin: typeof ro?.stdin === 'boolean' ? ro.stdin : undefined,
          tty: typeof ro?.tty === 'boolean' ? ro.tty : undefined,
          args: Array.isArray(ro?.args) ? (ro.args as string[]) : null,
          primary_port: specs.some((s) => s.container_port === primaryPort) ? primaryPort : null,
        },
      });
      setOk('已儲存連接埠設定。後端正在驗證，稍後經 GitOps sync 生效（生效狀態約數秒後更新）。');
      await onSaved();
    } catch (e) {
      if (e instanceof ApiError && e.fields && e.fields.length > 0) {
        // 422 欄位級錯誤（validate_ports：欄位路徑＋原因）。
        setError(`連接埠設定有誤：${e.fields.map((f) => `${f.loc.join('.')}: ${f.msg}`).join('；')}`);
      } else {
        setError(e instanceof Error ? e.message : '儲存失敗，請稍後再試。');
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="stack">
      <PortEditor
        ports={specs}
        primaryPort={primaryPort}
        onChange={(nextPorts, nextPrimary) => {
          setSpecs(nextPorts);
          setPrimaryPort(nextPrimary);
        }}
        maxExternalPorts={maxExternalPorts ?? null}
        subdomain={app.subdomain}
      />
      <div className="form-actions">
        <button
          type="button"
          className="btn btn--ghost"
          onClick={handleSave}
          disabled={saving || !dirty || issues.length > 0}
        >
          {saving ? '儲存中…' : '儲存連接埠設定'}
        </button>
        {!dirty && <span className="caption muted">與目前設定相同。</span>}
      </div>
      {ok && (
        <Notice tone="ok" testId="ports-ok">
          {ok}
        </Notice>
      )}
      {error && (
        <Notice tone="err" testId="ports-error">
          {error}
        </Notice>
      )}

      <div className="stack--tight">
        <div className="row row--between">
          <span className="field__label">生效狀態（集群實時讀取）</span>
          <button type="button" className="btn btn--quiet btn--small" onClick={() => setStatusTick((t) => t + 1)}>
            重新整理
          </button>
        </div>
        {statusError && <span className="caption muted">讀不到生效狀態：{statusError}</span>}
        {!statusError && !status && <span className="caption muted">正在讀取生效狀態…</span>}
        {status && effective && effective.available === false && (
          <span className="caption muted">
            尚未部署或無權限讀取，僅顯示期望設定。
            {effective.error ? `（${effective.error}）` : ''}
          </span>
        )}
        {status && effective && effective.available && svcPorts.length > 0 && (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Service 埠</th>
                  <th>協定</th>
                  <th>目標埠</th>
                  <th>IngressRoute</th>
                </tr>
              </thead>
              <tbody>
                {svcPorts.map((sp, i) => {
                  const route = ingRoutes.find((r) => (r.services ?? []).some((s) => s.port === sp.port));
                  return (
                    <tr key={`${sp.port ?? 'p'}-${sp.protocol ?? 'TCP'}-${i}`}>
                      <td className="mono">{sp.port ?? '—'}</td>
                      <td>{sp.protocol ?? 'TCP'}</td>
                      <td className="mono">{sp.target_port ?? '—'}</td>
                      <td className="mono">{route?.match ?? '—'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

interface EventRow {
  id: string;
  time: string;
  type: string;
  detail: string;
}

export default function AppDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const id = params.id;
  const tab = searchParams.get('tab') ?? 'overview';

  // DB1：Pods 列表＋刪除（真集群；mock 後端回空列表）
  const [pods, setPods] = useState<ApiAppPod[]>([]);
  const [podsError, setPodsError] = useState<string | null>(null);
  const [podDeleting, setPodDeleting] = useState<string | null>(null);
  const [podMsg, setPodMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const loadPods = useCallback(async () => {
    try {
      setPods(await listAppPods(id));
      setPodsError(null);
    } catch (e) {
      setPodsError(e instanceof Error ? e.message : '無法載入 Pods。');
    }
  }, [id]);

  useEffect(() => {
    void loadPods();
  }, [loadPods]);

  const handleDeletePod = useCallback(
    async (podName: string) => {
      if (
        !window.confirm(
          `确定要删除 pod「${podName}」？由 Deployment 管理的 pod 删除后会自动重建。`,
        )
      )
        return;
      setPodDeleting(podName);
      setPodMsg(null);
      try {
        await deleteAppPod(id, podName);
        setPodMsg({ ok: true, text: `已删除 ${podName}。` });
        await loadPods();
      } catch (e) {
        setPodMsg({ ok: false, text: e instanceof Error ? `删除失败：${e.message}` : '删除 pod 失败。' });
      } finally {
        setPodDeleting(null);
      }
    },
    [id, loadPods],
  );

  const [apiApp, setApiApp] = useState<ApiApp | null>(null);
  const [source, setSource] = useState<'loading' | 'api' | 'unauthorized' | 'error' | 'notfound'>('loading');
  const [apiError, setApiError] = useState<string | null>(null);

  // 擴縮（1.43a）；WORKPKG-BE1：初始預設 1 副本（載入後以應用實際值覆寫，
  // 預設不主動建立副本）
  const [replicas, setReplicas] = useState(1);
  const [cpuMillicores, setCpuMillicores] = useState(500);
  const [memMb, setMemMb] = useState(512);
  const [preview, setPreview] = useState<PreviewOut | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [applying, setApplying] = useState(false);
  // 方案配額上限（GET /v1/quotas/limits，畫面 2-B「本方案最多 N 副本…」）
  const [planLimits, setPlanLimits] = useState<PlanLimits | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionOk, setActionOk] = useState<string | null>(null);

  // 事件串流（1.43d）
  const [events, setEvents] = useState<EventRow[]>([]);
  const [sseState, setSseState] = useState<'connecting' | 'open' | 'closed' | 'error'>('connecting');

  // PR1（P1-2）：部署卡住／失敗時，在總覽頁直接顯示一句可讀原因提示
  //（資料來源：最新的 app.deploy_stalled／app.status_error／app.image_unavailable
  // 事件 detail，後端已帶中文 message，例「等待節點資源：CPU 不足」）。
  const [stallHint, setStallHint] = useState<string | null>(null);
  useEffect(() => {
    if (source !== 'api' || !apiApp) return;
    if (apiApp.status !== 'creating' && apiApp.status !== 'error') {
      setStallHint(null);
      return;
    }
    let cancelled = false;
    fetchAppEvents(id)
      .then((rows) => {
        if (cancelled) return;
        const matches = rows.filter(
          (r) =>
            r.type === 'app.deploy_stalled' ||
            r.type === 'app.status_error' ||
            r.type === 'app.image_unavailable',
        );
        if (matches.length === 0) {
          setStallHint(null);
          return;
        }
        const sorted = [...matches].sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : 0));
        setStallHint(eventDetailText(sorted[sorted.length - 1].detail) || null);
      })
      .catch(() => {
        if (!cancelled) setStallHint(null);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, source, apiApp?.status]);

  // 用量聚合（1.43：CPU／記憶體實際用量；GET /v1/usage/summary?app_id=）
  const [usage, setUsage] = useState<ApiUsageApp | null>(null);
  const [usageError, setUsageError] = useState<string | null>(null);

  // 用量曲線（WORKPKG-BK4：GET /v1/apps/{id}/metrics?days=；計費週期聚合序列，非即時叢集指標）
  const [metrics, setMetrics] = useState<ApiAppMetricsOut | null>(null);
  const [metricsError, setMetricsError] = useState<string | null>(null);
  const [metricsDays, setMetricsDays] = useState(30);
  const [metricsLoading, setMetricsLoading] = useState(false);
  const [metricsTick, setMetricsTick] = useState(0); // 重試計數：變化時強制重 fetch

  // 日誌串流（1.40：WS /v1/apps/{id}/logs）
  const [logLines, setLogLines] = useState<{ ts: string; stream: string; line: string }[]>([]);
  const [logState, setLogState] = useState<'off' | 'connecting' | 'open' | 'ended' | 'error'>('off');
  const [logError, setLogError] = useState<string | null>(null);
  const logWsRef = useRef<WebSocket | null>(null);

  // 網頁終端（WS /v1/apps/{id}/terminal；CE1：真實 k8s exec，Enter 送 CR）
  const [termLines, setTermLines] = useState<TermLine[]>([]);
  const [termTarget, setTermTarget] = useState<string | null>(null);
  const [termState, setTermState] = useState<'off' | 'connecting' | 'open' | 'closed' | 'error'>('off');
  const [termInput, setTermInput] = useState('');
  const termWsRef = useRef<WebSocket | null>(null);

  // attach（IL：POST /v1/apps/{id}/attach 真實端點；mock backend 回 501）
  const [attachState, setAttachState] = useState<'off' | 'calling'>('off');
  const [attachMsg, setAttachMsg] = useState<{ ok: boolean; text: string } | null>(null);

  // 工作包 V4：:restart／:run-job 真集群操作
  const [restartState, setRestartState] = useState<'off' | 'calling'>('off');
  const [restartMsg, setRestartMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [jobCmd, setJobCmd] = useState('');
  const [jobState, setJobState] = useState<'off' | 'calling'>('off');
  const [jobMsg, setJobMsg] = useState<{ ok: boolean; text: string } | null>(null);

  // 日誌 REST 快照（IL：GET /v1/apps/{id}/logs）
  const [snapshotState, setSnapshotState] = useState<'off' | 'loading'>('off');
  const [snapshotMsg, setSnapshotMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const a = await fetchApp(id);
      setApiApp(a);
      setReplicas(a.replicas);
      setCpuMillicores(a.cpu_millicores);
      setMemMb(a.memory_mb);
      setSource('api');
    } catch (e) {
      const msg = e instanceof Error ? e.message : '無法載入應用。';
      setApiError(msg);
      // 去 mock（WORKPKG-RB2）：404→找不到；401→未登入；其他→錯誤
      if (e instanceof ApiError && e.status === 404) {
        setSource('notfound');
      } else if (e instanceof ApiError && e.status === 401) {
        setSource('unauthorized');
      } else {
        setSource('error');
      }
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  // 用量聚合（當月 CPU／記憶體 core-hours／GB-hours）；失敗只顯示提示，不影響主資料
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const s = await fetchUsageSummary({ appId: id });
        if (cancelled) return;
        const mine = s.apps.find((a) => a.app_id === id) ?? null;
        setUsage(mine);
        setUsageError(null);
      } catch (e) {
        if (cancelled) return;
        setUsage(null);
        setUsageError(e instanceof Error ? e.message : '讀不到用量。');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id]);

  // 用量曲線（WORKPKG-BK4：GET /v1/apps/{id}/metrics?days=）；僅在切到 metrics 分頁時載入。
  // 注意：後端 series 為計費週期聚合（usage_records），非即時叢集指標——文案如實標注。
  useEffect(() => {
    if (tab !== 'metrics') return;
    let cancelled = false;
    setMetricsLoading(true);
    (async () => {
      try {
        const m = await fetchAppMetrics(id, metricsDays);
        if (cancelled) return;
        setMetrics(m);
        setMetricsError(null);
      } catch (e) {
        if (cancelled) return;
        setMetrics(null);
        setMetricsError(e instanceof Error ? e.message : '讀不到用量。');
      } finally {
        if (!cancelled) setMetricsLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id, tab, metricsDays, metricsTick]);

  // 方案配額上限（GET /v1/quotas/limits）；失敗靜默（未登入時不顯示）
  useEffect(() => {
    let cancelled = false;
    fetchQuotaLimits()
      .then((l) => {
        if (!cancelled) setPlanLimits(l);
      })
      .catch(() => {
        /* 未登入／API 錯誤：不顯示配額上限區塊 */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // ---------- 日誌串流（WS /v1/apps/{id}/logs） ----------
  const closeLogs = useCallback(() => {
    const ws = logWsRef.current;
    logWsRef.current = null;
    if (ws && ws.readyState === WebSocket.OPEN) {
      // 骨架實作：follow=True 時收到任何訊息即視為客戶端主動結束
      try {
        ws.send(JSON.stringify({ type: 'close' }));
      } catch {
        /* ignore */
      }
    }
    ws?.close();
  }, []);

  const openLogs = useCallback(() => {
    closeLogs();
    setLogError(null);
    setSnapshotMsg(null);
    setLogLines([]);
    setLogState('connecting');
    const ws = new WebSocket(wsUrl(`/v1/apps/${encodeURIComponent(id)}/logs?tail=100&follow=true`));
    logWsRef.current = ws;
    ws.onopen = () => setLogState('open');
    ws.onmessage = (ev) => {
      try {
        const frame = JSON.parse(ev.data as string) as {
          type?: string;
          timestamp?: string;
          line?: string;
          stream?: string;
          reason?: string;
          detail?: string;
        };
        if (frame.type === 'log') {
          setLogLines((prev) =>
            [
              ...prev,
              {
                ts: frame.timestamp ?? '',
                stream: frame.stream ?? 'stdout',
                line: frame.line ?? '',
              },
            ].slice(-500),
          );
        } else if (frame.type === 'stream_end') {
          setLogState('ended');
        } else if (frame.type === 'error') {
          setLogError(frame.detail ?? '日誌串流發生錯誤。');
          setLogState('error');
        }
      } catch {
        /* 非 JSON frame：忽略 */
      }
    };
    ws.onerror = () => {
      setLogState('error');
      setLogError('連不上日誌串流。請確認已登入，且這個應用屬於你。');
    };
    ws.onclose = (ev) => {
      if (logWsRef.current !== ws) return; // 已被主動關閉
      logWsRef.current = null;
      setLogState((prev) => (prev === 'open' ? 'ended' : 'error'));
      if (ev.code === 4401) setLogError('登入已失效，請重新登入。');
      else if (ev.code === 4403) setLogError('你沒有這個應用的權限。');
      else if (ev.code === 4404) setLogError('找不到這個應用。');
    };
  }, [id, closeLogs]);

  // ---------- 網頁終端（WS /v1/apps/{id}/terminal；CE1：只認真實 exec，無模擬分支） ----------
  const closeTerminal = useCallback(() => {
    const ws = termWsRef.current;
    termWsRef.current = null;
    if (ws && ws.readyState === WebSocket.OPEN) {
      try {
        ws.send(JSON.stringify({ type: 'close' }));
      } catch {
        /* ignore */
      }
    }
    ws?.close();
    setTermState('off');
  }, []);

  const openTerminal = useCallback(() => {
    closeTerminal();
    setTermLines([]);
    setTermTarget(null);
    setTermState('connecting');
    const ws = new WebSocket(wsUrl(`/v1/apps/${encodeURIComponent(id)}/terminal?cols=80&rows=24`));
    termWsRef.current = ws;
    ws.onopen = () => setTermState('open');
    ws.onmessage = (ev) => {
      try {
        const frame = JSON.parse(ev.data as string) as {
          type?: string;
          data?: string;
          reason?: string;
          detail?: string;
          pty?: { cols?: number; rows?: number };
          exec?: string;
          pod?: string;
          error?: string;
        };
        if (frame.type === 'hello') {
          // CE1：只認真實 exec（exec === 'kubernetes'）；不再顯示「模擬終端」。
          const real = frame.exec === 'kubernetes';
          setTermTarget(real ? frame.pod ?? null : null);
          setTermLines((prev) => [
            ...prev,
            {
              kind: 'sys',
              text: real
                ? `已連線到 ${frame.pod ?? '容器'}（真實容器 shell）`
                : '後端未提供真實容器終端，已停止。',
            },
          ]);
          if (!real) {
            setTermState('error');
            try {
              ws.close();
            } catch {
              /* ignore */
            }
          }
        } else if (frame.type === 'output') {
          // PTY 輸出是位元組流、不是逐行訊息：一個 frame 可能只有半行（例如
          // "/bin/sh: 1: " 與 "help: not found" 分兩個 frame 到達）。
          // 因此接續上一個 out 行，遇到 \n 才換行；\r 視為回到行首。
          const chunk = (frame.data ?? '').replace(/\r\n/g, '\n').replace(/\r(?!\n)/g, '');
          setTermLines((prev) => {
            const next = [...prev];
            const parts = chunk.split('\n');
            parts.forEach((part, i) => {
              const last = next[next.length - 1];
              if (i === 0 && last && last.kind === 'out' && !last.closed) {
                next[next.length - 1] = { ...last, text: last.text + part };
              } else {
                next.push({ kind: 'out', text: part });
              }
              if (i < parts.length - 1) next[next.length - 1] = { ...next[next.length - 1], closed: true };
            });
            return next.slice(-400);
          });
        } else if (frame.type === 'closed') {
          setTermState('closed');
          setTermLines((prev) => [...prev, { kind: 'sys', text: '連線已結束。' }]);
        } else if (frame.type === 'error') {
          setTermLines((prev) => [...prev, { kind: 'err', text: frame.detail ?? '發生錯誤。' }]);
        }
      } catch {
        /* 非 JSON frame：忽略 */
      }
    };
    ws.onerror = () => {
      setTermState('error');
      setTermLines((prev) => [...prev, { kind: 'err', text: '連不上終端。請確認應用正在執行。' }]);
    };
    ws.onclose = (ev) => {
      if (termWsRef.current !== ws) return;
      termWsRef.current = null;
      setTermState((prev) => (prev === 'open' ? 'closed' : 'error'));
      if (ev.code === 4401) setTermLines((prev) => [...prev, { kind: 'err', text: '登入已失效，請重新登入。' }]);
      else if (ev.code === 4403) setTermLines((prev) => [...prev, { kind: 'err', text: '你沒有這個應用的權限。' }]);
      else if (ev.code === 4404) setTermLines((prev) => [...prev, { kind: 'err', text: '找不到這個應用。' }]);
    };
  }, [id, closeTerminal]);

  function sendTerminal() {
    const ws = termWsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN || !termInput.trim()) return;
    // CE1：PTY 需要 CR（\r）才會提交指令執行；回顯由 PTY 本身完成，
    // 前端不再另加本地 cmd 行（避免指令顯示兩次）。
    ws.send(JSON.stringify({ type: 'stdin', data: `${termInput}\r` }));
    setTermInput('');
  }

  // ---------- 日誌 REST 快照（IL：GET /v1/apps/{id}/logs?tail=） ----------
  async function fetchSnapshot() {
    setSnapshotState('loading');
    setSnapshotMsg(null);
    try {
      const snap = await fetchAppLogs(id, { tail: 100 });
      setLogLines(snap.lines.map((l) => ({ ts: l.timestamp, stream: l.stream, line: l.line })).slice(-500));
      setLogError(null);
      setSnapshotMsg(`已讀取最近 ${snap.count} 行。`);
    } catch (e) {
      setLogError(
        e instanceof ApiError && e.status === 502
          ? '暫時讀不到容器日誌，請稍後再試。'
          : e instanceof Error
            ? e.message
            : '讀取失敗。',
      );
    } finally {
      setSnapshotState('off');
    }
  }

  // ---------- attach（IL：POST /v1/apps/{id}/attach；僅 interactive 模式） ----------
  async function handleAttach() {
    setAttachState('calling');
    setAttachMsg(null);
    try {
      await attachApp(id);
      setAttachMsg({ ok: true, text: '已連到主程序。' });
    } catch (e) {
      const text =
        e instanceof ApiError && e.status === 501
          ? '目前無法連到主程序，請改用終端。'
          : e instanceof ApiError && e.status === 400
            ? '只有互動式應用可以連到主程序。'
            : e instanceof Error
              ? e.message
              : '連接失敗。';
      setAttachMsg({ ok: false, text });
    } finally {
      setAttachState('off');
    }
  }

  // ---------- 工作包 V4：:restart（真集群重啟，pod UID 換新為證據） ----------
  async function handleRestart() {
    setRestartState('calling');
    setRestartMsg(null);
    try {
      const res = await restartApp(id);
      // CH1：真集群重啟改 202 非同步——不再同步等 rollout（旧版必超前端 15s 逾時），
      // 完成结果由背景 worker 写进事件区（app.restarted／app.restart_failed）。
      setRestartMsg({
        ok: true,
        text: res.pending || res.cluster?.pending
          ? '已送出重啟，背景重建中；完成後結果會顯示在下方事件區。'
          : res.cluster
            ? '已重啟，所有副本都已重新建立。'
            : `已送出重啟（這個應用累計重啟 ${res.restart_count} 次）。`,
      });
      void load();
    } catch (e) {
      setRestartMsg({ ok: false, text: e instanceof Error ? `重啟失敗：${e.message}` : '重啟失敗。' });
    } finally {
      setRestartState('off');
    }
  }

  // ---------- 工作包 V4：:run-job（真建 K8s Job，同步輪詢至終態或逾時） ----------
  async function handleRunJob() {
    setJobState('calling');
    setJobMsg(null);
    try {
      const cmd = jobCmd.trim();
      // 後端 command 為 argv；輸入視為 shell 指令，以 /bin/sh -c 包裝
      const res = await runJob(id, cmd ? { command: ['/bin/sh', '-c', cmd] } : {});
      const result = res.detail?.result as { phase?: string; message?: string; timeout?: boolean } | undefined;
      const phase = result?.phase ? JOB_PHASE[result.phase] ?? result.phase : null;
      const text = result?.timeout
        ? '工作仍在執行，稍後可在事件頁查看結果。'
        : phase
          ? `工作${phase}${result?.message ? `：${result.message}` : '。'}`
          : '工作已送出。';
      setJobMsg({ ok: result?.phase !== 'Failed', text });
    } catch (e) {
      setJobMsg({ ok: false, text: e instanceof Error ? `執行失敗：${e.message}` : '執行失敗。' });
    } finally {
      setJobState('off');
    }
  }

  // ---------- HPA／rebalance 儲存（1.53：PATCH 已接受 autoscaling／rebalance） ----------
  async function saveAutoScaling(patch: {
    autoscaling: { enabled: boolean; min_replicas?: number; max_replicas?: number };
    rebalance: boolean;
  }) {
    await updateApp(id, patch);
    await load();
  }

  // 離頁／分頁切換時關閉 WS（日誌與終端只在 logs 分頁使用）
  useEffect(() => {
    if (tab !== 'logs') {
      closeLogs();
      closeTerminal();
      setLogState('off');
      setTermState('off');
    }
    return () => {
      closeLogs();
      closeTerminal();
    };
  }, [tab, closeLogs, closeTerminal]);

  // CH1：事件區 seeding——進入「設定／事件」分頁時先拉 AuditLog history（真來源，
  // 持久），SSE 只補新事件；否則重新整理後事件區永遠空白（bus history 只在記憶體）。
  const eventsSeeded = useRef(false);
  useEffect(() => {
    if (tab !== 'settings' || source === 'loading' || source === 'notfound') return;
    if (eventsSeeded.current) return;
    eventsSeeded.current = true;
    let cancelled = false;
    fetchAppEvents(id)
      .then((rows) => {
        if (cancelled || rows.length === 0) return;
        setEvents((prev) => {
          const known = new Set(prev.map((e) => e.id));
          const fresh = rows
            .filter((r) => !known.has(String(r.id)))
            .map((r) => ({ id: String(r.id), time: r.time, type: r.type, detail: r.detail }));
          return [...fresh, ...prev].slice(0, 50);
        });
      })
      .catch(() => {
        // seeding 失敗不擋 SSE 即時串流
      });
    return () => {
      cancelled = true;
    };
  }, [tab, source, id]);

  // SSE 事件串流（只在「設定／事件」分頁開啟）
  useEffect(() => {
    if (tab !== 'settings' || source === 'loading' || source === 'notfound') return;
    let count = 0;
    const close = openSseStream(
      '/v1/events/stream',
      {
        onOpen: () => setSseState('open'),
        onMessage: (msg: SseMessage) => {
          count += 1;
          let type = msg.event;
          let detail = msg.data;
          try {
            const parsed = JSON.parse(msg.data) as {
              type?: string;
              payload?: Record<string, unknown>;
              created_at?: string;
              id?: string;
            };
            type = parsed.type ?? msg.event;
            detail = JSON.stringify(parsed.payload ?? parsed);
            const time = parsed.created_at ?? '';
            setEvents((prev) => [
              { id: parsed.id ?? String(count), time, type, detail },
              ...prev,
            ].slice(0, 50));
          } catch {
            setEvents((prev) => [{ id: String(count), time: '', type, detail }, ...prev].slice(0, 50));
          }
        },
        onError: () => setSseState('error'),
      },
      { maxRetries: 3 },
    );
    setSseState('connecting');
    return () => {
      close();
      setSseState('closed');
    };
  }, [tab, source]);

  async function runPreview() {
    setPreviewing(true);
    setActionError(null);
    setActionOk(null);
    try {
      const out = await previewAppChange(id, {
        replicas,
        cpu_millicores: cpuMillicores,
        memory_mb: memMb,
      });
      setPreview(out);
    } catch (e) {
      setPreview(null);
      setActionError(e instanceof Error ? e.message : '操作失敗，請稍後再試。');
    } finally {
      setPreviewing(false);
    }
  }

  async function applyChange() {
    setApplying(true);
    setActionError(null);
    setActionOk(null);
    try {
      await updateApp(id, { replicas, cpu_millicores: cpuMillicores, memory_mb: memMb });
      setActionOk('已套用，副本正在更新。');
      setPreview(null);
      await load();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : '操作失敗，請稍後再試。');
    } finally {
      setApplying(false);
    }
  }

  async function handleDelete() {
    if (!window.confirm('確定刪除這個應用？此操作無法復原。')) return;
    setActionError(null);
    try {
      await deleteApp(id);
      router.push('/apps');
    } catch (e) {
      setActionError(e instanceof Error ? e.message : '操作失敗，請稍後再試。');
    }
  }


  if (source === 'loading') {
    return (
      <AppShell>
        <PageHead title="應用詳情" back={{ href: '/apps', label: '我的應用' }} />
        <Loading />
      </AppShell>
    );
  }

  if (source === 'notfound') {
    return (
      <AppShell>
        <PageHead title="找不到這個應用" back={{ href: '/apps', label: '我的應用' }} />
        <Empty
          title="這個應用不存在或已被刪除"
          action={
            <Link href="/apps" className="btn">
              回我的應用
            </Link>
          }
        />
      </AppShell>
    );
  }

  if (source === 'unauthorized' || source === 'error' || !apiApp) {
    return (
      <AppShell>
        <PageHead title="無法載入應用" back={{ href: '/apps', label: '我的應用' }} />
        {source === 'unauthorized' ? (
          <Notice action={<Link href="/login" className="btn btn--small">登入</Link>}>
            登入後才能查看這個應用的狀態、日誌與用量。
          </Notice>
        ) : (
          <Notice tone="err" action={<button type="button" className="btn btn--quiet btn--small" onClick={() => void load()}>重試</button>}>
            {apiError ?? '無法載入應用。'}
          </Notice>
        )}
      </AppShell>
    );
  }

  const app = apiApp;
  const ports = app.run_options?.ports ?? [];
  // WORKPKG-QH1：概覽埠标签需要主埠資訊（formatPortLabel 標记 HTTP 主埠）。
  const overviewPrimaryPort =
    typeof app.run_options?.primary_port === 'number' ? app.run_options?.primary_port : null;
  const volumes = app.run_options?.volumes ?? [];
  const quotaOk = preview?.quota_checks.every((q: QuotaCheck) => q.ok) ?? false;
  const changed = replicas !== app.replicas || cpuMillicores !== app.cpu_millicores || memMb !== app.memory_mb;

  return (
    <AppShell>
      <PageHead
        back={{ href: '/apps', label: '我的應用' }}
        title={app.name}
        lead={<span className="mono">{app.image}</span>}
        actions={
          <>
            {app.subdomain && (
              <a href={`https://${app.subdomain}`} target="_blank" rel="noreferrer" className="btn">
                開啟應用
              </a>
            )}
            <button type="button" className="btn btn--quiet" onClick={handleRestart} disabled={restartState === 'calling'}>
              {restartState === 'calling' ? '重啟中…' : '重啟'}
            </button>
          </>
        }
      />

      <div className="hero">
        {app.subdomain ? (
          <AppUrl host={app.subdomain} appName={app.name} />
        ) : (
          <p className="muted">
            這個應用不對外開放，沒有公開網址。要開放的話到{' '}
            <Link href={app.run_options?.stack_id ? '/apps' : `/apps/${app.id}?tab=scaling`} className="linkbtn">
              設定連接埠
            </Link>
            。
          </p>
        )}
        <p className="urlstatus">
          <AppState status={app.status} />
          <span className="sep" />
          <span>{app.replicas} 個副本</span>
          <span className="sep" />
          <span>每個 {app.cpu_millicores / 1000} vCPU · {app.memory_mb} MiB</span>
          <span className="sep" />
          <span>{MODE_LABEL[app.mode] ?? app.mode}</span>
        </p>
      </div>

      {Boolean(app.run_options?.stack_id) && (
        <Notice tone="info">
          這個應用屬於堆疊「{String(app.run_options.stack_name ?? '')}」。終端、日誌、事件與用量都能在這裡看；
          要改設定或刪除，請回{' '}
          <Link href="/apps" className="linkbtn">
            我的應用 → 堆疊服務
          </Link>
          。
        </Notice>
      )}

      {restartMsg && <Notice tone={restartMsg.ok ? 'ok' : 'err'}>{restartMsg.text}</Notice>}

      {stallHint && (
        <Notice tone={app.status === 'error' ? 'err' : 'warn'} testId="deploy-stall-hint">
          {app.status === 'error' ? '部署或執行失敗：' : '部署尚未完成：'}
          {stallHint}
        </Notice>
      )}

      <nav className="tabs" aria-label="應用分頁">
        {TABS.map((t) => (
          <Link
            key={t.key}
            href={`/apps/${id}?tab=${t.key}`}
            className="tabs__tab"
            aria-current={tab === t.key ? 'page' : undefined}
            scroll={false}
          >
            {t.label}
          </Link>
        ))}
      </nav>

      {tab === 'overview' && (
        <div className="split">
          <div className="stack">
            <KV
              rows={[
                ['執行模式', MODE_LABEL[app.mode] ?? app.mode],
                ['連接埠', ports.length ? <span className="mono">{ports.map((p) => formatPortLabel(p, overviewPrimaryPort)).join('、')}</span> : '不對外'],
                ['儲存空間', volumes.length ? <span className="mono">{volumes.join('、')}</span> : '無'],
                ['資料保存', app.persistent ? '重啟後保留' : '重啟後清空'],
                ['作業系統', app.os === 'windows' ? 'Windows' : 'Linux'],
                ['建立時間', fmtDate(app.created_at)],
                ['最後更新', fmtDate(app.updated_at)],
              ]}
            />
            <div className="panel panel--line">
              <h3>執行一次性工作</h3>
              <p className="caption muted">用同一個映像跑一次指令，例如資料庫遷移。指令以 /bin/sh -c 執行，留空則執行映像預設指令。</p>
              <div className="form-actions">
                <input
                  className="grow mono"
                  value={jobCmd}
                  onChange={(e) => setJobCmd(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && jobState !== 'calling' && handleRunJob()}
                  placeholder="python manage.py migrate"
                  aria-label="工作指令"
                  disabled={jobState === 'calling'}
                  spellCheck={false}
                />
                <button type="button" className="btn btn--ghost" onClick={handleRunJob} disabled={jobState === 'calling'}>
                  {jobState === 'calling' ? '執行中…' : '執行'}
                </button>
              </div>
              {jobMsg && <Notice tone={jobMsg.ok ? 'ok' : 'err'}>{jobMsg.text}</Notice>}
            </div>

            <div className="panel panel--line">
              <h3>Pods</h3>
              <p className="caption muted">
                由 Deployment／ReplicaSet 管理的 pod 刪除後會由 controller 自動重建；刪除 pod
                不影響應用設定。
              </p>
              {podsError && <Notice tone="err">{podsError}</Notice>}
              {pods.length === 0 && !podsError && (
                <p className="caption muted">目前没有 pod（或後端未连接真集群）。</p>
              )}
              {pods.length > 0 && (
                <div className="table-scroll">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>名称</th>
                        <th>状態</th>
                        <th>節點</th>
                        <th>重啟</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {pods.map((p) => (
                        <tr key={p.name}>
                          <td className="mono">{p.name}</td>
                          <td>{p.phase || '—'}</td>
                          <td className="mono">{p.node ?? '—'}</td>
                          <td className="num">{p.restarts ?? 0}</td>
                          <td>
                            <button
                              type="button"
                              className="btn btn--ghost"
                              disabled={podDeleting === p.name}
                              onClick={() => handleDeletePod(p.name)}
                            >
                              {podDeleting === p.name ? '刪除中…' : '刪除此 Pod'}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {podMsg && <Notice tone={podMsg.ok ? 'ok' : 'err'}>{podMsg.text}</Notice>}
            </div>
          </div>

          <aside className="panel">
            <h3>本月用量</h3>
            {usage ? (
              <KV
                rows={[
                  ['費用', <strong key="c" className="num">{formatDollars(usage.cost_cents)}</strong>],
                  ['CPU', <span key="cpu" className="num">{usage.cpu_core_hours} 核心小時</span>],
                  ['記憶體', <span key="m" className="num">{usage.memory_gb_hours} GB 小時</span>],
                  ['儲存', <span key="s" className="num">{usage.storage_gb_hours} GB 小時</span>],
                  ['流量', <span key="n" className="num">{usage.network_gb} GB</span>],
                ]}
              />
            ) : (
              <p className="caption muted">{usageError ?? '這個月還沒有用量紀錄。'}</p>
            )}
            <p className="caption">
              <Link href={`/apps/${id}?tab=metrics`} scroll={false}>
                看用量趨勢
              </Link>
            </p>
          </aside>
        </div>
      )}

      {tab === 'scaling' && (
        <div className="split">
          <div>
            <Section flush title="手動調整" hint="先預覽費用與配額，確認後再套用。">
              <div className="grid-3">
                <div className="field">
                  <label htmlFor="replicas">副本數</label>
                  <input id="replicas" type="number" min={1} max={20} value={replicas} onChange={(e) => setReplicas(Number(e.target.value) || 1)} />
                </div>
                <div className="field">
                  <label htmlFor="cpu">每個副本 CPU</label>
                  <input id="cpu" type="number" min={50} max={32000} step={50} value={cpuMillicores} onChange={(e) => setCpuMillicores(Number(e.target.value) || 50)} />
                  <span className="field__hint">millicores，1000 = 1 vCPU</span>
                </div>
                <div className="field">
                  <label htmlFor="mem">每個副本記憶體</label>
                  <input id="mem" type="number" min={64} max={131072} value={memMb} onChange={(e) => setMemMb(Number(e.target.value) || 64)} />
                  <span className="field__hint">MiB</span>
                </div>
              </div>
              <div className="form-actions">
                <button type="button" className="btn btn--ghost" onClick={runPreview} disabled={previewing || !changed}>
                  {previewing ? '計算中…' : '預覽費用與配額'}
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={applyChange}
                  disabled={applying || !preview || !quotaOk || !!preview.rejected_reason}
                >
                  {applying ? '套用中…' : '套用變更'}
                </button>
                {!changed && <span className="caption muted">數值和目前設定相同。</span>}
              </div>
              <div className="stack mt">
                {actionError && <Notice tone="err">{actionError}</Notice>}
                {actionOk && <Notice tone="ok">{actionOk}</Notice>}
                {preview && (
                  <>
                    <Stats
                      items={[
                        { label: '目前月費', value: formatDollars(preview.cost.current_cents) },
                        { label: '變更後月費', value: formatDollars(preview.cost.proposed_cents) },
                        {
                          label: '差額',
                          value: `${preview.cost.delta_cents >= 0 ? '+' : ''}${formatDollars(preview.cost.delta_cents)}`,
                        },
                      ]}
                    />
                    <div className="table-scroll">
                      <table className="table">
                        <thead>
                          <tr>
                            <th>配額項目</th>
                            <th className="num">目前</th>
                            <th className="num">變更後</th>
                            <th className="num">上限</th>
                            <th>結果</th>
                          </tr>
                        </thead>
                        <tbody>
                          {preview.quota_checks.map((q) => (
                            <tr key={q.resource}>
                              <td>{RESOURCE_LABEL[q.resource] ?? q.resource}</td>
                              <td className="num">{q.current_total}</td>
                              <td className="num">{q.proposed_total}</td>
                              <td className="num">{q.quota}</td>
                              <td>{q.ok ? <Status tone="on">在範圍內</Status> : <Status tone="down">超出 {q.over_by}</Status>}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {preview.rejected_reason && <Notice tone="err">無法套用：{preview.rejected_reason}</Notice>}
                  </>
                )}
              </div>
            </Section>

            <Section title="自動調整">
              <AutoScalingPanel runOptions={app.run_options} onSave={saveAutoScaling} />
            </Section>

            {/* WORKPKG-QH1：運行中應用調整連接埠（加／改／刪 → PATCH run_options.ports → Argo sync 生效）。 */}
            <Section title="連接埠" hint="新增、修改或刪除連接埠；儲存後後端驗證並經 GitOps sync 生效（生效狀態約數秒後更新）。">
              <PortsPanel app={app} onSaved={load} />
            </Section>
          </div>

          <aside className="panel">
            <h3>方案上限</h3>
            {planLimits ? (
              <KV
                rows={[
                  ['方案', planLimits.plan_id],
                  ['映像大小', planLimits.image_max_size_mb != null ? `${planLimits.image_max_size_mb} MB` : '—'],
                  ['單一儲存空間', planLimits.volume_max_size_gib != null ? `${planLimits.volume_max_size_gib} GiB` : '—'],
                  ['儲存空間總量', planLimits.requests_storage_gib != null ? `${planLimits.requests_storage_gib} GiB` : '—'],
                ]}
              />
            ) : (
              <p className="caption muted">讀不到方案上限。副本與 CPU 配額會在預覽時檢查。</p>
            )}
          </aside>
        </div>
      )}

      {tab === 'metrics' && (
        <div className="stack">
          <div className="row row--between">
            <p className="caption muted">
              依計費週期累計的用量，不是即時監控數據。
              {metrics && ` ${fmtDate(metrics.window_start, false)} 至 ${fmtDate(metrics.window_end, false)}。`}
            </p>
            <div className="chips" role="group" aria-label="期間">
              {[7, 30, 90, 365].map((d) => (
                <button key={d} type="button" className="chip" aria-pressed={metricsDays === d} onClick={() => setMetricsDays(d)}>
                  {d === 365 ? '一年' : `${d} 天`}
                </button>
              ))}
            </div>
          </div>
          {metricsLoading && <Loading text="載入用量…" />}
          {metricsError && (
            <Notice tone="err" action={<button type="button" className="btn btn--quiet btn--small" onClick={() => setMetricsTick((t) => t + 1)}>重試</button>}>
              {metricsError}
            </Notice>
          )}
          {!metricsLoading && !metricsError && metrics && metrics.series.length === 0 && (
            <Empty title="這段期間沒有用量">換一個較長的期間，或確認應用曾經執行。</Empty>
          )}
          {!metricsLoading && !metricsError && metrics && metrics.series.length > 0 && (
            <>
              <Stats
                items={[
                  { label: '期間費用', value: formatDollars(metrics.totals.cost_cents) },
                  { label: 'CPU', value: metrics.totals.cpu_core_hours, note: '核心小時' },
                  { label: '記憶體', value: metrics.totals.memory_gb_hours, note: 'GB 小時' },
                  { label: '儲存', value: metrics.totals.storage_gb_hours, note: 'GB 小時' },
                  { label: '流量', value: metrics.totals.network_gb, note: 'GB' },
                ]}
              />
              <Section flush title="每期費用">
                <UsageCurve
                  points={metrics.series.map((p) => ({ label: p.period_start?.slice(5, 10) ?? '—', value: p.cost_cents }))}
                  valueFormat={(v) => formatDollars(v)}
                />
              </Section>
            </>
          )}
        </div>
      )}

      {tab === 'logs' && (
        <>
          <Section flush title="日誌" hint="即時顯示所有副本的輸出，最多保留最新 500 行。">
            <LogViewer
              appName={app.name}
              lines={logLines}
              state={logState}
              error={logError}
              message={snapshotMsg}
              snapshotBusy={snapshotState === 'loading'}
              onStart={openLogs}
              onStop={() => {
                closeLogs();
                setLogState('off');
              }}
              onSnapshot={fetchSnapshot}
              onClear={() => setLogLines([])}
            />
          </Section>

          <Section title="終端" hint="直接在容器裡執行指令，適合查看檔案或除錯。">
            <TerminalPanel
              appName={app.name}
              target={termTarget}
              lines={termLines}
              state={termState}
              input={termInput}
              onInput={setTermInput}
              onOpen={openTerminal}
              onClose={closeTerminal}
              onSend={sendTerminal}
              onClear={() => setTermLines([])}
              footer={
                app.mode === 'interactive' ? (
                  <span className="row row--tight">
                    {attachMsg && <span className={attachMsg.ok ? 'text-ok' : 'text-down'}>{attachMsg.text}</span>}
                    <button type="button" className="btn btn--small btn--ghost" onClick={handleAttach} disabled={attachState === 'calling'}>
                      {attachState === 'calling' ? '連接中…' : '連到主程序'}
                    </button>
                  </span>
                ) : undefined
              }
            />
          </Section>
        </>
      )}

      {tab === 'settings' && (
        <>
          <Section
            flush
            title="事件"
            hint="部署、擴縮、重啟等動作會即時出現在這裡。"
            actions={
              <Status tone={sseState === 'open' ? 'on' : sseState === 'connecting' ? 'busy' : sseState === 'error' ? 'down' : 'off'}>
                {sseState === 'open' ? '即時更新中' : sseState === 'connecting' ? '連線中…' : sseState === 'error' ? '連線中斷，重試中' : '已停止'}
              </Status>
            }
          >
            {events.length === 0 ? (
              <Empty title="還沒有事件">開著這一頁，之後的動作會即時顯示。</Empty>
            ) : (
              <div className="table-scroll">
                <table className="table">
                  <thead>
                    <tr>
                      <th>時間</th>
                      <th>事件</th>
                      <th>內容</th>
                    </tr>
                  </thead>
                  <tbody>
                    {events.map((ev) => (
                      <tr key={ev.id}>
                        <td className="nowrap tnum">{fmtDate(ev.time) === '—' ? '' : fmtDate(ev.time)}</td>
                        <td className="mono" title={ev.type}>{eventTypeLabel(ev.type)}</td>
                        <td className="muted" title={ev.detail}>{eventDetailText(ev.detail)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Section>

          <Section title="刪除應用" hint="會停止所有副本並釋放網址。儲存空間裡的資料無法復原。">
            <button type="button" className="btn btn--danger" onClick={handleDelete}>
              刪除 {app.name}
            </button>
          </Section>
        </>
      )}
    </AppShell>
  );
}