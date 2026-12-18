'use client';

import { useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import CostPreview from '@/components/CostPreview';
import { AppUrl, KV, Loading, Notice, PageHead, Status } from '@/components/ui';
import { parseDockerRun, type DockerRunParseResult } from '@/lib/docker-run';
import {
  createApp,
  updateApp,
  fetchBalance,
  fetchPlans,
  fetchQuotaLimits,
  fetchMyTenant,
  fetchRegistries,
  formatDollars,
  checkAbuseImage,
  fetchHighRiskImages,
  parseDockerRunCommand,
  inspectImage,
  checkSubdomain,
  checkQuota,
  fetchPlanDetail,
  // WORKPKG-QD4：「從已建置映像選擇」——GET /v1/builds succeeded 清單。
  fetchBuilds,
  getAuthToken,
  ApiError,
  type ApiPlan,
  type ApiRegistry,
  type ApiCheckImage,
  type ApiHighRiskImage,
  type ApiBuild,
  type SubdomainCheckOut,
  type QuotaCheckResult,
  type ApiImageInspect,
  type AppUpdatePayload,
  type DispatchDecision,
} from '@/lib/api';
import { exposedPortNumbers, validatePortSpecs, type PortSpec } from '@/lib/port-policy';
// WORKPKG-PA3：共用連接埠編輯器（與 /apps/[id]「連接埠」區塊同一元件）。
import PortEditor, { initialSpecsFromExposed } from '@/components/PortEditor';

/**
 * 部署精靈（五步）：
 * 1 映像：POST /v1/images/inspect 讀 digest、平台、大小、連接埠；POST /v1/abuse/check-image 安全檢查；
 *   POST /v1/quotas/check（image）
 * 2 設定：名稱與網址（GET /v1/subdomains/check/{label}）、執行模式
 * 3 資源：方案 GET /v1/plans、/v1/plans/{id}；資源上限依方案；POST /v1/quotas/check（volume）
 * 4 進階：docker run 指令本地解析＋POST /v1/docker-run/parse 取派送決策；私有 registry
 * 5 確認：POST /v1/apps；自動擴縮／自動搬移於建立後 PATCH /v1/apps/{id}
 * 方案價格 price_cents 為 null 時只說明未公布，不自造數字。
 */

const STEPS = ['映像', '設定', '資源', '進階', '確認'];

const POOL_LABELS: Record<string, string> = {
  shared: '共享節點（每個應用獨立隔離）',
  'dedicated-x86': '專屬 x86 節點',
  'dedicated-gpu': '專屬 GPU 節點',
  'dedicated-arm64': '專屬 arm64 節點',
  'dedicated-windows-2022': '專屬 Windows Server 2022 節點',
  reject: '無法部署',
};

function poolLabel(pool: string): string {
  return POOL_LABELS[pool] ?? pool;
}

// WORKPKG-CW1：「常駐服務」與「互動式」合併——只剩「常駐」＋「保持終端」開關
// （等同 docker run -it；見 keepTerminal state）。job 仍為獨立模式。
const MODES: { value: 'service' | 'job'; title: string; desc: string }[] = [
  { value: 'service', title: '常駐', desc: '一直執行的程式（網站、API、資料庫、終端工具）' },
  { value: 'job', title: '一次性工作', desc: '跑完就結束，例如批次處理' },
];

/** WORKPKG-CW1：映像是否為純 shell 工具映像（entrypoint/cmd 只是 bash/sh 等）。
 *  此類映像以常駐模式部署會立刻 exit（無 TTY）→ CrashLoopBackOff；部署精靈
 *  偵測到時自動打開「保持終端」開關並提示使用者。 */
const SHELL_BINARIES = new Set(['sh', 'bash', 'dash', 'zsh', 'ash', 'busybox', 'powershell', 'pwsh', 'cmd']);
function looksLikeShellImage(info: ApiImageInspect | null): boolean {
  if (!info) return false;
  const first = (info.entrypoint && info.entrypoint[0]) || (info.cmd && info.cmd[0]) || '';
  const base = first.split('/').pop() ?? '';
  return SHELL_BINARIES.has(base);
}

/** 平台清單去掉 attestation manifest（os／architecture 為 unknown）。 */
function realPlatforms(info: ApiImageInspect | null) {
  return (info?.platforms ?? []).filter(
    (p) => p.os && p.architecture && p.os !== 'unknown' && p.architecture !== 'unknown',
  );
}

function platformText(p: { os?: string | null; architecture?: string | null; variant?: string | null }) {
  return `${p.os ?? '?'}/${p.architecture ?? '?'}${p.variant ? `/${p.variant}` : ''}`;
}

/** WORKPKG-QD4：已建置映像的顯示名稱——GitHub repo 短名（owner/repo），
 *  與 builds 頁 repoShort 同規則；非 GitHub URL 時退回完整 URL。 */
function builtImageName(b: ApiBuild): string {
  return b.repo_url.replace(/^https?:\/\/(www\.)?github\.com\//, '').replace(/\.git$/, '') || b.repo_url;
}

/** WORKPKG-QD4：短 digest（sha256:＋前 12 字元），「從已建置映像選擇」清單顯示用。 */
function shortDigest(digest: string): string {
  return digest.startsWith('sha256:') ? `sha256:${digest.slice(7, 19)}` : digest.slice(0, 19);
}

export default function DeployWizard() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // 初始映像：?image= 查詢參數（商店搜尋結果／範本卡片導來）。
  // 工作包 CV1：不預設任何映像（原本 ?? 'nginx' 已被移除）——URL 沒帶 ?image
  // 時欄位為空，由使用者自行輸入；空映像時不自動呼叫 /v1/images/inspect。
  const initialImage = searchParams.get('image') ?? '';

  const qStep = Number(searchParams.get('step'));
  const [step, setStep] = useState(
    Number.isFinite(qStep) && qStep >= 1 && qStep <= 5 ? qStep : 1,
  );
  // 工作包 QI1：應用名稱永遠不預填——映像字串不是合法名稱，也不該直接當名稱。
  // （原本 useState(initialImage) 会让 ?image=nginx 進入時名稱＝「nginx」映像字串。）
  // docker run 解析有明確 --name 時仍會填入（handleParse，見下）。
  const [appName, setAppName] = useState('');
  // 工作包 BH1：步驟 1 映像引用輸入（可改貼其他映像／digest 重新解析）
  const [imageRefInput, setImageRefInput] = useState(initialImage);
  const currentImage = imageRefInput.trim() || initialImage;
  // 工作包 CV1：已有映像引用與否——空映像時「下一步」disabled、步驟 1 顯示提示，
  // 且不自動向 /v1/images/inspect 發空查詢（runImageInspect／runImageCheck 自带空值守衛）。
  const hasImage = currentImage.trim().length > 0;
  // WORKPKG-BE1：預設不主動建立副本——replicas 預設 1、自動擴縮預設關
  // （後端 AppCreate.replicas 預設即 1；此前前端預設 2＋HPA min 2，
  //  等於每次部署都主動多建副本，違反「預設不主動建立副本」）。
  const [replicas, setReplicas] = useState(1);
  const [cpuVcpu, setCpuVcpu] = useState(0.5);
  const [memMb, setMemMb] = useState(512);
  const [scratchGi, setScratchGi] = useState(2);
  const [autoScale, setAutoScale] = useState(false);
  const [autoMove, setAutoMove] = useState(true);
  // 步驟 3 自動擴縮參數（控制式；WORKPKG-MV）：建立時意向，建立成功後經
  // PATCH 送出（見 handleDeploy）；後端 HPA 以 CPU 目標利用率擴縮
  const [asMin, setAsMin] = useState(1);
  const [asMax, setAsMax] = useState(6);
  const [asTarget, setAsTarget] = useState(70);
  const [asMetric, setAsMetric] = useState<'cpu' | 'mem'>('cpu');
  const [mode, setMode] = useState<'service' | 'job'>('service');
  // WORKPKG-CW1：保持終端開關（等同 docker run -it → stdin＋tty）。常駐模式
  // 下打開時：副本固定 1、停用自動擴縮、不自動補 80 埠；映像 inspect 若為
  // 純 shell 映像（bash/sh）會自動打開（見 runImageInspect）。
  const [keepTerminal, setKeepTerminal] = useState(false);
  const [keepTerminalAuto, setKeepTerminalAuto] = useState(false); // 是否為自動打開（提示用）
  const [agreed, setAgreed] = useState(false);

  // 步驟 4：docker run 解析結果
  const [dockerCmd, setDockerCmd] = useState('');
  const [parsed, setParsed] = useState<DockerRunParseResult | null>(null);
  // 實際部署的映像：docker run 匯入的映像優先，其次是第一步目前的映像
  const deployImage = parsed && !parsed.error && parsed.image ? parsed.image : currentImage;
  // 工作包 JE／1.37a：後端權威派送決策（POST /v1/docker-run/parse；
  // null＝後端不可用，退回前端 hostLevel 提示）
  const [dispatch, setDispatch] = useState<DispatchDecision | null>(null);
  const [dispatchLoading, setDispatchLoading] = useState(false);

  // 2.3（工作包 IZ）：高風險映像 pre-check（POST /v1/abuse/check-image）
  const [imageCheck, setImageCheck] = useState<ApiCheckImage | null>(null);
  const [imageCheckLoading, setImageCheckLoading] = useState(false);
  // WORKPKG-BK5：高風險映像黑名單（GET /v1/abuse/high-risk-images；公開端點，best-effort）
  const [highRiskImages, setHighRiskImages] = useState<ApiHighRiskImage[] | null>(null);
  const [highRiskError, setHighRiskError] = useState<string | null>(null);
  // WORKPKG-BK5：子網域可用性檢查（GET /v1/subdomains/check/{label}；命名欄即時檢查）
  const [tenantUsername, setTenantUsername] = useState<string | null>(null);
  const [subdomainCheck, setSubdomainCheck] = useState<SubdomainCheckOut | null>(null);
  const [subdomainChecking, setSubdomainChecking] = useState(false);
  const [subdomainError, setSubdomainError] = useState<string | null>(null);
  // WORKPKG-BK5：配額檢查（POST /v1/quotas/check；映像 kind=image、暫存盤 kind=volume）
  const [imageQuota, setImageQuota] = useState<QuotaCheckResult | null>(null);
  const [imageQuotaError, setImageQuotaError] = useState<string | null>(null);
  const [volumeQuota, setVolumeQuota] = useState<QuotaCheckResult | null>(null);
  const [volumeQuotaError, setVolumeQuotaError] = useState<string | null>(null);

  // 工作包 BH1：步驟 1 映像解析真資料（POST /v1/images/inspect；後端向
  // registry 抓取 manifest/config＋image-inspector 鏡像解析）。null＝尚未解析。
  const [imageInspect, setImageInspect] = useState<ApiImageInspect | null>(null);
  const [imageInspectLoading, setImageInspectLoading] = useState(false);
  const [imageInspectError, setImageInspectError] = useState<string | null>(null);
  // WORKPKG-QD4：步驟 1「從已建置映像選擇」——GET /v1/builds 只列 status=succeeded
  // （按 created_at desc，最新在上）。null＝尚未載入；[]＝租戶尚無成功建置。
  // pickedBuiltId＝下拉目前揀選的 build（手動改映像欄时清空，避免顯示过期揀選）。
  const [builtImages, setBuiltImages] = useState<ApiBuild[] | null>(null);
  const [builtImagesLoading, setBuiltImagesLoading] = useState(false);
  const [builtImagesError, setBuiltImagesError] = useState<string | null>(null);
  const [pickedBuiltId, setPickedBuiltId] = useState<string | null>(null);
  // WORKPKG-BQ1: 主埠（通用規則預選：HTTP 候選優先、不取 SSH；步驟 1 可改）。
  const [primaryPort, setPrimaryPort] = useState<number | null>(null);
  // WORKPKG-PA3：PortEditor 完整的 port 清單（受控 state）。portsCustomized＝使用者
  // 手動改過連接埠 → 以 PortSpec dict 格式送出（PA1 後端契約）；否則維持 BQ1 的
  // int[] 舊格式（向下相容現行後端，不回歸既有部署行為）。
  const [portSpecs, setPortSpecs] = useState<PortSpec[]>([]);
  const [portsCustomized, setPortsCustomized] = useState(false);

  // 私有 registry 憑證清單（GET /v1/registries；best-effort，失敗時下拉僅「無」）
  const [registries, setRegistries] = useState<ApiRegistry[]>([]);
  const [selectedRegistry, setSelectedRegistry] = useState('');

  // 工作包 UC：方案清單（GET /v1/plans，權威來源 data/plans.yaml）與租戶上下文。
  // 租戶上下文（目前方案 quotas/limits＋信任等級 tenants/me）均 best-effort：
  // 未登入时默认選第一個免驗證方案，資格由後端 POST /v1/apps 權威驗証（403）。
  const [plans, setPlans] = useState<ApiPlan[]>([]);
  const [plansLoading, setPlansLoading] = useState(true);
  const [plansError, setPlansError] = useState<string | null>(null);
  const [selectedPlanId, setSelectedPlanId] = useState<string | null>(null);
  const [trustLevel, setTrustLevel] = useState<'new' | 'standard' | 'trusted' | null>(null);
  const selectedPlan = plans.find((p) => p.id === selectedPlanId) ?? null;

  // WORKPKG-BK4（2026-12-17）：所選方案詳情（GET /v1/plans/{plan_id}）——best-effort，
  // 404（方案不存在）如實顯示，不 fallback 到清單資料。
  const [planDetail, setPlanDetail] = useState<ApiPlan | null>(null);
  const [planDetailError, setPlanDetailError] = useState<string | null>(null);

  // 載入方案清單＋預選：租戶目前方案 → 第一個免驗證方案 → 清單首笔
  useEffect(() => {
    let cancelled = false;
    (async () => {
      setPlansLoading(true);
      try {
        const list = await fetchPlans();
        if (cancelled) return;
        setPlans(list.plans);
        setPlansError(null);
        let tenantPlanId: string | null = null;
        try {
          const limits = await fetchQuotaLimits();
          tenantPlanId = limits.plan_id;
        } catch {
          /* 未登入或後端不可用：用下方 fallback，不擋wizard */
        }
        if (cancelled) return;
        setSelectedPlanId((prev) => {
          if (prev && list.plans.some((p) => p.id === prev)) return prev;
          if (tenantPlanId && list.plans.some((p) => p.id === tenantPlanId)) return tenantPlanId;
          return list.plans.find((p) => !p.requires_verification)?.id ?? list.plans[0]?.id ?? null;
        });
      } catch (e) {
        if (!cancelled) {
          setPlans([]);
          setPlansError(e instanceof Error ? e.message : '無法取得方案清單。');
        }
      } finally {
        if (!cancelled) setPlansLoading(false);
      }
    })();
    // 信任等級：best-effort（僅用于預標「需驗證」方案；未登入时後端部署时驗証）
    (async () => {
      try {
        const me = await fetchMyTenant();
        if (!cancelled) {
          setTrustLevel(me.trust_level);
          // WORKPKG-BK5：username 供子網域檢查 <app>-<user> 使用
          setTenantUsername(me.username ?? null);
        }
      } catch {
        /* 未登入：不預標，POST /v1/apps 權威驗証（403 顯示於送出錯誤） */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  /** 工作包 UC：方案是否可選（requires_verification × 信任等級；
   * trust 未知時不預擋——後端部署時權威驗証）。 */
  function planSelectable(p: ApiPlan): boolean {
    return !p.requires_verification || trustLevel !== 'new';
  }

  // WORKPKG-BK4（2026-12-17）：所選方案詳情（GET /v1/plans/{plan_id}）。
  // best-effort：載入失敗或 404 只在詳情區顯示訊息，不擋wizard（部署資格由後端權威驗証）。
  useEffect(() => {
    if (!selectedPlanId) {
      setPlanDetail(null);
      setPlanDetailError(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const detail = await fetchPlanDetail(selectedPlanId);
        if (cancelled) return;
        setPlanDetail(detail);
        setPlanDetailError(null);
      } catch (e) {
        if (cancelled) return;
        setPlanDetail(null);
        setPlanDetailError(e instanceof Error ? `讀不到方案詳情：${e.message}` : '讀不到方案詳情。');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedPlanId]);

  // 步驟 5：送出狀態（餘額=null 表示未登入或取不到，顯示「—」）
  const [balance, setBalance] = useState<number | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [createdId, setCreatedId] = useState<string | null>(null);
  const [createdHost, setCreatedHost] = useState<string | null>(null);
  // 建立後 PATCH（自動擴縮／自動搬移）失敗警示；不影響建立成功（WORKPKG-MV）
  const [createdWarning, setCreatedWarning] = useState<string | null>(null);

  // 2.3（工作包 IZ）：高風險映像 pre-check —— 掛載時與解析映像更新時各跑一次
  // （POST /v1/abuse/check-image；公開端點，best-effort：後端掛掉不擋wizard）。
  useEffect(() => {
    runImageCheck(initialImage);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // WORKPKG-BK5：高風險映像黑名單（GET /v1/abuse/high-risk-images）——掛載時抓一次，
  // 公開端點、best-effort；失敗只顯示提示，不擋wizard。顯示於步驟 1（部署前自查）。
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await fetchHighRiskImages();
        if (!cancelled) {
          setHighRiskImages(list);
          setHighRiskError(null);
        }
      } catch (e) {
        if (!cancelled) {
          setHighRiskError('暫時讀不到禁止部署清單；送出時仍會檢查。');
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // WORKPKG-BK5：子網域可用性檢查（GET /v1/subdomains/check/{label}）——步驟 2 命名欄
  // 防抖 500ms；label＝<app>-<username>。未登入無 username 時不跑（提示登入後確認）。
  useEffect(() => {
    const app = appName.trim().toLowerCase();
    if (!tenantUsername || !app) {
      setSubdomainCheck(null);
      setSubdomainError(null);
      return;
    }
    const label = `${app}-${tenantUsername}`;
    setSubdomainChecking(true);
    const timer = setTimeout(async () => {
      try {
        const out = await checkSubdomain(label);
        setSubdomainCheck(out);
        setSubdomainError(null);
      } catch (e) {
        setSubdomainCheck(null);
        setSubdomainError(e instanceof Error ? `無法檢查網址：${e.message}` : '無法檢查網址。');
      } finally {
        setSubdomainChecking(false);
      }
    }, 500);
    return () => clearTimeout(timer);
  }, [appName, tenantUsername]);

  // WORKPKG-BK5：映像配額檢查（POST /v1/quotas/check，kind=image，單位 MB）——
  // 解析出壓縮大小後觸發；401/404（未登入、無租戶）顯示提示不擋流程，422＝超上限。
  useEffect(() => {
    const bytes = imageInspect?.compressed_size;
    if (bytes == null) {
      setImageQuota(null);
      setImageQuotaError(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const out = await checkQuota('image', Math.round(bytes / 1_000_000));
        if (!cancelled) {
          setImageQuota(out);
          setImageQuotaError(null);
        }
      } catch (e) {
        if (cancelled) return;
        setImageQuota(null);
        setImageQuotaError(
          e instanceof ApiError && e.status === 401
            ? '登入後才能檢查配額。'
            : e instanceof ApiError && e.status === 404
              ? '建立帳號空間後才能檢查配額。'
              : e instanceof Error
                ? e.message
                : '無法檢查配額。',
        );
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [imageInspect]);

  // WORKPKG-BK5：暫存盤配額檢查（POST /v1/quotas/check，kind=volume，單位 GiB）——
  // 步驟 3 scratch 大小變更防抖 400ms；需登入（有 tenantUsername）才跑。
  useEffect(() => {
    if (!tenantUsername) {
      setVolumeQuota(null);
      setVolumeQuotaError(null);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const out = await checkQuota('volume', scratchGi);
        if (!cancelled) {
          setVolumeQuota(out);
          setVolumeQuotaError(null);
        }
      } catch (e) {
        if (cancelled) return;
        setVolumeQuota(null);
        setVolumeQuotaError(
          e instanceof ApiError && e.status === 401 ? '登入後才能檢查配額。' : e instanceof Error ? e.message : '無法檢查配額。',
        );
      }
    }, 400);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [scratchGi, tenantUsername]);

  /** 呼叫後端高風險映像清單檢制映像引用。 */
  async function runImageCheck(image: string) {
    if (!image) return;
    setImageCheckLoading(true);
    try {
      const result = await checkAbuseImage(image);
      setImageCheck(result);
    } catch {
      setImageCheck(null); // 檢制不可用時不擋流程（後端 POST /v1/apps 仍會擋）
    } finally {
      setImageCheckLoading(false);
    }
  }

  // 工作包 BH1：掛載時解析初始映像（真 digest／OS-arch／大小／ports／HEALTHCHECK）。
  useEffect(() => {
    runImageInspect(initialImage);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** 呼叫 POST /v1/images/inspect 解析映像引用（需登入；失敗顯示原因）。 */
  async function runImageInspect(image: string) {
    if (!image) return;
    setImageInspectLoading(true);
    setImageInspectError(null);
    try {
      const result = await inspectImage(image);
      setImageInspect(result);
      // WORKPKG-BQ1: 主埠以通用規則預選（HTTP 候選優先、不取 SSH），步驟 1 可改。
      // WORKPKG-PA3：同时初始化完整 PortSpec 清單（主埠→http、其餘僅叢集內），
      // 由 PortEditor 編輯；未改动时仍走 BQ1 旧格式。
      const seeded = initialSpecsFromExposed(result.exposed_ports);
      setPortSpecs(seeded.ports);
      setPrimaryPort(seeded.primaryPort);
      setPortsCustomized(false);
      // WORKPKG-CW1: 純 shell 映像（entrypoint/cmd 只是 bash/sh）→ 自動打開
      // 「保持終端」開關（等同 docker run -it），避免常駐部署立刻 exit 0 導致
      // CrashLoopBackOff；步骤 1／2 顯示提示，使用者可手動關閉。
      if (looksLikeShellImage(result)) {
        setKeepTerminal(true);
        setKeepTerminalAuto(true);
      }
    } catch (e) {
      setImageInspect(null);
      setPrimaryPort(null);
      setPortSpecs([]);
      setPortsCustomized(false);
      // WORKPKG-BP1：404＝「找不到映像或需登入」（不存在／私有／錯 tag），後端 detail
      // 已是完整說明（含引用與原因），直接显示；401＝平台需登入；其餘＝e.message。
      setImageInspectError(
        e instanceof ApiError && e.status === 401
          ? '登入後才能讀取映像資訊。'
          : e instanceof ApiError && e.status === 404
            ? e.detail
            : e instanceof Error
              ? e.message
              : '讀取映像失敗。',
      );
    } finally {
      setImageInspectLoading(false);
    }
  }

  // WORKPKG-QD4：進入步驟 1 時載入「已建置映像」清單（GET /v1/builds，只取
  // status=succeeded、按 created_at desc 最新在上）。fetchBuilds 需登入 token：
  // 未登入不發請求、直接提示；載入失敗不擋手動輸入（Notice 顯示原因）。
  useEffect(() => {
    if (step !== 1) return;
    if (!getAuthToken()) {
      setBuiltImages(null);
      setBuiltImagesError('登入後才能讀取已建置映像。');
      return;
    }
    let cancelled = false;
    (async () => {
      setBuiltImagesLoading(true);
      setBuiltImagesError(null);
      try {
        const list = await fetchBuilds();
        if (cancelled) return;
        setBuiltImages(
          list
            .filter((b) => b.status === 'succeeded')
            .sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id)),
        );
      } catch (e) {
        if (cancelled) return;
        setBuiltImages(null);
        setBuiltImagesError(
          e instanceof ApiError && e.status === 401
            ? '登入後才能讀取已建置映像。'
            : e instanceof Error
              ? e.message
              : '無法載入已建置映像。',
        );
      } finally {
        if (!cancelled) setBuiltImagesLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [step]);

  /** WORKPKG-QD4：揀選已建置映像→填入映像欄，並走與手動輸入＋Enter 相同的
   *  inspect／abuse-check 流程。後端 ``image_uri`` 已是完整 ECR 引用
   *  （registry/tenants/<ns>/<image>@<digest>，digest 已釘選）；舊後端無此欄
   *  時退回 ``image_name``（與 builds 頁 deployHref 同一退回規則）。 */
  function handlePickBuiltImage(buildId: string) {
    const b = (builtImages ?? []).find((x) => x.id === buildId);
    if (!b) {
      setPickedBuiltId(null);
      return;
    }
    const ref = b.image_uri || b.image_name;
    setPickedBuiltId(b.id);
    setImageRefInput(ref);
    runImageInspect(ref);
    runImageCheck(ref);
  }

  /** 把解析結果轉成 dispatch-engine 的 image_info（os＋architectures 清單）。 */
  function toImageInfo(info: ApiImageInspect | null): Record<string, unknown> | null {
    if (!info) return null;
    const real = realPlatforms(info);
    const architectures = (real.length
      ? real
      : [{ os: info.os ?? 'linux', architecture: info.architecture ?? 'amd64', variant: null }]
    ).map((p) =>
      [p.os ?? 'linux', p.architecture ?? ''].filter(Boolean).join('/') +
      (p.variant ? `/${p.variant}` : ''),
    );
    return {
      os: info.os ?? 'linux',
      os_version: info.os_version ?? undefined,
      architectures,
      schema_version: info.schema_version ?? 2,
    };
  }

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const b = await fetchBalance();
        if (!cancelled) setBalance(b.balance_cents / 100);
      } catch {
        /* 未登入或後端不可用：保持 null，顯示「—」 */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // 私有憑證清單：best-effort；?registry= 查詢參數預選（商店頁導來）
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await fetchRegistries();
        if (cancelled) return;
        setRegistries(list);
        const want = searchParams.get('registry');
        if (want && list.some((r) => r.id === want)) setSelectedRegistry(want);
      } catch {
        if (!cancelled) setRegistries([]);
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** 解析貼上的 docker run 指令（前端本地解析＋後端權威派送決策）。 */
  async function handleParse() {
    const result = parseDockerRun(dockerCmd);
    setParsed(result);
    setDispatch(null);
    // 工作包 QI1：只在 docker run 指令明確帶 --name 時才回填名稱
    // （parseDockerRun 的 result.name 僅來自 --name，見 lib/docker-run.ts）；
    // 映像字串永不用作名稱。
    if (!result.error && result.name) setAppName(result.name);
    // 2.3（工作包 IZ）：解析出的映像也過高風險清單檢制
    if (!result.error && result.image) runImageCheck(result.image);
    // 工作包 BH1：解析出的映像若與目前解析不同，重新向 registry 解析
    // （真 digest／OS-arch／大小／ports／HEALTHCHECK 同步到步驟 1）
    if (!result.error && result.image && result.image !== imageInspect?.requested_ref) {
      runImageInspect(result.image);
    }
    // 工作包 JE／1.37a：送後端取權威派送決策（host 參數自動改派專屬節點）。
    // 後端不可用（未登入／離線）時保留前端 hostLevel 提示，不擋流程。
    // 工作包 BH1：已知映像平台時一併送 image_info（避免 linux/amd64 假設誤判）。
    if (!result.error) {
      setDispatchLoading(true);
      try {
        const out = await parseDockerRunCommand(dockerCmd.trim(), toImageInfo(imageInspect));
        setDispatch(out.dispatch);
      } catch {
        setDispatch(null);
      } finally {
        setDispatchLoading(false);
      }
    }
  }

  /** 步驟 5「部署」：POST /v1/apps。 */
  async function handleDeploy() {
    setSubmitting(true);
    setSubmitError(null);
    // 映像來源：步驟 4 解析成功時以解析出的映像優先（任務 1.42：解析結果要真的
    // 反映到部署），否則沿用步驟 1 選擇的映像。補齊 docker.io/library/…:latest。
    const rawImage = deployImage;
    const image =
      rawImage.includes('/') || rawImage.includes(':') || rawImage.includes('@')
        ? rawImage
        : `docker.io/library/${rawImage}:latest`;
    // WORKPKG-BQ1: ports 權威為 image config ExposedPorts（步驟 1 inspect）；
    // 無法解析时才用 docker run -p 解析結果。主埠＝通用規則預選（使用者可改）。
    const inspectPorts = imageInspect ? exposedPortNumbers(imageInspect.exposed_ports) : [];
    const legacyPorts = inspectPorts.length ? inspectPorts : parsed?.ports ?? [];
    // WORKPKG-PA3：使用者在 PortEditor 自訂過連接埠 → 以 PortSpec dict 格式送出
    // （PA1 後端契約；後端未落地時會 422，訊息顯示於 submitError）；否則維持 BQ1
    // int[] 舊格式。送出前即時驗證，有錯誤就擋下（PortEditor 內已同步顯示）。
    const portIssues = portsCustomized
      ? validatePortSpecs(portSpecs, primaryPort, { maxExternalPorts: planDetail?.max_external_ports ?? null })
      : [];
    if (portIssues.length > 0) {
      setSubmitting(false);
      setSubmitError(`連接埠設定有误：${portIssues.map((i) => i.message).join('；')}`);
      return;
    }
    const sentPorts: (number | PortSpec)[] =
      portsCustomized && portSpecs.length > 0 ? portSpecs : legacyPorts;
    try {
      const created = await createApp({
        // 工作包 QI1：名稱必须是真的應用名稱（不再 fallback 到 rawImage）；
        // 未填名稱時「下一步／部署」已 disabled（見 form-actions gating）。
        name: appName.trim(),
        image,
        mode,
        // WORKPKG-CW1: 保持終端 → 副本固定 1（终端 session 绑单一 pod）。
        replicas: keepTerminal && mode === 'service' ? 1 : replicas,
        cpu_millicores: Math.round(cpuVcpu * 1000),
        memory_mb: memMb,
        persistent: false,
        // 工作包 UC：所選方案随部署送出（後端驗証存在／資格／資源上限，
        // 存入 run_options["plan"]；403／422 顯示于 submitError）
        plan: selectedPlanId ?? undefined,
        // WORKPKG-BQ1: ports 權威為 image config ExposedPorts（步驟 1 inspect）；
        // 主埠随通用規則預選送出（後端驗證：须在 finalPorts 內且非 SSH，否則忽略）。
        run_options: {
          ports: sentPorts,
          env: parsed?.env ?? {},
          volumes: parsed?.volumes ?? [],
          // WORKPKG-QP1／QD1：CPU request＝所選值两成（limit 維持 2×cpu 不变）——
          // QD1：預設預留 250m→100m（0.5 vCPU → request 100m／limit 1000m）；
          // tenant shared pool 塞更多應用，應用要用 CPU 時照樣可以衝到 limit。
          // 下限 50m（對齊 cpu 下限）。
          cpu_request_millicores: Math.max(50, Math.round(cpuVcpu * 200)),
          command: parsed && parsed.command.length > 0 ? parsed.command : null,
          // WORKPKG-CW1: 保持終端開關 → stdin＋tty（後端映射 chart stdin/tty；
          // 副本固定 1、停用自動擴縮、不自動補 80 埠）。
          stdin: keepTerminal && mode === 'service',
          tty: keepTerminal && mode === 'service',
          primary_port:
            primaryPort != null &&
            sentPorts.some((p) => (typeof p === 'number' ? p === primaryPort : p.container_port === primaryPort))
              ? primaryPort
              : null,
        },
        // 工作包 JE／1.37a：讓後端權威解析＋派送決策（host 參數自動改派專屬節點；
        // 決策被拒絕時後端回 422，錯誤顯示於 submitError）
        docker_run_command:
          parsed && !parsed.error && dockerCmd.trim() ? dockerCmd.trim() : undefined,
      });
      setCreatedId(created.id);
      setCreatedHost(created.subdomain ?? null);
      // 任務 1.42（WORKPKG-MV）：POST /v1/apps 不收自動擴縮／自動搬移欄位
      // （後端 AppCreate 無此欄），建立成功後立即 PATCH /v1/apps/{id}
      // （AppUpdate 收 autoscaling／rebalance，任務 1.53），使步驟 3 設定生效。
      // PATCH 失敗不回滾建立，僅於成功頁顯示警示。
      const patch: AppUpdatePayload = {};
      // WORKPKG-CW1: 保持終端時不送自動擴縮（HPA minReplicas 會蓋掉固定 1 副本）。
      if (autoScale && !(keepTerminal && mode === 'service')) {
        patch.autoscaling = {
          enabled: true,
          min_replicas: Math.min(asMin, asMax),
          max_replicas: Math.max(asMin, asMax),
          target_utilization: asTarget,
        };
      }
      if (autoMove) patch.rebalance = true;
      if (Object.keys(patch).length > 0) {
        try {
          await updateApp(created.id, patch);
        } catch (e2) {
          setCreatedWarning(
            `應用已建立，但自動調整設定沒有套用成功（${e2 instanceof Error ? e2.message : '未知原因'}）。可以在應用的「擴縮與資源」重新設定。`,
          );
        }
      }
    } catch (e) {
      setSubmitError(
        e instanceof ApiError && e.status === 401
          ? '登入已失效，請重新登入後再部署。'
          : e instanceof Error
            ? e.message
            : '部署失敗，請稍後再試。',
      );
    } finally {
      setSubmitting(false);
    }
  }

  // 工作包 UC：價格與資源上限全部來自所選方案（GET /v1/plans → data/plans.yaml）。
  // price_cents＝月基本價（分）；null＝待確认（任務 3.10）→ 空狀態，不自造數字
  // （原 `hourly = 0.017 * replicas` 硬編碼已移除——0.017 實為 RDS db.t3.micro
  //  單價，見 docs/pricing.md，與計算節點無關）。
  const planMonthlyDollars =
    selectedPlan?.price_cents != null ? selectedPlan.price_cents / 100 : null;
  // 滑桿上限：所選方案 limits.container.max 換算；方案未載入時退回
  // 2 vCPU／4096 MiB／8 GiB（僅 UI 佔位，後端 POST /v1/apps 仍權威驗証）
  const cpuMaxVcpu = selectedPlan ? selectedPlan.max_cpu_millicores / 1000 : 2;
  const memMaxMb = selectedPlan ? selectedPlan.max_memory_mb : 4096;
  const scratchMaxGi = selectedPlan?.volume_max_size_gib ?? 8;

  // 切換方案時收斂資源输入到新上限（避免送出後才吃 422）
  useEffect(() => {
    if (!selectedPlan) return;
    setCpuVcpu((v) => Math.min(v, selectedPlan.max_cpu_millicores / 1000));
    setMemMb((v) => Math.min(v, selectedPlan.max_memory_mb));
  }, [selectedPlan]);

  const platforms = realPlatforms(imageInspect);
  const exposed = imageInspect
    ? Object.keys(imageInspect.exposed_ports ?? {})
        .map((key) => ({ key, port: Number.parseInt(key.split('/')[0], 10) }))
        .filter((x) => Number.isFinite(x.port))
    : [];
  const hostPreview = `${(appName || 'app').toLowerCase()}-${tenantUsername ?? 'username'}.apps.hwyuan.uk`;
  const registry = registries.find((x) => x.id === selectedRegistry) ?? null;
  const envCount = parsed ? Object.keys(parsed.env).length : 0;
  const blocked = !!imageCheck?.high_risk || dispatch?.status === 'rejected';

  if (createdId) {
    return (
      <AppShell>
        <PageHead title="部署已送出" lead={`「${appName}」正在建立，通常一到兩分鐘就會開始執行。`} />
        <div className="stack">
          {createdHost && <AppUrl host={createdHost} appName={appName} />}
          {createdWarning && <Notice tone="warn">{createdWarning}</Notice>}
          <div className="form-actions">
            <button type="button" className="btn" onClick={() => router.push(`/apps/${createdId}`)}>
              查看應用
            </button>
            <Link href="/apps" className="btn btn--quiet">
              回我的應用
            </Link>
          </div>
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <PageHead title="部署應用" lead="選好映像、取個名字、決定資源，就會拿到一個 https 網址。" />

      <ol className="steps">
        {STEPS.map((s, i) => (
          <li key={s} aria-current={step === i + 1 ? 'step' : undefined} className={step > i + 1 ? 'is-done' : undefined}>
            <button
              type="button"
              // 工作包 CV1：無映像時只能留在／回首頁步驟，不能往前跳
              onClick={() => {
                if (i + 1 <= step || hasImage) setStep(i + 1);
              }}
            >
              {s}
            </button>
          </li>
        ))}
      </ol>

      <div className="split">
        <div>
          {step === 1 && (
            <div className="stack">
              <div className="row row--top">
                <div className="field grow">
                  <label htmlFor="image">映像</label>
                  <input
                    id="image"
                    className="mono"
                    value={imageRefInput}
                    onChange={(e) => {
                      setImageRefInput(e.target.value);
                      // WORKPKG-QD4：手動改映像欄→清空「從已建置映像選擇」的揀選。
                      setPickedBuiltId(null);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        runImageInspect(imageRefInput.trim());
                        runImageCheck(imageRefInput.trim());
                      }
                    }}
                    placeholder="nginx、ollama/ollama:latest 或 repo@sha256:…"
                    spellCheck={false}
                  />
                </div>
                <div className="field">
                  <span className="field__label" aria-hidden="true">&nbsp;</span>
                  <button
                    type="button"
                    className="btn btn--ghost"
                    onClick={() => {
                      runImageInspect(imageRefInput.trim());
                      runImageCheck(imageRefInput.trim());
                    }}
                    disabled={imageInspectLoading || !imageRefInput.trim()}
                  >
                    {imageInspectLoading ? '讀取中…' : '讀取映像'}
                  </button>
                </div>
              </div>

              {/* WORKPKG-QD4：從已建置映像選擇——GET /v1/builds 的 succeeded 清單
                  （最新在上）；揀選即填入上方映像欄並自動讀取映像資訊。保留手動輸入。 */}
              <div className="field">
                <label htmlFor="built-image">從已建置映像選擇</label>
                {builtImagesLoading && <Loading text="正在載入已建置映像…" />}
                {builtImagesError && !builtImagesLoading && (
                  <Notice tone="err">{builtImagesError}</Notice>
                )}
                {!builtImagesLoading && !builtImagesError && builtImages && builtImages.length === 0 && (
                  <p className="caption muted">
                    尚未有已建置映像——可手動輸入映像，或到 <Link href="/builds">映像建置</Link>{' '}
                    從 GitHub repo 建置。
                  </p>
                )}
                {!builtImagesLoading && !builtImagesError && builtImages && builtImages.length > 0 && (
                  <>
                    <select
                      id="built-image"
                      value={pickedBuiltId ?? ''}
                      onChange={(e) => handlePickBuiltImage(e.target.value)}
                    >
                      <option value="">— 選擇已建置映像 —</option>
                      {builtImages.map((b) => (
                        <option key={b.id} value={b.id}>
                          {builtImageName(b)}
                          {b.image_digest ? ` ＠ ${shortDigest(b.image_digest)}` : ''}
                        </option>
                      ))}
                    </select>
                    <span className="field__hint">
                      只列建置完成的映像，最新在上；揀選後會自動填入並讀取映像資訊。
                    </span>
                  </>
                )}
              </div>

              {!hasImage && (
                <p className="caption muted">
                  尚未輸入映像——請先填入要部署的映像（例如 <span className="mono">nginx</span>、
                  <span className="mono">ollama/ollama:latest</span> 或 <span className="mono">repo@sha256:…</span>），
                  輸入後「下一步」即可使用。平台不會預填任何映像。
                </p>
              )}

              {imageInspectLoading && <Loading text="正在向 registry 讀取映像資訊…" />}
              {imageInspectError && !imageInspectLoading && !imageInspect && <Notice tone="err">{imageInspectError}</Notice>}
              {imageCheck?.high_risk && (
                <Notice tone="err">
                  <p>
                    <strong>這個映像在禁止部署清單上。</strong>
                  </p>
                  <p>
                    {imageCheck.matched?.reason ?? '符合高風險規則'}（規則 <span className="mono">{imageCheck.matched?.pattern}</span>）。請換一個映像。
                  </p>
                </Notice>
              )}

              {imageInspect && !imageInspectLoading && (
                <KV
                  rows={[
                    [
                      'Digest',
                      <span key="d">
                        <span className="mono" title={imageInspect.digest}>
                          {imageInspect.digest.slice(0, 23)}…
                        </span>
                        <span className="field__hint"> 部署會鎖定這個版本，之後 tag 更新不會影響。</span>
                      </span>,
                    ],
                    [
                      '平台',
                      <span key="p">
                        {imageInspect.os ?? '?'}/{imageInspect.architecture ?? '?'}
                        {platforms.length > 1 && (
                          <span className="field__hint"> 共支援 {platforms.length} 種：{platforms.map(platformText).join('、')}</span>
                        )}
                      </span>,
                    ],
                    [
                      '大小',
                      <span key="s" className="row row--tight">
                        <span>
                          {imageInspect.compressed_size != null
                            ? `${(imageInspect.compressed_size / 1_000_000).toFixed(1)} MB（壓縮後）`
                            : 'registry 未提供'}
                        </span>
                        {imageQuota &&
                          (imageQuota.ok ? (
                            <Status tone="on">在方案上限 {imageQuota.limit} {imageQuota.unit} 內</Status>
                          ) : (
                            <Status tone="down">超過方案上限 {imageQuota.limit} {imageQuota.unit}</Status>
                          ))}
                        {!imageQuota && imageQuotaError && <span className="caption muted">{imageQuotaError}</span>}
                      </span>,
                    ],
                    [
                      '連接埠',
                      // WORKPKG-PA3：BQ1 的單選 radio 換成共用 PortEditor（表格：容器埠／
                      // 協定／對外型態／主埠單選＋即時驗證）。映像沒宣告埠時使用者仍可
                      // 手動新增；CV1「無預設映像」與空映像守衛不動、不預填任何值。
                      <div key="ports" className="stack--tight">
                        <PortEditor
                          ports={portSpecs}
                          primaryPort={primaryPort}
                          onChange={(nextPorts, nextPrimary) => {
                            setPortSpecs(nextPorts);
                            setPrimaryPort(nextPrimary);
                            setPortsCustomized(true);
                          }}
                          maxExternalPorts={planDetail?.max_external_ports ?? null}
                          suggestions={exposed.map((e) => e.port)}
                          // WORKPKG-PA4：每列顯示生成的对外網址＋複製按鈕（命名前
                          // hostPreview 带 app/username 佔位，與步驟總覽網址預覽同源）。
                          subdomain={hostPreview}
                        />
                        {exposed.length === 0 && portSpecs.length === 0 && (
                          <span className="muted caption">映像沒有宣告連接埠。可在上表手動新增，或到「進階」用 docker run -p 指定。</span>
                        )}
                        {primaryPort == null ? (
                          <span className="text-down caption">這個映像只開放 SSH，常駐服務需要一個 HTTP 連接埠。</span>
                        ) : (
                          <span className="field__hint">網址會連到選中的 HTTP 主埠。</span>
                        )}
                      </div>,
                    ],
                    ['資料目錄', Object.keys(imageInspect.volumes ?? {}).length ? <span key="v" className="mono">{Object.keys(imageInspect.volumes).join('、')}</span> : '無'],
                    ['健康檢查', imageInspect.healthcheck ? '映像有設定，平台會沿用' : '映像沒有設定'],
                    ['執行身分', imageInspect.user ? <span key="u" className="mono">{imageInspect.user}</span> : 'root（映像未指定）'],
                    [
                      '啟動指令',
                      imageInspect.entrypoint?.length || imageInspect.cmd?.length ? (
                        <span key="c" className="mono">
                          {[...(imageInspect.entrypoint ?? []), ...(imageInspect.cmd ?? [])].join(' ')}
                        </span>
                      ) : (
                        '映像未指定'
                      ),
                    ],
                    ['安全檢查', imageCheckLoading ? '檢查中…' : imageCheck ? (imageCheck.high_risk ? <Status key="h" tone="down">禁止部署</Status> : <Status key="h" tone="on">通過</Status>) : '—'],
                  ]}
                />
              )}

              {/* WORKPKG-CW1：純 shell 映像（bash/sh）且無宣告連接埠 → 提示。
                  此類映像以一般常駐模式部署會立刻 exit 0（無 TTY）→ CrashLoopBackOff；
                  已自動打開「保持終端」開關（步驟 2 可見／可改）。 */}
              {keepTerminal && looksLikeShellImage(imageInspect) && (
                <Notice tone="warn">
                  這個映像的啟動指令是 shell（{[...(imageInspect?.entrypoint ?? []), ...(imageInspect?.cmd ?? [])].join(' ') || '未指定'}）
                  {exposed.length === 0 ? '，且沒有宣告連接埠' : ''}。以一般常駐模式部署時容器會立刻結束並反复重啟；
                  已自動打開「保持終端」（等同 docker run -it，副本固定 1、不自動擴縮、不自動補 80 埠）。
                  可在步驟 2 調整。
                </Notice>
              )}

              {(highRiskImages?.length ?? 0) > 0 && (
                <details className="disclosure">
                  <summary>禁止部署的映像（{highRiskImages!.length} 條規則）</summary>
                  <div className="disclosure__body">
                    <ul className="caption">
                      {highRiskImages!.map((h) => (
                        <li key={h.pattern}>
                          <span className="mono">{h.pattern}</span>：{h.reason}
                        </li>
                      ))}
                    </ul>
                  </div>
                </details>
              )}
              {highRiskError && <p className="caption muted">{highRiskError}</p>}
            </div>
          )}

          {step === 2 && (
            <div className="stack">
              <div className="field">
                <label htmlFor="app-name">應用名稱</label>
                <input
                  id="app-name"
                  value={appName}
                  onChange={(e) => setAppName(e.target.value)}
                  // 工作包 QI1：placeholder 只示例格式，不从映像推算名稱。
                  placeholder="例如 my-app"
                  autoComplete="off"
                  spellCheck={false}
                  aria-describedby="app-name-hint"
                />
                <span className="field__hint" id="app-name-hint">
                  {!appName.trim()
                    ? '請輸入名稱，只能用小寫英文、數字和連字號。'
                    : !tenantUsername
                      ? '登入後會檢查網址是否可用。'
                      : subdomainChecking
                        ? '檢查網址中…'
                        : subdomainError
                          ? subdomainError
                          : subdomainCheck
                            ? subdomainCheck.available
                              ? <Status tone="on">網址可以使用</Status>
                              : <Status tone="down">網址不能使用：{subdomainCheck.reason ?? '已被使用'}</Status>
                            : null}
                </span>
              </div>

              <fieldset className="field">
                <legend className="field__label">執行模式</legend>
                <div className="choices" role="radiogroup">
                  {MODES.map((m) => (
                    <button
                      key={m.value}
                      type="button"
                      role="radio"
                      className="choice"
                      aria-checked={mode === m.value}
                      onClick={() => setMode(m.value)}
                    >
                      <span className="choice__title">{m.title}</span>
                      <span className="choice__desc">{m.desc}</span>
                    </button>
                  ))}
                </div>
                {mode === 'service' && (
                  <div className="panel panel--line toggle-row" style={{ marginTop: 12 }}>
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={keepTerminal}
                        onChange={(e) => {
                          setKeepTerminal(e.target.checked);
                          setKeepTerminalAuto(false);
                        }}
                      />
                      保持終端（等同 docker run -it）
                    </label>
                    <span className="field__hint toggle-row__desc">
                      {keepTerminal
                        ? keepTerminalAuto
                          ? '已偵測此映像的啟動指令是 shell（bash／sh），自動打開保持終端——否则容器會立刻結束、反复重啟。副本固定為 1、不自動擴縮、不自動補 80 埠。'
                          : '容器會配置 stdin＋tty（可用終端機連進去操作）。副本固定為 1、不自動擴縮、不自動補 80 埠。'
                        : '給 ubuntu、alpine 這類工具型映像用：開啟後容器不會立刻結束，可從「日誌與終端」連進去操作。網站、API 等一般服務不需要。'}
                    </span>
                  </div>
                )}
              </fieldset>

              <KV
                rows={[
                  [
                    '環境變數',
                    envCount ? (
                      <span key="e" className="mono">
                        {Object.keys(parsed!.env).join('、')}
                      </span>
                    ) : (
                      <span key="e" className="muted">無。可在「進階」貼上 docker run 指令匯入。</span>
                    ),
                  ],
                  ['儲存空間', parsed?.volumes.length ? <span key="v" className="mono">{parsed.volumes.join('、')}</span> : '臨時空間（重啟後清空）'],
                  ['啟動指令', parsed?.command.length ? <span key="c" className="mono">{parsed.command.join(' ')}</span> : '沿用映像設定'],
                ]}
              />
            </div>
          )}

          {step === 3 && (
            <div className="stack">
              <fieldset className="field">
                <legend className="field__label">方案</legend>
                {plansLoading && <Loading text="載入方案…" />}
                {plansError && <Notice tone="err">{plansError} 沒有方案資料就無法部署，請稍後再試。</Notice>}
                {!plansLoading && !plansError && plans.length === 0 && <Notice tone="err">目前沒有可用的方案，請聯絡營運人員。</Notice>}
                <div className="choices" role="radiogroup">
                  {plans.map((p) => {
                    const ok = planSelectable(p);
                    return (
                      <button
                        key={p.id}
                        type="button"
                        role="radio"
                        className="choice"
                        aria-checked={selectedPlanId === p.id}
                        disabled={!ok}
                        onClick={() => setSelectedPlanId(p.id)}
                      >
                        <span className="choice__title">
                          {p.name} {!ok && <span className="tag">需驗證</span>}
                        </span>
                        <span className="choice__desc">
                          每個副本最多 {p.max_cpu_millicores / 1000} vCPU · {p.max_memory_mb} MiB
                        </span>
                        <span className="choice__desc">{p.price_cents != null ? `${formatDollars(p.price_cents)}／月` : '價格尚未公布'}</span>
                      </button>
                    );
                  })}
                </div>
                {planDetail && (
                  <p className="field__hint">
                    {planDetail.max_external_ports === 0 ? '不能對外' : `最多 ${planDetail.max_external_ports} 個對外連接埠`}
                    <span className="sep" />
                    映像上限 {planDetail.image_max_size_mb} MB
                    {planDetail.volume_max_size_gib != null && (
                      <>
                        <span className="sep" />
                        儲存空間上限 {planDetail.volume_max_size_gib} GiB
                      </>
                    )}
                    {planDetail.max_custom_domains != null && (
                      <>
                        <span className="sep" />
                        自訂網域 {planDetail.max_custom_domains} 個
                      </>
                    )}
                  </p>
                )}
                {planDetailError && <p className="field__hint">{planDetailError}</p>}
              </fieldset>

              <div className="grid-3">
                <div className="field">
                  <label htmlFor="cpu">每個副本 CPU</label>
                  <input type="range" aria-label="CPU 滑桿" min={0.05} max={cpuMaxVcpu} step={0.05} value={Math.min(cpuVcpu, cpuMaxVcpu)} onChange={(e) => setCpuVcpu(Number(e.target.value))} />
                  <div className="row row--tight">
                    <input id="cpu" type="number" step="0.25" min="0.05" max={cpuMaxVcpu} value={cpuVcpu} onChange={(e) => setCpuVcpu(Number(e.target.value) || 0.05)} />
                    <span className="caption muted nowrap">vCPU，上限 {cpuMaxVcpu}</span>
                  </div>
                </div>
                <div className="field">
                  <label htmlFor="mem">每個副本記憶體</label>
                  <input type="range" aria-label="記憶體滑桿" min={64} max={memMaxMb} step={64} value={Math.min(memMb, memMaxMb)} onChange={(e) => setMemMb(Number(e.target.value))} />
                  <div className="row row--tight">
                    <input id="mem" type="number" min="64" max={memMaxMb} value={memMb} onChange={(e) => setMemMb(Number(e.target.value) || 64)} />
                    <span className="caption muted nowrap">MiB，上限 {memMaxMb}</span>
                  </div>
                </div>
                <div className="field">
                  <label htmlFor="scratch">暫存空間</label>
                  <input type="range" aria-label="暫存空間滑桿" min={1} max={scratchMaxGi} step={1} value={Math.min(scratchGi, scratchMaxGi)} onChange={(e) => setScratchGi(Number(e.target.value))} />
                  <div className="row row--tight">
                    <input id="scratch" type="number" min={1} max={scratchMaxGi} value={scratchGi} onChange={(e) => setScratchGi(Number(e.target.value) || 1)} />
                    <span className="caption muted nowrap">GiB</span>
                  </div>
                  <span className="field__hint">
                    {volumeQuota
                      ? volumeQuota.ok
                        ? '用滿會被重新啟動。'
                        : `超過方案上限 ${volumeQuota.limit} ${volumeQuota.unit}。`
                      : volumeQuotaError ?? '用滿會被重新啟動。'}
                  </span>
                </div>
              </div>

              <div className="field">
                <span className="field__label">副本數</span>
                <div className="row row--tight">
                  <button type="button" className="btn btn--quiet btn--small" aria-label="減少副本" disabled={keepTerminal && mode === 'service'} onClick={() => setReplicas((r) => Math.max(1, r - 1))}>
                    −
                  </button>
                  <strong className="num">{keepTerminal && mode === 'service' ? 1 : replicas}</strong>
                  <button type="button" className="btn btn--quiet btn--small" aria-label="增加副本" disabled={keepTerminal && mode === 'service'} onClick={() => setReplicas((r) => Math.min(20, r + 1))}>
                    +
                  </button>
                  <span className="caption muted">
                    {keepTerminal && mode === 'service'
                      ? '保持終端時副本固定為 1（終端 session 綁定單一 pod）。'
                      : '兩個以上的副本會分散到不同可用區，其中一區故障時仍能服務。'}
                  </span>
                </div>
              </div>

              <div className="panel panel--line stack">
                <label className="check">
                  <input
                    type="checkbox"
                    checked={autoScale && !(keepTerminal && mode === 'service')}
                    disabled={keepTerminal && mode === 'service'}
                    onChange={(e) => setAutoScale(e.target.checked)}
                  />
                  依流量自動增減副本
                </label>
                {keepTerminal && mode === 'service' && (
                  <span className="field__hint">保持終端時不自動擴縮（副本固定 1）。</span>
                )}
                {autoScale && (
                  <div className="grid-3">
                    <div className="field">
                      <label htmlFor="as-min">最少</label>
                      <input id="as-min" type="number" min={1} max={20} value={asMin} onChange={(e) => setAsMin(Number(e.target.value) || 1)} />
                    </div>
                    <div className="field">
                      <label htmlFor="as-max">最多</label>
                      <input id="as-max" type="number" min={1} max={20} value={asMax} onChange={(e) => setAsMax(Number(e.target.value) || 1)} />
                    </div>
                    <div className="field">
                      <label htmlFor="as-target">CPU 目標使用率（%）</label>
                      <input id="as-target" type="number" min={1} max={100} value={asTarget} onChange={(e) => setAsTarget(Number(e.target.value) || 1)} />
                    </div>
                  </div>
                )}
                <label className="check">
                  <input type="checkbox" checked={autoMove} onChange={(e) => setAutoMove(e.target.checked)} />
                  允許平台在節點維護時搬移副本（兩個以上副本時逐一搬移）
                </label>
              </div>

              <CostPreview
                currentHourly={null}
                maxHourly={null}
                replicas={replicas}
                maxReplicas={autoScale ? Math.max(asMax, replicas) : replicas}
                pendingNote={
                  selectedPlan
                    ? selectedPlan.price_cents != null
                      ? `「${selectedPlan.name}」月費 ${formatDollars(selectedPlan.price_cents)}；用量費用另計，部署後在帳單頁查看。`
                      : `「${selectedPlan.name}」的價格尚未公布。`
                    : undefined
                }
              />
            </div>
          )}

          {step === 4 && (
            <div className="stack">
              <div className="field">
                <label htmlFor="docker-run">從 docker run 指令匯入</label>
                <textarea
                  id="docker-run"
                  rows={3}
                  value={dockerCmd}
                  onChange={(e) => setDockerCmd(e.target.value)}
                  placeholder="docker run -p 8080:80 -e TZ=Asia/Taipei -v data:/var/lib/data nginx"
                  spellCheck={false}
                />
                <span className="field__hint">會帶入名稱、連接埠、環境變數、儲存空間和啟動指令。</span>
              </div>
              <div className="form-actions">
                <button type="button" className="btn btn--ghost" onClick={handleParse} disabled={!dockerCmd.trim()}>
                  匯入
                </button>
                {dispatchLoading && <span className="caption muted">判斷執行位置中…</span>}
              </div>

              {parsed?.error && <Notice tone="err">{parsed.error}</Notice>}
              {parsed && !parsed.error && (
                <Notice tone="ok">
                  已匯入 <span className="mono">{parsed.image}</span>
                  {parsed.ports.length ? `，連接埠 ${parsed.ports.join('、')}` : ''}
                  {envCount ? `，${envCount} 個環境變數` : ''}
                  {parsed.volumes.length ? `，${parsed.volumes.length} 個儲存空間` : ''}。
                </Notice>
              )}
              {parsed && parsed.unsupported.length > 0 && <Notice tone="warn">這些參數不支援，會被忽略：{parsed.unsupported.join('；')}</Notice>}
              {dispatch && (
                <Notice tone={dispatch.status === 'rejected' ? 'err' : dispatch.pool === 'shared' ? 'ok' : 'warn'}>
                  <p>
                    執行位置：<strong>{poolLabel(dispatch.pool)}</strong>
                    {dispatch.status === 'coming_soon' && '（即將支援）'}
                  </p>
                  {dispatch.reasons.length > 0 && <p>原因：{dispatch.reasons.join('；')}</p>}
                  {dispatch.notes.length > 0 && <p className="muted">{dispatch.notes.join('；')}</p>}
                  {dispatch.status === 'rejected' && <p>這個指令無法部署，請調整參數或換映像。</p>}
                </Notice>
              )}
              {!dispatch && parsed && parsed.hostLevel.length > 0 && (
                <Notice tone="warn">
                  指令用到主機層級的參數（{parsed.hostLevel.join('、')}），需要改在專屬節點執行，費用會不同。送出時會再確認。
                </Notice>
              )}
              {!imageInspect && !imageInspectLoading && !(parsed?.ports.length) && mode === 'service' && (
                <Notice tone="warn">
                  讀不到映像的連接埠，平台會預設使用 80。如果程式不是聽 80，網址會打不開；請回到第一步讀取映像，或用 -p 指定。
                </Notice>
              )}

              <div className="field">
                <label htmlFor="registry">私有 Registry 憑證</label>
                <select id="registry" value={selectedRegistry} onChange={(e) => setSelectedRegistry(e.target.value)}>
                  <option value="">不需要（公開映像）</option>
                  {registries.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}（{r.registry_host}）
                    </option>
                  ))}
                </select>
                <span className="field__hint">
                  沒有憑證？到 <Link href="/registries">私有 Registry</Link> 新增。
                </span>
              </div>
            </div>
          )}

          {step === 5 && (
            <div className="stack">
              <KV
                rows={[
                  // 工作包 QI1：不再 fallback 到 currentImage——未填時明示「未填寫」。
                  ['應用名稱', appName.trim() || <span key="n" className="text-down">未填寫，請回步驟 2 輸入</span>],
                  ['映像', <span key="i" className="mono">{deployImage}</span>],
                  ['執行模式', MODES.find((m) => m.value === mode)?.title ?? mode],
                  ['方案', selectedPlan ? selectedPlan.name : <span key="p" className="text-down">方案未載入，無法部署</span>],
                  ['執行位置', dispatch ? poolLabel(dispatch.pool) : poolLabel('shared')],
                  ['資源', `${replicas} 個副本，每個 ${cpuVcpu} vCPU · ${memMb} MiB · 暫存 ${scratchGi} GiB`],
                  ['自動調整', `${autoScale ? `自動增減 ${Math.min(asMin, asMax)}–${Math.max(asMin, asMax)} 個副本（CPU ${asTarget}%）` : '固定副本數'}；${autoMove ? '允許搬移' : '不搬移'}`],
                  ['環境變數', envCount ? `${envCount} 個` : '無'],
                  ['私有憑證', registry ? `${registry.name}（${registry.registry_host}）` : '不使用'],
                  [
                    '費用',
                    planMonthlyDollars != null
                      ? `方案月費 $${planMonthlyDollars.toFixed(2)}，用量另計`
                      : '方案價格尚未公布；實際用量會顯示在帳單頁',
                  ],
                  ['目前餘額', balance !== null ? formatDollars(Math.round(balance * 100)) : '—'],
                ]}
              />
              <label className="check">
                <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
                我已閱讀並同意可接受使用政策
              </label>
              {blocked && <Notice tone="err">這個設定目前無法部署，請回到前面的步驟調整。</Notice>}
              {submitError && <Notice tone="err">部署失敗：{submitError}</Notice>}
            </div>
          )}

          <div className="form-actions">
            {step > 1 && (
              <button type="button" className="btn btn--quiet" onClick={() => setStep((s) => s - 1)}>
                上一步
              </button>
            )}
            {step < 5 ? (
              <button
                type="button"
                className="btn"
                // 工作包 CV1：步驟 1 未輸入映像時「下一步」disabled
                // 工作包 QI1：步驟 2 未輸入應用名稱時「下一步」disabled
                // （hint「請輸入名稱…」在名稱欄下方同步顯示）。
                disabled={
                  (step === 1 && !hasImage) ||
                  (step === 2 && !appName.trim())
                }
                onClick={() => setStep((s) => s + 1)}
              >
                下一步：{STEPS[step]}
              </button>
            ) : (
              // 工作包 QI1：部署鈕加 !appName.trim()——名稱必填，不用映像字串代稱。
              <button type="button" className="btn" disabled={!agreed || submitting || selectedPlanId == null || blocked || !deployImage.trim() || !appName.trim()} onClick={handleDeploy}>
                {submitting ? '部署中…' : '部署'}
              </button>
            )}
          </div>
        </div>

        <aside className="panel stack">
          <h3>部署後的網址</h3>
          <AppUrl host={hostPreview} appName={(appName || 'app').toLowerCase()} linked={false} />
          <KV
            rows={[
              ['映像', <span key="i" className="mono">{deployImage}</span>],
              ['方案', selectedPlan?.name ?? '—'],
              ['副本', `${replicas} 個 · ${cpuVcpu} vCPU · ${memMb} MiB`],
              ['餘額', balance !== null ? formatDollars(Math.round(balance * 100)) : '—'],
            ]}
          />
        </aside>
      </div>
    </AppShell>
  );
}
