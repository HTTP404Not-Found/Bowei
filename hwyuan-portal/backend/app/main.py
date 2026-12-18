"""FastAPI application entry point (task 1.31 skeleton)."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import settings
from app.db import Base, engine
from app.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from app.routers import (
    abuse,
    account,
    admin,
    apps,
    billing,
    builds,
    catalog,
    compose_advanced,
    costguard,
    dns,
    docker_run,
    domains,
    events,
    health,
    images,
    plans,
    quotas,
    registries,
    registry_credentials,
    retention,
    stacks,
    streams,
    subdomains,
    tenants,
    usage,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI):
    # Skeleton: create tables directly. Production uses Alembic
    # migrations (alembic/ directory, task 1.31 DoD).
    Base.metadata.create_all(bind=engine)
    # WORKPKG-PR6：既有 DB 冪等補欄位（create_all 不會 ALTER 既有表；
    # production 為 PVC 上的 SQLite，P1-3 新欄位靠這步補上）。
    from app.db import ensure_schema

    ensure_schema()
    # Task 1.39（工作包 JL）：ROUTE53_BACKEND=boto3 時注入真 Route 53
    # client（IAM role／AWS_PROFILE，不寫金鑰）；預設維持 in-memory。
    from app.services.route53_boto import apply_route53_backend

    apply_route53_backend()
    # Task 2.3（工作包 IZ）：ABUSE_ALERT_BACKEND=boto3 時注入真 SNS
    # 告警 notifier（IAM role／AWS_PROFILE，不寫金鑰）；預設維持 logging。
    from app.services.sns_boto import apply_alert_backend

    apply_alert_backend()
    # 工作包 NZ（2.4）：CERT_BACKEND=acm 時注入真 ACM 憑證 provisioner
    #（DNS 驗證，IAM role／AWS_PROFILE，不寫金鑰）；預設維持不注入（domains 停在 verified）。
    from app.services.certs_boto import apply_cert_backend

    apply_cert_backend()
    # WORKPKG-PR6 P0-1：DNS_RESOLVER_BACKEND=system/public 時注入真實 DNS
    # resolver（dnspython，TXT/CNAME 所有權驗證）；預設不注入（維持離線
    # 骨架行為：「驗證」回「DNS resolver 未設定」）。
    from app.services.dns_resolver import apply_dns_resolver_backend

    dns_backend = apply_dns_resolver_backend()
    logger.info("PR6: DNS resolver backend=%s", dns_backend)
    # 工作包 RP（限定 email 註冊）：COGNITO_ADMIN_BACKEND=boto3 時注入真
    # cognito-idp admin client（供 POST /v1/admin/invites）；預設維持 in-memory。
    from app.services.cognito_admin import apply_cognito_admin_backend

    apply_cognito_admin_backend()
    # 工作包 BG1（任務 2.7 最後一哩）：BUILD_RUNNER_BACKEND=buildkit 時注入真
    # BuildKit executor（kubectl exec → build-system/buildkitd 內 buildctl
    # build→push ECR→回傳 digest；push 憑據用 pod 挂载的 DOCKER_CONFIG，portal
    # 不經手）。預設 none：不注入，維持骨架離線行為（dispatch 標「runner 未設定」）。
    from app.services.buildkit_executor import apply_build_backend

    apply_build_backend()
    # 工作包 MN（2.23）：RETENTION_PURGE_ENABLED=true 時啟動行程內 purge 排程器
    # 背景執行緒（供 lab 單 pod SQLite 等無法跨 pod 共用 DB 的部署；正式環境
    # 建議改用 K8s CronJob：hwyuan-gitops/platform/retention-purge/）。
    # 預設（未設定）不啟動，不影響現有測試與 API 行為。
    from app.jobs.retention_purge import start_background_scheduler

    purge_stop_event = start_background_scheduler()
    # WORKPKG-V3（UA10-B3）：NODE_SYNC_ENABLED=true 時啟動 cluster→DB 節點同步
    # 背景執行緒（kubectl get nodes／top nodes／get pods → nodes 表 upsert），
    # 讓 GET /v1/admin/nodes 有帶用量的真資料；手動触发见
    # POST /v1/admin/nodes:sync。預設（未設定）不啟動，不影響現有測試。
    from app.jobs.node_sync import start_background_scheduler as start_node_sync_scheduler

    node_sync_stop_event = start_node_sync_scheduler()
    # WORKPKG-BO1：APP_DEPLOY_SYNC_ENABLED=true 時啟動 app 部署狀態同步背景
    # 執行緒（image ECR mirror＋ArgoCD reconcile＋status 回寫），讓 app 不再
    # 永遠卡 CREATING／URL 404。預設（未設定）不啟動，不影響現有測試。
    from app.jobs.app_deploy_sync import start_background_scheduler as start_app_deploy_sync

    app_deploy_stop_event = start_app_deploy_sync()
    # WORKPKG-PR2：USAGE_METERING_ENABLED=true 時啟動用量計量背景執行緒
    # （metrics-server pod usage／request×replicas 估算 → upsert usage_records），
    # 讓 GET /v1/usage/summary 有真資料（USER-JOURNEY-7 P1-1 全零問題）。
    # 預設（未設定）不啟動，不影響現有測試。
    from app.jobs.usage_meter import start_background_scheduler as start_usage_meter

    usage_meter_stop_event = start_usage_meter()
    # WORKPKG-PR6：DOMAIN_SYNC_ENABLED=true 時啟動自訂網域路由同步＋孤兒
    # 清理背景執行緒（P1-4/P1-5）；預設（未設定）不啟動，不影響現有測試。
    from app.jobs.domain_sync import start_background_scheduler as start_domain_sync

    domain_sync_stop_event = start_domain_sync()
    # 工作包 BZ7：啟動時把非終態 stack 部署任務重新入列（crash recovery；
    # 部署為冪等 apply，重跑收斂到相同狀態）。
    from app.services import stack_deploy

    try:
        recovered = stack_deploy.recover_pending_deployments()
        if recovered:
            logger.info("BZ7: re-enqueued %d pending stack deployments", recovered)
    except Exception:  # noqa: BLE001 - recovery 失敗不阻斷啟動
        logger.exception("BZ7: stack deployment recovery failed (non-fatal)")
    yield
    if purge_stop_event is not None:
        purge_stop_event.set()
    if node_sync_stop_event is not None:
        node_sync_stop_event.set()
    if app_deploy_stop_event is not None:
        app_deploy_stop_event.set()
    if usage_meter_stop_event is not None:
        usage_meter_stop_event.set()
    if domain_sync_stop_event is not None:
        domain_sync_stop_event.set()
    # 工作包 MK：shutdown 時釋放真實 k8s exec client 的連線池
    # （K8S_EXEC_BACKEND 預設 mock 時為 no-op）。
    from app.services.k8s_exec import aclose_exec_client

    await aclose_exec_client()


def _docs_enabled() -> bool:
    """JG-02（WORKPKG-MD）：Swagger／ReDoc／OpenAPI schema 暴露開關。

    完整 schema（含 admin 端點參數與錯誤契約）曾經前端 ``/api`` 首碼代理
    對未認證呼叫者公開（JG-02，中危）。production 預設關閉全部三個文件
    端點；需要臨時除錯時以 ``DOCS_ENABLED=1|true|yes|on`` 強制開啟、
    ``DOCS_ENABLED=0|false|no|off`` 強制關閉。預設值跟隨 APP_ENV：
    非 production（本機開發／測試）維持開啟，以免破壞既有開發體驗與測試。
    """
    flag = os.environ.get("DOCS_ENABLED", "").strip().lower()
    if flag:
        return flag in ("1", "true", "yes", "on")
    return os.environ.get("APP_ENV", "development") != "production"


def create_app() -> FastAPI:
    docs_on = _docs_enabled()
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "hwyuan-portal backend API (skeleton for tasks 1.31/1.32/1.33/1.38/1.39,"
            " extended with 1.43d/1.53/1.54/1.62)"
        ),
        lifespan=lifespan,
        # JG-02：production 不註冊 /docs、/redoc、/openapi.json 路由。
        docs_url="/docs" if docs_on else None,
        redoc_url="/redoc" if docs_on else None,
        openapi_url="/openapi.json" if docs_on else None,
    )
    application.add_middleware(RateLimitMiddleware)
    # JG-08：安全標頭中繼層註冊在最外層（最後 add → 最外），
    # 429／錯誤回應亦帶標頭。
    application.add_middleware(SecurityHeadersMiddleware)

    application.include_router(health.router)
    application.include_router(tenants.router)
    application.include_router(account.router)  # task 2.24: export / account deletion
    application.include_router(apps.router)
    application.include_router(catalog.router)
    application.include_router(registries.router)
    application.include_router(registry_credentials.router)  # task 1.36b
    application.include_router(subdomains.router)
    application.include_router(billing.router)
    application.include_router(abuse.router)
    application.include_router(abuse.verification_router)  # 工作包 Z／2.3 手機驗證
    application.include_router(admin.router)
    # 工作包 IN（任務 2.23／2.26）：保留管理 API 與每租戶成本保護接線
    application.include_router(retention.router)
    application.include_router(costguard.router)
    application.include_router(events.router)
    application.include_router(events.admin_router)
    application.include_router(stacks.router)
    application.include_router(stacks.convert_router)
    application.include_router(streams.router)
    # Phase 2 work package V (tasks 2.4-2.7)
    application.include_router(domains.router)
    # 工作包 CO（任務 1.39／0.14）：Route 53／DNS 記錄管理介面
    application.include_router(dns.router)
    application.include_router(usage.router)
    application.include_router(compose_advanced.router)
    application.include_router(builds.router)
    # 工作包 Z（任務 2.3／1.11a／1.47）：配額與大小上限查詢／驗証
    application.include_router(quotas.router)
    application.include_router(plans.router)  # 工作包 UC：GET /v1/plans（方案清單）
    # 工作包 JE（任務 1.37a）：docker run 解析＋派送決策（host 參數改派專屬節點）
    application.include_router(docker_run.router)
    # 工作包 BH1：映像解析（registry 抓取＋image-inspector 鏡像；部署精靈步驟 1）
    application.include_router(images.router)

    return application


app = create_app()
