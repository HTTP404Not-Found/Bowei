'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useParams, useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import StatusBadge from '@/components/StatusBadge';
import CostPreview from '@/components/CostPreview';
import type { AppStatus } from '@/lib/types';
import { openSseStream, type SseMessage } from '@/lib/sse';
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
  restartApp,
  runJob,
  wsUrl,
  formatDollars,
  ApiError,
  type ApiApp,
  type ApiUsageApp,
  type ApiAppMetricsOut,
  type BackendAppStatus,
  type PreviewOut,
  type QuotaCheck,
  type PlanLimits,
} from '@/lib/api';
import UsageCurve from '@/components/UsageCurve';
import PortEditor, { EXPOSE_LABEL, toSpec, validatePorts } from '@/components/PortEditor';
import type { PortSpec } from '@/lib/api';

/**
 * 應用詳情頁（任務 1.43／1.43a／1.43d／IL）：
 * - 概覽：GET /v1/apps/{id}（404→找不到、401→登入提示、其他→錯誤提示；不用示意資料）；刪除走 DELETE。
 *   用量：GET /v1/usage/summary?app_id=（實際計量聚合；即時 CPU 曲線後端無端點）。
 * - 擴縮與資源（1.43a／1.53）：POST /v1/apps/{id}:preview 顯示費用變化與配額檢查，
 *   套用走 PATCH /v1/apps/{id}；HPA／rebalance 亦可經 PATCH 修改（後端已接受）。
 * - 日誌／終端／attach（1.40／IL）：WebSocket /v1/apps/{id}/logs 與
 *   /v1/apps/{id}/terminal（backend/app/routers/streams.py）；另有
 *   GET /v1/apps/{id}/logs REST 快照與 POST /v1/apps/{id}/attach（真實端點；
 *   真實 k8s exec 未接線前 attach 回 501，前端如實顯示後端 detail）。
 * - 設定／事件（1.43d）：SSE GET /v1/events/stream（租戶自有事件，
 *   已去除節點名稱等敏感欄位）；以 lib/sse.ts 的 fetch 串流實作
 *   （EventSource 無法帶 Authorization header）。
 * - 重啟／執行 job：工作包 V4 已接真集群操作（POST :restart＝kubectl rollout
 *   restart／刪 pod 重建並驗證 pod UID 換新；POST :run-job＝真建 K8s Job 並
 *   輪詢狀態；backend/app/services/k8s_app_ops.py）。
 */

/** 後端 AppStatus → 前端 ui-plan §4.4 枚舉；無法對應者顯示原始字串。 */
const STATUS_MAP: Partial<Record<BackendAppStatus, AppStatus>> = {
  creating: 'deploying',
  running: 'running',
  error: 'failed',
};

/**
 * 自動擴縮／自動搬移面板（任務 1.43a／1.53）。
 *
 * 後端 PATCH /v1/apps/{id}（AppUpdate）已接受 autoscaling（enabled／min_replicas／
 * max_replicas，存入 run_options["autoscaling"]）與 rebalance: bool（任務 1.53 DoD），
 * 因此本面板可編輯並送出；:preview 在 HPA 開啟時會拒絕手動副本數調整，
 * 後端 PATCH 亦有相同 guard（400「HPA 已開啟，不接受手動副本數調整」）。
 */
function AutoScalingPanel({
  runOptions,
  onSave,
}: {
  runOptions?: ApiApp['run_options'];
  // 工作包 IL 已於呼叫端接線 onSave={saveAutoScaling}（PATCH /v1/apps/{id} autoscaling／rebalance）。
  // 保留為可選係防禦性設計：未提供時送出按鈕停用，不影響既有渲染。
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
      setOk('✓ 已送出（PATCH /v1/apps/{id}：autoscaling／rebalance）');
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '未知錯誤');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div style={{ background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12, margin: '8px 0' }}>
      <p style={{ margin: 0, fontSize: 14 }}>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
          自動擴縮（HPA）
        </label>
        {enabled && (
          <span style={{ marginLeft: 12, fontSize: 13, color: 'var(--ink)' }}>
            最少{' '}
            <input type="number" min={1} max={20} value={minReplicas} onChange={(e) => setMinReplicas(Number(e.target.value) || 1)} style={{ width: 56 }} />
            ／最多{' '}
            <input type="number" min={1} max={20} value={maxReplicas} onChange={(e) => setMaxReplicas(Number(e.target.value) || 20)} style={{ width: 56 }} />
            {' '}副本
            {auto?.target_utilization != null && <span>，CPU 目標 {auto.target_utilization}%（唯讀）</span>}
          </span>
        )}
      </p>
      <p style={{ margin: '6px 0 0', fontSize: 14 }}>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <input type="checkbox" checked={allowRebalance} onChange={(e) => setAllowRebalance(e.target.checked)} />
          允許自動搬移（rebalance）
        </label>
      </p>
      <p style={{ margin: '8px 0 0', display: 'flex', gap: 12, alignItems: 'center' }}>
        <button onClick={handleSave} disabled={saving || !onSave} title={onSave ? undefined : 'onSave 尚未接線（PATCH /v1/apps/{id} autoscaling）'} style={{ background: onSave ? 'var(--link)' : 'var(--muted)', color: 'var(--paper)', border: 'none', borderRadius: 'var(--radius)', padding: '6px 14px', cursor: saving || !onSave ? 'not-allowed' : 'pointer' }}>
          {saving ? '送出中…' : '儲存 HPA／rebalance 設定'}
        </button>
        {ok && <span style={{ color: 'var(--ok)', fontSize: 13 }}>{ok}</span>}
      </p>
      {error && (
        <p style={{ margin: '6px 0 0', color: 'var(--ink)', fontSize: 13 }}>
          {error}
          {enabled && error.includes('HPA') ? '（HPA 開啟時後端拒絕手動副本數調整；請先關閉 HPA 再改副本）' : ''}
        </p>
      )}
      <p style={{ margin: '6px 0 0', color: 'var(--muted)', fontSize: 12 }}>
        來源：PATCH /v1/apps/&#123;id&#125;（AppUpdate 已接受 autoscaling／rebalance，任務 1.53）；
        HPA 設定存入 run_options["autoscaling"]，與 :preview／reconciler 讀取的 shape 一致。
      </p>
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

  // 網頁終端（1.40：WS /v1/apps/{id}/terminal；骨架為受控 echo）
  const [termLines, setTermLines] = useState<string[]>([]);
  const [termState, setTermState] = useState<'off' | 'connecting' | 'open' | 'closed' | 'error'>('off');
  const [termInput, setTermInput] = useState('');
  const termWsRef = useRef<WebSocket | null>(null);

  // attach（IL：POST /v1/apps/{id}/attach 真實端點；mock backend 回 501）
  const [attachState, setAttachState] = useState<'off' | 'calling'>('off');
  const [attachMsg, setAttachMsg] = useState<string | null>(null);

  // 工作包 V4：:restart／:run-job 真集群操作
  const [restartState, setRestartState] = useState<'off' | 'calling'>('off');
  const [restartMsg, setRestartMsg] = useState<string | null>(null);
  const [jobCmd, setJobCmd] = useState('');
  const [jobState, setJobState] = useState<'off' | 'calling'>('off');
  const [jobMsg, setJobMsg] = useState<string | null>(null);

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
      const msg = e instanceof ApiError ? e.message : '未知錯誤';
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
        setUsageError(e instanceof ApiError ? e.message : '未知錯誤');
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
        setMetricsError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
          setLogError(frame.detail ?? '日誌串流錯誤');
          setLogState('error');
        }
      } catch {
        /* 非 JSON frame：忽略 */
      }
    };
    ws.onerror = () => {
      setLogState('error');
      setLogError('WebSocket 連線失敗（未登入、非本租戶或應用不存在時後端以 4401／4403／4404 拒絕握手）');
    };
    ws.onclose = (ev) => {
      if (logWsRef.current !== ws) return; // 已被主動關閉
      logWsRef.current = null;
      setLogState((prev) => (prev === 'open' ? 'ended' : 'error'));
      if (ev.code === 4401) setLogError('未認證（WS close 4401）：請先登入取得 token');
      else if (ev.code === 4403) setLogError('無權訪問此應用（4403）');
      else if (ev.code === 4404) setLogError('應用不存在（4404）');
    };
  }, [id, closeLogs]);

  // ---------- 網頁終端（WS /v1/apps/{id}/terminal；V4：hello 幀標記真 exec／mock） ----------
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
          // 工作包 V4：hello 幀带 exec 模式標記（kubernetes＝真 exec；mock＝受控回顯）
          const execLabel =
            frame.exec === 'kubernetes'
              ? `真實 k8s exec（pod ${frame.pod ?? '?'}）`
              : `mock echo（真 exec 未接線${frame.error ? `：${frame.error}` : ''}）`;
          setTermLines((prev) => [
            ...prev,
            `# 已連線（${execLabel}；pty ${frame.pty?.cols ?? 80}×${frame.pty?.rows ?? 24}）`,
          ]);
        } else if (frame.type === 'output') {
          setTermLines((prev) => [...prev, ...(frame.data ?? '').split('\n')].slice(-200));
        } else if (frame.type === 'closed') {
          setTermState('closed');
          setTermLines((prev) => [...prev, `# 終端已關閉（${frame.reason ?? ''}）`]);
        } else if (frame.type === 'error') {
          setTermLines((prev) => [...prev, `# 錯誤：${frame.detail ?? '未知'}`]);
        }
      } catch {
        /* 非 JSON frame：忽略 */
      }
    };
    ws.onerror = () =>
      setTermState('error');
    ws.onclose = (ev) => {
      if (termWsRef.current !== ws) return;
      termWsRef.current = null;
      setTermState((prev) => (prev === 'open' ? 'closed' : 'error'));
      if (ev.code === 4401) setTermLines((prev) => [...prev, '# 未認證（4401）：請先登入']);
      else if (ev.code === 4403) setTermLines((prev) => [...prev, '# 無權訪問此應用（4403）']);
      else if (ev.code === 4404) setTermLines((prev) => [...prev, '# 應用不存在（4404）']);
    };
  }, [id, closeTerminal]);

  function sendTerminal() {
    const ws = termWsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN || !termInput.trim()) return;
    ws.send(JSON.stringify({ type: 'stdin', data: termInput }));
    setTermLines((prev) => [...prev, `$ ${termInput}`]);
    setTermInput('');
  }

  // ---------- 日誌 REST 快照（IL：GET /v1/apps/{id}/logs?tail=） ----------
  async function fetchSnapshot() {
    setSnapshotState('loading');
    setSnapshotMsg(null);
    try {
      const snap = await fetchAppLogs(id, { tail: 100 });
      setLogLines(
        snap.lines.map((l) => ({ ts: l.timestamp, stream: l.stream, line: l.line })).slice(-500),
      );
      setSnapshotMsg(`✓ 快照完成：${snap.count} 行（GET /v1/apps/{id}/logs?tail=100）`);
    } catch (e) {
      setSnapshotMsg(
        e instanceof ApiError
          ? e.status === 502
            ? `kubectl 日誌讀取失敗（HTTP 502）：${e.detail}`
            : `快照失敗：${e.message}`
          : '未知錯誤',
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
      const res = await attachApp(id);
      setAttachMsg(`✓ attach 成功（attached=${res.attached}；POST /v1/apps/{id}/attach）`);
    } catch (e) {
      if (e instanceof ApiError) {
        if (e.status === 501) {
          setAttachMsg(`後端已受理並寫入 audit（app.attach），但 mock backend 的 attach 未接真 exec（HTTP 501）；真互動請用上方網頁終端：${e.detail}`);
        } else if (e.status === 400) {
          setAttachMsg(`attach 僅限 interactive 模式應用（HTTP 400）：${e.detail}`);
        } else if (e.status === 401 || e.status === 403 || e.status === 404) {
          setAttachMsg(`無法 attach（HTTP ${e.status}）：${e.detail}`);
        } else {
          setAttachMsg(`attach 失敗（HTTP ${e.status}）：${e.detail}`);
        }
      } else {
        setAttachMsg('未知錯誤');
      }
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
      const c = res.cluster;
      const clusterInfo = c
        ? `；真集群：${c.method}${c.deployment ? `（deployment ${c.deployment}）` : ''}，pod UID ${
            c.pods_before.map((p) => p.uid.slice(0, 8)).join('、') || '—'
          } → ${c.pods_after.map((p) => p.uid.slice(0, 8)).join('、') || '—'}（UID 換新＝真重建）`
        : '（mock backend：僅計數，未動集群）';
      setRestartMsg(
        `✓ 重啟完成（累計 ${res.restart_count} 次；best-effort Argo sync ${res.synced ? '成功' : '未做'}）${clusterInfo}`,
      );
    } catch (e) {
      setRestartMsg(
        e instanceof ApiError ? `重啟失敗（HTTP ${e.status}）：${e.detail ?? e.message}` : '未知錯誤',
      );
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
      // 後端 RunJobRequest.command 为 argv list；輸入視為 shell 指令，以 /bin/sh -c 包裝
      const res = await runJob(id, cmd ? { command: ['/bin/sh', '-c', cmd] } : {});
      const k8s = res.detail?.k8s as { job?: string; namespace?: string } | undefined;
      const result = res.detail?.result as
        | { phase?: string; message?: string; timeout?: boolean }
        | undefined;
      const k8sInfo = k8s?.job ? `（K8s Job ${k8s.job} @ ${k8s.namespace}）` : '（mock backend：僅 queued）';
      const resultInfo = result?.phase
        ? `；phase=${result.phase}${result.message ? `（${result.message}）` : ''}${
            result.timeout ? '；集群仍在跑（輪詢逾時，稍後查 job 狀態）' : ''
          }`
        : '';
      setJobMsg(`✓ Job 記錄 ${res.id}：${res.status}${k8sInfo}${resultInfo}`);
    } catch (e) {
      setJobMsg(
        e instanceof ApiError ? `Job 失敗（HTTP ${e.status}）：${e.detail ?? e.message}` : '未知錯誤',
      );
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
      setActionError(e instanceof ApiError ? e.message : '未知錯誤');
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
      setActionOk('✓ 已套用（PATCH /v1/apps/{id}）；狀態更新中');
      setPreview(null);
      await load();
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : '未知錯誤');
    } finally {
      setApplying(false);
    }
  }

  // ---------- 連接埠（階段 A）：PATCH run_options.ports，後端驗證後同步 Argo CD ----------
  const [portDraft, setPortDraft] = useState<PortSpec[] | null>(null);
  const [portSaving, setPortSaving] = useState(false);
  const [portMsg, setPortMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const savedPorts: PortSpec[] = (apiApp?.run_options.ports ?? []).map(toSpec);
  const editingPorts = portDraft ?? savedPorts;
  const portError = validatePorts(editingPorts);

  async function savePorts() {
    if (!apiApp || portError) return;
    setPortSaving(true);
    setPortMsg(null);
    try {
      await updateApp(id, { run_options: { ...apiApp.run_options, ports: editingPorts } as never });
      setPortMsg({ ok: true, text: '✓ 已儲存；Argo CD 同步中，應用會滾動重啟（約數十秒）' });
      setPortDraft(null);
      await load();
    } catch (e) {
      setPortMsg({ ok: false, text: e instanceof ApiError ? e.message : '未知錯誤' });
    } finally {
      setPortSaving(false);
    }
  }

  async function handleDelete() {
    if (!window.confirm('確定刪除這個應用？此操作無法復原。')) return;
    setActionError(null);
    try {
      await deleteApp(id);
      router.push('/apps');
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : '未知錯誤');
    }
  }

  if (source === 'loading') {
    return (
      <AppShell>
        <p style={{ color: 'var(--muted)' }}>載入中…</p>
      </AppShell>
    );
  }

  if (source === 'notfound') {
    return (
      <AppShell>
        <h1>找不到應用</h1>
        {apiError && <p style={{ color: 'var(--ink)', fontSize: 13 }}>（{apiError}）</p>}
        <Link href="/apps">回我的應用</Link>
      </AppShell>
    );
  }

  if (source === 'unauthorized' || source === 'error') {
    return (
      <AppShell>
        <h1>無法載入應用詳情</h1>
        {source === 'unauthorized' ? (
          <p className="notice">
            尚未登入或登入已過期（{apiError}）。<Link href="/login">前往登入</Link>後即可查看此應用的即時狀態、日誌與用量。
          </p>
        ) : (
          <p className="notice notice--err">後端 API 無法使用（{apiError}）。稍後重新整理。</p>
        )}
        <Link href="/apps">回我的應用</Link>
      </AppShell>
    );
  }

  const isApi = source === 'api';
  const rawStatus = isApi && apiApp ? apiApp.status : null;
  const mappedStatus = rawStatus ? STATUS_MAP[rawStatus] : undefined;
  const displayName = isApi && apiApp ? apiApp.name : id;
  const displayImage = isApi && apiApp ? apiApp.image : '—';
  const displayUrl = isApi && apiApp
    ? apiApp.subdomain
      ? `https://${apiApp.subdomain}`
      : '—（不對外）'
    : '—';
  const displayReplicas = isApi && apiApp ? apiApp.replicas : 0;
  const hourly = 0.017 * displayReplicas;

  const quotaOk = preview?.quota_checks.every((q: QuotaCheck) => q.ok) ?? false;

  return (
    <AppShell>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <h1>
          {displayName}　
          {mappedStatus ? (
            <StatusBadge status={mappedStatus} />
          ) : rawStatus ? (
            <span>{rawStatus}</span>
          ) : null}
        </h1>
        <span style={{ color: 'var(--muted)' }}>{displayUrl}</span>
      </div>
      <p style={{ color: 'var(--muted)' }}>{displayImage}</p>

      <nav style={{ display: 'flex', gap: 16, borderBottom: '1px solid var(--rule)', marginBottom: 16 }}>
        {[
          { key: 'overview', label: '概覽' },
          { key: 'scaling', label: '擴縮與資源' },
          { key: 'ports', label: '連接埠' },
          // WORKPKG-BK4（2026-12-17）：用量曲線分頁（GET /v1/apps/{id}/metrics）。
          { key: 'metrics', label: '用量曲線' },
          { key: 'logs', label: '日誌 / 終端 / attach' },
          { key: 'settings', label: '設定 / 事件' },
        ].map((t) => (
          <Link
            key={t.key}
            href={`/apps/${id}?tab=${t.key}`}
            style={{ fontWeight: tab === t.key ? 700 : 400, color: tab === t.key ? 'var(--link)' : undefined }}
          >
            {t.label}
          </Link>
        ))}
      </nav>

      {tab === 'overview' && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2>概覽</h2>
          <dl style={{ display: 'grid', gridTemplateColumns: '140px 1fr', rowGap: 6 }}>
            <dt>方案／資源</dt>
            <dd>
              {isApi && apiApp
                ? `${apiApp.cpu_millicores / 1000} vCPU / ${apiApp.memory_mb} MiB 每副本`
                : '— / — 每副本'}
            </dd>
            <dt>副本</dt><dd>{displayReplicas}</dd>
            <dt>可用區分佈</dt><dd>—（後端 AppOut 尚無此欄位）</dd>
            <dt>執行模式</dt><dd>{isApi && apiApp ? apiApp.mode : '—'}</dd>
            <dt>對外方式</dt><dd>{isApi && apiApp ? (apiApp.run_options.ports.length ? apiApp.run_options.ports.map((p) => { const q = toSpec(p); return `${q.container_port}/${q.protocol}（${EXPOSE_LABEL[q.expose]}）`; }).join('、') : '不對外') : '—'}</dd>
            <dt>卷</dt><dd>{isApi && apiApp ? (apiApp.run_options.volumes.length ? apiApp.run_options.volumes.join('、') : '無') : '—'}</dd>
            <dt>持久化</dt><dd>{isApi && apiApp ? (apiApp.persistent ? '是' : '否') : '—'}</dd>
            <dt>建立時間</dt><dd>{isApi && apiApp ? apiApp.created_at : '—'}</dd>
            <dt>更新時間</dt><dd>{isApi && apiApp ? apiApp.updated_at : '—'}</dd>
            <dt>當月用量</dt>
            <dd>
              {usage ? (
                <>
                  CPU {usage.cpu_core_hours} core-hours　記憶體 {usage.memory_gb_hours} GB-hours　
                  storage {usage.storage_gb_hours} GB-hours　網路 {usage.network_gb} GB　
                  費用 {formatDollars(usage.cost_cents)}
                  <span style={{ color: 'var(--muted)', fontSize: 12 }}>（來源：GET /v1/usage/summary?app_id=）</span>
                </>
              ) : usageError ? (
                <span style={{ color: 'var(--muted)' }}>—（用量 API 無法取得：{usageError}）</span>
              ) : (
                '—（載入中或尚無計量紀錄）'
              )}
            </dd>
          </dl>
          <div style={{ display: 'flex', gap: 12, marginTop: 16, flexWrap: 'wrap' }}>
            <button onClick={handleDelete} style={{ color: 'var(--ink)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: '6px 12px', background: 'var(--paper)', cursor: 'pointer' }}>
              刪除應用
            </button>
            <Link href={'/report?app=' + id} style={{ color: 'var(--ink)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: '6px 12px', background: 'var(--mist)', textDecoration: 'none' }}>
              檢舉濫用
            </Link>
            <button
              onClick={handleRestart}
              disabled={restartState === 'calling'}
              title="POST /v1/apps/{id}:restart — 工作包 V4：真集群重啟（kubectl rollout restart；無 Deployment 時刪 pod 等重建），驗證 pod UID 換新"
              style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: '6px 12px', background: 'var(--paper)', cursor: restartState === 'calling' ? 'wait' : 'pointer' }}
            >
              {restartState === 'calling' ? '重啟中…（等待 pod 重建）' : '重啟'}
            </button>
          </div>
          <p style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap', alignItems: 'center' }}>
            <input
              value={jobCmd}
              onChange={(e) => setJobCmd(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && jobState !== 'calling' && handleRunJob()}
              placeholder="Job 指令（可空；以 /bin/sh -c 包裝，例如 echo hwyuan-v4-ok）"
              disabled={jobState === 'calling'}
              style={{ flex: 1, minWidth: 260, maxWidth: 480, padding: 6, fontFamily: 'var(--mono)' }}
            />
            <button
              onClick={handleRunJob}
              disabled={jobState === 'calling'}
              title="POST /v1/apps/{id}:run-job — 工作包 V4：真建 K8s Job（batch/v1）並同步輪詢狀態至終態或逾時（預設 90s）"
              style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: '6px 12px', background: 'var(--paper)', cursor: jobState === 'calling' ? 'wait' : 'pointer' }}
            >
              {jobState === 'calling' ? 'Job 執行中…' : '執行 job'}
            </button>
          </p>
          {(restartMsg || jobMsg) && (
            <p style={{ color: 'var(--ink)', fontSize: 13, marginTop: 8, whiteSpace: 'pre-wrap' }}>
              {restartMsg}
              {restartMsg && jobMsg ? '\n' : ''}
              {jobMsg}
            </p>
          )}
          <p style={{ color: 'var(--muted)', fontSize: 13, marginTop: 12 }}>
            用量曲線：WORKPKG-BK4 已接 GET /v1/apps/&#123;id&#125;/metrics?days=（計費週期聚合序列，見「用量曲線」分頁）；
            後端仍無即時叢集指標端點——日誌／終端／attach 已接 WS 端點，請見「日誌 / 終端 / attach」分頁。
          </p>
        </section>
      )}

      {tab === 'ports' && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2>連接埠</h2>
          <p style={{ color: 'var(--muted)' }}>
            儲存後會滾動重啟應用。HTTP 對外埠最多 1 個（經 {displayUrl}）；對外 TCP/UDP 受方案上限限制。
          </p>
          <PortEditor value={editingPorts} onChange={setPortDraft} disabled={!isApi || portSaving} />
          {portError && <p role="alert" style={{ color: 'var(--danger, #b00020)' }}>{portError}</p>}
          {portMsg && <p role="status" style={{ color: portMsg.ok ? 'inherit' : 'var(--danger, #b00020)' }}>{portMsg.text}</p>}
          <div style={{ marginTop: 12, display: 'flex', gap: 8 }}>
            <button type="button" disabled={!portDraft || !!portError || portSaving} onClick={savePorts}>
              {portSaving ? '儲存中…' : '儲存連接埠'}
            </button>
            <button type="button" disabled={!portDraft || portSaving} onClick={() => { setPortDraft(null); setPortMsg(null); }}>
              還原
            </button>
          </div>
        </section>
      )}

      {tab === 'scaling' && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2>擴縮與資源（畫面 2-B）</h2>
          <p>
            手動副本數：
            <input type="number" min={1} max={20} value={replicas} onChange={(e) => setReplicas(Number(e.target.value) || 1)} style={{ width: 60 }} />
            　每副本資源：
            <input type="number" min={50} max={32000} step={50} value={cpuMillicores} onChange={(e) => setCpuMillicores(Number(e.target.value) || 50)} style={{ width: 80 }} />{' '}
            millicores　
            <input type="number" min={64} max={131072} value={memMb} onChange={(e) => setMemMb(Number(e.target.value) || 64)} style={{ width: 80 }} />{' '}
            MiB
          </p>
          <AutoScalingPanel runOptions={apiApp?.run_options} onSave={saveAutoScaling} />
          <CostPreview currentHourly={hourly} maxHourly={hourly * 3} replicas={displayReplicas} maxReplicas={6} />
          <p style={{ display: 'flex', gap: 12, marginTop: 12 }}>
            <button onClick={runPreview} disabled={previewing}>
              {previewing ? '預覽中…' : '預覽變更（費用＋配額）'}
            </button>
            <button
              onClick={applyChange}
              disabled={applying || !preview || !quotaOk || !!preview.rejected_reason}
              title={!preview ? '請先「預覽變更」確認費用與配額（任務 1.43a）' : !quotaOk || preview.rejected_reason ? '配額檢查未通過，無法套用' : undefined}
            >
              {applying ? '套用中…' : '套用變更'}
            </button>
          </p>
          {actionError && (
            <p style={{ color: 'var(--ink)', fontSize: 13, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 10 }}>
              {actionError}
            </p>
          )}
          {actionOk && <p style={{ color: 'var(--ok)', fontSize: 13 }}>{actionOk}</p>}
          {preview && (
            <div style={{ marginTop: 12, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12 }}>
              <p>
                費用變化（月度）：目前 {formatDollars(preview.cost.current_cents)} → 提議 {formatDollars(preview.cost.proposed_cents)}（<strong style={{ color: preview.cost.delta_cents > 0 ? 'var(--ink)' : 'var(--ok)' }}>{preview.cost.delta_cents >= 0 ? '+' : ''}{formatDollars(preview.cost.delta_cents)}</strong>）
              </p>
              <table style={{ borderCollapse: 'collapse', width: '100%' }}>
                <thead>
                  <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)' }}>
                    <th style={{ padding: 4 }}>資源</th><th style={{ padding: 4 }}>目前總量</th><th style={{ padding: 4 }}>提議總量</th><th style={{ padding: 4 }}>配額</th><th style={{ padding: 4 }}>結果</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.quota_checks.map((q) => (
                    <tr key={q.resource} style={{ borderBottom: '1px solid var(--mist)' }}>
                      <td style={{ padding: 4 }}>{q.resource}</td>
                      <td style={{ padding: 4 }}>{q.current_total}</td>
                      <td style={{ padding: 4 }}>{q.proposed_total}</td>
                      <td style={{ padding: 4 }}>{q.quota}</td>
                      <td style={{ padding: 4, color: q.ok ? 'var(--ok)' : 'var(--ink)' }}>{q.ok ? 'ok' : `超過 ${q.over_by}`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {preview.rejected_reason && (
                <p style={{ color: 'var(--ink)', fontSize: 13 }}>rejected：{preview.rejected_reason}</p>
              )}
              <p style={{ color: 'var(--muted)', fontSize: 12 }}>來源：POST /v1/apps/{id}:preview</p>
            </div>
          )}
          {planLimits && (
            <div style={{ marginTop: 12, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12 }}>
              <p style={{ margin: 0, fontSize: 13 }}>
                <strong>方案配額（{planLimits.plan_id}）</strong>：
                映像上限 {planLimits.image_max_size_mb ?? '—'} MB、
                卷上限 {planLimits.volume_max_size_gib ?? '—'} GiB、
                請求儲存 {planLimits.requests_storage_gib ?? '—'} GiB
              </p>
              <p style={{ margin: '4px 0 0', color: 'var(--muted)', fontSize: 12 }}>
                來源：GET /v1/quotas/limits；副本／CPU 配額由 :preview 的 quota_checks 回傳。
              </p>
            </div>
          )}
        </section>
      )}

      {/* WORKPKG-BK4（2026-12-17）：用量曲線分頁——GET /v1/apps/{id}/metrics?days=。
          誠實原則：series 為計費週期聚合（usage_records），非即時叢集指標；無資料顯示空狀態，不畫示意線。 */}
      {tab === 'metrics' && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2>用量曲線</h2>
          <p style={{ color: 'var(--muted)', fontSize: 13 }}>
            來源：GET /v1/apps/&#123;id&#125;/metrics?days=（後端聚合 usage_records 之計費週期序列；
            <strong>非即時叢集指標</strong>——與 /usage 儀表板同源數據）。
          </p>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', margin: '12px 0', flexWrap: 'wrap' }}>
            <label style={{ fontSize: 13 }}>
              窗口：
              {' '}
              <select
                value={metricsDays}
                onChange={(e) => setMetricsDays(Number(e.target.value))}
                style={{ padding: 4 }}
                aria-label="用量曲線窗口（天）"
              >
                {[7, 30, 90, 365].map((d) => (
                  <option key={d} value={d}>{d} 天</option>
                ))}
              </select>
            </label>
            {metrics && (
              <span style={{ color: 'var(--muted)', fontSize: 12 }}>
                視窗：{metrics.window_start?.slice(0, 10) ?? '—'} ～ {metrics.window_end?.slice(0, 10) ?? '—'}（{metrics.days} 天）
              </span>
            )}
          </div>

          {metricsLoading && <p style={{ color: 'var(--muted)' }}>載入用量序列…</p>}
          {metricsError && (
            <div className="empty">
              <h3>無法載入用量曲線</h3>
              <p>{metricsError}</p>
              <button type="button" className="btn btn--ghost" onClick={() => setMetricsTick((t) => t + 1)}>重試</button>
            </div>
          )}

          {!metricsLoading && !metricsError && metrics && (
            <>
              {metrics.series.length === 0 ? (
                <div className="empty">
                  <h3>窗口內無用量記錄</h3>
                  <p>此應用在所選窗口（{metrics.days} 天）內沒有計費週期記錄；換更大窗口或確認應用曾執行。</p>
                </div>
              ) : (
                <>
                  <dl style={{ display: 'grid', gridTemplateColumns: '160px 1fr', rowGap: 6, fontSize: 13, marginBottom: 12 }}>
                    <dt>窗口合計費用</dt>
                    <dd>{metrics.totals.cost_cents} cents（{formatDollars(metrics.totals.cost_cents)}）</dd>
                    <dt>CPU 時數</dt><dd>{metrics.totals.cpu_core_hours} core-hours</dd>
                    <dt>記憶體時數</dt><dd>{metrics.totals.memory_gb_hours} GB-hours</dd>
                    <dt>儲存時數</dt><dd>{metrics.totals.storage_gb_hours} GB-hours</dd>
                    <dt>流量</dt><dd>{metrics.totals.network_gb} GB</dd>
                    <dt>当前配置</dt>
                    <dd>
                      副本 {metrics.allocation.replicas ?? '—'}、
                      CPU {metrics.allocation.cpu_millicores != null ? `${metrics.allocation.cpu_millicores} millicores` : '—'}、
                      記憶體 {metrics.allocation.memory_mb != null ? `${metrics.allocation.memory_mb} MB` : '—'}、
                      模式 {metrics.allocation.mode ?? '—'}
                    </dd>
                  </dl>
                  <UsageCurve
                    points={metrics.series.map((p) => ({
                      label: p.period_start?.slice(5, 10) ?? '—',
                      value: p.cost_cents,
                    }))}
                    valueFormat={(v) => `${v} cents`}
                    emptyText="窗口內無用量記錄"
                  />
                  <p style={{ color: 'var(--muted)', fontSize: 12, marginTop: 8 }}>
                    曲線為各計費週期的費用（cents）；hover 資料點可看週期起始日與數值。
                  </p>
                </>
              )}
            </>
          )}
        </section>
      )}

      {tab === 'logs' && (
        <>
          <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 16 }}>
            <h2>
              日誌串流
              <span style={{ fontSize: 13, fontWeight: 400, marginLeft: 12, color: logState === 'open' ? 'var(--ok)' : logState === 'error' ? 'var(--ink)' : 'var(--muted)' }}>
                {logState === 'open' ? '● 串流中' : logState === 'connecting' ? '○ 連線中…' : logState === 'ended' ? '● 串流結束' : logState === 'error' ? '● 連線錯誤' : '○ 未連線'}
              </span>
            </h2>
            <p style={{ color: 'var(--muted)', fontSize: 13 }}>
              來源：WS /v1/apps/{id}/logs（任務 1.40；tail=100、follow=true；HD 已修 WS 認證）。
              瀏覽器 WebSocket 無法附加 Authorization header，故 lib/api.ts 的 wsUrl() 會自動把 id token
              以 ?token=*** 附加（後端 _bearer_from_websocket 同時支援 header 與 query，header 優先）；
              未登入時後端以 close 4401 拒絕。另有 REST 快照端點 GET /v1/apps/{id}/logs（tail／since／container）。
            </p>
            <p style={{ display: 'flex', gap: 8 }}>
              <button
                onClick={openLogs}
                disabled={logState === 'connecting' || logState === 'open'}
                style={{ background: 'var(--link)', color: 'var(--paper)', border: 'none', borderRadius: 'var(--radius)', padding: '6px 14px', cursor: 'pointer' }}
              >
                {logState === 'open' ? '串流中…' : '連接日誌串流'}
              </button>
              <button
                onClick={() => {
                  closeLogs();
                  setLogState('off');
                }}
                disabled={logState === 'off'}
              >
                中斷
              </button>
              <button
                onClick={fetchSnapshot}
                disabled={snapshotState === 'loading'}
                title="GET /v1/apps/{id}/logs?tail=100 — 一次抓取最近日誌（REST 快照；k8s 讀取失敗時後端回 502）"
              >
                {snapshotState === 'loading' ? '抓取中…' : '抓取日誌快照（REST）'}
              </button>
              <button onClick={() => setLogLines([])} disabled={logLines.length === 0}>
                清空
              </button>
            </p>
            {snapshotMsg && (
              <p style={{ color: snapshotMsg.startsWith('✓') ? 'var(--ok)' : 'var(--ink)', fontSize: 13 }}>
                {snapshotMsg}
              </p>
            )}
            {logError && (
              <p style={{ color: 'var(--ink)', fontSize: 13, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 10 }}>
                {logError}
              </p>
            )}
            <pre style={{ background: 'var(--ink)', color: 'var(--rule)', borderRadius: 'var(--radius)', padding: 12, maxHeight: 320, overflow: 'auto', fontSize: 12 }}>
              {logLines.length === 0
                ? '（尚未連接；按下「連接日誌串流」後即時顯示）'
                : logLines.map((l, i) => `[${l.ts}] (${l.stream}) ${l.line}`).join('\n')}
            </pre>
          </section>

          <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
            <h2>
              網頁終端／attach
              <span style={{ fontSize: 13, fontWeight: 400, marginLeft: 12, color: termState === 'open' ? 'var(--ok)' : termState === 'error' ? 'var(--ink)' : 'var(--muted)' }}>
                {termState === 'open' ? '● 已連線' : termState === 'connecting' ? '○ 連線中…' : termState === 'closed' ? '● 已關閉' : termState === 'error' ? '● 連線錯誤' : '○ 未連線'}
              </span>
            </h2>
            <p style={{ color: 'var(--muted)', fontSize: 13 }}>
              來源：WS /v1/apps/{id}/terminal（任務 1.40；HD 已修 WS 認證：Authorization header 或 ?token=***
              工作包 V4：後端 K8S_EXEC_BACKEND=kubernetes 時 hello 幀標記 exec=kubernetes，輸入幀直送 pod
              stdin、輸出經背景泵回 WS；真 exec 開啟失敗時 hello 带 error 原因並降级 mock echo。
              每次 attach 會寫入 audit_logs（app.terminal.attach）。
              另有 REST 端點 POST /v1/apps/{id}/attach（僅 interactive 模式，回 400 於其他模式；
              mock backend 回 501，前端如實顯示後端 detail）。
            </p>
            <p style={{ display: 'flex', gap: 8 }}>
              <button
                onClick={openTerminal}
                disabled={termState === 'connecting' || termState === 'open'}
                style={{ background: 'var(--link)', color: 'var(--paper)', border: 'none', borderRadius: 'var(--radius)', padding: '6px 14px', cursor: 'pointer' }}
              >
                {termState === 'open' ? '終端中…' : '開啟終端'}
              </button>
              <button onClick={closeTerminal} disabled={termState === 'off'}>
                關閉終端
              </button>
              <button
                onClick={handleAttach}
                disabled={attachState === 'calling'}
                title="POST /v1/apps/{id}/attach — interactive 模式 attach 入口；後端完整授權並寫入 audit（app.attach）"
                style={{ background: 'var(--link)', color: 'var(--paper)', border: 'none', borderRadius: 'var(--radius)', padding: '6px 14px', cursor: 'pointer' }}
              >
                {attachState === 'calling' ? 'attach 中…' : 'attach（REST）'}
              </button>
            </p>
            {attachMsg && (
              <p style={{ color: attachMsg.startsWith('✓') ? 'var(--ok)' : 'var(--ink)', fontSize: 13 }}>
                {attachMsg}
              </p>
            )}
            <pre style={{ background: 'var(--ink)', color: 'var(--rule)', borderRadius: 'var(--radius)', padding: 12, minHeight: 120, maxHeight: 260, overflow: 'auto', fontSize: 12, whiteSpace: 'pre-wrap' }}>
              {termLines.length === 0 ? '（尚未開啟終端）' : termLines.join('\n')}
            </pre>
            <p style={{ display: 'flex', gap: 8 }}>
              <input
                value={termInput}
                onChange={(e) => setTermInput(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && sendTerminal()}
                placeholder={termState === 'open' ? '輸入指令（Enter 送出；hello 幀 exec=kubernetes 時直送 pod stdin）' : '先開啟終端'}
                disabled={termState !== 'open'}
                style={{ flex: 1, maxWidth: 480, padding: 6, fontFamily: 'var(--mono)' }}
              />
              <button onClick={sendTerminal} disabled={termState !== 'open' || !termInput.trim()}>
                送出
              </button>
            </p>
          </section>
        </>
      )}

      {tab === 'settings' && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2>
            事件串流（SSE）
            <span style={{ fontSize: 13, fontWeight: 400, marginLeft: 12, color: sseState === 'open' ? 'var(--ok)' : sseState === 'error' ? 'var(--ink)' : 'var(--muted)' }}>
              {sseState === 'open' ? '● 已連線' : sseState === 'connecting' ? '○ 連線中…' : sseState === 'error' ? '● 連線錯誤（自動重連中）' : '○ 已關閉'}
            </span>
          </h2>
          <p style={{ color: 'var(--muted)', fontSize: 13 }}>
            來源：GET /v1/events/stream（租戶自有事件；後端已去除節點名稱等敏感欄位，heartbeat 每 20 秒）。
          </p>
          {events.length === 0 ? (
            <p style={{ color: 'var(--muted)' }}>尚無事件。部署／擴縮／刪除等動作發生後會即時顯示。</p>
          ) : (
            <table style={{ borderCollapse: 'collapse', width: '100%' }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)' }}>
                  <th style={{ padding: 4 }}>時間</th><th style={{ padding: 4 }}>類型</th><th style={{ padding: 4 }}>内容</th>
                </tr>
              </thead>
              <tbody>
                {events.map((ev) => (
                  <tr key={ev.id} style={{ borderBottom: '1px solid var(--mist)', fontSize: 13 }}>
                    <td style={{ padding: 4, whiteSpace: 'nowrap' }}>{ev.time}</td>
                    <td style={{ padding: 4 }}>{ev.type}</td>
                    <td style={{ padding: 4, color: 'var(--muted)' }}>{ev.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}
    </AppShell>
  );
}