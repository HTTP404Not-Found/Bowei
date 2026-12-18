'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { load as yamlLoad } from 'js-yaml';
import AppShell from '@/components/AppShell';
import { Dialog, Empty, Loading, Notice, PageHead, Section, Stats, Status, fmtDate } from '@/components/ui';
import {
  convertComposeAdvanced,
  // WORKPKG-BK5：dead 函式接回 UI（基本轉換＋僅驗證）
  convertCompose,
  validateCompose,
  createStack,
  fetchStacks,
  fetchStack,
  fetchStackComposeYaml,
  deleteStack,
  diffStack,
  updateStack,
  resolveImageRef,
  ApiError,
  type ApiStack,
  type ComposeEntry,
  type ComposeValidateOut,
  type StackConvertOut,
  type ImageResolveOut,
  type StackDiffOut,
  type StackUpdatePayload,
} from '@/lib/api';
import { findComposeVars, interpolateCompose, parseDotenv } from '@/lib/dotenv';

/**
 * Compose 部署：貼上或上傳 compose（YAML／JSON）＋選填 .env。
 * 檢查並轉換 POST /v1/stacks:convert-advanced（含報告）；只驗證 POST /v1/stacks:validate；
 * 建立 POST /v1/stacks；清單 GET /v1/stacks；匯出 GET /v1/stacks/{id}/compose.yaml；
 * 比對 POST /v1/stacks/{id}:diff；更新 PATCH /v1/stacks/{id}:update；刪除 DELETE /v1/stacks/{id}。
 * 映像以同源 /api/image-resolve 自動查詢 digest、大小、架構。
 */

/** 可照抄範例（WORKPKG-BI1：nginx＋redis＋mariadb 三服務）。
 *  三個映像都在 Docker Hub 可解析——載入後「映像解析」區會自動顯示真 digest。 */
const SAMPLE = `services:
  web:
    image: nginx:1.27
    ports:
      - "80:80"
    depends_on:
      - cache
      - db
  cache:
    image: redis:7-alpine
  db:
    image: mariadb:11
    environment:
      - MARIADB_ROOT_PASSWORD=\${DB_PASSWORD}
    volumes:
      - db-data:/var/lib/mysql
volumes:
  db-data:
`;

/** 自動映像解析的每個映像狀態（WORKPKG-BI1）。 */
type ResolveState =
  | { status: 'pending' }
  | { status: 'ok'; data: ImageResolveOut }
  | { status: 'error'; message: string };

/** compose 內一個服務的映像與容器埠（自動解析用）。 */
interface ComposeImageService {
  name: string;
  image: string;
  ports: number[];
}

/** 從 compose 文字抽出各服務的 image 與容器埠；YAML 不完整時回空array（不阻擋輸入）。 */
function extractComposeServices(text: string): ComposeImageService[] {
  if (!text.trim()) return [];
  try {
    const parsed = yamlLoad(text) as { services?: Record<string, unknown> } | null;
    const services = parsed && typeof parsed === 'object' ? parsed.services : null;
    if (!services || typeof services !== 'object') return [];
    const out: ComposeImageService[] = [];
    for (const [name, svc] of Object.entries(services)) {
      if (!svc || typeof svc !== 'object') continue;
      const image = (svc as Record<string, unknown>).image;
      if (typeof image !== 'string' || !image.trim()) continue;
      out.push({ name, image: image.trim(), ports: extractPorts((svc as Record<string, unknown>).ports) });
    }
    return out;
  } catch {
    return [];
  }
}

/** 連接埠可為數字、"80:80"、"8000:80/tcp" 或 {published,target}；取容器端埠。 */
function extractPorts(ports: unknown): number[] {
  if (!Array.isArray(ports)) return [];
  const out: number[] = [];
  for (const p of ports) {
    let container: string | number | undefined;
    if (typeof p === 'number') container = p;
    else if (typeof p === 'string') {
      const first = p.split('/')[0];
      container = first.includes(':') ? first.slice(first.lastIndexOf(':') + 1) : first;
    } else if (p && typeof p === 'object') {
      container = (p as { target?: string | number }).target;
    }
    const n = Number(container);
    if (Number.isInteger(n) && n > 0 && n <= 65535) out.push(n);
  }
  return out;
}

/** digest 縮短顯示（完整值放 title）。 */
function shortDigest(digest: string): string {
  return digest.length > 20 ? `${digest.slice(0, 19)}…` : digest;
}

/** 常見埠推測對外類型（畫面 1-E：3306、5432、6379 預設不對外）。 */
function guessPortExposure(containerPort: number): 'http' | 'tcp' | 'udp' | 'none' {
  if ([80, 443, 8080, 8000, 3000, 5000, 8888].includes(containerPort)) return 'http';
  if ([3306, 5432, 6379, 27017, 9200].includes(containerPort)) return 'none';
  return 'tcp';
}

const STATUS_LABEL: Record<string, string> = {
  mapped: '已對應',
  adjusted: '已調整',
  noted: '提醒',
  blocked: '阻擋',
};
const ENTRY_TONE: Record<string, 'on' | 'busy' | 'warn' | 'down'> = {
  mapped: 'on',
  adjusted: 'busy',
  noted: 'warn',
  blocked: 'down',
};

const EXPOSURE_LABEL: Record<string, string> = {
  http: 'HTTP',
  tcp: 'TCP',
  udp: 'UDP',
  none: '不對外',
};

/** 後端目前建立堆疊後狀態即為 active（尚未接上實際部署），顯示為「已建立」。 */
const STACK_STATUS: Record<string, string> = {
  active: '已建立',
  pending: '等待部署',
  deploying: '部署中',
  error: '失敗',
};

export default function ComposePage() {
  const [stackName, setStackName] = useState('');
  const [composeText, setComposeText] = useState('');
  const [envText, setEnvText] = useState('');
  const [busy, setBusy] = useState(false);
  const [convertError, setConvertError] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  // WORKPKG-BK5：POST /v1/stacks:validate（僅驗證）與 POST /v1/stacks:convert（基本轉換）結果
  const [validation, setValidation] = useState<ComposeValidateOut | null>(null);
  const [plainConvert, setPlainConvert] = useState<StackConvertOut | null>(null);
  const [validateError, setValidateError] = useState<string | null>(null);

  // 轉換報告（convert-advanced）
  const [entries, setEntries] = useState<ComposeEntry[] | null>(null);
  const [convertedServices, setConvertedServices] = useState<
    { name: string; image: string; replicas: number; cpu_millicores: number; memory_mb: number; containerPorts: number[] }[]
  >([]);
  // 報告區的連接埠類型／方案選擇（key: `${service}:${port}`）
  const [portExposure, setPortExposure] = useState<Record<string, string>>({});
  const [servicePlans, setServicePlans] = useState<Record<string, string>>({});

  const [stacks, setStacks] = useState<ApiStack[] | null>(null);
  const [stacksError, setStacksError] = useState<string | null>(null);
  // WORKPKG-BK3：堆疊定義編輯（diff／update）
  const [editStack, setEditStack] = useState<ApiStack | null>(null);
  const [editJson, setEditJson] = useState('');
  const [editBusy, setEditBusy] = useState(false);
  const [editMsg, setEditMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [diffResult, setDiffResult] = useState<StackDiffOut | null>(null);
  const composeFileRef = useRef<HTMLInputElement>(null);
  const envFileRef = useRef<HTMLInputElement>(null);

  // WORKPKG-BI1：自動映像解析狀態（效果在本檔稍後、interpolated 推導之後）
  const [imageServices, setImageServices] = useState<ComposeImageService[]>([]);
  const [imageResolving, setImageResolving] = useState(false);
  const [imageResolveResults, setImageResolveResults] = useState<Record<string, ResolveState>>({});
  const [sampleCopied, setSampleCopied] = useState(false);
  const resolveSeqRef = useRef(0);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await fetchStacks();
        if (!cancelled) setStacks(list);
      } catch (e) {
        if (cancelled) return;
        setStacksError(e instanceof ApiError && e.status === 401 ? '登入後才能看到你的堆疊。' : e instanceof Error ? e.message : '無法載入堆疊。');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  /** .env 解析結果與變數插入結果（每次 render 由 composeText／envText 推導）。 */
  const env = useMemo(() => parseDotenv(envText), [envText]);
  const interpolated = useMemo(() => interpolateCompose(composeText, env), [composeText, env]);
  const detectedVars = useMemo(() => findComposeVars(composeText), [composeText]);

  /** 解析 compose 文字（YAML 或 JSON；已插入 .env 值）。 */
  function parseCompose(): Record<string, unknown> | null {
    const text = interpolated.text.trim();
    if (!text) return null;
    try {
      const parsed = yamlLoad(text);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        return parsed as Record<string, unknown>;
      }
      setConvertError('compose 內容格式不對：最外層應該有 services。');
      return null;
    } catch (e) {
      setConvertError(e instanceof Error ? `YAML 格式錯誤：${e.message}` : 'YAML 格式錯誤。');
      return null;
    }
  }

  // WORKPKG-BI1：compose 文字變化（貼上／載入範例／上傳檔）後，去抖動 600ms
  // 自動抽出各服務 image 並解析（GET /api/image-resolve——伺服端代理 Docker Hub／
  // ghcr.io registry metadata，回真 digest、大小、架構；同源避免瀏覽器 CORS）。
  useEffect(() => {
    const services = extractComposeServices(interpolated.text);
    setImageServices(services);
    const uniqueImages = [...new Set(services.map((s) => s.image))];
    if (uniqueImages.length === 0) {
      setImageResolveResults({});
      setImageResolving(false);
      return;
    }
    const timer = setTimeout(async () => {
      const seq = ++resolveSeqRef.current;
      setImageResolving(true);
      // 先標記 pending（保留既有 ok 結果避免閃爍；error 重試）
      setImageResolveResults((prev) => {
        const next = { ...prev };
        for (const img of uniqueImages) {
          if (!(img in next) || next[img].status === 'error') next[img] = { status: 'pending' };
        }
        return next;
      });
      await Promise.all(
        uniqueImages.map(async (img) => {
          try {
            const data = await resolveImageRef(img);
            if (resolveSeqRef.current !== seq) return;
            setImageResolveResults((prev) => ({ ...prev, [img]: { status: 'ok', data } }));
          } catch (e) {
            if (resolveSeqRef.current !== seq) return;
            setImageResolveResults((prev) => ({
              ...prev,
              [img]: { status: 'error', message: e instanceof Error ? e.message : '找不到映像' },
            }));
          }
        }),
      );
      if (resolveSeqRef.current === seq) setImageResolving(false);
    }, 600);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [interpolated.text]);

  /** 複製範例到剪貼簿（WORKPKG-BI1）。 */
  async function copySample() {
    try {
      await navigator.clipboard.writeText(SAMPLE);
      setSampleCopied(true);
      setTimeout(() => setSampleCopied(false), 2000);
    } catch {
      setMsg({ ok: false, text: '無法複製，請手動選取範例文字。' });
    }
  }

  function handleComposeFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setComposeText(String(reader.result ?? ''));
    reader.onerror = () => setConvertError('讀不到這個檔案。');
    reader.readAsText(file);
  }

  function handleEnvFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setEnvText(String(reader.result ?? ''));
    reader.onerror = () => setConvertError('讀不到這個 .env 檔案。');
    reader.readAsText(file);
  }

  /** 轉換並檢查：convert-advanced（含報告）。 */
  async function handleConvert() {
    setBusy(true);
    setConvertError(null);
    setMsg(null);
    setEntries(null);
    setConvertedServices([]);
    const compose = parseCompose();
    if (!compose) {
      setBusy(false);
      return;
    }
    try {
      const out = await convertComposeAdvanced(compose);
      setEntries(out.entries);
      // container_ports 不在 StackServiceIn 型別內，但 advanced 轉換會輸出
      const rawServices = (out.definition.services ?? []) as unknown as Record<string, unknown>[];
      setConvertedServices(
        rawServices.map((s) => ({
          name: String(s.name ?? ''),
          image: String(s.image ?? ''),
          replicas: Number(s.replicas ?? 1),
          cpu_millicores: Number(s.cpu_millicores ?? 250),
          memory_mb: Number(s.memory_mb ?? 256),
          containerPorts: Array.isArray(s.container_ports) ? (s.container_ports as number[]) : [],
        })),
      );
      // 初始化連接埠類型預設（依常見埠推測）
      setPortExposure((prev) => {
        const next = { ...prev };
        for (const s of rawServices) {
          const ports = Array.isArray(s.container_ports) ? (s.container_ports as number[]) : [];
          for (const p of ports) {
            const key = `${s.name}:${p}`;
            if (!(key in next)) next[key] = guessPortExposure(p);
          }
        }
        return next;
      });
    } catch (e) {
      setConvertError(e instanceof Error ? e.message : '轉換失敗，請稍後再試。');
    } finally {
      setBusy(false);
    }
  }

  const hasBlocked = (entries ?? []).some((e) => e.status === 'blocked');

  /** WORKPKG-BK5：僅驗證（POST /v1/stacks:validate）——不做轉換、不建堆疊，只回驗證報告。 */
  async function handleValidate() {
    setBusy(true);
    setConvertError(null);
    setMsg(null);
    setValidateError(null);
    setValidation(null);
    setPlainConvert(null);
    const compose = parseCompose();
    if (!compose) {
      setBusy(false);
      return;
    }
    try {
      const out = await validateCompose(compose);
      setValidation(out);
    } catch (e) {
      setValidateError(e instanceof Error ? e.message : '驗證失敗。');
    } finally {
      setBusy(false);
    }
  }

  /** WORKPKG-BK5：基本轉換（POST /v1/stacks:convert）——docker-compose JSON → stack 定義
   *  （與 convert-advanced 互補：無轉換報告、無阻擋判定，供快速預覽定義）。 */
  async function handlePlainConvert() {
    setBusy(true);
    setConvertError(null);
    setMsg(null);
    setValidateError(null);
    setValidation(null);
    setPlainConvert(null);
    const compose = parseCompose();
    if (!compose) {
      setBusy(false);
      return;
    }
    try {
      const out = await convertCompose(compose);
      setPlainConvert(out);
      setMsg({ ok: true, text: `轉換完成：${out.services?.length ?? 0} 個服務、${out.volumes?.length ?? 0} 個儲存空間。` });
    } catch (e) {
      setValidateError(e instanceof Error ? e.message : '轉換失敗。');
    } finally {
      setBusy(false);
    }
  }

  async function handleCreate() {
    if (!stackName.trim()) {
      setMsg({ ok: false, text: '請先填寫堆疊名稱。' });
      return;
    }
    setBusy(true);
    setConvertError(null);
    setMsg(null);
    const compose = parseCompose();
    if (!compose) {
      setBusy(false);
      return;
    }
    try {
      const out = await convertComposeAdvanced(compose);
      if (out.entries.some((e) => e.status === 'blocked')) {
        setMsg({ ok: false, text: '還有阻擋項目，請先修改 compose。' });
        setBusy(false);
        return;
      }
      const created = await createStack({
        name: stackName.trim(),
        services: out.definition.services,
        volumes: out.definition.volumes,
      });
      // WORKPKG-BZ7：部署非同步（202＋task id）——輪詢 status pending → running／error。
      setMsg({ ok: true, text: `✓ 堆疊已建立，背景部署中（id：${created.id}，任務：${created.deployment_id}）` });
      const deadline = Date.now() + 150_000;
      let current: ApiStack = created;
      while (Date.now() < deadline) {
        await new Promise((r) => setTimeout(r, 3000));
        current = await fetchStack(created.id).catch(() => current);
        if (current.status === 'running' || current.status === 'error') break;
      }
      setMsg(
        current.status === 'running'
          ? { ok: true, text: `✓ 堆疊部署完成（id：${current.id}）` }
          : current.status === 'error'
            ? { ok: false, text: `✗ 堆疊部署失敗（id：${current.id}）——請查看部署任務明細` }
            : { ok: true, text: `部署仍在進行（id：${current.id}，狀態：${current.status}）` },
      );
      setMsg({ ok: true, text: `✓ 堆疊已建立（id：${created.id}，狀態：${created.status}）` });
      const list = await fetchStacks().catch(() => null);
      if (list) setStacks(list);
    } catch (e) {
      const text = e instanceof ApiError && e.status === 401
        ? '登入已失效，請重新登入後再建立。'
        : e instanceof Error
          ? `建立失敗：${e.message}`
          : '建立失敗。';
      setMsg({ ok: false, text });
    } finally {
      setBusy(false);
    }
  }

  async function handleExportCompose(stack: ApiStack) {
    try {
      const yaml = await fetchStackComposeYaml(stack.id);
      const blob = new Blob([yaml], { type: 'text/yaml;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${stack.name}-compose.yaml`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? `匯出失敗：${e.message}` : '匯出失敗。' });
    }
  }

  async function handleDelete(stack: ApiStack) {
    const def = stack.definition as { volumes?: unknown[] };
    const hasPersistent = Array.isArray(def?.volumes) && def.volumes.length > 0;
    const ok = window.confirm(
      hasPersistent
        ? `確定刪除堆疊「${stack.name}」？裡面的儲存空間資料也會一併刪除，無法復原。`
        : `確定刪除堆疊「${stack.name}」？`,
    );
    if (!ok) return;
    try {
      await deleteStack(stack.id, hasPersistent);
      setStacks((prev) => (prev ?? []).filter((s) => s.id !== stack.id));
      setMsg({ ok: true, text: `已刪除堆疊「${stack.name}」。` });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? `刪除失敗：${e.message}` : '刪除失敗。' });
    }
  }

  // ---------- WORKPKG-BK3：堆疊 diff／update ----------

  /** 開啟編輯器：把堆疊 definition 的 services／volumes 轉成可編輯 JSON。 */
  function openStackEditor(s: ApiStack) {
    const def = s.definition as { services?: unknown[]; volumes?: unknown[] };
    setEditStack(s);
    setEditJson(JSON.stringify({ services: def?.services ?? [], volumes: def?.volumes ?? [] }, null, 2));
    setEditMsg(null);
    setDiffResult(null);
  }

  /** 解析編輯器 JSON → StackUpdatePayload；失敗回 null 並顯示訊息。 */
  function parseEditPayload(): StackUpdatePayload | null {
    let parsed: unknown;
    try {
      parsed = JSON.parse(editJson);
    } catch (e) {
      setEditMsg({ ok: false, text: `JSON 格式錯誤：${e instanceof Error ? e.message : String(e)}` });
      return null;
    }
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      setEditMsg({ ok: false, text: '格式須為 {"services": [...], "volumes": [...]} 物件。' });
      return null;
    }
    const obj = parsed as { services?: unknown; volumes?: unknown };
    if (obj.services !== undefined && (!Array.isArray(obj.services) || obj.services.length === 0)) {
      setEditMsg({ ok: false, text: 'services 至少要有一個服務；只想改儲存空間時，請刪掉 services 欄位。' });
      return null;
    }
    if (obj.volumes !== undefined && !Array.isArray(obj.volumes)) {
      setEditMsg({ ok: false, text: 'volumes 須為陣列。' });
      return null;
    }
    setEditMsg(null);
    return {
      services: obj.services as StackUpdatePayload['services'],
      volumes: obj.volumes as StackUpdatePayload['volumes'],
    };
  }

  /** POST /v1/stacks/{id}:diff — 預覽變更（不落庫）。 */
  async function handleDiff() {
    if (!editStack) return;
    const payload = parseEditPayload();
    if (!payload) return;
    setEditBusy(true);
    try {
      const d = await diffStack(editStack.id, payload);
      setDiffResult(d);
      const total = d.added.length + d.removed.length + d.changed.length + d.volume_added.length + d.volume_removed.length;
      setEditMsg({ ok: true, text: total === 0 ? '沒有變更。' : `共 ${total} 項變更：` });
    } catch (e) {
      setEditMsg({ ok: false, text: e instanceof Error ? `比對失敗：${e.message}` : '比對失敗。' });
    } finally {
      setEditBusy(false);
    }
  }

  /** PATCH /v1/stacks/{id}:update — 套用變更（含 confirm）。 */
  async function handleUpdate() {
    if (!editStack) return;
    const payload = parseEditPayload();
    if (!payload) return;
    const ok = window.confirm(`確定套用到堆疊「${editStack.name}」？`);
    if (!ok) return;
    setEditBusy(true);
    try {
      const updated = await updateStack(editStack.id, payload);
      setStacks((prev) => (prev ?? []).map((s) => (s.id === updated.id ? updated : s)));
      setEditMsg({ ok: true, text: `已更新「${updated.name}」。` });
      setDiffResult(null);
    } catch (e) {
      setEditMsg({ ok: false, text: e instanceof Error ? `更新失敗：${e.message}` : '更新失敗。' });
    } finally {
      setEditBusy(false);
    }
  }

  const grouped = useMemo(() => {
    const g: Record<string, ComposeEntry[]> = { blocked: [], adjusted: [], noted: [], mapped: [] };
    for (const e of entries ?? []) {
      (g[e.status] ??= []).push(e);
    }
    return g;
  }, [entries]);


  const resolvedCount = imageServices.filter((s) => imageResolveResults[s.image]?.status === 'ok').length;

  return (
    <AppShell>
      <PageHead
        title="Compose 部署"
        lead="貼上 docker-compose.yml，平台會逐一檢查每個服務，轉換成一個可以部署的堆疊。"
      />

      <Section flush>
        <div className="split">
          <div className="stack">
            <div className="row row--top">
              <div className="field grow">
                <label htmlFor="stack-name">堆疊名稱</label>
                <input id="stack-name" value={stackName} onChange={(e) => setStackName(e.target.value)} placeholder="例如 blog、shop" autoComplete="off" spellCheck={false} />
                <span className="field__hint">
                  每個對外服務的網址會是 <span className="mono">服務-{stackName.trim() || '堆疊名稱'}-帳號.apps.hwyuan.uk</span>
                </span>
              </div>
              <div className="field">
                <span className="field__label" aria-hidden="true">&nbsp;</span>
                <button type="button" className="btn btn--quiet" onClick={() => composeFileRef.current?.click()}>
                  上傳檔案
                </button>
                <input ref={composeFileRef} type="file" accept=".yaml,.yml,.json" onChange={handleComposeFile} hidden />
              </div>
            </div>

            <div className="field">
              <label htmlFor="compose-text">docker-compose.yml</label>
              <textarea
                id="compose-text"
                value={composeText}
                placeholder={'貼上你的 docker-compose.yml，或按右側範例的「載入」。'}
                onChange={(e) => setComposeText(e.target.value)}
                rows={18}
                spellCheck={false}
              />
            </div>

            <details className="disclosure" open={detectedVars.length > 0}>
              <summary>
                環境變數（.env）
                {interpolated.missing.length > 0 && <span className="tag tag--ink">還有 {interpolated.missing.length} 個沒填</span>}
              </summary>
              <div className="disclosure__body stack">
                <p className="caption muted">
                  {detectedVars.length > 0 ? (
                    <>
                      compose 用到這些變數：<span className="mono">{detectedVars.join('、')}</span>
                    </>
                  ) : (
                    'compose 裡沒有用到 ${VAR} 變數。'
                  )}
                </p>
                <textarea
                  aria-label=".env 內容"
                  value={envText}
                  onChange={(e) => setEnvText(e.target.value)}
                  rows={4}
                  placeholder={'DB_PASSWORD=請改成你的密碼'}
                  spellCheck={false}
                />
                <div className="row">
                  <button type="button" className="btn btn--quiet btn--small" onClick={() => envFileRef.current?.click()}>
                    上傳 .env
                  </button>
                  <input ref={envFileRef} type="file" accept=".env,.txt" onChange={handleEnvFile} hidden />
                  {interpolated.provided.length > 0 && (
                    <Status tone="on">已帶入 {interpolated.provided.join('、')}</Status>
                  )}
                </div>
                {interpolated.missing.length > 0 && (
                  <Notice tone="warn">
                    還沒有值：<span className="mono">{interpolated.missing.join('、')}</span>。請在上面填寫，或在 compose 裡用 <span className="mono">{'${VAR:-預設值}'}</span>。
                  </Notice>
                )}
              </div>
            </details>

            <div className="form-actions">
              <button type="button" className="btn" onClick={handleConvert} disabled={busy}>
                {busy ? '檢查中…' : '檢查並轉換'}
              </button>
              <button type="button" className="btn btn--ghost" onClick={handleCreate} disabled={busy || hasBlocked || !entries}>
                建立堆疊
              </button>
              <button type="button" className="linkbtn caption" onClick={handleValidate} disabled={busy}>
                只驗證格式
              </button>
            </div>
            {!entries && <p className="caption muted">先檢查並轉換，確認沒有阻擋項目後再建立堆疊。</p>}
            {convertError && <Notice tone="err">{convertError}</Notice>}
            {msg && <Notice tone={msg.ok ? 'ok' : 'err'}>{msg.text}</Notice>}
            {validateError && <Notice tone="err">{validateError}</Notice>}
            {validation && (
              <Notice tone={validation.ok ? 'ok' : 'err'}>
                <p>{validation.ok ? '格式正確，可以轉換。' : `有 ${validation.blocked?.length ?? 0} 個項目無法支援：`}</p>
                {(validation.blocked?.length ?? 0) > 0 && (
                  <ul>
                    {validation.blocked.map((e, i) => (
                      <li key={i}>
                        <span className="mono">{e.service}.{e.field}</span>：{e.detail}
                      </li>
                    ))}
                  </ul>
                )}
              </Notice>
            )}
          </div>

          <aside className="panel stack">
            <div className="row row--between">
              <h3>範例</h3>
              <div className="row row--tight">
                <button type="button" className="btn btn--quiet btn--small" onClick={copySample}>
                  {sampleCopied ? '已複製' : '複製'}
                </button>
                <button
                  type="button"
                  className="btn btn--quiet btn--small"
                  onClick={() => {
                    setComposeText(SAMPLE);
                    setConvertError(null);
                  }}
                >
                  載入
                </button>
              </div>
            </div>
            <p className="caption muted">網站＋快取＋資料庫，三個服務。</p>
            <pre className="codeblock">{SAMPLE}</pre>
            <p className="caption muted">目前不支援上傳整個專案壓縮檔，所以相對路徑掛載、env_file 和 secrets 檔案無法使用。</p>
          </aside>
        </div>
      </Section>

      <Section
        title="映像"
        hint="從 compose 讀出每個服務的映像，並向 registry 查詢版本與大小。"
        actions={imageServices.length > 0 ? <span className="caption muted">{imageResolving ? '查詢中…' : `${resolvedCount}／${imageServices.length} 個已確認`}</span> : undefined}
      >
        {imageServices.length === 0 ? (
          <p className="muted caption">compose 裡還沒有含 image 的服務。</p>
        ) : (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>服務</th>
                  <th>映像</th>
                  <th>Digest</th>
                  <th className="num">大小</th>
                  <th>架構</th>
                  <th>連接埠</th>
                  <th>狀態</th>
                </tr>
              </thead>
              <tbody>
                {imageServices.map((s) => {
                  const st = imageResolveResults[s.image];
                  const archs =
                    st?.status === 'ok'
                      ? (st.data.architectures ?? []).map((a) => a.architecture).filter((a) => a && a !== 'unknown')
                      : [];
                  return (
                    <tr key={s.name}>
                      <td className="strong">{s.name}</td>
                      <td className="mono">{s.image}</td>
                      <td>
                        {st?.status === 'ok' && st.data.digest ? (
                          <span className="mono" title={st.data.digest}>
                            {shortDigest(st.data.digest)}
                          </span>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td className="num nowrap">
                        {st?.status === 'ok' && st.data.size_bytes ? `${(st.data.size_bytes / 1024 / 1024).toFixed(1)} MiB` : '—'}
                      </td>
                      <td>{archs.length ? archs.join('、') : '—'}</td>
                      <td className="nowrap">
                        {s.ports.length > 0
                          ? s.ports.map((p) => `${p}（${EXPOSURE_LABEL[guessPortExposure(p)]}）`).join('、')
                          : <span className="muted">不對外</span>}
                      </td>
                      <td>
                        {st?.status === 'ok' ? (
                          <Status tone="on">已確認</Status>
                        ) : st?.status === 'error' ? (
                          <span title={st.message}>
                            <Status tone="down">找不到</Status>
                          </span>
                        ) : (
                          <Status tone="busy">查詢中</Status>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      {entries && (
        <Section
          title="檢查結果"
          actions={hasBlocked ? <Status tone="down">有阻擋項目，不能建立</Status> : <Status tone="on">可以建立</Status>}
        >
          <div className="stack">
            <Stats
              items={[
                { label: '服務', value: convertedServices.length },
                { label: '阻擋', value: grouped.blocked.length, note: '必須修改' },
                { label: '已調整', value: grouped.adjusted.length, note: '平台自動改寫' },
                { label: '提醒', value: grouped.noted.length, note: '可以部署，但請留意' },
              ]}
            />
            {convertedServices.length > 0 && (
              <div className="table-scroll">
                <table className="table">
                  <thead>
                    <tr>
                      <th>服務</th>
                      <th>映像</th>
                      <th className="num">副本</th>
                      <th className="num">CPU</th>
                      <th className="num">記憶體</th>
                      <th>對外</th>
                    </tr>
                  </thead>
                  <tbody>
                    {convertedServices.map((s) => (
                      <tr key={s.name}>
                        <td className="strong">{s.name}</td>
                        <td className="mono">{s.image}</td>
                        <td className="num">{s.replicas}</td>
                        <td className="num nowrap">{s.cpu_millicores / 1000} vCPU</td>
                        <td className="num nowrap">{s.memory_mb} MiB</td>
                        <td>
                          {s.containerPorts.length === 0 ? (
                            <span className="muted">只在堆疊內部使用</span>
                          ) : (
                            s.containerPorts.map((p) => `${p}（${EXPOSURE_LABEL[portExposure[`${s.name}:${p}`] ?? guessPortExposure(p)]}）`).join('、')
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {(['blocked', 'adjusted', 'noted', 'mapped'] as const).map((status) =>
              (grouped[status]?.length ?? 0) > 0 ? (
                <details key={status} className="disclosure" open={status === 'blocked' || status === 'adjusted'}>
                  <summary>
                    <Status tone={ENTRY_TONE[status]}>
                      {STATUS_LABEL[status]}（{grouped[status].length}）
                    </Status>
                  </summary>
                  <ul className="disclosure__body caption">
                    {grouped[status].map((e, i) => (
                      <li key={i}>
                        <span className="mono">{e.service ? `${e.service}.${e.field}` : e.field}</span>：{e.detail}
                      </li>
                    ))}
                  </ul>
                </details>
              ) : null,
            )}
          </div>
        </Section>
      )}

      <Section title="我的堆疊" hint="建立過的堆疊。可以編輯定義、匯出成 compose 檔或刪除。">
        {stacksError && <Notice tone="err">{stacksError}</Notice>}
        {!stacks && !stacksError && <Loading />}
        {stacks && stacks.length === 0 && <Empty title="還沒有堆疊">在上方貼上 compose，檢查後建立第一個堆疊。</Empty>}
        {stacks && stacks.length > 0 && (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>名稱</th>
                  <th className="num">服務</th>
                  <th>狀態</th>
                  <th>最後更新</th>
                  <th className="actions">
                    <span className="sr-only">操作</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {stacks.map((s) => {
                  const def = s.definition as { services?: unknown[] };
                  return (
                    <tr key={s.id}>
                      <td className="strong">{s.name}</td>
                      <td className="num">{Array.isArray(def?.services) ? def.services.length : '—'}</td>
                      <td>
                        <Status tone={s.status === 'active' ? 'on' : s.status === 'error' ? 'down' : 'busy'}>
                          {STACK_STATUS[s.status] ?? s.status}
                        </Status>
                      </td>
                      <td className="nowrap tnum">{fmtDate(s.updated_at)}</td>
                      <td className="actions">
                        <button type="button" className="linkbtn" onClick={() => openStackEditor(s)}>
                          編輯
                        </button>
                        <button type="button" className="linkbtn" onClick={() => handleExportCompose(s)}>
                          匯出
                        </button>
                        <button type="button" className="linkbtn linkbtn--danger" onClick={() => handleDelete(s)}>
                          刪除
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      {editStack && (
        <Dialog
          title={`編輯「${editStack.name}」`}
          onClose={() => {
            setEditStack(null);
            setDiffResult(null);
            setEditMsg(null);
          }}
        >
          <div className="stack">
            <p className="caption muted">
              以 JSON 編輯服務與儲存空間。先「比對變更」確認差異，再套用。只想改儲存空間時，可以刪掉 services 欄位。
            </p>
            <textarea aria-label="堆疊定義" value={editJson} onChange={(e) => setEditJson(e.target.value)} rows={14} spellCheck={false} />
            <div className="form-actions">
              <button type="button" className="btn btn--ghost" onClick={handleDiff} disabled={editBusy}>
                比對變更
              </button>
              <button type="button" className="btn" onClick={handleUpdate} disabled={editBusy}>
                套用
              </button>
              {editBusy && <span className="caption muted">處理中…</span>}
            </div>
            {editMsg && <Notice tone={editMsg.ok ? 'ok' : 'err'}>{editMsg.text}</Notice>}
            {diffResult && (
              <ul className="caption">
                {diffResult.added.map((n) => (
                  <li key={`a-${n}`}>
                    新增服務 <span className="mono">{n}</span>
                  </li>
                ))}
                {diffResult.removed.map((n) => (
                  <li key={`r-${n}`}>
                    移除服務 <span className="mono">{n}</span>
                  </li>
                ))}
                {diffResult.changed.map((c, i) => (
                  <li key={`c-${i}`}>
                    修改服務 <span className="mono">{String(c.name ?? '?')}</span>
                  </li>
                ))}
                {diffResult.volume_added.map((n) => (
                  <li key={`va-${n}`}>
                    新增儲存空間 <span className="mono">{n}</span>
                  </li>
                ))}
                {diffResult.volume_removed.map((n) => (
                  <li key={`vr-${n}`}>
                    移除儲存空間 <span className="mono">{n}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Dialog>
      )}
    </AppShell>
  );
}
