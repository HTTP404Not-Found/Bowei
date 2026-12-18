/**
 * Backend API fetch wrapper.
 *
 * Base URL 由環境變數 NEXT_PUBLIC_API_BASE 控制：
 *   - 未設定（預設空字串）→ 使用相對路徑（同源 reverse proxy）
 *   - 例：NEXT_PUBLIC_API_BASE=https://api.hwyuan.uk → 絕對位址
 *
 * 後端路徑依據 backend/app/routers/*.py：
 *   /health、/v1/apps、/v1/tenants、/v1/billing …
 * 除 /health 外多半需要 Cognito JWT（Authorization: Bearer …），
 * 登入流程完成前呼叫回傳 401，呼叫端應自行 fallback。
 */

import { getStoredToken } from './auth';
// WORKPKG-PA3：連接埠型別（PortSpec／RunOptionPort）定義於 lib/port-policy.ts，此處轉出共用。
import type { RunOptionPort } from './port-policy';
export type { RunOptionPort };

export const API_BASE: string = process.env.NEXT_PUBLIC_API_BASE ?? '';

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
    public path: string,
    /** WORKPKG-PA3：FastAPI 422 的欄位級錯誤（detail 為 [{loc, msg, type}] 時解析），
     *  供「連接埠」儲存失敗時顯示欄位訊息。 */
    public fields?: { loc: (string | number)[]; msg: string }[],
  ) {
    super(`API ${path} 失敗（HTTP ${status}）：${detail}`);
    this.name = 'ApiError';
  }
}

/** 後端 models.AppStatus（backend/app/models.py），與前端 AppStatus 枚舉不同。 */
export type BackendAppStatus = 'creating' | 'running' | 'stopped' | 'error' | 'deleting';

/** 對應 backend/app/schemas.py AppOut。 */
export interface ApiApp {
  id: string;
  tenant_id: string;
  name: string;
  image: string;
  os: 'linux' | 'windows';
  mode: 'service' | 'job' | 'interactive';
  status: BackendAppStatus;
  run_options: {
    /** WORKPKG-PA3：元素可能是舊 int（向下相容）或新 PortSpec dict（PA1 後端上線後）。 */
    ports: RunOptionPort[];
    env: Record<string, string>;
    volumes: string[];
    command: string[] | null;
    /** 後端 :preview 會讀 run_options.autoscaling.enabled（HPA 開啟時拒絕手動副本數）。
     *  PATCH /v1/apps/{id} 已接受 autoscaling 欄位（任務 1.53，存入 run_options）。 */
    autoscaling?: { enabled?: boolean; min_replicas?: number; max_replicas?: number; target_utilization?: number };
    /** 自動搬移（rebalance）偏好；PATCH /v1/apps/{id} 已接受 rebalance: bool（任務 1.53）。 */
    rebalance?: boolean | { allowed?: boolean };
    [key: string]: unknown;
  };
  replicas: number;
  cpu_millicores: number;
  memory_mb: number;
  persistent: boolean;
  subdomain: string | null;
  created_at: string;
  updated_at: string;
}

export interface HealthOut {
  status: string;
  [key: string]: unknown;
}

/** WORKPKG-BE1：request() 逾時（毫秒）。fetch 無內建逾時——後端重啟／
 *  網路停滯時 promise 永不 settle，頁面會永遠停在「載入中…」。
 *  15s 逾時後抛 ApiError(status=0)，呼叫端據此進入 error 態。 */
export const REQUEST_TIMEOUT_MS = 15_000;

async function request<T>(
  path: string,
  init?: RequestInit,
  /** WORKPKG-PN1：单次调用逾时上限（清理端点在大规模集群可能超过默认 15s）。 */
  timeoutMs: number = REQUEST_TIMEOUT_MS,
): Promise<T> {
  const url = `${API_BASE}${path}`;
  // WORKPKG-BE1：AbortController 逾時；呼叫端自帶 signal 時兩者取其一先触发
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let res: Response;
  try {
    res = await fetch(url, {
      headers: { Accept: 'application/json', ...(init?.headers ?? {}) },
      ...init,
      signal: controller.signal,
    });
  } catch (e) {
    // 網路層失敗（連不上、CORS、DNS、逾時等）
    const aborted = controller.signal.aborted || (e instanceof Error && e.name === 'AbortError');
    throw new ApiError(
      0,
      aborted
        ? `請求逾時（超過 ${Math.round(REQUEST_TIMEOUT_MS / 1000)} 秒），請稍後重試`
        : e instanceof Error ? e.message : '網路錯誤',
      path,
    );
  } finally {
    clearTimeout(timer);
  }
  if (!res.ok) {
    let detail = res.statusText;
    let fields: { loc: (string | number)[]; msg: string }[] | undefined;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') detail = body.detail;
      else if (Array.isArray(body?.detail) && body.detail.every((d: unknown) => d && typeof d === 'object' && Array.isArray((d as { loc?: unknown }).loc) && typeof (d as { msg?: unknown }).msg === 'string')) {
        // WORKPKG-PA3：FastAPI 驗證錯誤（422）→ 保留欄位級訊息。
        const mapped = (body.detail as { loc: (string | number)[]; msg: string }[]).map((d) => ({ loc: d.loc, msg: d.msg }));
        fields = mapped;
        detail = mapped.map((f) => `${f.loc.join('.')}: ${f.msg}`).join('；');
      } else if (body?.detail) detail = JSON.stringify(body.detail);
    } catch {
      /* 非 JSON 回應體，沿用 statusText */
    }
    throw new ApiError(res.status, detail, path, fields);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** 讀取登入 token（WORKPKG-RO：改用 sessionStorage('hwyuan_id_token')，
 *  見 lib/auth.ts getStoredToken——含舊 localStorage 副本的一次性搬移）。
 *  登入流程寫入後，所有 API 呼叫即自動帶上 Authorization。 */
export function getAuthToken(): string | undefined {
  return getStoredToken();
}

/** 組出含（可選）Bearer token 的請求 headers。 */
function authHeaders(token?: string): Record<string, string> | undefined {
  const t = token ?? getAuthToken();
  return t ? { Authorization: `Bearer ${t}` } : undefined;
}

/** GET /health（不需鉴权） */
export function fetchHealth(): Promise<HealthOut> {
  return request<HealthOut>('/health');
}

/**
 * 組出 WebSocket 位址（backend/app/routers/streams.py 的
 * WS /v1/apps/{id}/logs、/terminal 用）。
 *
 * API_BASE 為空字串（同源 reverse proxy）時以目前頁面 origin 推導；
 * 絕對位址時把 http(s):// 換成 ws(s)://。
 *
 * 瀏覽器 WebSocket 無法自訂 Authorization 標頭，因此本函式自動把
 * sessionStorage('hwyuan_id_token') 的 token 以 `?token=<JWT>` 附加到
 * query（後端 `_bearer_from_websocket` 支援 header 或 query token）。
 * 未登入（無 token）時原樣回傳，由後端拒絕握手（4401／403）。
 * 注意：?token=*** 仍出現在 WS 握手 URL（可能落入存取 log）——WORKPKG-RO
 * 残留風險，見 docs/WORKPKG-RO.md；根除需後端改支援 Sec-WebSocket-Protocol
 * 或短效一次性 ticket，不在本包範圍。
 */
export function wsUrl(path: string): string {
  if (typeof window === 'undefined') return path;
  let base: string;
  if (!API_BASE) {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    base = `${proto}//${window.location.host}${path}`;
  } else {
    base = API_BASE.replace(/^http/, 'ws') + path;
  }
  const token = getAuthToken();
  if (!token) return base;
  const sep = base.includes('?') ? '&' : '?';
  return `${base}${sep}token=${encodeURIComponent(token)}`;
}

/** GET /v1/apps — 需要 Bearer token；未帶 token 時後端回 401。 */
export function fetchApps(token?: string): Promise<ApiApp[]> {
  return request<ApiApp[]>('/v1/apps', { headers: authHeaders(token) });
}

// ---------- Billing（backend/app/routers/billing.py） ----------

/** 對應 schemas.BalanceOut。 */
export interface ApiBalance {
  tenant_id: string;
  balance_cents: number;
  low_balance_alert_cents: number;
}

/** 分數格式化：balance_cents → "$128.40"。 */
export function formatDollars(cents: number): string {
  return `$${(cents / 100).toFixed(2)}`;
}

/** GET /v1/billing/balance — 需要 Bearer token；租戶未建立時回 404。 */
export function fetchBalance(token?: string): Promise<ApiBalance> {
  return request<ApiBalance>('/v1/billing/balance', { headers: authHeaders(token) });
}

/** POST /v1/billing/topup — stub（骨架階段直接加餘額）。 */
export function topupBalance(amountCents: number, token?: string): Promise<ApiBalance> {
  return request<ApiBalance>('/v1/billing/topup', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify({ amount_cents: amountCents }),
  });
}

// ---------- Admin（backend/app/routers/admin.py） ----------

/** 對應 schemas.NodeOut（backend/app/schemas.py）。WORKPKG-W3（UA10-B1）：
 *  NodeOut 已含 requests（要求用量）欄位（production 由 cluster 同步聚合
 *  各 pod resources.requests；0＝無資料／尚未同步）。per-node Pod 清單
 *  見 fetchNodePods（UA10-B2）。 */
export interface ApiNode {
  id: string;
  name: string;
  instance_type: string;
  /** active | cordoned | draining | removed（backend models.Node） */
  status: string;
  cpu_capacity_millicores: number;
  memory_capacity_mb: number;
  /** 1.54 DoD 欄位；舊後端可能未回傳，前端以 0 預設。 */
  cpu_used_millicores?: number;
  memory_used_mb?: number;
  pod_count?: number;
  /** WORKPKG-QJ1：pod 計數分流——用戶（租戶 ns ``t-*``）／系統（其余）；
   *  舊後端可能未回傳，以 0 預設。 */
  pod_count_user?: number;
  pod_count_system?: number;
  /** WORKPKG-W3（UA10-B1）pod requests 加總；舊後端可能未回傳，以 0 預設。 */
  cpu_requested_millicores?: number;
  memory_requested_mb?: number;
  /** 支援 KVM（Kata 隔離）＝可跑租戶容器；舊後端未回傳視為 false。 */
  kvm?: boolean;
  zone: string | null;
}

/** GET /v1/admin/nodes — 需要營運者 token；非營運者回 403。
 *  WORKPKG-UA10 註記：production 實測（2026-12-17）回空清單——nodes 表無資料，
 *  cluster→DB 用量同步無寫入者（後端缺口 UA10-B1/B3，見 docs/WORKPKG-UA10.md）。 */
export function fetchAdminNodes(token?: string): Promise<ApiNode[]> {
  return request<ApiNode[]>('/v1/admin/nodes', { headers: authHeaders(token) });
}

/** POST /v1/admin/nodes/{id}:cordon — 標記不可排程（僅 active 節點）。 */
export function cordonNode(nodeId: string, token?: string): Promise<ApiNode> {
  return request<ApiNode>(`/v1/admin/nodes/${encodeURIComponent(nodeId)}:cordon`, {
    method: 'POST',
    headers: authHeaders(token),
  });
}

/** POST /v1/admin/nodes/{id}:uncordon — 恢復排程（僅 cordoned 節點）。 */
export function uncordonNode(nodeId: string, token?: string): Promise<ApiNode> {
  return request<ApiNode>(`/v1/admin/nodes/${encodeURIComponent(nodeId)}:uncordon`, {
    method: 'POST',
    headers: authHeaders(token),
  });
}

/** POST /v1/admin/nodes/{id}:drain — 驱逐 Pod（active／cordoned 節點）。 */
export function drainNode(nodeId: string, token?: string): Promise<ApiNode> {
  return request<ApiNode>(`/v1/admin/nodes/${encodeURIComponent(nodeId)}:drain`, {
    method: 'POST',
    headers: authHeaders(token),
  });
}

/** WORKPKG-W3（UA10-B2）：GET /v1/admin/nodes/{node_id}/pods 的單筆 pod。
 *  即時查集群（kubectl --field-selector=spec.nodeName），不落 DB。
 *  cpu_millicores／memory_mb＝容器 requests 加總（0＝未声明）；
 *  app_id 取 label hwyuan.uk/app-id；tenant_id 由 apps／tenants 表解析，
 *  無租戶属性時 null（平台／系統 pod 如實為 null）。 */
export interface ApiNodePod {
  name: string;
  namespace: string;
  /** Running | Succeeded | Failed | Pending | ...（如實回報） */
  phase: string;
  cpu_millicores: number;
  memory_mb: number;
  app_id: string | null;
  tenant_id: string | null;
  /** 租戶帳號名／應用名（舊後端可能未回傳）。 */
  tenant_name?: string | null;
  app_name?: string | null;
}

/** GET /v1/admin/nodes/{node_id}/pods — 需要營運者 token；非營運者回 403。
 *  節點不存在回 404；集群指令失败回 502（detail 如實顯示）。 */
export function fetchNodePods(nodeId: string, token?: string): Promise<ApiNodePod[]> {
  return request<ApiNodePod[]>(`/v1/admin/nodes/${encodeURIComponent(nodeId)}/pods`, {
    headers: authHeaders(token),
  });
}

/** GET /v1/admin/audit-logs。 */
export interface ApiAuditLog {
  id: string;
  tenant_id: string | null;
  actor: string;
  action: string;
  target: string | null;
  created_at: string | null;
}

export function fetchAuditLogs(limit = 100, token?: string): Promise<ApiAuditLog[]> {
  return request<ApiAuditLog[]>(`/v1/admin/audit-logs?limit=${limit}`, {
    headers: authHeaders(token),
  });
}

/** GET /v1/admin/autoscaling/groups/{asg_name} — 需要營運者 token。
 *  WORKPKG-W3（UA10-B4）：後端已補 list 端點（fetchAsgs）；單組查詢
 *  （本函式）保留給精確查詢用。資料來源為 autoscaling_groups 表。 */
export interface ApiAsg {
  id: string;
  asg_name: string;
  min_size: number;
  max_size: number;
  desired_size: number;
  instance_type: string;
  node_ids: string[];
}

export interface ApiAsgUpdate {
  min_size?: number;
  max_size?: number;
  desired_size?: number;
}

export function fetchAsg(asgName: string, token?: string): Promise<ApiAsg> {
  return request<ApiAsg>(
    `/v1/admin/autoscaling/groups/${encodeURIComponent(asgName)}`,
    { headers: authHeaders(token) },
  );
}

/** WORKPKG-W3（UA10-B4）：GET /v1/admin/autoscaling/groups — 全部 ASG
 *  （按名稱排序）。production 目前 0 筆＝誠實空清單，不以示意值冒充。 */
export function fetchAsgs(token?: string): Promise<ApiAsg[]> {
  return request<ApiAsg[]>('/v1/admin/autoscaling/groups', {
    headers: authHeaders(token),
  });
}

/** PATCH /v1/admin/autoscaling/groups/{asg_name} — 調整 ASG 大小。 */
export function updateAsg(asgName: string, patch: ApiAsgUpdate, token?: string): Promise<ApiAsg> {
  return request<ApiAsg>(
    `/v1/admin/autoscaling/groups/${encodeURIComponent(asgName)}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
      body: JSON.stringify(patch),
    },
  );
}

/** POST /v1/admin/rebalance — 計算 rebalance 方案並寫入稽核日誌。
 *  1.54：action＝plan（預設，僅建議）／execute（實際執行 cordon→drain 搬移，WORKPKG-MF）／pause／resume；
 *  threshold_percent 改動觸發建議的利用率門檻（持久化於後端 rebalance_states）。 */
/** WORKPKG-MF：execute 的單一節點搬移結果（對應後端 NodeMove.to_dict）。 */
export interface ApiRebalanceMove {
  node_name: string;
  utilization_percent: number;
  cordoned: boolean;
  drained: boolean;
  /** pending | cordoned | draining | failed */
  status: string;
  error?: string | null;
}

export interface ApiRebalanceResult {
  action: string;
  candidates: Record<string, unknown>[];
  audit_log_id: string;
  /** 1.54：門檻與暫停狀態一併回報。 */
  threshold_percent?: number | null;
  paused?: boolean;
  /** WORKPKG-MF：execute 的實際搬移結果（plan 時為空 list，向後相容）。 */
  moves?: ApiRebalanceMove[];
  /** WORKPKG-MF：execute 實際搬移的節點名稱清單。 */
  moved_nodes?: string[];
}

export interface ApiRebalanceRequest {
  asg_name?: string;
  reason?: string;
  action?: 'plan' | 'execute' | 'pause' | 'resume';
  threshold_percent?: number;
}

export function rebalance(
  req: ApiRebalanceRequest,
  token?: string,
): Promise<ApiRebalanceResult> {
  return request<ApiRebalanceResult>('/v1/admin/rebalance', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(req),
  });
}

// ---------- WORKPKG-PN1：殭屍／舊 Pod 清理（POST /v1/admin/cleanup） ----------

/** 清理候選項（對應後端 CleanupCandidateOut）。 */
export interface ApiCleanupCandidate {
  ns: string;
  name: string;
  /** failed_pod | succeeded_pod | orphan_pod | stuck_terminating | failed_job */
  reason: string;
  /** 年龄（秒）。 */
  age: number;
  /** pod | job */
  kind?: string;
}

/** 單筆刪除結果（對應後端 CleanupDeletedOut）。 */
export interface ApiCleanupDeleted {
  ns: string;
  name: string;
  reason: string;
  kind?: string;
  /** deleted | failed */
  status: string;
  error?: string | null;
}

export interface ApiCleanupResult {
  dry_run: boolean;
  candidates: ApiCleanupCandidate[];
  /** dry_run=true 時為空 list。 */
  deleted: ApiCleanupDeleted[];
  /** 非致命錯誤（如 jobs 清單無權限、孤兒檢查跳過）。 */
  errors?: string[];
  audit_log_id?: string;
}

/** POST /v1/admin/cleanup — dry_run 預設 true（只列候選）；false 才實刪。
 *  大集群時孤兒檢查可能超過預設 15s 逾時，此調用放宽为 60s。 */
export function runCleanup(
  dryRun: boolean,
  token?: string,
): Promise<ApiCleanupResult> {
  return request<ApiCleanupResult>(
    '/v1/admin/cleanup',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
      body: JSON.stringify({ dry_run: dryRun }),
    },
    60_000,
  );
}

// ---------- Catalog（backend/app/routers/catalog.py，公開） ----------

/** Docker Hub 搜尋結果項（services/dockerhub.py _normalize 後的寬鬆型別）。 */
export interface CatalogHit {
  name?: string;
  repo?: string;
  description?: string;
  stars?: number;
  pulls?: number;
  official?: boolean;
  [key: string]: unknown;
}

export interface CatalogSearchOut {
  query: string;
  cached: boolean;
  results: CatalogHit[];
}

/** 精選範本（backend/data/templates.yaml）。 */
export interface CatalogTemplate {
  id: string;
  name?: string;
  image?: string;
  category?: string;
  description?: string;
  plan?: string;
  persistent?: boolean;
  ports?: { port: number; protocol?: string }[];
  /** WORKPKG-BQ1: image config ExposedPorts 的真 ports（權威來源，後端動態解析＋快取）。 */
  resolved_ports?: { port: number; protocol?: string }[];
  /** 'image_config'＝實查成功；'template_fallback'＝解析失敗，沿用範本建議埠（fallback）。 */
  ports_source?: 'image_config' | 'template_fallback';
  /** 解析失敗的明確原因（ports_source=template_fallback 時；不默默用預設埠）。 */
  ports_error?: string | null;
  /** 通用規則預選的主埠（HTTP 候選優先、不取 SSH；null＝只有 SSH 埠或無埠）。 */
  primary_port?: number | null;
  env?: { key: string; description?: string; default?: string; required?: boolean }[];
  volume?: { path?: string; description?: string };
  [key: string]: unknown;
}

export interface CatalogTemplatesOut {
  count: number;
  templates: CatalogTemplate[];
}

/** GET /v1/catalog/search?q=&limit= — Docker Hub 鏡像倉庫搜尋（公開）。 */
export function searchCatalog(q: string, limit = 10, token?: string): Promise<CatalogSearchOut> {
  const qs = new URLSearchParams({ q, limit: String(limit) });
  return request<CatalogSearchOut>(`/v1/catalog/search?${qs}`, { headers: authHeaders(token) });
}

/** GET /v1/catalog/templates — 精選範本清單（可過濾，公開）。 */
export function fetchCatalogTemplates(
  opts: { q?: string; category?: string; plan?: string } = {},
  token?: string,
): Promise<CatalogTemplatesOut> {
  const qs = new URLSearchParams();
  if (opts.q) qs.set('q', opts.q);
  if (opts.category) qs.set('category', opts.category);
  if (opts.plan) qs.set('plan', opts.plan);
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return request<CatalogTemplatesOut>(`/v1/catalog/templates${suffix}`, {
    headers: authHeaders(token),
  });
}

/** GET /v1/catalog/templates/{id} — 單一模板；找不到回 404。 */
export function fetchCatalogTemplate(templateId: string, token?: string): Promise<CatalogTemplate> {
  return request<CatalogTemplate>(
    `/v1/catalog/templates/${encodeURIComponent(templateId)}`,
    { headers: authHeaders(token) },
  );
}

// ---------- Registries（backend/app/routers/registries.py，私有憑證） ----------

/** WORKPKG-BF1：GET /api/image-resolve 的回應（frontend 自有 route handler，
 *  伺服端代理 Docker Hub tags API／ghcr.io manifest API——瀏覽器直連會被 CORS 擋）。 */
export interface ImageResolveOut {
  registry: string;
  repo: string;
  tag: string;
  digest?: string | null;
  size_bytes?: number | null;
  last_pushed?: string | null;
  architectures?: { architecture: string; digest?: string; size?: number }[];
  source: string;
}

/** GET /api/image-resolve?image=<raw> — 解析映像位址（URL／owner/repo:tag／@digest）。
 *  失敗時後端回 4xx/5xx，detail 含原因（ApiError 會顯示）。 */
export function resolveImageRef(image: string, token?: string): Promise<ImageResolveOut> {
  const qs = new URLSearchParams({ image });
  return request<ImageResolveOut>(`/api/image-resolve?${qs}`, { headers: authHeaders(token) });
}

/** 對應 schemas.RegistryOut（API 永不回傳明文credential，僅 secret_ref）。 */
export interface ApiRegistry {
  id: string;
  tenant_id: string;
  name: string;
  registry_host: string;
  secret_ref: string;
  created_at: string;
}

/** GET /v1/registries — 目前租戶的私有 registry 清單；需要 Bearer token。 */
export function fetchRegistries(token?: string): Promise<ApiRegistry[]> {
  return request<ApiRegistry[]>('/v1/registries', { headers: authHeaders(token) });
}

/** POST /v1/registries — 新增私有 registry（secret_ref 先留空，之後以 PUT credentials 寫入憑證）。 */
export function createRegistry(
  body: { name: string; registry_host: string; secret_ref?: string },
  token?: string,
): Promise<ApiRegistry> {
  return request<ApiRegistry>('/v1/registries', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify({ secret_ref: '', ...body }),
  });
}

// ---------- Apps：建立／更新／刪除／預覽（backend/app/routers/apps.py） ----------

/** 對應 schemas.AppCreate。 */
export interface AppCreatePayload {
  name: string;
  image: string;
  os?: 'linux' | 'windows';
  mode?: 'service' | 'job' | 'interactive';
  run_options?: {
    /** WORKPKG-PA3：舊 int 或 PortSpec dict 混合（PATCH 整包覆寫 run_options）。 */
    ports?: RunOptionPort[];
    env?: Record<string, string>;
    volumes?: string[];
    command?: string[] | null;
    /** WORKPKG-CW1: 保持終端開關（等同 docker run -it）→ 後端映射 chart
     * stdin／tty；副本固定 1、停用自動擴縮、不自動補 80 埠。 */
    stdin?: boolean;
    tty?: boolean;
    args?: string[] | null;
    /** WORKPKG-BQ1: 精靈所選主埠（須在 ports 內且非 SSH；後端通用規則兜底）。 */
    primary_port?: number | null;
    /** WORKPKG-QP1: CPU request／limit 拆分——request 只影響排程 reservation，
     * limit 維持 2×cpu_millicores（應用要用 CPU 照樣衝上去）。未填＝request=cpu。 */
    cpu_request_millicores?: number | null;
  };
  replicas?: number;
  cpu_millicores?: number;
  memory_mb?: number;
  persistent?: boolean;
  /** 工作包 JE／1.37a：docker run 一行指令；後端權威解析＋派送決策
   *（host 層級參數自動改派專屬節點，寫入 run_options["dispatch"]）。 */
  docker_run_command?: string;
  /** 工作包 UC：部署精靈所選方案（GET /v1/plans 的 id，權威來源 data/plans.yaml）。
   * 後端驗証方案存在／租戶資格／每副本資源上限，並存入 run_options["plan"]。 */
  plan?: string;
}

/** 工作包 JE／1.37a：dispatch-engine 派送決策（對應 backend dispatch_engine.decide_dict）。 */
export interface DispatchDecision {
  /** shared | dedicated-x86 | dedicated-gpu | dedicated-arm64 | dedicated-windows-2022 | reject */
  pool: string;
  /** ok | coming_soon | rejected */
  status: 'ok' | 'coming_soon' | 'rejected';
  reasons: string[];
  notes: string[];
}

/** 對應 schemas.DockerRunParseOut（POST /v1/docker-run/parse）。 */
export interface DockerRunParseOut {
  run_options: Record<string, unknown>;
  dispatch: DispatchDecision;
  /** true＝未提供 image_info，後端以 linux/amd64 預設計算。 */
  assumed_image: boolean;
}

/** POST /v1/docker-run/parse — 解析 docker run 指令＋派送決策（backend/app/routers/docker_run.py）。 */
export function parseDockerRunCommand(
  command: string,
  imageInfo?: Record<string, unknown> | null,
  token?: string,
): Promise<DockerRunParseOut> {
  return request<DockerRunParseOut>('/v1/docker-run/parse', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders(token) },
    body: JSON.stringify({ command, image_info: imageInfo ?? null }),
  });
}

/** 對應 schemas.AppUpdate（均可選填）。1.53：另接受 autoscaling／rebalance。 */
export interface AppAutoscalingIn {
  enabled: boolean;
  min_replicas?: number;
  max_replicas?: number;
  /** 工作包 ML：CPU 目標利用率（%，1–100）；enabled=True 且未提供時後端補預設 70。 */
  target_utilization?: number;
}

export type AppUpdatePayload = Partial<AppCreatePayload> & {
  /** PATCH 已接受（任務 1.53）：HPA 設定，後端存入 run_options["autoscaling"]。 */
  autoscaling?: AppAutoscalingIn;
  /** PATCH 已接受（任務 1.53）：自動搬移偏好（bool）。 */
  rebalance?: boolean;
};

/** 對應 schemas.PreviewRequest。 */
export interface PreviewRequest {
  replicas?: number;
  cpu_millicores?: number;
  memory_mb?: number;
}

/** 對應 schemas.QuotaCheck。 */
export interface QuotaCheck {
  resource: string;
  current_total: number;
  proposed_total: number;
  quota: number;
  ok: boolean;
  over_by: number;
}

/** 對應 schemas.CostDelta（月度費用，分）。 */
export interface CostDelta {
  current_cents: number;
  proposed_cents: number;
  delta_cents: number;
}

/** 對應 schemas.PreviewOut。 */
export interface PreviewOut {
  app_id: string;
  quota_checks: QuotaCheck[];
  cost: CostDelta;
  quota_ok: boolean;
  hpa_enabled: boolean;
  rejected_reason: string | null;
}

/** GET /v1/apps/{app_id}。 */
export function fetchApp(appId: string, token?: string): Promise<ApiApp> {
  return request<ApiApp>(`/v1/apps/${encodeURIComponent(appId)}`, { headers: authHeaders(token) });
}

/** GET /v1/apps/{app_id}/ports 的生效狀態。WORKPKG-QH1：對齊 PA1 後端實際回應
 *  （apps.py get_app_ports：configured／primary_port／effective）；PA3 暫定欄位
 *  （desired／service_ports／synced 等）後端不存在，移除。404／未部署時呼叫端
 *  應 gracefully 降級為「尚無生效狀態」。 */
export interface ApiAppPortsStatus {
  app_id?: string;
  /** 期望設定（run_options.ports 的原樣回傳，int 或 PortSpec）。 */
  configured?: RunOptionPort[];
  primary_port?: number | null;
  /** kubectl 唯讀生效狀態；available=false＝未部署或無權限（降級、不擋請求）。 */
  effective?: {
    available?: boolean;
    /** Service 實際 ports。 */
    service?: { ports?: { name?: string | null; port?: number; protocol?: string; target_port?: number | null }[] } | null;
    /** IngressRoute（HTTP 主埠路由目標）。 */
    ingress_route?: {
      entry_points?: string[];
      routes?: { match?: string | null; services?: { name?: string | null; port?: number }[] }[];
    } | null;
    /** 降級原因（available=false 或讀取失敗時帶）。 */
    error?: string | null;
  } | null;
  [key: string]: unknown;
}

/** GET /v1/apps/{app_id}/ports — 連接埠生效狀態（PA1）。 */
export function fetchAppPorts(appId: string, token?: string): Promise<ApiAppPortsStatus> {
  return request<ApiAppPortsStatus>(`/v1/apps/${encodeURIComponent(appId)}/ports`, {
    headers: authHeaders(token),
  });
}

/** POST /v1/apps — 建立應用。 */
export function createApp(payload: AppCreatePayload, token?: string): Promise<ApiApp> {
  return request<ApiApp>('/v1/apps', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(payload),
  });
}

/** PATCH /v1/apps/{app_id} — 更新應用（副本／資源等）。 */
export function updateApp(appId: string, patch: AppUpdatePayload, token?: string): Promise<ApiApp> {
  return request<ApiApp>(`/v1/apps/${encodeURIComponent(appId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(patch),
  });
}

/** DELETE /v1/apps/{app_id}（204）。 */
export function deleteApp(appId: string, token?: string): Promise<void> {
  return request<void>(`/v1/apps/${encodeURIComponent(appId)}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  });
}

/** POST /v1/apps/{app_id}:preview — 變更預覽：cost delta + quota 檢查。 */
export function previewAppChange(
  appId: string,
  change: PreviewRequest,
  token?: string,
): Promise<PreviewOut> {
  return request<PreviewOut>(`/v1/apps/${encodeURIComponent(appId)}:preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(change),
  });
}

// ---------- Streams：日誌快照／attach（backend/app/routers/streams.py，任務 1.40／IL） ----------

/** 對應 GET /v1/apps/{app_id}/logs 的 REST 快照回應。 */
export interface ApiLogsSnapshot {
  app_id: string;
  count: number;
  lines: { timestamp: string; line: string; stream: string }[];
}

/**
 * GET /v1/apps/{app_id}/logs — 日誌快照（REST；follow 在 REST 語意下恆為 false）。
 * kubectl 後端失敗時後端回 502（ApiError）。
 */
export function fetchAppLogs(
  appId: string,
  opts: { tail?: number; since?: string; container?: string } = {},
  token?: string,
): Promise<ApiLogsSnapshot> {
  const qs = new URLSearchParams();
  if (opts.tail !== undefined) qs.set('tail', String(opts.tail));
  if (opts.since) qs.set('since', opts.since);
  if (opts.container) qs.set('container', opts.container);
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return request<ApiLogsSnapshot>(`/v1/apps/${encodeURIComponent(appId)}/logs${suffix}`, {
    headers: authHeaders(token),
  });
}

/** 對應 POST /v1/apps/{app_id}/attach 的成功回應。 */
export interface ApiAttachResult {
  app_id: string;
  attached: boolean;
}

/**
 * POST /v1/apps/{app_id}/attach — interactive 模式 attach 入口（任務 1.40 DoD）。
 *
 * 後端完整執行授權（401／403／404 語意同其他 REST 端點）並寫入 audit
 * （app.attach）；attach 只允許 mode=interactive（其他模式回 400）。
 * 真實 k8s exec 尚未接線時回 501——呼叫端會收到 ApiError(status=501)，
 * detail 含原因；接線真實 exec 後此呼叫改回 200（ApiAttachResult），協定不變。
 */
export function attachApp(
  appId: string,
  opts: { container?: string; command?: string } = {},
  token?: string,
): Promise<ApiAttachResult> {
  const qs = new URLSearchParams();
  if (opts.container) qs.set('container', opts.container);
  if (opts.command) qs.set('command', opts.command);
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return request<ApiAttachResult>(`/v1/apps/${encodeURIComponent(appId)}/attach${suffix}`, {
    method: 'POST',
    headers: authHeaders(token),
  });
}

// ---------- 工作包 V4：:restart／:run-job 真集群操作 ----------

/** 對應 schemas.AppRestartOut（cluster 為真集群重啟證據；mock backend 時 null）。 */
export interface ApiAppRestart {
  app_id: string;
  status: BackendAppStatus;
  restart_count: number;
  restarted_at: string;
  synced: boolean;
  pending?: boolean;  // CH1：真集群重启改 202 非同步，背景 worker 完成后写结果
  cluster: {
    method: 'rollout-restart' | 'delete-pod';
    pending?: boolean;
    deployment: string | null;
    pods_before: Array<{ name: string; uid: string; phase: string; owned: boolean }>;
    pods_after: Array<{ name: string; uid: string; phase: string; owned: boolean }>;
  } | null;
}

/**
 * POST /v1/apps/{app_id}:restart — 工作包 V4：真集群重啟。
 *
 * 後端（K8S_APP_OPS_BACKEND=kubectl）以 kubectl rollout restart（無
 * Deployment 時退化成刪 controller 管理的 pod）觸發重建，並驗證 pod UID
 * 換新；集群失敗回 502 且不改 DB。mock backend 只計數（cluster=null）。
 */
export function restartApp(appId: string, token?: string): Promise<ApiAppRestart> {
  return request<ApiAppRestart>(`/v1/apps/${encodeURIComponent(appId)}:restart`, {
    method: 'POST',
    headers: authHeaders(token),
  });
}

/** DB1：app pod 摘要列（GET /v1/apps/{id}/pods；后端 app_pod_diagnostics 映射）。 */
export interface ApiAppPod {
  name: string;
  phase: string;
  node?: string | null;
  restarts?: number;
  schedulable?: boolean;
  schedule_reason?: string;
  schedule_message?: string;
  waiting_reason?: string;
  waiting_message?: string;
}

/** DB1：列出此應用的 pods（真集群；mock 後端回空陣列）。 */
export function listAppPods(appId: string, token?: string): Promise<ApiAppPod[]> {
  return request<ApiAppPod[]>(`/v1/apps/${encodeURIComponent(appId)}/pods`, {
    headers: authHeaders(token),
  });
}

/** DB1：刪除單一 pod（Deployment 管理的 pod 刪除後會由 controller 自動重建）。 */
export interface ApiAppPodDeleteResult {
  app_id: string;
  pod: string;
  namespace: string;
  deleted: boolean;
  mock: boolean;
}

export function deleteAppPod(appId: string, podName: string, token?: string): Promise<ApiAppPodDeleteResult> {
  return request<ApiAppPodDeleteResult>(
    `/v1/apps/${encodeURIComponent(appId)}/pods/${encodeURIComponent(podName)}`,
    { method: 'DELETE', headers: authHeaders(token) },
  );
}

/** CH1：应用事件 history 列（后端 AuditLog 映射；事件区 seeding 用）。 */
export interface ApiAppEventRow {
  id: string;
  time: string;
  type: string;
  detail: string;
}

/** CH1：拉取应用事件 history（真来源＝后端 AuditLog），事件区开启时 seeding。 */
export async function fetchAppEvents(appId: string, token?: string): Promise<ApiAppEventRow[]> {
  const data = await request<ApiAppEventRow[]>(
    `/v1/apps/${encodeURIComponent(appId)}/events`,
    { headers: authHeaders(token) },
  );
  return Array.isArray(data) ? data : [];
}

/** 對應 schemas.JobRunOut（detail 含 k8s{job,namespace,image,command} 與 result）。 */
export interface ApiJobRun {
  id: string;
  tenant_id: string;
  app_id: string;
  status: 'queued' | 'running' | 'succeeded' | 'failed';
  detail: Record<string, unknown>;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

/**
 * POST /v1/apps/{app_id}:run-job — 工作包 V4：真建 K8s Job 並回狀態。
 *
 * command 為 argv list（如 ["/bin/sh","-c","echo ok"]）；後端同步輪詢
 * Job 至終態或 timeout_s（5–300，預設 90）逾時則回 running（Job 續跑）。
 */
export function runJob(
  appId: string,
  opts: { command?: string[]; timeout_s?: number } = {},
  token?: string,
): Promise<ApiJobRun> {
  return request<ApiJobRun>(`/v1/apps/${encodeURIComponent(appId)}:run-job`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(opts),
  });
}

// ---------- Stacks（compose，backend/app/routers/stacks.py） ----------

/** 對應 schemas.StackServiceIn。 */
export interface StackServiceIn {
  name: string;
  image: string;
  replicas?: number;
  cpu_millicores?: number;
  memory_mb?: number;
  command?: string[] | null;
  env?: Record<string, string>;
  depends_on?: string[];
}

/** 對應 schemas.StackVolumeIn。 */
export interface StackVolumeIn {
  name: string;
  size_mb?: number;
  persistent?: boolean;
}

/** 對應 schemas.StackCreate。 */
export interface StackCreatePayload {
  name: string;
  services: StackServiceIn[];
  volumes?: StackVolumeIn[];
}

/** 對應 schemas.StackOut。 */
export interface ApiStack {
  id: string;
  tenant_id: string;
  name: string;
  definition: Record<string, unknown>;
  status: string;
  created_at: string;
  updated_at: string;
  /** 服務名 → 公開網址主機名；內部服務（資料庫等）不在其中。舊後端未回傳。 */
  service_urls?: Record<string, string>;
  /** 服務名 → 對應應用 id（可開 /apps/{id}：終端、日誌、事件） */
  service_app_ids?: Record<string, string>;
}

/** POST /v1/stacks:convert 輸出（docker-compose JSON → stack 定義）。 */
export interface StackConvertOut {
  services: StackServiceIn[];
  volumes: StackVolumeIn[];
  [key: string]: unknown;
}

/** GET /v1/stacks。 */
export function fetchStacks(token?: string): Promise<ApiStack[]> {
  return request<ApiStack[]>('/v1/stacks', { headers: authHeaders(token) });
}

/** GET /v1/stacks/{stack_id}。 */
export function fetchStack(stackId: string, token?: string): Promise<ApiStack> {
  return request<ApiStack>(`/v1/stacks/${encodeURIComponent(stackId)}`, {
    headers: authHeaders(token),
  });
}

/** POST /v1/stacks — 建立堆疊。 */
/** POST /v1/stacks — 建立堆疊（WORKPKG-BZ7：202 非同步部署，回 deployment 任務 id）。 */
export function createStack(
  payload: StackCreatePayload,
  token?: string,
): Promise<ApiStack & { deployment_id: string }> {
  return request<ApiStack & { deployment_id: string }>('/v1/stacks', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(payload),
  });
}


/** POST /v1/stacks/{stack_id}:deploy — 重新部署（WORKPKG-BZ7：同 202＋task id 契約）。 */
export function deployStack(
  stackId: string,
  token?: string,
): Promise<ApiStack & { deployment_id: string }> {
  return request<ApiStack & { deployment_id: string }>(
    `/v1/stacks/${encodeURIComponent(stackId)}:deploy`,
    { method: 'POST', headers: authHeaders(token) },
  );
}

/** 對應 schemas.StackDeploymentOut（WORKPKG-BZ7 部署任務）。 */
export interface ApiStackDeployment {
  id: string;
  stack_id: string;
  status: string;
  phase: string;
  error: string;
  services: {
    name: string;
    image: string;
    application: string;
    ports: number[];
    status: string;
    error: string;
  }[];
  created_at: string;
  updated_at: string;
  finished_at: string | null;
}

/** GET /v1/stacks/{stack_id}/deployments — 部署任務歷史（新到舊，供輪詢）。 */
export function fetchStackDeployments(
  stackId: string,
  token?: string,
): Promise<ApiStackDeployment[]> {
  return request<ApiStackDeployment[]>(
    `/v1/stacks/${encodeURIComponent(stackId)}/deployments`,
    { headers: authHeaders(token) },
  );
}

/** DELETE /v1/stacks/{stack_id}；含持久化 volume 時需 confirm_persistent_volumes=true。 */
export function deleteStack(
  stackId: string,
  confirmPersistentVolumes = false,
  token?: string,
): Promise<{ stack_id: string; deleted: boolean; persistent_volumes: string[] }> {
  const qs = confirmPersistentVolumes ? '?confirm_persistent_volumes=true' : '';
  return request(`/v1/stacks/${encodeURIComponent(stackId)}${qs}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  });
}

/** POST /v1/stacks:convert — 本體即 docker-compose 风格 JSON（{services:{...}, volumes:{...}}）。 */
export function convertCompose(
  compose: Record<string, unknown>,
  token?: string,
): Promise<StackConvertOut> {
  return request<StackConvertOut>('/v1/stacks:convert', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(compose),
  });
}

/** GET /v1/stacks/{stack_id}/compose.yaml — 匯出 compose YAML（文字）。 */
export async function fetchStackComposeYaml(stackId: string, token?: string): Promise<string> {
  const res = await fetch(`${API_BASE}/v1/stacks/${encodeURIComponent(stackId)}/compose.yaml`, {
    headers: { Accept: 'text/yaml, text/plain', ...(authHeaders(token) ?? {}) },
  });
  if (!res.ok) throw new ApiError(res.status, res.statusText, `/v1/stacks/${stackId}/compose.yaml`);
  return res.text();
}

// ---------- Stacks 進階：diff／update（BK3） ----------

/** 對應 schemas.StackUpdate（PATCH :update 與 POST :diff 共用 body）。
 *  services 送空陣列會吃 422（min_length=1）；不送（undefined）＝不變更。
 *  欄型對照 schemas.StackServiceIn／StackVolumeIn。 */
export interface StackUpdatePayload {
  services?: {
    name: string;
    image: string;
    replicas?: number;
    cpu_millicores?: number;
    memory_mb?: number;
    command?: string[] | null;
    env?: Record<string, string>;
    depends_on?: string[];
  }[];
  volumes?: { name: string; size_mb?: number; persistent?: boolean }[];
}

/** 對應 schemas.StackDiffOut：POST /v1/stacks/{id}:diff 的回報。 */
export interface StackDiffOut {
  stack_id: string;
  added: string[];
  removed: string[];
  /** 每項形如 {name, before, after}（後端以 dict 回傳）。 */
  changed: { name?: string; before?: unknown; after?: unknown }[];
  volume_added: string[];
  volume_removed: string[];
}

/** POST /v1/stacks/{stack_id}:diff — 預覽變更（不落庫）；body 同 :update。 */
export function diffStack(stackId: string, payload: StackUpdatePayload, token?: string): Promise<StackDiffOut> {
  return request<StackDiffOut>(`/v1/stacks/${encodeURIComponent(stackId)}:diff`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(payload),
  });
}

/** PATCH /v1/stacks/{stack_id}:update — 套用變更，回 StackOut（含更新後 definition）。 */
export function updateStack(stackId: string, payload: StackUpdatePayload, token?: string): Promise<ApiStack> {
  return request<ApiStack>(`/v1/stacks/${encodeURIComponent(stackId)}:update`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(payload),
  });
}

// ---------- Builds（BK3） ----------

/** 對應 schemas.BuildCreate（POST /v1/builds）。repo_url 僅接受公開 GitHub HTTPS。 */
export interface BuildCreatePayload {
  repo_url: string;
  repo_ref?: string;
  context?: string;
  dockerfile?: string | null;
  image_name?: string;
}

/** 對應 schemas.BuildOut。status：queued→building→pushing→succeeded｜failed；queued→cancelled。 */
export interface ApiBuild {
  id: string;
  tenant_id: string;
  repo_url: string;
  repo_ref: string;
  context: string;
  dockerfile: string | null;
  image_name: string;
  status: string;
  image_digest: string | null;
  /** 工作包 CU1：成功建置的完整 ECR 映像引用（含 digest 釘選）；其他狀態為 null。 */
  image_uri?: string | null;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

/** GET /v1/builds — 當前租戶的建置任務列表。 */
export function fetchBuilds(token?: string): Promise<ApiBuild[]> {
  return request<ApiBuild[]>('/v1/builds', { headers: authHeaders(token) });
}

/** GET /v1/builds/{job_id} — 單一建置任務詳情（404＝不存在或跨租戶）。 */
export function fetchBuild(jobId: string, token?: string): Promise<ApiBuild> {
  return request<ApiBuild>(`/v1/builds/${encodeURIComponent(jobId)}`, { headers: authHeaders(token) });
}

/** POST /v1/builds — 註冊並同步派工（BuildKit 已接時直接進 building；無 runner 時維持 queued）。
 *  400＝repo_url 格式不符；201＝建立成功。 */
export function createBuild(payload: BuildCreatePayload, token?: string): Promise<ApiBuild> {
  return request<ApiBuild>('/v1/builds', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(payload),
  });
}

/** POST /v1/builds/{job_id}:cancel — 取消（僅 queued 可取消，其餘 409）。 */
export function cancelBuild(jobId: string, token?: string): Promise<ApiBuild> {
  return request<ApiBuild>(`/v1/builds/${encodeURIComponent(jobId)}:cancel`, {
    method: 'POST',
    headers: authHeaders(token),
  });
}

// ---------- Subdomains（公開） ----------

/** 對應 schemas.SubdomainCheckOut。 */
export interface SubdomainCheckOut {
  label: string;
  available: boolean;
  reason: string | null;
}

/** GET /v1/subdomains/check/{label} — 驗證 <app>-<user> 格式並回報可用性。 */
export function checkSubdomain(label: string, token?: string): Promise<SubdomainCheckOut> {
  return request<SubdomainCheckOut>(
    `/v1/subdomains/check/${encodeURIComponent(label)}`,
    { headers: authHeaders(token) },
  );
}

// ---------- Tenants ----------

/** GET /v1/tenants/me — 当前 JWT 對應的租戶資料。 */
export interface ApiTenant {
  id?: string;
  username?: string;
  namespace?: string;
  [key: string]: unknown;
}

export function fetchTenantMe(token?: string): Promise<ApiTenant> {
  return request<ApiTenant>('/v1/tenants/me', { headers: authHeaders(token) });
}

// ---------- Usage（backend/app/routers/usage.py，任務 2.5／1.43b） ----------

/** 對應 schemas.UsageTotalsOut。 */
export interface ApiUsageTotals {
  cpu_core_hours: number;
  memory_gb_hours: number;
  storage_gb_hours: number;
  network_gb: number;
  cost_cents: number;
}

/** 對應 schemas.UsageAppOut（單一應用的當月用量聚合）。 */
export interface ApiUsageApp {
  app_id: string;
  app_name: string;
  cpu_core_hours: number;
  memory_gb_hours: number;
  storage_gb_hours: number;
  network_gb: number;
  cost_cents: number;
}

/** 對應 schemas.UsageSummaryOut。 */
export interface ApiUsageSummary {
  tenant_id: string;
  period_start: string;
  period_end: string;
  totals: ApiUsageTotals;
  apps: ApiUsageApp[];
  plan_code?: string | null;
  plan_base_price_cents?: number;
  estimated_total_cents?: number;
}

/**
 * GET /v1/usage/summary — 計量聚合（無即時 metrics）。
 *
 * WORKPKG-AA4（2026-12-17）：補 periodStart／periodEnd 查詢參數——
 * backend UA8 已暴露 ``period_start``／``period_end``（ISO 8601；
 * 格式錯或起＞訖回 400），用量儀表板（/usage）可指定統計窗口。
 * 不帶參數時後端以「當月曆月」為預設窗口。
 */
export function fetchUsageSummary(
  opts: { appId?: string; periodStart?: string; periodEnd?: string } = {},
  token?: string,
): Promise<ApiUsageSummary> {
  const params = new URLSearchParams();
  if (opts.appId) params.set('app_id', opts.appId);
  if (opts.periodStart) params.set('period_start', opts.periodStart);
  if (opts.periodEnd) params.set('period_end', opts.periodEnd);
  const qs = params.toString() ? `?${params.toString()}` : '';
  return request<ApiUsageSummary>(`/v1/usage/summary${qs}`, {
    headers: authHeaders(token),
  });
}

// ---------- Quotas（backend/app/routers/quotas.py） ----------

/** 對應 schemas.PlanLimitsOut。 */
export interface PlanLimits {
  plan_id: string;
  image_max_size_mb: number | null;
  volume_max_size_gib: number | null;
  requests_storage_gib: number | null;
}

/** GET /v1/quotas/limits — 目前方案的配額上限。 */
export function fetchQuotaLimits(token?: string): Promise<PlanLimits> {
  return request<PlanLimits>('/v1/quotas/limits', { headers: authHeaders(token) });
}

/** 對應 schemas.QuotaCheckOut（映像／卷大小檢查）。 */
export interface QuotaCheckResult {
  ok: boolean;
  kind: string;
  size: number;
  limit: number;
  unit: string;
}

/** POST /v1/quotas/check — 檢查映像或卷大小是否超過方案配額。 */
export function checkQuota(
  kind: 'image' | 'volume',
  size: number,
  token?: string,
): Promise<QuotaCheckResult> {
  return request<QuotaCheckResult>('/v1/quotas/check', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify({ kind, size }),
  });
}

// ---------- Plans：方案清單（backend/app/routers/plans.py，工作包 UC） ----------

/** 對應 schemas.PlanOut（資料源 data/plans.yaml，經後端驗證）。 */
export interface ApiPlan {
  id: string;
  name: string;
  tier: 'shared' | 'dedicated' | string;
  /** 需完成身分／付款驗證才可使用（新帳號僅 shared-mini）。 */
  requires_verification: boolean;
  /** 月基本價（分）。null＝價格待確認（plans.yaml 現況全部 null，任務 3.10）
   * —— 前端據此顯示空狀態，不得自造數字。 */
  price_cents: number | null;
  max_external_ports: number;
  image_max_size_mb: number;
  volume_max_size_gib: number | null;
  max_custom_domains: number | null;
  /** 單一副本資源上限（limits.container.max 換算），供滑杆與部署驗証共用。 */
  max_cpu_millicores: number;
  max_memory_mb: number;
  quota: Record<string, unknown>;
}

/** 對應 schemas.PlanListOut。 */
export interface ApiPlanList {
  count: number;
  plans: ApiPlan[];
}

/** GET /v1/plans — 全部方案（公開端點，與 /v1/catalog 同層級；無需 token）。 */
export function fetchPlans(token?: string): Promise<ApiPlanList> {
  return request<ApiPlanList>('/v1/plans', { headers: authHeaders(token) });
}

// ---------- Stacks：advanced 轉換（backend/app/routers/compose_advanced.py，任務 1.63） ----------

/** 對應 schemas.ComposeEntryOut：轉換報告的一列。 */
export interface ComposeEntry {
  service: string;
  field: string;
  /** mapped | adjusted | noted | blocked */
  status: string;
  detail: string;
}

/** 對應 schemas.ComposeConvertOut。 */
export interface ComposeConvertAdvancedOut {
  definition: {
    services: StackServiceIn[];
    volumes: StackVolumeIn[];
    [key: string]: unknown;
  };
  entries: ComposeEntry[];
}

/** POST /v1/stacks:convert-advanced — 驗證＋轉換，回傳 stack 定義與轉換報告。
 *  含受阻欄位（build:、volumes_from、外部網路等）時後端回 400。 */
export function convertComposeAdvanced(
  compose: Record<string, unknown>,
  token?: string,
): Promise<ComposeConvertAdvancedOut> {
  return request<ComposeConvertAdvancedOut>('/v1/stacks:convert-advanced', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(compose),
  });
}

/** 對應 schemas.ComposeValidateOut。 */
export interface ComposeValidateOut {
  services: ComposeEntry[];
  blocked: ComposeEntry[];
  ok: boolean;
}

/** POST /v1/stacks:validate — 只驗證、不做轉換（轉換報告預覽用）。 */
export function validateCompose(
  compose: Record<string, unknown>,
  token?: string,
): Promise<ComposeValidateOut> {
  return request<ComposeValidateOut>('/v1/stacks:validate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(compose),
  });
}

// ---------- Abuse 檢舉（backend/app/routers/abuse.py；任務 1.49／工作包 IM） ----------

/** 對應 schemas.AbuseReportOut。 */
export interface ApiAbuseReport {
  id: string;
  reason: string;
  status: string;
  created_at: string;
}

/** 對應 schemas.AbuseReportCreate。 */
export interface AbuseReportPayload {
  /** 被檢舉應用（可空：純文字檢舉）。 */
  target_app_id?: string | null;
  reason: string;
  /** 可選聯絡方式（email）；後端只存 abuse_reports.reporter。 */
  reporter_contact?: string | null;
}

/** POST /v1/abuse/reports — **公開端點**（不需 Bearer token）。 */
export function submitAbuseReport(payload: AbuseReportPayload): Promise<ApiAbuseReport> {
  return request<ApiAbuseReport>('/v1/abuse/reports', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

// ---------- 2.3 濫用防護進階（backend/app/routers/abuse.py；工作包 Z／IZ） ----------

/** 對應 schemas.HighRiskImageOut（data/abuse.yaml deny list 項目）。 */
export interface ApiHighRiskImage {
  pattern: string;
  reason: string;
}

/** GET /v1/abuse/high-risk-images — **公開端點**；部署精靈提示用。 */
export function fetchHighRiskImages(): Promise<ApiHighRiskImage[]> {
  return request<ApiHighRiskImage[]>('/v1/abuse/high-risk-images');
}

/** 對應 schemas.CheckImageOut。 */
export interface ApiCheckImage {
  image: string;
  high_risk: boolean;
  matched: ApiHighRiskImage | null;
}

/** POST /v1/abuse/check-image — **公開端點**；部署前 pre-check。 */
export function checkAbuseImage(image: string): Promise<ApiCheckImage> {
  return request<ApiCheckImage>('/v1/abuse/check-image', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ image }),
  });
}

// ---------- Images：映像解析（WORKPKG-BH1，backend/app/routers/images.py） ----------

/** 對應 image_inspector.ImageInfo.to_dict()＋抓取端附加欄位
 * （POST /v1/images/inspect 回應）。 */
export interface ApiImageInspect {
  /** 平台 manifest digest（部署一律釘選此值） */
  digest: string;
  schema_version: number | null;
  media_type: string | null;
  os: string | null;
  os_version: string | null;
  architecture: string | null;
  /** registry 回報的全部平台（manifest list 多於一個時） */
  platforms: Array<{
    digest: string;
    size: number | null;
    architecture: string | null;
    os: string | null;
    variant: string | null;
  }>;
  selected_platform: {
    digest: string;
    size: number | null;
    architecture: string | null;
    os: string | null;
    variant: string | null;
  } | null;
  /** 壓縮後大小（layers 總和，bytes；無 image manifest 時為 null） */
  compressed_size: number | null;
  exposed_ports: Record<string, unknown>;
  volumes: Record<string, unknown>;
  env: string[];
  entrypoint: string[] | null;
  cmd: string[] | null;
  user: string | null;
  working_dir: string | null;
  healthcheck: Record<string, unknown> | null;
  stop_signal: string | null;
  labels: Record<string, string> | null;
  // ---- 抓取端附加欄位（image_registry.inspect_image） ----
  registry: string;
  repository: string;
  tag: string | null;
  requested_ref: string;
  /** multi-platform index 的 manifest list digest（單平台時為 null） */
  index_digest: string | null;
  platform_requested: string;
}

/** POST /v1/images/inspect — 解析映像引用 → 真 digest／OS-arch／大小／ports／
 * HEALTHCHECK／USER（需登入；後端向 registry 抓取＋image-inspector 鏡像解析）。 */
export function inspectImage(image: string, platform = 'linux/amd64'): Promise<ApiImageInspect> {
  return request<ApiImageInspect>('/v1/images/inspect', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders() ?? {}) },
    body: JSON.stringify({ image, platform }),
  });
}

/** 對應 schemas.AlertCheckOut（POST /v1/abuse/alerts/check 回應）。 */
export interface ApiAlertCheck {
  alerted: boolean;
  alert_type: string | null;
  threshold: number | null;
  value: number;
  detail: string;
}

/** POST /v1/abuse/alerts/check — 需要 Bearer token；門檻檢制。
 * metric=cpu 時 duration_minutes 必填（後端回 422）。 */
export function checkAbuseAlerts(
  payload: { metric: 'egress' | 'cpu'; value: number; duration_minutes?: number },
  token?: string,
): Promise<ApiAlertCheck> {
  return request<ApiAlertCheck>('/v1/abuse/alerts/check', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders(token) },
    body: JSON.stringify(payload),
  });
}

/** 對應 schemas.PhoneStartOut（POST /v1/account/verification/phone/start）。 */
export interface ApiPhoneStart {
  verification_id: string;
  phone: string;
  expires_in_seconds: number;
  /** skeleton：固定 "mock"，不真送 SMS。 */
  delivery: string;
}

/** POST /v1/account/verification/phone/start — 需要 Bearer token；發 OTP。 */
export function startPhoneVerification(phone: string, token?: string): Promise<ApiPhoneStart> {
  return request<ApiPhoneStart>('/v1/account/verification/phone/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders(token) },
    body: JSON.stringify({ phone }),
  });
}

/** 對應 schemas.PhoneVerifyOut。 */
export interface ApiPhoneVerify {
  verified: boolean;
}

/** POST /v1/account/verification/phone/verify — 需要 Bearer token；驗 OTP。
 * 成功時 TrustLevel 由 new 升 standard。 */
export function verifyPhoneCode(code: string, token?: string): Promise<ApiPhoneVerify> {
  return request<ApiPhoneVerify>('/v1/account/verification/phone/verify', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders(token) },
    body: JSON.stringify({ code }),
  });
}

/** 對應 schemas.TenantOut（信任分級顯示用；GET /v1/tenants/me）。 */
export interface ApiTenantMe {
  id: string;
  username: string;
  namespace: string;
  trust_level: 'new' | 'standard' | 'trusted';
  quota_apps: number;
  quota_cpu: number;
  quota_memory_mb: number;
  created_at: string;
}

/** GET /v1/tenants/me — 需要 Bearer token；租戶未建立時回 404。 */
export function fetchMyTenant(token?: string): Promise<ApiTenantMe> {
  return request<ApiTenantMe>('/v1/tenants/me', { headers: authHeaders(token) });
}

/** 對應 schemas.TenantCreate（後端以 JWT 的 sub 綁定 cognito_sub，body 只收 username）。 */
export interface TenantCreatePayload {
  username: string;
}

/**
 * POST /v1/tenants — 首次登入建租戶（任務 1.33；WORKPKG-RN）。
 * 任何已通過 Cognito 驗簽的呼叫者都能替自己建租戶；username 須為
 * [a-z0-9]{3,20} 且不含 '-'（backend/app/services/subdomains.py）。
 * 成功回 201（TenantOut）；名稱已被使用／不合法回 400。
 */
export function createTenant(payload: TenantCreatePayload, token?: string): Promise<ApiTenantMe> {
  return request<ApiTenantMe>('/v1/tenants', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(payload),
  });
}


// ---------- 工作包 RP（限定 email 註冊）：admin 邀請端點 ----------

/** 對應後端 schemas.InviteOut（POST /v1/admin/invites 回應）。 */
export interface ApiInviteResult {
  email: string;
  username: string;
  sub: string;
  status: string;
  created_at: string;
  backend: string;
  audit_log_id: string | null;
}

/**
 * POST /v1/admin/invites — 邀請新使用者（僅營運者；require_operator）。
 * 租戶池已設 AllowAdminCreateUserOnly=true（自助註冊封鎖），新帳號只能
 * 由此端點經 Cognito AdminCreateUser 建立。成功回 201；email 无效／重複回 400。
 */
export function inviteUser(email: string, token?: string): Promise<ApiInviteResult> {
  return request<ApiInviteResult>('/v1/admin/invites', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify({ email }),
  });
}

// ---------- Admin 子頁接線（WORKPKG-UA10 第二期／TB follow-up，2026-12-17） ----------
// /admin/tenants、/admin/abuse 兩個新分頁所需的型別與函式。全部經 request()
// 自動帶 Authorization（sessionStorage token；ALB 路徑另有 x-amzn-oidc-accesstoken
// 中繼，backend v10 支援——前端無需重複處理）。

/** 對應後端 schemas.TenantOut（/admin/tenants 頁的租戶視圖）。 */
export interface ApiAdminTenant {
  id: string;
  username: string;
  namespace: string;
  trust_level: string;
  quota_apps: number;
  quota_cpu: number;
  quota_memory_mb: number;
  created_at: string;
}

/** GET /v1/tenants/{username} — 單一租戶查詢（deployed backend v10 已存在此端點）。
 *  不存在回 404「租戶不存在」（頁面如實顯示）。 */
export function fetchTenantByUsername(username: string, token?: string): Promise<ApiAdminTenant> {
  return request<ApiAdminTenant>(`/v1/tenants/${encodeURIComponent(username)}`, {
    headers: authHeaders(token),
  });
}

/** GET /v1/admin/tenants — 租戶清單（WORKPKG-V3：UA10-B6 已補此端點，
 *  require_operator；回傳 TenantOut 清單。先前 /v1/tenants 無 list 端點，
 *  頁面只能顯示缺口——現在如實顯示真資料，空清單顯示空狀態）。 */
export function fetchTenantList(token?: string): Promise<ApiAdminTenant[]> {
  return request<ApiAdminTenant[]>('/v1/admin/tenants', { headers: authHeaders(token) });
}

/** DELETE /v1/admin/tenants/{id} — 刪除租戶：移除其所有應用與 Pod、登入帳號與資料。 */
export interface ApiTenantDeleteResult {
  tenant_id: string;
  username: string;
  apps_removed: number;
  pods_deleted: number;
  cognito_deleted: boolean;
  errors: string[];
}
export function deleteTenant(id: string, token?: string): Promise<ApiTenantDeleteResult> {
  return request<ApiTenantDeleteResult>(`/v1/admin/tenants/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  });
}

/** POST /v1/admin/nodes:sync — WORKPKG-V3（UA10-B3）：手動触发一輪
 *  cluster→DB 節點同步（背景排程器 NODE_SYNC_ENABLED 亦週期執行）。
 *  回傳 summary：created／updated／removed／usage_available／
 *  pod_counts_available／node_count／errors。 */
export interface ApiNodeSyncSummary {
  created: number;
  updated: number;
  removed: number;
  usage_available: boolean;
  pod_counts_available: boolean;
  /** WORKPKG-W3（UA10-B1）：requests 加總是否成功取得；舊後端可能未回傳。 */
  requests_available?: boolean;
  node_count: number;
  errors: string[];
}

export function syncAdminNodes(token?: string): Promise<ApiNodeSyncSummary> {
  return request<ApiNodeSyncSummary>('/v1/admin/nodes:sync', {
    method: 'POST',
    headers: authHeaders(token),
  });
}

/** WORKPKG-W3（UA10-B5）：GET /v1/admin/control-plane 的控制節點狀態。
 *  即時查集群（kubectl get nodes 筛 control-plane 角色＋kube-system static
 *  pod＋stats/summary），不落 DB。 */
export interface ApiControlPlaneNode {
  name: string;
  zone: string | null;
  /** node conditions Ready=True。 */
  ready: boolean;
  /** kube-apiserver-<node> static pod Running；null＝無法判定。 */
  api_ok: boolean | null;
  /** etcd-<node> static pod Running；null＝無法判定。 */
  etcd_ok: boolean | null;
  /** stats/summary node.fs.capacityBytes（GB，1 位小數）；null＝不可讀。 */
  volume_gb: number | null;
  /** K8s API 無此資訊（AWS 侧 EBS snapshot），一律 null。 */
  last_s3_snapshot: string | null;
}

/** kube-system 平台 pod（控制面元件健康代理）。 */
export interface ApiPlatformPod {
  name: string;
  namespace: string;
  phase: string;
  /** 所有容器 ready（無 containerStatuses＝false）。 */
  ready: boolean;
  restarts: number;
}

export interface ApiControlPlane {
  nodes: ApiControlPlaneNode[];
  platform_pods: ApiPlatformPod[];
  /** 各步失败原因（graceful degradation；空陣列＝全部成功）。 */
  errors: string[];
}

/** GET /v1/admin/control-plane — 需要營運者 token；非營運者回 403。 */
export function fetchControlPlane(token?: string): Promise<ApiControlPlane> {
  return request<ApiControlPlane>('/v1/admin/control-plane', {
    headers: authHeaders(token),
  });
}

/** 對應後端 schemas.AdminAbuseReportOut（GET /v1/admin/abuse-reports 回應）。 */
export interface ApiAdminAbuseReport {
  id: string;
  reporter: string | null;
  target_tenant_id: string | null;
  target_app_id: string | null;
  reason: string;
  /** open | resolved | dismissed */
  status: string;
  created_at: string;
  handled_by: string | null;
  resolved_at: string | null;
}

/** GET /v1/admin/abuse-reports — 檢舉清單（僅營運者；require_operator）。
 *  status 過濾：open／resolved／dismissed（省略＝全部）；limit 1–500。 */
export function fetchAdminAbuseReports(
  status?: 'open' | 'resolved' | 'dismissed',
  limit = 100,
  token?: string,
): Promise<ApiAdminAbuseReport[]> {
  const q = new URLSearchParams({ limit: String(limit) });
  if (status) q.set('status', status);
  return request<ApiAdminAbuseReport[]>(`/v1/admin/abuse-reports?${q.toString()}`, {
    headers: authHeaders(token),
  });
}

/** POST /v1/admin/abuse-reports/{id}:resolve — 結案檢舉。
 *  status 只接受 resolved／dismissed；note 選填（≤2000 字元）。
 *  非 open 檢舉回 409「檢舉已處理」（頁面如實顯示）。 */
export function resolveAdminAbuseReport(
  reportId: string,
  status: 'resolved' | 'dismissed',
  note?: string,
  token?: string,
): Promise<ApiAdminAbuseReport> {
  return request<ApiAdminAbuseReport>(
    `/v1/admin/abuse-reports/${encodeURIComponent(reportId)}:resolve`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
      body: JSON.stringify({ status, ...(note && note.trim() ? { note: note.trim() } : {}) }),
    },
  );
}

// ---------- 工作包 BK1：admin 運營 UI 接線（cost-guard／legal-holds／retention／audit export） ----------
// BJ1 稽核找出 12 條後端路由沒有前端頁面接；本節補齊 api.ts 函式，
// 頁面：/admin/cost-guard、/admin/legal-holds、/admin/retention（含 audit export）。
// 全部端點 require_operator（後端 costguard.py／retention.py），非營運者回 403。
// **無 mock fallback**：頁面只顯示 API 真資料；空清單顯示空狀態。

/** 對應 GET /v1/admin/cost-guard 的 config 區（CostGuardConfig）。 */
export interface ApiCostGuardConfig {
  /** 每月出網流量上限（GB）；超過 → PAUSE。 */
  monthly_egress_limit_gb: number;
  /** 開啟連接埠數上限；超過 → PAUSE。 */
  max_open_ports: number;
  /** 單月累計費用上限（config.currency 主單位）；超過 → PAUSE。 */
  monthly_cost_threshold: number;
  /** 費用幣別（與 monthly_cost_threshold 同單位）。 */
  currency: string;
  /** 總開關；false 時所有檢查回 ALLOW。 */
  enabled: boolean;
}

/** 對應 GET /v1/admin/cost-guard 的 records 區（單一租戶保護狀態，process-local）。 */
export interface ApiCostGuardRecord {
  tenant_id: string;
  /** true＝已 PAUSE（人工／帳務恢復前不自動解除）。 */
  paused: boolean;
  pause_reasons: string[];
  /** 最近一次檢查決策：allow | pause；null＝尚未檢查過。 */
  last_decision: string | null;
  notifications: string[];
  updated_at: string | null;
}

/** 對應 GET /v1/admin/cost-guard 回應。 */
export interface ApiCostGuardOut {
  config: ApiCostGuardConfig;
  records: ApiCostGuardRecord[];
}

/** GET /v1/admin/cost-guard — 目前設定與各租戶保護狀態。 */
export function fetchCostGuard(token?: string): Promise<ApiCostGuardOut> {
  return request<ApiCostGuardOut>('/v1/admin/cost-guard', { headers: authHeaders(token) });
}

/** 對應 POST /v1/admin/cost-guard/check 的單一項檢查結果。 */
export interface ApiCostGuardDecision {
  /** egress | ports | monthly_cost */
  check: string;
  /** allow | pause */
  action: string;
  reasons: string[];
  notifications: string[];
}

/** 對應 POST /v1/admin/cost-guard/check 回應。 */
export interface ApiCostGuardCheckOut {
  tenant_id: string;
  /** 任一項超過上限 → true（後端同時寫 audit_logs：cost_guard.pause）。 */
  paused: boolean;
  reasons: string[];
  decisions: ApiCostGuardDecision[];
}

/** POST /v1/admin/cost-guard/check — 手動檢查；至少提供一項指標，否則後端回 400。
 *  租戶不存在回 404。 */
export function runCostGuardCheck(
  payload: {
    tenant_id: string;
    /** 本月出網流量（GB） */
    used_gb?: number;
    /** 目前開啟連接埠數 */
    open_ports?: number;
    /** 本月累計費用（config.currency 主單位） */
    month_cost?: number;
  },
  token?: string,
): Promise<ApiCostGuardCheckOut> {
  return request<ApiCostGuardCheckOut>('/v1/admin/cost-guard/check', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(payload),
  });
}

/** 對應 POST /v1/admin/cost-guard/check-from-usage 回應（含本次使用的數據源摘要）。 */
export interface ApiCostGuardUsageCheckOut extends ApiCostGuardCheckOut {
  /** 固定 "usage_records"（計量管線本月累計）。 */
  source: string;
  /** 統計窗口起點（當月 1 日，ISO）。 */
  period_start: string;
  used_gb: number;
  month_cost: number;
  currency: string;
}

/** POST /v1/admin/cost-guard/check-from-usage — 以 usage_records 本月累計
 *  （出網流量＋累計費用）執行檢查，无需呼叫端自帶指標。租戶不存在回 404。 */
export function runCostGuardCheckFromUsage(
  tenantId: string,
  token?: string,
): Promise<ApiCostGuardUsageCheckOut> {
  return request<ApiCostGuardUsageCheckOut>('/v1/admin/cost-guard/check-from-usage', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify({ tenant_id: tenantId }),
  });
}

/** POST /v1/admin/cost-guard/{tenant_id}/resume — 人工／帳務恢復（解除 PAUSE，
 *  寫 audit_logs：cost_guard.resume）。回傳恢复後的租戶保護狀態（ApiCostGuardRecord）。
 *  租戶不存在回 404。 */
export function resumeCostGuard(tenantId: string, token?: string): Promise<ApiCostGuardRecord> {
  return request<ApiCostGuardRecord>(
    `/v1/admin/cost-guard/${encodeURIComponent(tenantId)}/resume`,
    { method: 'POST', headers: authHeaders(token) },
  );
}

/** 對應 GET /v1/admin/legal-holds 的單一 hold（LegalHold）。 */
export interface ApiLegalHold {
  id: string;
  /** 案號（唯一；重複回 400）。 */
  case_number: string;
  /** tenant | platform */
  scope_type: string;
  /** scope_type=tenant 時必填且租戶須存在（否則 404）；platform 時 null。 */
  tenant_id: string | null;
  note: string | null;
  created_by: string;
  created_at: string | null;
  /** null＝生效中（active=true）；非 null＝已解除。 */
  released_at: string | null;
  active: boolean;
}

/** 對應 GET /v1/admin/legal-holds 回應。 */
export interface ApiLegalHoldListOut {
  count: number;
  holds: ApiLegalHold[];
}

/** GET /v1/admin/legal-holds — legal hold 清單；include_released 預設 true
 *  （含已解除；false 只回生效中）。 */
export function fetchLegalHolds(includeReleased = true, token?: string): Promise<ApiLegalHoldListOut> {
  const qs = new URLSearchParams({ include_released: String(includeReleased) });
  return request<ApiLegalHoldListOut>(`/v1/admin/legal-holds?${qs.toString()}`, {
    headers: authHeaders(token),
  });
}

/** POST /v1/admin/legal-holds — 設定 legal hold（生效中暫停自動刪除）。
 *  scope_type=tenant 時 tenant_id 必填且須存在（404）；案號重複回 400。 */
export function createLegalHold(
  payload: {
    case_number: string;
    scope_type?: 'tenant' | 'platform';
    tenant_id?: string | null;
    note?: string | null;
  },
  token?: string,
): Promise<ApiLegalHold> {
  return request<ApiLegalHold>('/v1/admin/legal-holds', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(payload),
  });
}

/** DELETE /v1/admin/legal-holds/{hold_id} — 解除 legal hold（解除後超過保留期
 *  的資料於下次 purge 刪除）。不存在回 404；已解除回 409。回傳解除後的 hold。 */
export function releaseLegalHold(holdId: string, token?: string): Promise<ApiLegalHold> {
  return request<ApiLegalHold>(`/v1/admin/legal-holds/${encodeURIComponent(holdId)}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  });
}

/** 對應 GET /v1/admin/retention 的單一保留政策（RetentionPolicy）。 */
export interface ApiRetentionPolicy {
  id: string;
  /** 類別（如 audit_logs）；唯一。 */
  category: string;
  /** 保留天數；null＝不自動刪除。 */
  retention_days: number | null;
  /** manual | purge_job（僅 purge_job 類別可由 API 手動 purge）。 */
  delete_method: string;
  /** 類別層 legal hold（true 時暂停該類別自動刪除）。 */
  legal_hold: boolean;
  hold_case: string | null;
  note: string | null;
  updated_by: string;
  updated_at: string | null;
  /** 該類別最近一次 purge 紀錄；null＝未曾 purge。 */
  last_purge: {
    started_at: string | null;
    finished_at: string | null;
    deleted_rows: number;
    dry_run: boolean;
  } | null;
}

/** 對應 GET /v1/admin/retention 回應。 */
export interface ApiRetentionOut {
  count: number;
  policies: ApiRetentionPolicy[];
}

/** GET /v1/admin/retention — 目前保留政策（含最後 purge 資訊）。 */
export function fetchRetention(token?: string): Promise<ApiRetentionOut> {
  return request<ApiRetentionOut>('/v1/admin/retention', { headers: authHeaders(token) });
}

/** POST /v1/admin/retention/policies — 建立／修改保留政策（依 category upsert，
 *  寫 audit_logs）。只送要改的欄位（後端以 model_fields_set 判斷）；无效值回 400。 */
export function upsertRetentionPolicy(
  payload: {
    category: string;
    retention_days?: number | null;
    delete_method?: string;
    note?: string | null;
  },
  token?: string,
): Promise<ApiRetentionPolicy> {
  return request<ApiRetentionPolicy>('/v1/admin/retention/policies', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(payload),
  });
}

/** PATCH /v1/admin/retention/policies/{category} — 部分修改（含類別層 legal_hold
 *  與 hold_case）。類別不存在回 404；无效值回 400。 */
export function patchRetentionPolicy(
  category: string,
  patch: {
    retention_days?: number | null;
    delete_method?: string;
    note?: string | null;
    legal_hold?: boolean;
    hold_case?: string | null;
  },
  token?: string,
): Promise<ApiRetentionPolicy> {
  return request<ApiRetentionPolicy>(
    `/v1/admin/retention/policies/${encodeURIComponent(category)}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
      body: JSON.stringify(patch),
    },
  );
}

/** 對應 POST /v1/admin/retention/purge 回應。 */
export interface ApiPurgeOut {
  category: string;
  dry_run: boolean;
  /** 符合刪除條件（超過保留期且不在 hold 範圍）的筆數。 */
  deleted_rows: number;
  /** 刪除界限（ISO）：created_at < cutoff 才會刪。 */
  cutoff: string;
  /** 因租戶級 legal hold 排除的租戶數。 */
  held_tenants_excluded: number;
  policy_retention_days: number | null;
  purge_run_id: string;
}

/** POST /v1/admin/retention/purge — 手動觸發一次性 purge。
 *  參數為 query（category 預設 audit_logs、dry_run 預設 true＝只回筆數不實際刪除）。
 *  類別不存在 404；非 purge_job 類別／未設 retention_days／legal hold 中 400／409。 */
export function triggerRetentionPurge(
  opts: { category?: string; dry_run?: boolean } = {},
  token?: string,
): Promise<ApiPurgeOut> {
  const qs = new URLSearchParams();
  if (opts.category) qs.set('category', opts.category);
  if (opts.dry_run !== undefined) qs.set('dry_run', String(opts.dry_run));
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return request<ApiPurgeOut>(`/v1/admin/retention/purge${suffix}`, {
    method: 'POST',
    headers: authHeaders(token),
  });
}

/** 對應 GET /v1/admin/audit-logs/export 的單筆日誌（含 detail）。 */
export interface ApiAuditExportLog {
  id: string;
  tenant_id: string | null;
  actor: string;
  action: string;
  target: string | null;
  detail: Record<string, unknown>;
  created_at: string | null;
}

/** 對應 GET /v1/admin/audit-logs/export（format=json）回應。 */
export interface ApiAuditExportOut {
  count: number;
  logs: ApiAuditExportLog[];
}

/** 稽核匯出條件（时间范围、租戶、action、actor）。 */
export interface ApiAuditExportQuery {
  tenant_id?: string;
  action?: string;
  actor?: string;
  /** ISO 8601（含）；格式錯後端回 400。 */
  since?: string;
  /** ISO 8601；僅日期時視為該日終（exclusive）。 */
  until?: string;
  /** 1–10000，預設 1000。 */
  limit?: number;
}

/** GET /v1/admin/audit-logs/export（format=json）— 依條件匯出稽核日誌，
 *  供法律程序與外部稽核。 */
export function exportAuditLogs(
  query: ApiAuditExportQuery = {},
  token?: string,
): Promise<ApiAuditExportOut> {
  const qs = new URLSearchParams({ format: 'json' });
  if (query.tenant_id) qs.set('tenant_id', query.tenant_id);
  if (query.action) qs.set('action', query.action);
  if (query.actor) qs.set('actor', query.actor);
  if (query.since) qs.set('since', query.since);
  if (query.until) qs.set('until', query.until);
  if (query.limit !== undefined) qs.set('limit', String(query.limit));
  return request<ApiAuditExportOut>(`/v1/admin/audit-logs/export?${qs.toString()}`, {
    headers: authHeaders(token),
  });
}

/** GET /v1/admin/audit-logs/export（format=csv）— 匯出 CSV 文字
 *  （Content-Disposition: attachment; filename=audit-logs-export.csv）。
 *  回傳純文字，由呼叫端觸發瀏覽器下載。 */
export async function exportAuditLogsCsv(
  query: ApiAuditExportQuery = {},
  token?: string,
): Promise<string> {
  const qs = new URLSearchParams({ format: 'csv' });
  if (query.tenant_id) qs.set('tenant_id', query.tenant_id);
  if (query.action) qs.set('action', query.action);
  if (query.actor) qs.set('actor', query.actor);
  if (query.since) qs.set('since', query.since);
  if (query.until) qs.set('until', query.until);
  if (query.limit !== undefined) qs.set('limit', String(query.limit));
  const path = `/v1/admin/audit-logs/export?${qs.toString()}`;
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { Accept: 'text/csv', ...(authHeaders(token) ?? {}) },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') detail = body.detail;
    } catch {
      /* 非 JSON 回應體 */
    }
    throw new ApiError(res.status, detail, path);
  }
  return res.text();
}

// ---------- DNS／Route 53（backend/app/routers/dns.py，任務 1.39／0.14） ----------
// WORKPKG-BK2（2026-12-17）：前端接線。records 三條需營運者（require_operator）；
// zones 後端未要求 auth。Route53Error → 後端回 400（detail 为中文訊息）。

/** GET /v1/dns/zones 回應：三個委派 zona＋哪些是萬用記錄服務。 */
export interface ApiDnsZones {
  zones: string[];
  wildcard_zones: string[];
}

/** 對應 dns.py RecordIn／list_records 回傳項。 */
export interface ApiDnsRecord {
  name: string;
  type: string;
  values: string[];
  ttl: number;
}

/** POST /v1/dns/records 请求体（RecordIn）；name 可為裸 label 或 FQDN（後端補齊）。 */
export interface ApiDnsRecordIn {
  zone: string;
  name: string;
  type?: string;
  values: string[];
  ttl?: number;
}

/** GET /v1/dns/zones — 委派 zona 清單（不需 auth，仍帶 token 無妨）。 */
export function fetchDnsZones(token?: string): Promise<ApiDnsZones> {
  return request<ApiDnsZones>('/v1/dns/zones', { headers: authHeaders(token) });
}

/** GET /v1/dns/records?zone=… — 列出 zona 內記錄（需營運者）。 */
export function fetchDnsRecords(zone: string, token?: string): Promise<ApiDnsRecord[]> {
  const qs = new URLSearchParams({ zone });
  return request<ApiDnsRecord[]>(`/v1/dns/records?${qs.toString()}`, {
    headers: authHeaders(token),
  });
}

/** POST /v1/dns/records（201）— upsert 一筆記錄；寫入 audit dns.record.upsert。 */
export function upsertDnsRecord(body: ApiDnsRecordIn, token?: string): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>('/v1/dns/records', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify(body),
  });
}

/** DELETE /v1/dns/records?zone=&name=&type=（query 參數，無 body）— 刪除一筆記錄。 */
export function deleteDnsRecord(zone: string, name: string, type = 'A', token?: string): Promise<{ ok: boolean }> {
  const qs = new URLSearchParams({ zone, name, type });
  return request<{ ok: boolean }>(`/v1/dns/records?${qs.toString()}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  });
}

// ---------- 自訂網域（backend/app/routers/domains.py，任務 2.4） ----------
// WORKPKG-BK2（2026-12-17）：前端接線。全部 scoped 到登入租戶的一个應用。

/** 後端 models.DomainStatus 狀態機字串。 */
export type ApiDomainStatus = 'pending_verification' | 'verified' | 'active' | 'failed';

/** 對應 schemas.DomainOut。 */
export interface ApiDomain {
  id: string;
  tenant_id: string;
  app_id: string;
  domain: string;
  /** TXT 所有权验证 token（_hwyuan-verify.<domain> 的值）。 */
  verification_token: string;
  status: ApiDomainStatus;
  txt_verified_at: string | null;
  cname_verified_at: string | null;
  certificate_ref: string | null;
  /** PR6：ACM 憑證真實狀態（PENDING_VALIDATION/ISSUED/FAILED…）。 */
  cert_status?: string | null;
  /** PR6：尚未 SUCCESS 的 DNS validation CNAME（name/value），用戶需加到自己 DNS。 */
  cert_validation_name?: string | null;
  cert_validation_value?: string | null;
  /** PR6：用戶應指向的 CNAME 目標（平台入口，P1-2）。 */
  cname_target?: string;
  last_error: string | null;
  created_at: string;
}

/** 對應 schemas.DomainVerifyOut。 */
export interface ApiDomainVerifyOut {
  domain_id: string;
  domain: string;
  status: ApiDomainStatus;
  detail: string;
}

/** GET /v1/apps/{app_id}/domains — 列出应用的自訂網域（依建立時間排序）。 */
export function fetchAppDomains(appId: string, token?: string): Promise<ApiDomain[]> {
  return request<ApiDomain[]>(`/v1/apps/${encodeURIComponent(appId)}/domains`, {
    headers: authHeaders(token),
  });
}

/** POST /v1/apps/{app_id}/domains（201）— 新增綁定並開始驗證。
 *  422＝配額超限（QuotaViolation）、400＝格式不合法／已被綁定。 */
export function addAppDomain(appId: string, domain: string, token?: string): Promise<ApiDomain> {
  return request<ApiDomain>(`/v1/apps/${encodeURIComponent(appId)}/domains`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
    body: JSON.stringify({ domain }),
  });
}

/** POST /v1/apps/{app_id}/domains/{domain_id}:verify — 執行 TXT／CNAME 驗證。
 *  驗證結果不抛错：失敗写 last_error 並置 failed（回傳 200）。 */
export function verifyAppDomain(appId: string, domainId: string, token?: string): Promise<ApiDomainVerifyOut> {
  return request<ApiDomainVerifyOut>(
    `/v1/apps/${encodeURIComponent(appId)}/domains/${encodeURIComponent(domainId)}:verify`,
    { method: 'POST', headers: authHeaders(token) },
  );
}

/** DELETE /v1/apps/{app_id}/domains/{domain_id}（204）— 移除綁定。 */
export function deleteAppDomain(appId: string, domainId: string, token?: string): Promise<void> {
  return request<void>(`/v1/apps/${encodeURIComponent(appId)}/domains/${encodeURIComponent(domainId)}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  });
}

// ---------- WORKPKG-BK4（2026-12-17）：registry 憑證／租戶匯出／審計／metrics／方案詳情 ----------
// 後端契約：backend/app/routers/registry_credentials.py、registries.py、account.py、
// apps.py（metrics）、plans.py（detail）。BJ1 稽核列 79–82、71、97、48、74。

/** 對應 registry_credentials.RegistryCredentialStatus（API 永不回傳明文，僅狀態與 secret_ref）。 */
export interface ApiRegistryCredentialStatus {
  registry_id: string;
  secret_ref: string;
  exists: boolean;
  revoked: boolean;
}

/** 對應 registry_credentials.RegistryCredentialPut（明文只存入 Secrets Manager；DB 只留 secret_ref）。 */
export interface ApiRegistryCredentialPut {
  username: string;
  password: string;
}

/** GET /v1/registries/{registry_id}/credentials — 憑證狀態（404＝不存在或跨租戶）。 */
export function fetchRegistryCredentials(registryId: string, token?: string): Promise<ApiRegistryCredentialStatus> {
  return request<ApiRegistryCredentialStatus>(
    `/v1/registries/${encodeURIComponent(registryId)}/credentials`,
    { headers: authHeaders(token) },
  );
}

/** PUT /v1/registries/{registry_id}/credentials — 寫入／更新憑證（明文轉送 Secrets Manager；回應不含明文）。 */
export function putRegistryCredentials(
  registryId: string,
  payload: ApiRegistryCredentialPut,
  token?: string,
): Promise<ApiRegistryCredentialStatus> {
  return request<ApiRegistryCredentialStatus>(
    `/v1/registries/${encodeURIComponent(registryId)}/credentials`,
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', ...(authHeaders(token) ?? {}) },
      body: JSON.stringify(payload),
    },
  );
}

/** DELETE /v1/registries/{registry_id}/credentials — revoke 憑證（刪 SM secret＋清空 secret_ref；冪等）。
 *  revoke 後內部拉取路徑 resolve_credential() 拋出 CredentialUnavailable——「刪除後不能再用」。 */
export function deleteRegistryCredentials(registryId: string, token?: string): Promise<ApiRegistryCredentialStatus> {
  return request<ApiRegistryCredentialStatus>(
    `/v1/registries/${encodeURIComponent(registryId)}/credentials`,
    { method: 'DELETE', headers: authHeaders(token) },
  );
}

/** DELETE /v1/registries/{registry_id}（204）— 刪除私有 registry（404＝憑證不存在）。 */
export function deleteRegistry(registryId: string, token?: string): Promise<void> {
  return request<void>(`/v1/registries/${encodeURIComponent(registryId)}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  });
}

/** 對應 account.ExportOut（租戶自身資料匯出；絕不含任何明文秘密）。 */
export interface ApiExportOut {
  tenant: Record<string, unknown>;
  apps: Record<string, unknown>[];
  settings: Record<string, unknown>;
  audit_logs: Record<string, unknown>[];
  usage: Record<string, unknown>;
  builds: Record<string, unknown>[];
}

/** GET /v1/export — 租戶自身完整資料匯出（apps／settings／audit／usage／builds；404＝租戶尚未建立）。 */
export function fetchMyExport(token?: string): Promise<ApiExportOut> {
  return request<ApiExportOut>('/v1/export', { headers: authHeaders(token) });
}

/** 租戶自身稽核日誌單列（services/retention.py _audit_row）。 */
export interface ApiAuditLogRow {
  id: string;
  tenant_id: string;
  actor: string;
  action: string;
  target: string | null;
  detail: Record<string, unknown>;
  created_at: string | null;
}

/** 對應 GET /v1/tenants/me/audit-logs 回應外層。 */
export interface ApiMyAuditLogsOut {
  tenant_id: string;
  count: number;
  logs: ApiAuditLogRow[];
}

/** GET /v1/tenants/me/audit-logs?limit= — 租戶自身稽核紀錄（limit 上限 1000；404＝租戶尚未建立）。 */
export function fetchMyAuditLogs(limit = 100, token?: string): Promise<ApiMyAuditLogsOut> {
  return request<ApiMyAuditLogsOut>(`/v1/tenants/me/audit-logs?limit=${limit}`, {
    headers: authHeaders(token),
  });
}

/** 對應 schemas.MetricsPoint（單一計費週期聚合點；源自 usage_records，非即時叢集指標）。 */
export interface ApiMetricsPoint {
  period_start: string;
  period_end: string;
  cpu_core_hours: number;
  memory_gb_hours: number;
  storage_gb_hours: number;
  network_gb: number;
  cost_cents: number;
}

/** 對應 schemas.AppMetricsOut（GET /v1/apps/{id}/metrics）。 */
export interface ApiAppMetricsOut {
  app_id: string;
  app_name: string;
  status: BackendAppStatus;
  window_start: string;
  window_end: string;
  days: number;
  allocation: {
    replicas?: number;
    cpu_millicores?: number;
    memory_mb?: number;
    persistent?: boolean;
    mode?: string;
    [key: string]: unknown;
  };
  totals: ApiUsageTotals;
  series: ApiMetricsPoint[];
}

/** GET /v1/apps/{app_id}/metrics?days= — 計費週期用量聚合序列（days 1–365，預設 30；404＝應用不存在）。
 *  注意：portal reads its own DB only（usage_records），非即時叢集指標。 */
export function fetchAppMetrics(appId: string, days = 30, token?: string): Promise<ApiAppMetricsOut> {
  return request<ApiAppMetricsOut>(
    `/v1/apps/${encodeURIComponent(appId)}/metrics?days=${days}`,
    { headers: authHeaders(token) },
  );
}

/** GET /v1/plans/{plan_id} — 單一方案詳情（公開端點；404＝方案不存在，不猜測、不 fallback）。 */
export function fetchPlanDetail(planId: string, token?: string): Promise<ApiPlan> {
  return request<ApiPlan>(`/v1/plans/${encodeURIComponent(planId)}`, { headers: authHeaders(token) });
}
