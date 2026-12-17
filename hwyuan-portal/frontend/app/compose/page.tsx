'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { load as yamlLoad } from 'js-yaml';
import AppShell from '@/components/AppShell';
import {
  convertComposeAdvanced,
  // WORKPKG-BK5：dead 函式接回 UI（基本轉換＋僅驗證）
  convertCompose,
  validateCompose,
  createStack,
  fetchStacks,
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
 * Compose 部署頁（任務 1.63，ui-plan 畫面 1-D／1-E）。
 *
 * 流程：上傳或貼上 compose（YAML／JSON）＋（選填）.env → 「轉換並檢查」
 * 走 POST /v1/stacks:convert-advanced（含轉換報告：mapped／adjusted／noted／blocked）
 * → 無阻擋時「建立堆疊」走 POST /v1/stacks。
 *
 * - .env：前端解析（lib/dotenv.ts）並把 ${VAR}／${VAR:-預設} 插入 compose 文字；
 *   缺少且無預設值的變數列成「待填寫」清單（畫面 1-E 的 [待填寫] 項）。
 * - 專案壓縮檔：後端無上傳正規化端點（任務 1.56 compose-normalizer 未接入
 *   portal-api），按鈕停用並說明。
 * - 連接埠類型／每個服務的方案：報告區提供選擇控件；後端 StackServiceIn
 *   尚無 ports／plan 欄位，選擇僅記錄於報告（待後端支援後送出）。
 * - 堆疊清單：GET /v1/stacks；匯出：GET /v1/stacks/{id}/compose.yaml；
 *   刪除：DELETE /v1/stacks/{id}（含持久化 volume 需 confirm）。
 * - WORKPKG-BI1：文字框旁放可照抄範例（含一鍵複製）；貼上／載入 compose 後
 *   自動抽出各服務 image 走同源 /api/image-resolve 解析（真 digest／大小／架構／
 *   容器埠，欄位對照 /deploy 步驟1）。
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
const STATUS_COLOR: Record<string, string> = {
  mapped: 'var(--ok)',
  adjusted: 'var(--link)',
  noted: 'var(--ink)',
  blocked: 'var(--ink)',
};

export default function ComposePage() {
  const [stackName, setStackName] = useState('my-stack');
  const [composeText, setComposeText] = useState(SAMPLE);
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
        setStacksError(e instanceof ApiError ? e.message : '未知錯誤');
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
      setConvertError('compose 內容必須是物件（services／volumes）');
      return null;
    } catch (e) {
      setConvertError(e instanceof Error ? `YAML 解析失敗：${e.message}` : 'YAML 解析失敗');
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
              [img]: { status: 'error', message: e instanceof ApiError ? e.message : '解析失敗' },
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
      setMsg({ ok: false, text: '複製失敗：瀏覽器未授權剪貼簿，請手動選取範例文字複製。' });
    }
  }

  function handleComposeFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setComposeText(String(reader.result ?? ''));
    reader.onerror = () => setConvertError('讀取 compose 檔案失敗');
    reader.readAsText(file);
  }

  function handleEnvFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setEnvText(String(reader.result ?? ''));
    reader.onerror = () => setConvertError('讀取 .env 檔案失敗');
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
      setConvertError(e instanceof ApiError ? e.message : '未知錯誤');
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
      setValidateError(e instanceof ApiError ? `(${e.status}) ${e.message}` : '驗證失敗');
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
      setMsg({ ok: true, text: `✓ 基本轉換完成：${out.services?.length ?? 0} 個服務、${out.volumes?.length ?? 0} 個卷（未含轉換報告；如需阻擋判定請用「轉換並檢查」）。` });
    } catch (e) {
      setValidateError(e instanceof ApiError ? `(${e.status}) ${e.message}` : '轉換失敗');
    } finally {
      setBusy(false);
    }
  }

  async function handleCreate() {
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
        setMsg({ ok: false, text: '轉換報告含阻擋項，無法建立堆疊（請先修正 compose）。' });
        setBusy(false);
        return;
      }
      const created = await createStack({
        name: stackName.trim() || 'my-stack',
        services: out.definition.services,
        volumes: out.definition.volumes,
      });
      setMsg({ ok: true, text: `✓ 堆疊已建立（id：${created.id}，狀態：${created.status}）` });
      const list = await fetchStacks().catch(() => null);
      if (list) setStacks(list);
    } catch (e) {
      const text = e instanceof ApiError
        ? e.status === 401
          ? '建立失敗：未登入或 token 失效（HTTP 401）。'
          : `建立失敗：${e.message}`
        : '建立失敗';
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
      setMsg({ ok: false, text: e instanceof ApiError ? `匯出失敗：${e.message}` : '匯出失敗' });
    }
  }

  async function handleDelete(stack: ApiStack) {
    const def = stack.definition as { volumes?: unknown[] };
    const hasPersistent = Array.isArray(def?.volumes) && def.volumes.length > 0;
    const ok = window.confirm(
      hasPersistent
        ? `確定刪除堆疊「${stack.name}」？含具名卷，需要確認。`
        : `確定刪除堆疊「${stack.name}」？`,
    );
    if (!ok) return;
    try {
      await deleteStack(stack.id, hasPersistent);
      setStacks((prev) => (prev ?? []).filter((s) => s.id !== stack.id));
      setMsg({ ok: true, text: `✓ 已刪除堆疊「${stack.name}」` });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? `刪除失敗：${e.message}` : '刪除失敗' });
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
      setEditMsg({ ok: false, text: `JSON 解析失敗：${e instanceof Error ? e.message : String(e)}` });
      return null;
    }
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      setEditMsg({ ok: false, text: '格式須為 {"services": [...], "volumes": [...]} 物件。' });
      return null;
    }
    const obj = parsed as { services?: unknown; volumes?: unknown };
    if (obj.services !== undefined && (!Array.isArray(obj.services) || obj.services.length === 0)) {
      setEditMsg({ ok: false, text: 'services 須為非空陣列（後端 min_length=1）；只想改 volumes 時請刪除 services 欄位。' });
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
      setEditMsg({ ok: true, text: total === 0 ? '✓ 無變更——候選定義與目前定義相同。' : `比對完成：${total} 項變更（詳見下方）。` });
    } catch (e) {
      setEditMsg({ ok: false, text: e instanceof ApiError ? `比對失敗：${e.message}` : '比對失敗' });
    } finally {
      setEditBusy(false);
    }
  }

  /** PATCH /v1/stacks/{id}:update — 套用變更（含 confirm）。 */
  async function handleUpdate() {
    if (!editStack) return;
    const payload = parseEditPayload();
    if (!payload) return;
    const ok = window.confirm(`確定將編輯后的定义套用至堆疊「${editStack.name}」？此操作会更新堆疊定義（寫入 audit log）。`);
    if (!ok) return;
    setEditBusy(true);
    try {
      const updated = await updateStack(editStack.id, payload);
      setStacks((prev) => (prev ?? []).map((s) => (s.id === updated.id ? updated : s)));
      setEditMsg({ ok: true, text: `✓ 已更新堆疊「${updated.name}」（updated_at：${updated.updated_at}）。` });
      setDiffResult(null);
    } catch (e) {
      setEditMsg({ ok: false, text: e instanceof ApiError ? `更新失敗：${e.message}` : '更新失敗' });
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

  return (
    <AppShell>
      <h1>Compose 部署</h1>
      <p style={{ color: 'var(--muted)', fontSize: 14 }}>
        上傳或貼上 docker-compose 定義與（選填）.env，轉換為平台堆疊後建立（任務 1.63）。
        轉換走 <code>POST /v1/stacks:convert-advanced</code>（含轉換報告），建立走 <code>POST /v1/stacks</code>。
      </p>

      <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 16 }}>
        <h2>1. 上傳（畫面 1-D）</h2>
        <p>
          堆疊名稱：<input value={stackName} onChange={(e) => setStackName(e.target.value)} style={{ padding: 6 }} />
          <span style={{ color: 'var(--muted)', fontSize: 13 }}>　網址形如 &lt;服務&gt;-{stackName.trim() || 'my-stack'}-&lt;帳號&gt;.apps.hwyuan.uk</span>
        </p>
        <p style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
          <button onClick={() => composeFileRef.current?.click()}>上傳 compose 檔案（.yaml／.yml／.json）</button>
          <input ref={composeFileRef} type="file" accept=".yaml,.yml,.json" onChange={handleComposeFile} style={{ display: 'none' }} />
          <button onClick={() => { setComposeText(SAMPLE); setConvertError(null); }}>清空／載入範例</button>
        </p>
        {/* WORKPKG-BI1：文字框旁放可照抄範例（直接可見＋一鍵複製） */}
        <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'flex-start' }}>
          <textarea
            value={composeText}
            onChange={(e) => setComposeText(e.target.value)}
            rows={16}
            aria-label="docker-compose 內容"
            style={{ flex: '1 1 420px', minWidth: 320, maxWidth: 680, fontFamily: 'var(--mono)', fontSize: 13, padding: 8 }}
          />
          <div style={{ flex: '1 1 320px', minWidth: 300, maxWidth: 520 }}>
            <p style={{ fontSize: 13, fontWeight: 600, margin: '0 0 4px' }}>
              範例（可照抄）：nginx＋redis＋mariadb 三服務
              <button
                onClick={copySample}
                style={{ marginLeft: 8, fontSize: 12, padding: '2px 10px', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', cursor: 'pointer' }}
              >
                {sampleCopied ? '✓ 已複製' : '複製範例'}
              </button>
              <button
                onClick={() => { setComposeText(SAMPLE); setConvertError(null); }}
                style={{ marginLeft: 6, fontSize: 12, padding: '2px 10px', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', cursor: 'pointer' }}
              >
                載入到左邊
              </button>
            </p>
            <pre
              style={{
                margin: 0, fontFamily: 'var(--mono)', fontSize: 12, lineHeight: 1.5,
                background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)',
                padding: 10, overflow: 'auto', maxHeight: 340, whiteSpace: 'pre',
              }}
            >
              {SAMPLE}
            </pre>
            <p style={{ fontSize: 12, color: 'var(--muted)', margin: '4px 0 0' }}>
              貼上或載入任何 compose 後，下方「映像解析」會自動抽出各服務 image 並向 registry
              解析（真 digest／大小／架構）。
            </p>
          </div>
        </div>

        <h3 style={{ fontSize: 14, margin: '16px 0 4px' }}>.env（選填）</h3>
        <p style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <button onClick={() => envFileRef.current?.click()}>上傳 .env</button>
          <input ref={envFileRef} type="file" accept=".env,.txt" onChange={handleEnvFile} style={{ display: 'none' }} />
          {detectedVars.length > 0 ? (
            <span style={{ fontSize: 13, color: 'var(--ink)' }}>
              偵測到變數：{detectedVars.join('、')}
              {interpolated.missing.length > 0 && (
                <strong style={{ color: 'var(--ink)' }}>（尚未填寫：{interpolated.missing.join('、')}）</strong>
              )}
            </span>
          ) : (
            <span style={{ fontSize: 13, color: 'var(--muted)' }}>compose 中無 $&#123;VAR&#125; 變數</span>
          )}
        </p>
        <textarea
          value={envText}
          onChange={(e) => setEnvText(e.target.value)}
          rows={4}
          placeholder={'DB_PASSWORD=***\n# 註解與 export 前綴皆可'}
          style={{ width: '100%', maxWidth: 680, fontFamily: 'var(--mono)', fontSize: 13, padding: 8 }}
        />
        {interpolated.provided.length > 0 && (
          <p style={{ fontSize: 13, color: 'var(--ok)' }}>已插入：{interpolated.provided.join('、')}</p>
        )}
        {interpolated.missing.length > 0 && (
          <p style={{ fontSize: 13, color: 'var(--ink)', background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 8 }}>
            待填寫：{interpolated.missing.join('、')}——請在 .env 提供值或使用 $&#123;VAR:-預設值&#125; 語法。
            未填的變數會保留原樣送入轉換（後端可能報錯或留空）。
          </p>
        )}

        <h3 style={{ fontSize: 14, margin: '16px 0 4px' }}>專案壓縮檔（選填）</h3>
        <p>
          <button disabled title='後端無壓縮檔上傳端點（任務 1.56 compose-normalizer 未接入 portal-api）' style={{ cursor: 'not-allowed', opacity: 0.5 }}>
            上傳壓縮檔（.zip／.tar.gz，上限 10 MiB）
          </button>
          <span style={{ color: 'var(--muted)', fontSize: 13 }}>
            （尚未支援：供相對路徑掛載、env_file、secrets 使用；需後端 1.56 正規化端點）
          </span>
        </p>

        <p style={{ display: 'flex', gap: 12, marginTop: 12, flexWrap: 'wrap' }}>
          <button onClick={handleConvert} disabled={busy}>{busy ? '處理中…' : '轉換並檢查'}</button>
          {/* WORKPKG-BK5：POST /v1/stacks:validate — 僅驗證（不轉換、不建堆疊） */}
          <button onClick={handleValidate} disabled={busy} title='POST /v1/stacks:validate — 只驗證 compose，不做轉換'>
            僅驗證
          </button>
          {/* WORKPKG-BK5：POST /v1/stacks:convert — 基本轉換（無報告，快速預覽 stack 定義） */}
          <button onClick={handlePlainConvert} disabled={busy} title='POST /v1/stacks:convert — docker-compose JSON → stack 定義（無轉換報告）'>
            基本轉換
          </button>
          <button
            onClick={handleCreate}
            disabled={busy || hasBlocked}
            title={hasBlocked ? '轉換報告含阻擋項，無法建立' : undefined}
            style={{ background: 'var(--link)', color: 'var(--paper)', border: 'none', borderRadius: 'var(--radius)', padding: '6px 14px', cursor: hasBlocked ? 'not-allowed' : 'pointer', opacity: hasBlocked ? 0.5 : 1 }}
          >
            建立堆疊
          </button>
        </p>
        {convertError && (
          <p style={{ color: 'var(--ink)', fontSize: 13, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 10 }}>
            {convertError}
          </p>
        )}
        {msg && (
          <p style={{ fontSize: 13, color: msg.ok ? 'var(--ok)' : 'var(--ink)' }}>{msg.text}</p>
        )}
        {/* WORKPKG-BK5：僅驗證（/v1/stacks:validate）與基本轉換（/v1/stacks:convert）結果 */}
        {validateError && (
          <p style={{ color: 'var(--ink)', fontSize: 13, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 10 }}>
            {validateError}
          </p>
        )}
        {validation && (
          <div style={{ marginTop: 10, background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12 }}>
            <strong style={{ fontSize: 13 }}>僅驗證報告（POST /v1/stacks:validate）</strong>
            <p style={{ fontSize: 13, margin: '4px 0' }}>
              {validation.ok
                ? <span style={{ color: 'var(--ok)' }}>✓ 驗證通過：{validation.services?.length ?? 0} 個可映射欄位</span>
                : <span style={{ color: 'var(--ink)', fontWeight: 600 }}>⚠ 驗證未通過：{validation.blocked?.length ?? 0} 個阻擋項</span>}
            </p>
            {(validation.blocked?.length ?? 0) > 0 && (
              <ul style={{ margin: 0, paddingLeft: 20, fontSize: 13 }}>
                {validation.blocked.map((e, i) => (
                  <li key={i}><code>{e.service}.{e.field}</code>：{e.detail}</li>
                ))}
              </ul>
            )}
            {(validation.services?.length ?? 0) > 0 && (
              <details style={{ marginTop: 6 }}>
                <summary style={{ fontSize: 13, cursor: 'pointer' }}>可映射／提醒欄位（{validation.services.length}）</summary>
                <ul style={{ margin: '6px 0 0', paddingLeft: 20, fontSize: 13 }}>
                  {validation.services.map((e, i) => (
                    <li key={i}>[{e.status}] <code>{e.service}.{e.field}</code>：{e.detail}</li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        )}
        {plainConvert && (
          <div style={{ marginTop: 10, background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12 }}>
            <strong style={{ fontSize: 13 }}>基本轉換結果（POST /v1/stacks:convert）</strong>
            <table style={{ borderCollapse: 'collapse', fontSize: 13, marginTop: 6, width: '100%' }}>
              <thead>
                <tr>
                  <th style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)', padding: '4px 8px' }}>服務</th>
                  <th style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)', padding: '4px 8px' }}>映像</th>
                  <th style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)', padding: '4px 8px' }}>副本</th>
                  <th style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)', padding: '4px 8px' }}>CPU（millicores）</th>
                  <th style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)', padding: '4px 8px' }}>記憶體（MiB）</th>
                </tr>
              </thead>
              <tbody>
                {(plainConvert.services ?? []).map((s) => (
                  <tr key={s.name}>
                    <td style={{ padding: '4px 8px' }}>{s.name}</td>
                    <td style={{ padding: '4px 8px' }}><code>{s.image}</code></td>
                    <td style={{ padding: '4px 8px' }}>{s.replicas ?? 1}</td>
                    <td style={{ padding: '4px 8px' }}>{s.cpu_millicores ?? 250}</td>
                    <td style={{ padding: '4px 8px' }}>{s.memory_mb ?? 256}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {(plainConvert.volumes?.length ?? 0) > 0 && (
              <p style={{ fontSize: 13, marginTop: 6 }}>
                卷：{plainConvert.volumes.map((v) => `${v.name}${v.size_mb != null ? `（${v.size_mb} MB${v.persistent ? '，持久化' : ''}）` : ''}`).join('、')}
              </p>
            )}
          </div>
        )}
      </section>

      {/* WORKPKG-BI1：自動映像解析（貼上／載入 compose 後即觸發，欄位對照 /deploy 步驟1） */}
      <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 16 }}>
        <h2>
          2. 映像解析（自動）　
          <span style={{ fontSize: 13, fontWeight: 400 }}>
            貼上或載入 compose 後自動抽出各服務 image，向 registry 解析真 digest／大小／架構
            {imageResolving && <strong style={{ marginLeft: 8 }}>解析中…</strong>}
          </span>
        </h2>
        {imageServices.length === 0 ? (
          <p style={{ color: 'var(--muted)', fontSize: 13 }}>
            尚未偵測到含 image 的服務——請在上方文字框貼上 compose 或載入範例。
          </p>
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 8 }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)' }}>
                <th style={{ padding: 6 }}>服務</th>
                <th style={{ padding: 6 }}>映像</th>
                <th style={{ padding: 6 }}>Digest</th>
                <th style={{ padding: 6 }}>大小</th>
                <th style={{ padding: 6 }}>OS／架構</th>
                <th style={{ padding: 6 }}>容器埠</th>
                <th style={{ padding: 6 }}>狀態／來源</th>
              </tr>
            </thead>
            <tbody>
              {imageServices.map((s) => {
                const st = imageResolveResults[s.image];
                return (
                  <tr key={s.name} style={{ borderBottom: '1px solid var(--mist)', fontSize: 13 }}>
                    <td style={{ padding: 6 }}>{s.name}</td>
                    <td style={{ padding: 6 }}><code>{s.image}</code></td>
                    <td style={{ padding: 6 }}>
                      {st?.status === 'ok' ? (
                        st.data.digest ? (
                          <code title={st.data.digest}>{shortDigest(st.data.digest)}</code>
                        ) : (
                          <span style={{ color: 'var(--muted)' }}>registry 未提供</span>
                        )
                      ) : '—'}
                    </td>
                    <td style={{ padding: 6 }}>
                      {st?.status === 'ok' && st.data.size_bytes ? (
                        `${(st.data.size_bytes / 1024 / 1024).toFixed(1)} MiB`
                      ) : '—'}
                    </td>
                    <td style={{ padding: 6 }}>
                      {st?.status === 'ok' && st.data.architectures && st.data.architectures.length > 0 ? (
                        st.data.architectures.map((a) => a.architecture).join('、')
                      ) : '—'}
                    </td>
                    <td style={{ padding: 6 }}>
                      {s.ports.length > 0 ? (
                        s.ports.map((p) => (
                          <span key={p} style={{ marginRight: 6 }}>
                            {p}
                            <span style={{ color: 'var(--muted)', fontSize: 11 }}>（{guessPortExposure(p)}）</span>
                          </span>
                        ))
                      ) : (
                        <span style={{ color: 'var(--muted)' }}>不對外</span>
                      )}
                    </td>
                    <td style={{ padding: 6 }}>
                      {st?.status === 'ok' ? (
                        <span style={{ color: 'var(--ok)' }}>✓ {st.data.source}</span>
                      ) : st?.status === 'error' ? (
                        <span style={{ color: 'var(--ink)' }} title={st.message}>✗ 解析失敗：{st.message}</span>
                      ) : (
                        <span style={{ color: 'var(--muted)' }}>解析中…</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        <p style={{ color: 'var(--muted)', fontSize: 12 }}>
          （解析走同源 <code>/api/image-resolve</code>：Docker Hub tags API／ghcr.io manifest API；
          其他 registry 僅能解析文字格式，真 digest 由部署精靈的 image-inspector 於隔離環境解析。）
        </p>
      </section>

      {entries && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 16 }}>
          <h2>
            3. 轉換報告（畫面 1-E）　
            <span style={{ fontSize: 13, fontWeight: 400 }}>
              {convertedServices.length} 個服務、阻擋 {grouped.blocked.length}、提醒 {grouped.noted.length}
              　
              <strong style={{ color: hasBlocked ? 'var(--ink)' : 'var(--ok)' }}>
                {hasBlocked ? '結果：有阻擋，不能部署' : '結果：可以部署'}
              </strong>
            </span>
          </h2>

          {convertedServices.length > 0 && (
            <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 8 }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)' }}>
                  <th style={{ padding: 6 }}>服務</th>
                  <th style={{ padding: 6 }}>映像</th>
                  <th style={{ padding: 6 }}>副本</th>
                  <th style={{ padding: 6 }}>CPU（millicores）</th>
                  <th style={{ padding: 6 }}>記憶體（MiB）</th>
                  <th style={{ padding: 6 }}>對外（連接埠類型）</th>
                  <th style={{ padding: 6 }}>方案</th>
                </tr>
              </thead>
              <tbody>
                {convertedServices.map((s) => (
                  <tr key={s.name} style={{ borderBottom: '1px solid var(--mist)', fontSize: 13 }}>
                    <td style={{ padding: 6 }}>{s.name}</td>
                    <td style={{ padding: 6 }}><code>{s.image}</code></td>
                    <td style={{ padding: 6 }}>{s.replicas}</td>
                    <td style={{ padding: 6 }}>{s.cpu_millicores}</td>
                    <td style={{ padding: 6 }}>{s.memory_mb}</td>
                    <td style={{ padding: 6 }}>
                      {s.containerPorts.length === 0 ? (
                        <span style={{ color: 'var(--muted)' }}>不對外（堆疊內用 {s.name}:&lt;port&gt;）</span>
                      ) : (
                        s.containerPorts.map((p) => (
                          <span key={p} style={{ display: 'inline-flex', gap: 4, alignItems: 'center', marginRight: 10 }}>
                            {p}：
                            <select
                              value={portExposure[`${s.name}:${p}`] ?? 'tcp'}
                              onChange={(e) => setPortExposure((prev) => ({ ...prev, [`${s.name}:${p}`]: e.target.value }))}
                              style={{ fontSize: 12 }}
                            >
                              <option value="http">HTTP</option>
                              <option value="tcp">TCP</option>
                              <option value="udp">UDP</option>
                              <option value="none">不對外</option>
                            </select>
                          </span>
                        ))
                      )}
                    </td>
                    <td style={{ padding: 6 }}>
                      <select
                        value={servicePlans[s.name] ?? 'default'}
                        onChange={(e) => setServicePlans((prev) => ({ ...prev, [s.name]: e.target.value }))}
                        style={{ fontSize: 12 }}
                      >
                        <option value="default">方案預設</option>
                        <option value="shared">共享（預設）</option>
                        <option value="dedicated">專屬節點</option>
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p style={{ color: 'var(--muted)', fontSize: 12 }}>
            連接埠類型與方案選擇已記錄於報告；後端 StackServiceIn 尚無 ports／plan 欄位
            （待任務 1.37a／1.61 後端支援後隨堆疊定義送出）。
          </p>

          {(['blocked', 'adjusted', 'noted', 'mapped'] as const).map((status) =>
            (grouped[status]?.length ?? 0) > 0 ? (
              <div key={status} style={{ marginTop: 12 }}>
                <h3 style={{ fontSize: 14, color: STATUS_COLOR[status] }}>
                  {STATUS_LABEL[status]}（{grouped[status].length}）
                </h3>
                <ul style={{ margin: '4px 0', paddingLeft: 20, fontSize: 13 }}>
                  {grouped[status].map((e, i) => (
                    <li key={i}>
                      <code>{e.service ? `${e.service}.${e.field}` : e.field}</code>：{e.detail}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null,
          )}
        </section>
      )}

      {convertedServices.length > 0 && !entries?.length && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 16 }}>
          <h2>4. 轉換結果（stack 定義）</h2>
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)' }}>
                <th style={{ padding: 6 }}>名稱</th><th style={{ padding: 6 }}>映像</th><th style={{ padding: 6 }}>副本</th>
                <th style={{ padding: 6 }}>CPU（millicores）</th><th style={{ padding: 6 }}>記憶體（MiB）</th>
              </tr>
            </thead>
            <tbody>
              {convertedServices.map((s) => (
                <tr key={s.name} style={{ borderBottom: '1px solid var(--mist)', fontSize: 13 }}>
                  <td style={{ padding: 6 }}>{s.name}</td>
                  <td style={{ padding: 6 }}>{s.image}</td>
                  <td style={{ padding: 6 }}>{s.replicas}</td>
                  <td style={{ padding: 6 }}>{s.cpu_millicores}</td>
                  <td style={{ padding: 6 }}>{s.memory_mb}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
        <h2>5. 我的堆疊</h2>
        {stacksError && (
          <p style={{ color: 'var(--ink)', fontSize: 13, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 10 }}>
            後端 API unavailable（{stacksError}）。登入取得 token 後將顯示即時清單。
          </p>
        )}
        {stacks && stacks.length === 0 && <p style={{ color: 'var(--muted)' }}>尚無堆疊。</p>}
        {stacks && stacks.length > 0 && (
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)' }}>
                <th style={{ padding: 6 }}>名稱</th><th style={{ padding: 6 }}>id</th><th style={{ padding: 6 }}>狀態</th><th style={{ padding: 6 }}>更新時間</th><th style={{ padding: 6 }}>操作</th>
              </tr>
            </thead>
            <tbody>
              {stacks.map((s) => (
                <tr key={s.id} style={{ borderBottom: '1px solid var(--mist)', fontSize: 13 }}>
                  <td style={{ padding: 6 }}>{s.name}</td>
                  <td style={{ padding: 6 }}><code>{s.id}</code></td>
                  <td style={{ padding: 6 }}>{s.status}</td>
                  <td style={{ padding: 6 }}>{s.updated_at}</td>
                  <td style={{ padding: 6 }}>
                    <button onClick={() => openStackEditor(s)} style={{ marginRight: 8, border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', padding: '2px 10px', cursor: 'pointer' }}>
                      編輯定義（diff／update）
                    </button>
                    <button onClick={() => handleExportCompose(s)} style={{ marginRight: 8, border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', padding: '2px 10px', cursor: 'pointer' }}>
                      匯出 compose
                    </button>
                    <button onClick={() => handleDelete(s)} style={{ color: 'var(--ink)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: '2px 10px', background: 'var(--paper)', cursor: 'pointer' }}>
                      刪除
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {/* WORKPKG-BK3：堆疊定義編輯器（diff／update） */}
        {editStack && (
          <div style={{ marginTop: 16, border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12, background: 'var(--mist)' }}>
            <h3 style={{ fontSize: 14, marginTop: 0 }}>
              編輯堆疊定義：{editStack.name}（<code>{editStack.id}</code>）
              <button onClick={() => { setEditStack(null); setDiffResult(null); setEditMsg(null); }} style={{ marginLeft: 12, border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', padding: '2px 10px', cursor: 'pointer', fontSize: 12 }}>
                關閉
              </button>
            </h3>
            <p style={{ fontSize: 12, color: 'var(--muted)', marginTop: 0 }}>
              格式：<code>{'{"services": [{"name", "image", "replicas", "cpu_millicores", "memory_mb", "command", "env", "depends_on"}], "volumes": [{"name", "size_mb", "persistent"}]}'}</code>。
              services 送空陣列會被後端拒（min_length=1）；只想改 volumes 時請刪除 services 欄位。
              「比對變更」走 <code>POST /v1/stacks/&#123;id&#125;:diff</code>（預覽、不落庫）；「套用更新」走 <code>PATCH /v1/stacks/&#123;id&#125;:update</code>（寫入定義＋audit log）。
            </p>
            <textarea
              value={editJson}
              onChange={(e) => setEditJson(e.target.value)}
              rows={14}
              style={{ width: '100%', fontFamily: 'monospace', fontSize: 12, padding: 8, border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', boxSizing: 'border-box' }}
            />
            <p style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <button onClick={handleDiff} disabled={editBusy} style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', padding: '4px 14px', cursor: editBusy ? 'wait' : 'pointer' }}>
                比對變更（diff）
              </button>
              <button onClick={handleUpdate} disabled={editBusy} style={{ border: '1px solid var(--ink)', borderRadius: 'var(--radius)', background: 'var(--ink)', color: 'var(--paper)', padding: '4px 14px', cursor: editBusy ? 'wait' : 'pointer' }}>
                套用更新（update）
              </button>
              {editBusy && <span style={{ fontSize: 12, color: 'var(--muted)' }}>處理中…</span>}
            </p>
            {editMsg && (
              <p style={{ fontSize: 13, color: editMsg.ok ? 'var(--ok)' : 'var(--ink)' }}>{editMsg.text}</p>
            )}
            {diffResult && (
              <div style={{ fontSize: 13 }}>
                <h4 style={{ fontSize: 13, margin: '8px 0 4px' }}>比對結果（{editStack.name}）</h4>
                <ul style={{ margin: 0, paddingLeft: 20 }}>
                  {diffResult.added.map((n) => <li key={`a-${n}`}>新增服務：<code>{n}</code></li>)}
                  {diffResult.removed.map((n) => <li key={`r-${n}`}>移除服務：<code>{n}</code></li>)}
                  {diffResult.changed.map((c, i) => (
                    <li key={`c-${i}`}>
                      變更服務：<code>{String(c.name ?? '?')}</code>
                      {' — '}before：<code>{JSON.stringify(c.before)}</code> → after：<code>{JSON.stringify(c.after)}</code>
                    </li>
                  ))}
                  {diffResult.volume_added.map((n) => <li key={`va-${n}`}>新增卷：<code>{n}</code></li>)}
                  {diffResult.volume_removed.map((n) => <li key={`vr-${n}`}>移除卷：<code>{n}</code></li>)}
                  {diffResult.added.length + diffResult.removed.length + diffResult.changed.length + diffResult.volume_added.length + diffResult.volume_removed.length === 0 && (
                    <li style={{ color: 'var(--muted)' }}>無變更。</li>
                  )}
                </ul>
              </div>
            )}
          </div>
        )}
        <p style={{ color: 'var(--muted)', fontSize: 13 }}>
          （來源：GET /v1/stacks；匯出：GET /v1/stacks/&#123;id&#125;/compose.yaml；
          比對：POST /v1/stacks/&#123;id&#125;:diff；更新：PATCH /v1/stacks/&#123;id&#125;:update；
          <Link href="/builds" style={{ color: 'var(--link)' }}>映像建置</Link>／
          <Link href="/apps" style={{ color: 'var(--link)' }}>我的應用</Link>
          ——堆疊與應用的關聯欄位後端尚未提供，「我的應用」暫未按堆疊分組）
        </p>
      </section>
    </AppShell>
  );
}
