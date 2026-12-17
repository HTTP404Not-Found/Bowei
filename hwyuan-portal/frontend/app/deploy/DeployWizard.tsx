'use client';

import { useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import AppShell from '@/components/AppShell';
import CostPreview from '@/components/CostPreview';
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
  // WORKPKG-BK5：dead 函式接回 UI（子網域可用性＋配額檢查）
  checkSubdomain,
  checkQuota,
  // WORKPKG-BK4：所選方案詳情（GET /v1/plans/{plan_id}）
  fetchPlanDetail,
  ApiError,
  type ApiPlan,
  type ApiRegistry,
  type ApiCheckImage,
  type ApiHighRiskImage,
  type SubdomainCheckOut,
  type QuotaCheckResult,
  type ApiImageInspect,
  type AppUpdatePayload,
  type DispatchDecision,
} from '@/lib/api';
// WORKPKG-BQ1: 通用主埠規則（HTTP 候選優先、不取 SSH；mirror 後端 template_ports.py）
import { exposedPortNumbers, selectPrimaryPort } from '@/lib/port-policy';

/**
 * 部署精靈（任務 1.42）：
 * - 步驟 4「解析」：前端解析 docker run 指令（lib/docker-run.ts）並送
 *   POST /v1/docker-run/parse（工作包 JE／任務 1.37a）取得後端權威派送決策
 *   （host 層級參數自動改派專屬節點）；後端不可用（未登入／離線）時退回
 *   前端 hostLevel 提示。解析結果映射到連接埠／環境變數／卷／命令／執行模式，
 *   並同步到步驟 1／2 的欄位。
 * - 步驟 5「部署」：POST /v1/apps 建立應用（帶 docker_run_command 讓後端
 *   權威改派）；成功後導向 /apps/{id}。
 * - 餘額：GET /v1/billing/balance（未登入或失敗時顯示「—」，不用示意值）。
 * - 步驟 3（WORKPKG-MV／任務 1.42 DoD「每副本資源滑桿」）：CPU／記憶體／暫存
 *   提供滑桿＋數字輸入雙控制；自動擴縮最少／最多／目標／指標改控制式輸入，
 *   並反映到步驟 5 確認頁與 CostPreview 上限。POST /v1/apps 不收擴縮欄位，
 *   建立成功後立即 PATCH /v1/apps/{id}（AppUpdate 收 autoscaling／rebalance，
 *   任務 1.53）使步驟 3 設定實際生效。
 * - 方案與價格（工作包 UC，2026-12-17；WORKPKG-UB 审計修正）：步驟 3 方案按鈕、
 *   資源上限與費用全部改接真 API——GET /v1/plans（權威來源 data/plans.yaml，
 *   公开端點）；POST /v1/apps 带所選方案 id（後端驗証存在／資格／資源上限，
 *   存入 run_options["plan"]）。價格 price_cents 現况全部 null（任務 3.10 待定案）
 *   → 顯示空狀態，**不**硬編碼任何數字（原 0.017/hr 已移除）。
 * - 映像解析（工作包 BH1，2026-12-17）：步驟 1 改接真 API——
 *   POST /v1/images/inspect（後端向 registry 抓取 manifest／config，以
 *   image-inspector 鏡像解析），顯示真 digest／OS-arch／壓縮大小／ExposedPorts／
 *   HEALTHCHECK／USER；移除原「骨架示意」假資料。解析結果同時提供步驟 4
 *   docker-run parse 的 image_info（避免 linux/amd64 假設誤判派送）。
 */

const STEPS = ['1 映像', '2 設定', '3 資源與擴縮', '4 進階', '5 確認'];

/** 工作包 JE／1.37a：派送節點池代號 → 中文標籤（dispatch-engine POOL_*）。 */
const POOL_LABELS: Record<string, string> = {
  shared: '共享節點池（Kata microVM）',
  'dedicated-x86': '專屬 x86 節點',
  'dedicated-gpu': '專屬 GPU 節點',
  'dedicated-arm64': '專屬 Graviton（arm64）節點',
  'dedicated-windows-2022': '專屬 Windows 2022 節點',
  reject: '拒絕部署',
};

function poolLabel(pool: string): string {
  return POOL_LABELS[pool] ?? pool;
}

export default function DeployWizard() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // 初始映像：?image= 查詢參數（商店搜尋結果／範本卡片導來）
  const initialImage = searchParams.get('image') ?? 'nginx';

  const qStep = Number(searchParams.get('step'));
  const [step, setStep] = useState(
    Number.isFinite(qStep) && qStep >= 1 && qStep <= 5 ? qStep : 1,
  );
  const [appName, setAppName] = useState(initialImage);
  // 工作包 BH1：步驟 1 映像引用輸入（可改貼其他映像／digest 重新解析）
  const [imageRefInput, setImageRefInput] = useState(initialImage);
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
  const [mode, setMode] = useState<'service' | 'job' | 'interactive'>('service');
  const [agreed, setAgreed] = useState(false);

  // 步驟 4：docker run 解析結果
  const [dockerCmd, setDockerCmd] = useState('');
  const [parsed, setParsed] = useState<DockerRunParseResult | null>(null);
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
  // WORKPKG-BQ1: 主埠（通用規則預選：HTTP 候選優先、不取 SSH；步驟 1 可改）。
  const [primaryPort, setPrimaryPort] = useState<number | null>(null);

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
          setPlansError(e instanceof ApiError ? e.message : '無法取得方案清單');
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
        setPlanDetailError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
          setHighRiskError(e instanceof ApiError ? `(${e.status}) ${e.message}` : ' High-risk image list fetch failed');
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
        setSubdomainError(e instanceof ApiError ? `(${e.status}) ${e.message}` : ' Subdomain check failed');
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
          e instanceof ApiError
            ? e.status === 401
              ? '401 Login required for quota check'
              : e.status === 404
                ? '404 Tenant not created yet, cannot check quota'
                : `(${e.status}) ${e.message}`
            : ' Quota check failed'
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
          e instanceof ApiError
            ? e.status === 401
              ? '401 Login required for quota check'
              : `(${e.status}) ${e.message}`
            : ' Quota check failed'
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
      setPrimaryPort(selectPrimaryPort(exposedPortNumbers(result.exposed_ports)));
    } catch (e) {
      setImageInspect(null);
      setPrimaryPort(null);
      // WORKPKG-BP1：404＝「找不到映像或需登入」（不存在／私有／錯 tag），後端 detail
      // 已是完整說明（含引用與原因），直接显示；401＝平台需登入；其餘＝e.message。
      setImageInspectError(
        e instanceof ApiError
          ? e.status === 401
            ? '映像解析需要登入（POST /v1/images/inspect 回 401），請登入後重試'
            : e.status === 404
              ? e.detail
              : e.message
          : '映像解析失敗',
      );
    } finally {
      setImageInspectLoading(false);
    }
  }

  /** 把解析結果轉成 dispatch-engine 的 image_info（os＋architectures 清單）。 */
  function toImageInfo(info: ApiImageInspect | null): Record<string, unknown> | null {
    if (!info) return null;
    const architectures = (info.platforms?.length
      ? info.platforms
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
    const rawImage =
      parsed && !parsed.error && parsed.image ? parsed.image : initialImage;
    const image =
      rawImage.includes('/') || rawImage.includes(':')
        ? rawImage
        : `docker.io/library/${rawImage}:latest`;
    // WORKPKG-BQ1: ports 權威為 image config ExposedPorts（步驟 1 inspect）；
    // 無法解析时才用 docker run -p 解析結果。主埠＝通用規則預選（使用者可改）。
    const inspectPorts = imageInspect ? exposedPortNumbers(imageInspect.exposed_ports) : [];
    const finalPorts = inspectPorts.length ? inspectPorts : parsed?.ports ?? [];
    try {
      const created = await createApp({
        name: appName || rawImage,
        image,
        mode,
        replicas,
        cpu_millicores: Math.round(cpuVcpu * 1000),
        memory_mb: memMb,
        persistent: false,
        // 工作包 UC：所選方案随部署送出（後端驗証存在／資格／資源上限，
        // 存入 run_options["plan"]；403／422 顯示于 submitError）
        plan: selectedPlanId ?? undefined,
        // WORKPKG-BQ1: ports 權威為 image config ExposedPorts（步驟 1 inspect）；
        // 主埠随通用規則預選送出（後端驗證：须在 finalPorts 內且非 SSH，否則忽略）。
        run_options: {
          ports: finalPorts,
          env: parsed?.env ?? {},
          volumes: parsed?.volumes ?? [],
          command: parsed && parsed.command.length > 0 ? parsed.command : null,
          primary_port:
            primaryPort != null && finalPorts.includes(primaryPort) ? primaryPort : null,
        },
        // 工作包 JE／1.37a：讓後端權威解析＋派送決策（host 參數自動改派專屬節點；
        // 決策被拒絕時後端回 422，錯誤顯示於 submitError）
        docker_run_command:
          parsed && !parsed.error && dockerCmd.trim() ? dockerCmd.trim() : undefined,
      });
      setCreatedId(created.id);
      // 任務 1.42（WORKPKG-MV）：POST /v1/apps 不收自動擴縮／自動搬移欄位
      // （後端 AppCreate 無此欄），建立成功後立即 PATCH /v1/apps/{id}
      // （AppUpdate 收 autoscaling／rebalance，任務 1.53），使步驟 3 設定生效。
      // PATCH 失敗不回滾建立，僅於成功頁顯示警示。
      const patch: AppUpdatePayload = {};
      if (autoScale) {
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
            `應用已建立，但自動擴縮／自動搬移設定送出失敗（${e2 instanceof ApiError ? e2.message : '未知錯誤'}），可於應用詳情頁「擴縮與資源」修改。`,
          );
        }
      }
    } catch (e) {
      setSubmitError(
        e instanceof ApiError
          ? e.status === 401
            ? '未登入或 token 失效（HTTP 401）。請先登入取得 id token 後再送出。'
            : e.message
          : '未知錯誤',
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

  if (createdId) {
    return (
      <AppShell>
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 24 }}>
          <h2 style={{ color: 'var(--ok)' }}>✓ 部署已送出</h2>
          <p>
            應用 <strong>{appName}</strong> 已建立（id：<code>{createdId}</code>），狀態「部署中」。
          </p>
          {createdWarning && (
            <p style={{ color: 'var(--ink)', fontSize: 13, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 10 }}>
              [!] {createdWarning}
            </p>
          )}
          <button
            style={{ background: 'var(--link)', color: 'var(--paper)', border: 'none', borderRadius: 'var(--radius)', padding: '8px 16px', cursor: 'pointer' }}
            onClick={() => router.push(`/apps/${createdId}`)}
          >
            前往應用詳情 →
          </button>{' '}
          <button onClick={() => router.push('/apps')}>回我的應用</button>
        </section>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <h1>部署精靈</h1>
      <ol style={{ display: 'flex', gap: 16, listStyle: 'none', padding: 0 }}>
        {STEPS.map((s, i) => (
          <li
            key={s}
            style={{
              cursor: 'pointer',
              fontWeight: step === i + 1 ? 700 : 400,
              color: step === i + 1 ? 'var(--link)' : 'var(--muted)',
            }}
            onClick={() => setStep(i + 1)}
          >
            {s}
          </li>
        ))}
      </ol>

      {step === 1 && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2>步驟 1：映像解析（image-inspector 解析＋registry 真資料）</h2>
          {/* 工作包 BH1：映像引用可貼 tag 或 digest，送 POST /v1/images/inspect */}
          <p>
            映像：
            <input
              value={imageRefInput}
              onChange={(e) => setImageRefInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') runImageInspect(imageRefInput.trim());
              }}
              placeholder="nginx 或 ollama/ollama:latest 或 repo@sha256:…"
              style={{ padding: 6, minWidth: 320 }}
            />{' '}
            <button
              type="button"
              onClick={() => runImageInspect(imageRefInput.trim())}
              disabled={imageInspectLoading || !imageRefInput.trim()}
            >
              {imageInspectLoading ? '解析中…' : '解析'}
            </button>
            {imageInspect && imageInspect.requested_ref !== initialImage && (
              <span style={{ color: 'var(--muted)', fontSize: 13 }}>
                （目前解析：{imageInspect.requested_ref}）
              </span>
            )}
          </p>
          {imageInspectLoading && (
            <p style={{ color: 'var(--muted)', fontSize: 13 }}>
              向 registry 抓取 manifest／config 並解析中（POST /v1/images/inspect）…
            </p>
          )}
          {imageInspectError && !imageInspectLoading && !imageInspect && (
            <p style={{ color: 'var(--ink)', fontSize: 13 }}>
              [×] 映像解析失敗：{imageInspectError}
            </p>
          )}
          {imageInspect && !imageInspectLoading && (
            <dl style={{ display: 'grid', gridTemplateColumns: '120px 1fr', rowGap: 6 }}>
              <dt>digest</dt>
              <dd style={{ wordBreak: 'break-all' }}>
                {imageInspect.digest}
                <span style={{ color: 'var(--muted)', fontSize: 13 }}>
                  （部署一律使用此 digest，不受 tag 變動影響
                  {imageInspect.index_digest ? `；index ${imageInspect.index_digest.slice(0, 19)}…` : ''}）
                </span>
              </dd>
              <dt>OS / 架構</dt>
              <dd>
                {imageInspect.os ?? '?'} / {imageInspect.architecture ?? '?'}
                {imageInspect.platforms?.length > 1 && (
                  <span style={{ color: 'var(--muted)', fontSize: 13 }}>
                    （registry 共 {imageInspect.platforms.length} 個平台：
                    {imageInspect.platforms
                      .map((p) => `${p.os ?? '?'}/${p.architecture ?? '?'}${p.variant ? `/${p.variant}` : ''}`)
                      .join('、')}
                    ；本頁以 {imageInspect.platform_requested} 解析）
                  </span>
                )}
              </dd>
              <dt>大小</dt>
              <dd>
                {imageInspect.compressed_size != null
                  ? `壓縮後 ${(imageInspect.compressed_size / 1_000_000).toFixed(1)} MB（方案上限 ${selectedPlan ? `${selectedPlan.image_max_size_mb} MB` : '待定'}）`
                  : '（registry 未提供壓縮大小）'}
                {/* WORKPKG-BK5：POST /v1/quotas/check（kind=image）即時配額檢查 */}
                {imageInspect.compressed_size != null && (
                  imageQuota ? (
                    imageQuota.ok ? (
                      <span style={{ color: 'var(--ok)', fontSize: 13 }}>　✓ 配額檢查通過（{imageQuota.size}{imageQuota.unit}／上限 {imageQuota.limit}{imageQuota.unit}）</span>
                    ) : (
                      <span style={{ color: 'var(--ink)', fontSize: 13, fontWeight: 600 }}>　⚠ 超出映像配額（{imageQuota.size}{imageQuota.unit}／上限 {imageQuota.limit}{imageQuota.unit}），部署時可能被拒</span>
                    )
                  ) : imageQuotaError ? (
                    <span style={{ color: 'var(--muted)', fontSize: 13 }}>　配額檢查：{imageQuotaError}</span>
                  ) : (
                    <span style={{ color: 'var(--muted)', fontSize: 13 }}>　配額檢查中…</span>
                  )
                )}
              </dd>
              <dt>連接埠</dt>
              <dd>
                {/* WORKPKG-BQ1: ports 權威為 image config ExposedPorts；主埠以
                    通用規則預選（HTTP 候選優先、不取 SSH），多埠時使用者可改。 */}
                {Object.keys(imageInspect.exposed_ports ?? {}).length ? (
                  <>
                    {Object.keys(imageInspect.exposed_ports)
                      .map((key) => ({ key, port: Number.parseInt(key.split('/')[0], 10) }))
                      .filter((x) => Number.isFinite(x.port))
                      .map(({ key, port }) => (
                        <label key={key} style={{ marginRight: 14, whiteSpace: 'nowrap' }}>
                          <input
                            type="radio"
                            name="primaryPort"
                            checked={primaryPort === port}
                            onChange={() => setPrimaryPort(port)}
                          />{' '}
                          {key}
                          {primaryPort === port ? '（主埠）' : ''}
                        </label>
                      ))}
                    {primaryPort == null && (
                      <div style={{ color: 'var(--ink)', fontSize: 13, marginTop: 4, fontWeight: 600 }}>
                        ⚠ 此映像只曝露 SSH 埠，無可選的 HTTP 主埠——service 模式部署將被後端拒絕（請更换映像或指定 ports）
                      </div>
                    )}
                    <div style={{ color: 'var(--muted)', fontSize: 13, marginTop: 4 }}>
                      埠來自映像 config ExposedPorts（權威）；主埠預設依 HTTP 候選優先（80/8080/8000/3000/8081/443/8443），可更改
                    </div>
                  </>
                ) : (
                  '映像未宣告 ExposedPorts（如需對外請於步驟 4 指定）'
                )}
              </dd>
              <dt>卷</dt>
              <dd>
                {Object.keys(imageInspect.volumes ?? {}).length
                  ? Object.keys(imageInspect.volumes).join('、')
                  : '無（VOLUME 未宣告）'}
              </dd>
              <dt>健康檢查</dt>
              <dd>
                {imageInspect.healthcheck
                  ? `HEALTHCHECK：${JSON.stringify(imageInspect.healthcheck)}`
                  : '映像沒有 HEALTHCHECK → 不設探針（可在步驟 4 自訂）'}
              </dd>
              <dt>執行身分</dt>
              <dd>{imageInspect.user ?? 'root（映像未指定 USER）'}</dd>
              <dt>啟動命令</dt>
              <dd>
                {imageInspect.entrypoint?.length || imageInspect.cmd?.length
                  ? `${imageInspect.entrypoint?.length ? `ENTRYPOINT ${imageInspect.entrypoint.join(' ')}` : ''}${imageInspect.entrypoint?.length && imageInspect.cmd?.length ? ' ＋ ' : ''}${imageInspect.cmd?.length ? `CMD ${imageInspect.cmd.join(' ')}` : ''}`
                  : '（映像未指定）'}
              </dd>
              <dt>派送結果</dt>
              <dd>
                {dispatch
                  ? poolLabel(dispatch.pool)
                  : '共享節點池（Kata microVM）（linux/amd64 假設；步驟 4 解析後以真平台更新）'}
              </dd>
            </dl>
          )}
          <p style={{ color: 'var(--ink)' }}>[!] 若映像需要 hostNetwork、GPU 或只有 arm64，這裡會改顯示「專屬節點」與月費差異</p>
          {/* 2.3（工作包 IZ）：高風險映像 pre-check 結果 */}
          {imageCheckLoading && (
            <p style={{ color: 'var(--muted)', fontSize: 13 }}>高風險映像檢制中…</p>
          )}
          {imageCheck?.high_risk && (
            <div style={{ background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12, marginTop: 8 }}>
              <strong style={{ color: 'var(--ink)' }}>⛔ 命中高風險映像清單</strong>
              <p style={{ color: 'var(--ink)', fontSize: 13, margin: '4px 0 0' }}>
                映像 {imageCheck.image} 符合規則「{imageCheck.matched?.pattern}」：{imageCheck.matched?.reason}。
                部署時將被拒絕（HTTP 403），請更換映像。
              </p>
            </div>
          )}
          {imageCheck && !imageCheck.high_risk && !imageCheckLoading && (
            <p style={{ color: 'var(--ok)', fontSize: 13 }}>✓ 高風險映像檢制：未命中 deny list</p>
          )}
          {/* WORKPKG-BK5：GET /v1/abuse/high-risk-images — 完整 deny list（部署前自查） */}
          {highRiskError && (
            <p style={{ color: 'var(--muted)', fontSize: 13 }}>高風險映像清單：{highRiskError}</p>
          )}
          {highRiskImages && highRiskImages.length > 0 && (
            <details style={{ marginTop: 8 }}>
              <summary style={{ fontSize: 13, cursor: 'pointer' }}>
                高風險映像 deny list（{highRiskImages.length} 條規則，部署時命中將被拒絕 HTTP 403）
              </summary>
              <ul style={{ margin: '6px 0 0', paddingLeft: 20, fontSize: 13 }}>
                {highRiskImages.map((h) => (
                  <li key={h.pattern}>
                    <code>{h.pattern}</code>：{h.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}

      {step === 2 && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2>步驟 2：設定</h2>
          <p>
            應用名稱：<input value={appName} onChange={(e) => setAppName(e.target.value)} style={{ padding: 6 }} />{' '}
            <span style={{ color: 'var(--muted)', fontSize: 13 }}>
              網址格式：{appName || '…'}-{tenantUsername ?? '‹帳號›'}.apps.hwyuan.uk
            </span>
          </p>
          {/* WORKPKG-BK5：GET /v1/subdomains/check/{label} — 命名欄即時可用性檢查（防抖 500ms） */}
          <p style={{ marginTop: -8 }}>
            {!appName.trim() ? (
              <span style={{ color: 'var(--muted)', fontSize: 13 }}>子網域檢查：請先填應用名稱</span>
            ) : !tenantUsername ? (
              <span style={{ color: 'var(--muted)', fontSize: 13 }}>子網域檢查：登入後以 GET /v1/subdomains/check 確認可用性</span>
            ) : subdomainChecking ? (
              <span style={{ color: 'var(--muted)', fontSize: 13 }}>子網域檢查中…</span>
            ) : subdomainError ? (
              <span style={{ color: 'var(--muted)', fontSize: 13 }}>子網域檢查：{subdomainError}</span>
            ) : subdomainCheck ? (
              subdomainCheck.available ? (
                <span style={{ color: 'var(--ok)', fontSize: 13 }}>
                  ✓ 子網域 {subdomainCheck.label}.apps.hwyuan.uk 可用
                </span>
              ) : (
                <span style={{ color: 'var(--ink)', fontSize: 13, fontWeight: 600 }}>
                  ⚠ 子網域 {subdomainCheck.label} 不可用：{subdomainCheck.reason ?? '已被使用或仍在回收期內'}
                </span>
              )
            ) : null}
          </p>
          <p>
            對外方式：
            <select defaultValue="http">
              <option value="http">HTTP</option>
              <option value="tcp">TCP</option>
              <option value="udp">UDP</option>
              <option value="none">不對外</option>
            </select>
          </p>
          <p>
            環境變數：
            {parsed && Object.keys(parsed.env).length > 0
              ? Object.entries(parsed.env).map(([k, v]) => `${k}=${v}`).join('、')
              : '（無；於步驟 4 貼 docker run -e 解析）'}
          </p>
          <p>卷：{parsed?.volumes.length ? parsed.volumes.join('、') : '預設臨時，可改持久並選大小'}</p>
          <p>命令覆寫：{parsed?.command.length ? parsed.command.join(' ') : '（無）'}</p>
        </section>
      )}

      {step === 3 && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2>步驟 3：方案、資源與擴縮</h2>
          <p>
            方案：{' '}
            {plansLoading && <span style={{ color: 'var(--muted)' }}>方案載入中（GET /v1/plans）…</span>}
            {plansError && (
              <span style={{ color: 'var(--ink)' }}>[×] {plansError}——無方案資料不能部署，請稍後重試或連繫營運。</span>
            )}
            {!plansLoading && !plansError && plans.length === 0 && (
              <span style={{ color: 'var(--ink)' }}>[×] 方案清單為空（後端 data/plans.yaml 無方案）。</span>
            )}
            {plans.map((p) => {
              const ok = planSelectable(p);
              const selected = selectedPlanId === p.id;
              return (
                <button
                  key={p.id}
                  style={{
                    marginRight: 8,
                    fontWeight: selected ? 700 : 400,
                    border: selected ? '2px solid var(--link)' : '1px solid var(--rule)',
                  }}
                  disabled={!ok}
                  title={
                    ok
                      ? `${p.id}：每副本上限 ${p.max_cpu_millicores} mCPU／${p.max_memory_mb} MiB；${p.price_cents != null ? `月費 ${formatDollars(p.price_cents)}` : '價格待定案（任務 3.10）'}`
                      : '需完成身分／付款驗證才能使用（新帳號僅可使用 shared-mini）'
                  }
                  onClick={() => setSelectedPlanId(p.id)}
                >
                  {p.name}
                  {p.price_cents != null ? `（${formatDollars(p.price_cents)}／月）` : ''}
                  {!ok ? '（需驗證）' : ''}
                </button>
              );
            })}
            {selectedPlan && (
              <span style={{ color: 'var(--muted)', fontSize: 13 }}>
                已選 {selectedPlan.id}：每副本上限 {selectedPlan.max_cpu_millicores} mCPU／{selectedPlan.max_memory_mb} MiB
              </span>
            )}
          </p>
          {/* WORKPKG-BK4（2026-12-17）：所選方案詳情（GET /v1/plans/{plan_id}）；
              價格 null＝待定案（任務 3.10），如實顯示「價格待定案」，不自造數字。 */}
          {selectedPlanId && (
            <div style={{ background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12, margin: '8px 0 12px' }}>
              <p style={{ margin: 0, fontSize: 13, fontWeight: 700 }}>方案詳情（GET /v1/plans/{'{plan_id}'}）</p>
              {planDetailError && (
                <p style={{ margin: '4px 0 0', fontSize: 13, color: 'var(--ink)' }}>
                  [×] 詳情載入失敗：{planDetailError}——不影響部署（資格由後端驗証）。
                </p>
              )}
              {planDetail && (
                <dl style={{ display: 'grid', gridTemplateColumns: '160px 1fr', rowGap: 4, margin: '6px 0 0', fontSize: 13 }}>
                  <dt>方案</dt><dd>{planDetail.name}（{planDetail.id}／{planDetail.tier}）</dd>
                  <dt>月基本價</dt>
                  <dd>{planDetail.price_cents != null ? formatDollars(planDetail.price_cents) : '價格待定案（任務 3.10）'}</dd>
                  <dt>需驗證</dt><dd>{planDetail.requires_verification ? '是（新帳號僅可使用 shared-mini）' : '否'}</dd>
                  <dt>對外端口上限</dt><dd>{planDetail.max_external_ports === 0 ? '不對外' : `${planDetail.max_external_ports} 個`}</dd>
                  <dt>映像大小上限</dt><dd>{planDetail.image_max_size_mb} MB</dd>
                  <dt>卷大小上限</dt><dd>{planDetail.volume_max_size_gib != null ? `${planDetail.volume_max_size_gib} GiB` : '—'}</dd>
                  <dt>自訂網域上限</dt><dd>{planDetail.max_custom_domains != null ? `${planDetail.max_custom_domains} 個` : '—'}</dd>
                  <dt>每副本資源上限</dt>
                  <dd>{planDetail.max_cpu_millicores} mCPU／{planDetail.max_memory_mb} MiB</dd>
                </dl>
              )}
            </div>
          )}
          <fieldset style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)' }}>
            <legend>
              每個副本的資源（滑桿＋數字輸入；上限來自所選方案的 limits.container.max{selectedPlan ? `：${selectedPlan.id}` : ''}）
            </legend>
            <p>
              CPU：{' '}
              <input type="range" min={0.05} max={cpuMaxVcpu} step={0.05} value={Math.min(cpuVcpu, cpuMaxVcpu)} onChange={(e) => setCpuVcpu(Number(e.target.value))} style={{ width: 160, verticalAlign: 'middle' }} />{' '}
              <input type="number" step="0.25" min="0.05" max={cpuMaxVcpu} value={cpuVcpu} onChange={(e) => setCpuVcpu(Number(e.target.value) || 0.05)} style={{ width: 70 }} /> vCPU（方案上限 {cpuMaxVcpu} vCPU）
            </p>
            <p>
              記憶體：{' '}
              <input type="range" min={64} max={memMaxMb} step={64} value={Math.min(memMb, memMaxMb)} onChange={(e) => setMemMb(Number(e.target.value))} style={{ width: 160, verticalAlign: 'middle' }} />{' '}
              <input type="number" min="64" max={memMaxMb} value={memMb} onChange={(e) => setMemMb(Number(e.target.value) || 64)} style={{ width: 80 }} /> MiB（方案上限 {memMaxMb} MiB）
            </p>
            <p>
              暫存空間：{' '}
              <input type="range" min={1} max={scratchMaxGi} step={1} value={Math.min(scratchGi, scratchMaxGi)} onChange={(e) => setScratchGi(Number(e.target.value))} style={{ width: 160, verticalAlign: 'middle' }} />{' '}
              <input type="number" min={1} max={scratchMaxGi} value={scratchGi} onChange={(e) => setScratchGi(Number(e.target.value) || 1)} style={{ width: 60 }} /> GiB（超過會被重新啟動）
              {/* WORKPKG-BK5：POST /v1/quotas/check（kind=volume）即時配額檢查 */}
              {tenantUsername && (
                volumeQuota ? (
                  volumeQuota.ok ? (
                    <span style={{ color: 'var(--ok)', fontSize: 13 }}>　✓ 暫存盤配額通過（{volumeQuota.size}{volumeQuota.unit}／上限 {volumeQuota.limit}{volumeQuota.unit}）</span>
                  ) : (
                    <span style={{ color: 'var(--ink)', fontSize: 13, fontWeight: 600 }}>　⚠ 超出暫存盤配額（{volumeQuota.size}{volumeQuota.unit}／上限 {volumeQuota.limit}{volumeQuota.unit}）</span>
                  )
                ) : volumeQuotaError ? (
                  <span style={{ color: 'var(--muted)', fontSize: 13 }}>　暫存盤配額檢查：{volumeQuotaError}</span>
                ) : (
                  <span style={{ color: 'var(--muted)', fontSize: 13 }}>　暫存盤配額檢查中…</span>
                )
              )}
            </p>
          </fieldset>
          <p>
            副本數：
            <button onClick={() => setReplicas((r) => Math.max(1, r - 1))}>-</button>{' '}
            <strong>{replicas}</strong>{' '}
            <button onClick={() => setReplicas((r) => Math.min(20, r + 1))}>+</button>
          </p>
          <p>
            <label>
              <input type="checkbox" checked={autoScale} onChange={(e) => setAutoScale(e.target.checked)} /> 自動擴縮
            </label>{' '}
            最少 <input type="number" min={1} max={20} value={asMin} onChange={(e) => setAsMin(Number(e.target.value) || 1)} style={{ width: 50 }} /> 最多{' '}
            <input type="number" min={1} max={20} value={asMax} onChange={(e) => setAsMax(Number(e.target.value) || 1)} style={{ width: 50 }} /> 依{' '}
            <select value={asMetric} onChange={(e) => setAsMetric(e.target.value as 'cpu' | 'mem')}><option value="cpu">CPU</option><option value="mem">記憶體</option></select>{' '}
            目標 <input type="number" min={1} max={100} value={asTarget} onChange={(e) => setAsTarget(Number(e.target.value) || 1)} style={{ width: 50 }} /> %
          </p>
          <p style={{ color: 'var(--muted)', fontSize: 13 }}>
            （自動擴縮參數為建立時意向：建立成功後經 PATCH 送出、存入 run_options["autoscaling"]；
            後端 HPA 以 CPU 目標利用率擴縮，「記憶體」指標偏好僅供參考。之後可於應用詳情頁「擴縮與資源」修改（任務 1.43a））
          </p>
          <p>
            <label>
              <input type="checkbox" checked={autoMove} onChange={(e) => setAutoMove(e.target.checked)} /> 自動搬移
            </label>{' '}
            允許平台在節點之間重新平衡（副本數 &gt;= 2 才會搬移，逐一進行）
          </p>
          <p style={{ color: 'var(--muted)' }}>分佈：副本自動分散到 3 個可用區；某個可用區故障時其餘副本繼續服務</p>
          <CostPreview
            currentHourly={null}
            maxHourly={null}
            replicas={replicas}
            maxReplicas={autoScale ? Math.max(asMax, replicas) : replicas}
            pendingNote={
              selectedPlan
                ? selectedPlan.price_cents != null
                  ? `所選方案「${selectedPlan.name}」月基本價 ${formatDollars(selectedPlan.price_cents)}／月（plans.yaml price_cents）；每副本用量計費尚未公布，部署後於／billing 頁顯示。`
                  : `所選方案「${selectedPlan.name}」月費待定案（plans.yaml price_cents 為 null，任務 3.10 待 owner 確認）；定案後自動顯示，此處不標示推定數字。`
                : undefined
            }
          />
        </section>
      )}

      {step === 4 && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2>步驟 4：進階（docker run 參數）</h2>
          <p>
            貼上一行 <code>docker run</code> 指令自動解析：
            <input
              value={dockerCmd}
              onChange={(e) => setDockerCmd(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleParse()}
              placeholder="docker run -p 8080:80 -e FOO=bar nginx"
              style={{ width: '100%', maxWidth: 480, padding: 6 }}
            />{' '}
            <button onClick={handleParse} disabled={!dockerCmd.trim()}>解析</button>
          </p>
          {parsed?.error && <p style={{ color: 'var(--ink)', fontSize: 13 }}>{parsed.error}</p>}
          {parsed && !parsed.error && (
            <p style={{ color: 'var(--ok)', fontSize: 13 }}>
              ✓ 解析完成：映像 {parsed.image}
              {parsed.name ? `、名稱 ${parsed.name}` : ''}
              {parsed.ports.length ? `、連接埠 ${parsed.ports.join('、')}` : ''}
              {Object.keys(parsed.env).length ? `、環境變數 ${Object.keys(parsed.env).length} 個` : ''}
              {parsed.volumes.length ? `、卷 ${parsed.volumes.length} 個` : ''}
            </p>
          )}
          {parsed && parsed.unsupported.length > 0 && (
            <p style={{ color: 'var(--ink)', fontSize: 13 }}>
              [!] 不支援／需注意：{parsed.unsupported.join('；')}
            </p>
          )}
          {dispatch && (
            <p style={{
              fontSize: 13, borderRadius: 'var(--radius)', padding: 10,
              color: dispatch.status === 'rejected' ? 'var(--ink)' : dispatch.pool === 'shared' ? 'var(--ok)' : 'var(--link-dark)',
              background: dispatch.status === 'rejected' ? 'var(--mist)' : dispatch.pool === 'shared' ? 'var(--mist)' : 'var(--mist)',
              border: `1px solid ${dispatch.status === 'rejected' ? 'var(--rule)' : dispatch.pool === 'shared' ? 'var(--rule)' : 'var(--rule)'}`,
            }}>
              {dispatch.status === 'rejected' ? '[×]' : '[✓]'} 後端派送決策（任務 1.37a／1.37）：
              <strong>{poolLabel(dispatch.pool)}</strong>
              {dispatch.status === 'coming_soon' && '（即將支援）'}
              {dispatch.reasons.length > 0 && (
                <span>　原因：{dispatch.reasons.join('；')}</span>
              )}
              {dispatch.notes.length > 0 && (
                <span>　備註：{dispatch.notes.join('；')}</span>
              )}
              {dispatch.status === 'rejected' && '　此指令無法部署，請調整參數或映像。'}
            </p>
          )}
          {!dispatch && dispatchLoading && (
            <p style={{ color: 'var(--muted)', fontSize: 13 }}>派送決策計算中…</p>
          )}
          {!dispatch && parsed && parsed.hostLevel.length > 0 && (
            <p style={{ color: 'var(--ink)', fontSize: 13, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 10 }}>
              [!] 偵測到 host 層級參數：{parsed.hostLevel.join('、')}。
              依任務 1.37a 規則，此類需求將<strong>改派專屬節點</strong>（dedicated node）並更新月費；
              後端派送決策端點（POST /v1/docker-run/parse）目前不可用，建立應用時後端仍會權威改派，
              若決策被拒絕，將於送出時顯示錯誤。
            </p>
          )}
          <table style={{ borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--rule)', textAlign: 'left' }}>
                <th style={{ padding: 6 }}><code>docker run</code> 參數</th>
                <th style={{ padding: 6 }}>對應設定</th>
                <th style={{ padding: 6 }}>目前值</th>
              </tr>
            </thead>
            <tbody>
              <tr style={{ borderBottom: '1px solid var(--mist)' }}><td style={{ padding: 6 }}><code>-p</code></td><td style={{ padding: 6 }}>對外方式／連接埠</td><td style={{ padding: 6 }}>
                {/* WORKPKG-BQ1: 未解析時不默默顯示 80——明確標「未解析」。 */}
                {imageInspect && exposedPortNumbers(imageInspect.exposed_ports).length
                  ? `映像 ExposedPorts：${exposedPortNumbers(imageInspect.exposed_ports).join('、')}${primaryPort != null ? `（主埠 ${primaryPort}）` : ''}${parsed?.ports.length ? `；docker run -p：${parsed.ports.join('、')}` : ''}`
                  : parsed?.ports.length
                    ? `${parsed.ports.join('、')}（映像 config 未解析，暫用 docker run -p 解析結果）`
                    : '未解析（無法取得映像 config——請於步驟 1 解析映像或確認映像公開可取）'}
              </td></tr>
              <tr style={{ borderBottom: '1px solid var(--mist)' }}><td style={{ padding: 6 }}><code>-e</code></td><td style={{ padding: 6 }}>環境變數</td><td style={{ padding: 6 }}>{parsed && Object.keys(parsed.env).length ? Object.entries(parsed.env).map(([k, v]) => `${k}=${v}`).join('、') : '（無）'}</td></tr>
              <tr style={{ borderBottom: '1px solid var(--mist)' }}><td style={{ padding: 6 }}><code>-v</code></td><td style={{ padding: 6 }}>卷</td><td style={{ padding: 6 }}>{parsed?.volumes.length ? parsed.volumes.join('、') : '（無）'}</td></tr>
              <tr style={{ borderBottom: '1px solid var(--mist)' }}><td style={{ padding: 6 }}><code>--restart</code> / <code>--network</code> / <code>--privileged</code></td><td style={{ padding: 6 }}>不支援的參數明確提示；host 層級參數自動改派專屬節點並更新費用</td><td style={{ padding: 6 }}>{parsed?.unsupported.length ? parsed.unsupported.join('；') : '（無）'}</td></tr>
            </tbody>
          </table>
          {/* WORKPKG-BQ1: ports 未解析＋service 模式 → 明確警告（不默默用 80）。 */}
          {!imageInspect && !imageInspectLoading && !(parsed?.ports.length) && mode === 'service' && (
            <p style={{ color: 'var(--ink)', fontSize: 13, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 10 }}>
              [!] 映像 ports 未解析：無法自動選定主埠。部署時後端將預設暴露 80 埠——若映像實際未監聽 80，對外存取會失敗；請於步驟 1 解析映像或手動確認 ports。
            </p>
          )}
          <p>
            執行模式：
            <select value={mode} onChange={(e) => setMode(e.target.value as 'service' | 'job' | 'interactive')}>
              <option value="service">service</option>
              <option value="job">job</option>
              <option value="interactive">interactive</option>
            </select>
          </p>
          <p>
            私有 registry 憑證：
            <select
              value={selectedRegistry}
              onChange={(e) => setSelectedRegistry(e.target.value)}
              title={registries.length > 0 ? '來源：GET /v1/registries' : '尚未登入或後端無私有憑證'}
            >
              <option value="">無</option>
              {registries.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}（{r.registry_host}）
                </option>
              ))}
            </select>
            {selectedRegistry && (
              <span style={{ color: 'var(--muted)', fontSize: 13 }}>
                　明文 credential 由呼叫端轉送 Secrets Manager，本表單不顯示、不儲存明文。
              </span>
            )}
          </p>
        </section>
      )}

      {step === 5 && (
        <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
          <h2>步驟 5：確認</h2>
          <dl style={{ display: 'grid', gridTemplateColumns: '120px 1fr', rowGap: 6 }}>
            <dt>應用名稱</dt><dd>{appName || initialImage}（網址 {appName || initialImage}-‹帳號›.apps.hwyuan.uk）</dd>
            <dt>映像</dt><dd>{initialImage}</dd>
            <dt>方案</dt><dd>{selectedPlan ? `${selectedPlan.name}（${selectedPlan.id}）` : '—（方案資料未載入，無法部署）'}</dd>
            <dt>執行位置</dt><dd>{dispatch ? `${poolLabel(dispatch.pool)}${dispatch.pool === 'shared' ? '，3 個可用區' : ''}` : '共享節點池（Kata microVM），3 個可用區'}</dd>
            <dt>資源</dt><dd>{replicas} 副本 ×（{cpuVcpu} vCPU / {memMb} MiB / 暫存 {scratchGi} GiB）　自動擴縮 {autoScale ? `${asMin}–${asMax}（${asMetric === 'cpu' ? 'CPU' : '記憶體'}目標 ${asTarget}%）` : '關'}　自動搬移：{autoMove ? '開' : '關'}</dd>
            <dt>擴縮套用</dt><dd>建立後經 PATCH 存入 run_options["autoscaling"]；可於詳情頁「擴縮與資源」預覽／套用（任務 1.43a）</dd>
            <dt>環境變數</dt><dd>{parsed && Object.keys(parsed.env).length ? `${Object.keys(parsed.env).length} 個` : '無'}　卷：{parsed?.volumes.length ? `${parsed.volumes.length} 個` : '無'}</dd>
            <dt>docker run</dt><dd>{parsed && !parsed.error ? `映像 ${parsed.image}${parsed.command.length ? `，命令 ${parsed.command.join(' ')}` : ''}` : '無額外參數'}</dd>
            <dt>執行模式</dt><dd>{mode}</dd>
            <dt>私有憑證</dt>
            <dd>
              {selectedRegistry
                ? (() => {
                    const r = registries.find((x) => x.id === selectedRegistry);
                    return r ? `${r.name}（${r.registry_host}，secret_ref：${r.secret_ref}）` : selectedRegistry;
                  })()
                : '無'}
            </dd>
          </dl>
          <p>
            費用：{' '}
            {planMonthlyDollars != null
              ? `方案月基本價 $${planMonthlyDollars.toFixed(2)}／月（plans.yaml price_cents）；用量計費每 5 分鐘自餘額預估扣款，每小時對帳`
              : '方案月費待定案（data/plans.yaml price_cents 為 null，任務 3.10 待 owner 確認）——此處不顯示推定數字；實際用量計費於／billing 頁顯示'}
          </p>
          <p>
            餘額：{balance !== null ? formatDollars(Math.round(balance * 100)) : '—（未登入或無法取得）'}
          </p>
          <label>
            <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} /> 我已閱讀可接受使用政策
          </label>
          {submitError && (
            <p style={{ color: 'var(--ink)', fontSize: 13, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 10 }}>
              部署失敗：{submitError}
            </p>
          )}
          <p style={{ color: 'var(--muted)', fontSize: 13 }}>
            （「部署」送出 POST /v1/apps；需要已登入的 id token）
          </p>
        </section>
      )}

      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 12, marginTop: 16 }}>
        <button disabled={step === 1} onClick={() => setStep((s) => s - 1)}>上一步</button>
        {step < 5 ? (
          <button onClick={() => setStep((s) => s + 1)}>下一步</button>
        ) : (
          <button
            disabled={!agreed || submitting || selectedPlanId == null}
            title={selectedPlanId == null ? '方案資料未載入（GET /v1/plans）；無方案不能部署' : undefined}
            onClick={handleDeploy}
          >
            {submitting ? '部署中…' : '部署'}
          </button>
        )}
      </div>
    </AppShell>
  );
}