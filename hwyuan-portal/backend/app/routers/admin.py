"""Operator/admin endpoints (tasks 1.43d, 1.54).

Only reachable via admin.hwyuan.uk in production; the ALB enforces
operator-pool Cognito login first and portal-api re-checks the operator
group here. All mutations write audit_logs.

1.54 additions:
- GET   /v1/admin/nodes                          node inventory
- GET   /v1/admin/autoscaling/groups/{asg}       one ASG
- PATCH /v1/admin/autoscaling/groups/{asg}       resize ASG (audit-logged)
- POST  /v1/admin/rebalance                      rebalance plan (audit-logged)

工作包 MF（1.54「立即執行」缺口）：``execute``／``:cordon``／``:uncordon``／
``:drain`` 经 ``app.services.cluster_executor`` 對真集群操作
（``PORTAL_CLUSTER_BACKEND=kubectl`` 时为 kubectl 子程序；預設 mock）。

WORKPKG-W3（UA10 後端殘缺）：
- GET /v1/admin/nodes/{node_id}/pods     per-node pods 清單（UA10-B2）
- GET /v1/admin/control-plane            控制節點即時狀態（UA10-B5）
- GET /v1/admin/autoscaling/groups       ASG list（UA10-B4）
- NodeOut 加 requests 欄位（UA10-B1，见 schemas.py／node_sync.py）

WORKPKG-PN1：
- POST /v1/admin/cleanup                 殭屍／舊 Pod 清理（dry-run→execute；
                                         規則見 app/services/pod_cleanup.py）
"""
import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth import require_operator
from app.db import get_db
from app.models import AbuseReport, AuditLog, AutoscalingGroup, Node, RebalanceState, Tenant
from app.schemas import (
    AsgOut,
    AsgUpdate,
    CleanupOut,
    CleanupRequest,
    ControlPlaneOut,
    InviteCreate,
    InviteOut,
    NodeOut,
    NodePodOut,
    Principal,
    RebalanceOut,
    RebalanceRequest,
    AbuseReportResolve,
    AdminAbuseReportOut,
    TenantOut,
)
from app.services.cluster_executor import (
    ClusterCommandError,
    execute_rebalance,
    get_cluster_executor,
)
from app.services.control_plane import get_control_plane_status
from app.services.node_sync import list_node_pods, sync_nodes
from app.services.pod_cleanup import run_cleanup
from app.services.events import Event, bus

router = APIRouter(prefix="/v1/admin", tags=["admin"])


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = 100,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    return [
        {
            "id": log.id,
            "tenant_id": log.tenant_id,
            "actor": log.actor,
            "action": log.action,
            "target": log.target,
            "created_at": log.created_at.isoformat() if log.created_at else None,
        }
        for log in logs
    ]


# ---------- 1.54 nodes ----------
@router.get("/nodes", response_model=list[NodeOut])
def list_nodes(
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    return db.query(Node).order_by(Node.name).all()


@router.post("/nodes:sync")
def sync_nodes_endpoint(
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """WORKPKG-V3（UA10-B3）：手動触发一輪 cluster→DB 節點同步。

    背景執行緒（``NODE_SYNC_ENABLED=true``，app/jobs/node_sync.py）週期性執行
    kubectl get nodes／top nodes／get pods → upsert nodes 表；本端點供部署後
    或資料疑似過時時立即刷新，並寫 audit（action=admin.node_sync）。
    回傳 summary：created／updated／removed／usage_available／
    pod_counts_available／node_count／errors。
    """
    summary = sync_nodes(db)
    db.add(
        AuditLog(
            tenant_id=None,
            actor=operator.sub,
            action="admin.node_sync",
            target=None,
            detail=summary,
        )
    )
    db.commit()
    return summary


# ---------- WORKPKG-W3（UA10-B2）：per-node pods 清單 ----------
@router.get("/nodes/{node_id}/pods", response_model=list[NodePodOut])
def list_node_pods_endpoint(
    node_id: str,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """WORKPKG-W3（UA10-B2）：單節點上的 pod 清單（即時查集群、不落 DB）。

    ``kubectl get pods -A --field-selector=spec.nodeName=<name> -o json``；
    每筆含 name／namespace／phase（如實，含 Succeeded／Failed）與容器
    requests 加總；``tenant_id`` 由 pod label ``hwyuan.uk/app-id`` join
    apps 表（或 namespace join tenants 表）解析，無租戶属性時為 null
    （平台／系統 pod 如實為 null，不猜測）。集群指令失败回 502。
    """
    node = _get_node(db, node_id)
    try:
        return list_node_pods(db, node.name)
    except ClusterCommandError as exc:
        raise HTTPException(status_code=502, detail=f"集群 pods 查詢失敗：{exc}") from exc
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"集群 pods 資料解析失敗：{exc}") from exc


# ---------- WORKPKG-W3（UA10-B5）：控制節點狀態 ----------
@router.get("/control-plane", response_model=ControlPlaneOut)
def control_plane_status_endpoint(
    operator: Principal = Depends(require_operator),
):
    """WORKPKG-W3（UA10-B5）：控制節點（control-plane 角色）即時狀態。

    即時查集群（kubectl get nodes 筛 control-plane 角色＋kube-system
    static pod 狀態＋stats/summary 磁碟），不落 DB。各欄位如實：
    ``None``＝無法判定、``errors``＝各步失败原因（graceful degradation，
    单步失败不影響其他欄位）。详见 app/services/control_plane.py。
    """
    return get_control_plane_status()


# ---------- WORKPKG-V3（UA10-B6）：租戶清單 ----------
@router.get("/tenants", response_model=list[TenantOut])
def list_tenants(
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """租戶清單——/admin/tenants 頁的資料來源。

    /v1/tenants 僅有建立（POST ""）／self（GET /me）／單一查詢
    （GET /{username}），無 list 端點；營運者需要完整租戶視圖，故放_here
    （require_operator）。回傳 TenantOut：id／username／namespace／
    trust_level／配額／建立時間。
    """
    return db.query(Tenant).order_by(Tenant.created_at).all()


@router.delete("/tenants/{tenant_id}")
def delete_tenant(
    tenant_id: str,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """刪除租戶：移除其所有應用與 Pod、Cognito 帳號與資料庫資料。

    叢集端為 best-effort（失敗列在 ``errors``），資料庫一定清掉；
    有未解除法務保全回 409。
    """
    from app.services.tenant_purge import TenantPurgeBlocked, purge_tenant

    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶不存在")
    try:
        r = purge_tenant(db, tenant, operator.sub)
    except TenantPurgeBlocked as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "tenant_id": r.tenant_id,
        "username": r.username,
        "namespace": r.namespace,
        "apps_removed": r.apps_removed,
        "pods_deleted": len(r.pods_deleted),
        "cognito_deleted": r.cognito_deleted,
        "errors": r.errors,
    }


# ---------- 1.54 nodes cordon / drain（工作包 CO） ----------
def _get_node(db: Session, node_id: str) -> Node:
    node = db.query(Node).filter(Node.id == node_id).one_or_none()
    if node is None:
        raise HTTPException(status_code=404, detail="節點不存在")
    return node


def _set_node_status(
    db: Session, node: Node, new_status: str, action: str, operator: Principal
) -> Node:
    node.status = new_status
    db.add(
        AuditLog(
            tenant_id=None,
            actor=operator.sub,
            action=action,
            target=node.name,
            detail={"status": new_status},
        )
    )
    db.commit()
    db.refresh(node)
    return node


@router.post("/nodes/{node_id}:cordon", response_model=NodeOut)
def cordon_node(
    node_id: str,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """1.54: mark a node unschedulable.

    工作包 MF：同时对集群执行 ``kubectl cordon``（PORTAL_CLUSTER_BACKEND
    =kubectl 时；预设 mock 只记录）。集群失败回 502，portal DB 状态不变。
    """
    node = _get_node(db, node_id)
    if node.status != "active":
        raise HTTPException(
            status_code=400,
            detail=f"只有 active 節點可 cordon（目前：{node.status}）",
        )
    try:
        get_cluster_executor().cordon(node.name)
    except ClusterCommandError as exc:
        raise HTTPException(status_code=502, detail=f"集群 cordon 失敗：{exc}")
    return _set_node_status(db, node, "cordoned", "admin.node.cordon", operator)


@router.post("/nodes/{node_id}:uncordon", response_model=NodeOut)
def uncordon_node(
    node_id: str,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """工作包 MF：同时对集群执行 ``kubectl uncordon``。"""
    node = _get_node(db, node_id)
    if node.status != "cordoned":
        raise HTTPException(
            status_code=400,
            detail=f"只有 cordoned 節點可 uncordon（目前：{node.status}）",
        )
    try:
        get_cluster_executor().uncordon(node.name)
    except ClusterCommandError as exc:
        raise HTTPException(status_code=502, detail=f"集群 uncordon 失敗：{exc}")
    return _set_node_status(db, node, "active", "admin.node.uncordon", operator)


@router.post("/nodes/{node_id}:drain", response_model=NodeOut)
def drain_node(
    node_id: str,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """1.54: evict Pods from a node.

    工作包 MF：同时对集群执行 ``kubectl drain``（--ignore-daemonsets
    --delete-emptydir-data）；集群失败回 502，portal DB 状态不变。
    """
    node = _get_node(db, node_id)
    if node.status not in ("active", "cordoned"):
        raise HTTPException(
            status_code=400,
            detail=f"目前狀態不可 drain：{node.status}",
        )
    try:
        get_cluster_executor().drain(node.name)
    except ClusterCommandError as exc:
        raise HTTPException(status_code=502, detail=f"集群 drain 失敗：{exc}")
    return _set_node_status(db, node, "draining", "admin.node.drain", operator)


# ---------- 1.54 autoscaling groups ----------
def _get_asg(db: Session, asg_name: str) -> AutoscalingGroup:
    asg = (
        db.query(AutoscalingGroup)
        .filter(AutoscalingGroup.asg_name == asg_name)
        .one_or_none()
    )
    if asg is None:
        raise HTTPException(status_code=404, detail="ASG 不存在")
    return asg


@router.get("/autoscaling/groups", response_model=list[AsgOut])
def list_autoscaling_groups(
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """WORKPKG-W3（UA10-B4）：全部 autoscaling group（DB 視圖，按名稱排序）。

    既有端點只有單組 GET／PATCH（``/autoscaling/groups/{asg_name}``），
    前端 ASG 表只能逐名查詢累積；本端點一次回全清單。資料來源為
    ``autoscaling_groups`` 表（production 目前 0 筆＝誠實空清單，
    不以示意值冒充）。
    """
    return db.query(AutoscalingGroup).order_by(AutoscalingGroup.asg_name).all()


@router.get("/autoscaling/groups/{asg_name}", response_model=AsgOut)
def get_autoscaling_group(
    asg_name: str,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    return _get_asg(db, asg_name)


@router.patch("/autoscaling/groups/{asg_name}", response_model=AsgOut)
def update_autoscaling_group(
    asg_name: str,
    body: AsgUpdate,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    asg = _get_asg(db, asg_name)

    if body.min_size is not None and body.min_size > asg.max_size:
        raise HTTPException(status_code=400, detail="min_size 不得大於 max_size")
    if body.max_size is not None and body.max_size < asg.min_size:
        raise HTTPException(status_code=400, detail="max_size 不得小於 min_size")

    changes = {}
    for field_name in ("min_size", "max_size", "desired_size"):
        new_value = getattr(body, field_name)
        if new_value is not None and new_value != getattr(asg, field_name):
            changes[field_name] = {"from": getattr(asg, field_name), "to": new_value}
            setattr(asg, field_name, new_value)

    db.add(
        AuditLog(
            tenant_id=None,
            actor=operator.sub,
            action="admin.asg.update",
            target=asg.asg_name,
            detail=changes,
        )
    )
    db.commit()
    db.refresh(asg)
    bus.publish(Event(type="admin.asg.updated", payload={"asg": asg.asg_name}))
    return asg


# ---------- 1.54 rebalance ----------
def _get_rebalance_state(db: Session, scope: str) -> RebalanceState:
    state = (
        db.query(RebalanceState)
        .filter(RebalanceState.scope == scope)
        .one_or_none()
    )
    if state is None:
        state = RebalanceState(scope=scope)
        db.add(state)
        db.flush()  # get state.id
    return state


@router.post("/rebalance", response_model=RebalanceOut)
def rebalance(
    body: RebalanceRequest,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """1.54: plan / execute / pause / resume rebalance.

    Threshold and pause state persist per scope (``rebalance_states``);
    every action writes audit_logs.

    工作包 MF：``execute`` 不再只記錄意圖——经
    ``app.services.cluster_executor.execute_rebalance()`` 對候選節點
    实际执行 cordon→drain（kubectl 或 mock，见 ``PORTAL_CLUSTER_BACKEND``），
    并把搬移结果（moved_nodes／moves）写入 audit detail 与回应。
    """
    scope = body.asg_name or "global"
    state = _get_rebalance_state(db, scope)

    if body.threshold_percent is not None:
        state.threshold_percent = body.threshold_percent
        state.updated_by = operator.sub

    if body.action == "pause":
        state.paused = True
        state.updated_by = operator.sub
        log = AuditLog(
            tenant_id=None,
            actor=operator.sub,
            action="admin.rebalance.pause",
            target=scope,
            detail={"threshold_percent": state.threshold_percent},
        )
        db.add(log)
        db.commit()
        db.refresh(log)
        return RebalanceOut(
            action="paused",
            candidates=[],
            audit_log_id=log.id,
            threshold_percent=state.threshold_percent,
            paused=True,
        )

    if body.action == "resume":
        state.paused = False
        state.updated_by = operator.sub
        log = AuditLog(
            tenant_id=None,
            actor=operator.sub,
            action="admin.rebalance.resume",
            target=scope,
            detail={"threshold_percent": state.threshold_percent},
        )
        db.add(log)
        db.commit()
        db.refresh(log)
        return RebalanceOut(
            action="resumed",
            candidates=[],
            audit_log_id=log.id,
            threshold_percent=state.threshold_percent,
            paused=False,
        )

    # plan / execute
    if state.paused:
        raise HTTPException(status_code=409, detail="rebalance 已暫停，請先 resume")

    node_pool = None
    if body.asg_name is not None:
        asg = _get_asg(db, body.asg_name)
        node_pool = set(asg.node_ids or [])

    nodes = db.query(Node).filter(Node.status == "active").order_by(Node.name).all()
    if node_pool is not None:
        nodes = [n for n in nodes if n.id in node_pool]

    candidates = [
        {
            "node_id": n.id,
            "name": n.name,
            "zone": n.zone,
            "cpu_capacity_millicores": n.cpu_capacity_millicores,
            "memory_capacity_mb": n.memory_capacity_mb,
        }
        for n in nodes
    ]

    audit_action = "admin.rebalance" if body.action == "plan" else "admin.rebalance.execute"

    # 工作包 MF：execute 实际搬移——cordon→drain 利用率达门槛的节点。
    # plan 只列候选、不动集群（向后兼容）。
    execution = None
    if body.action == "execute":
        execution = execute_rebalance(
            nodes,
            threshold_percent=state.threshold_percent,
            executor=get_cluster_executor(),
        )
        db.commit()  # execute_rebalance 改了 node.status，一并落盘

    log = AuditLog(
        tenant_id=None,
        actor=operator.sub,
        action=audit_action,
        target=body.asg_name or "cluster",
        detail={
            "reason": body.reason,
            "candidates": len(candidates),
            "threshold_percent": state.threshold_percent,
            **(
                {"moves": execution.to_dict()}
                if execution is not None
                else {}
            ),
        },
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    bus.publish(
        Event(
            type="admin.rebalance",
            payload={
                "target": body.asg_name or "cluster",
                "reason": body.reason,
                "action": body.action,
                **(
                    {"moved_nodes": execution.moved_nodes}
                    if execution is not None
                    else {}
                ),
            },
        )
    )
    return RebalanceOut(
        action="planned" if body.action == "plan" else "executed",
        candidates=candidates,
        audit_log_id=log.id,
        threshold_percent=state.threshold_percent,
        paused=state.paused,
        moves=execution.to_dict()["moves"] if execution is not None else [],
        moved_nodes=execution.moved_nodes if execution is not None else [],
    )


# ---------------------------------------------------------------------------
# 工作包 NZ（1.49 處理紀錄收尾）：檢舉的營運視圖與結案。
# 建立端點已於 /v1/abuse/reports 寫入 abuse.report_created（工作包 IM）；
# 此處補「處理」端：結案寫入 AbuseReport 欄位＋AuditLog abuse.report_resolved。
# ---------------------------------------------------------------------------


@router.get("/abuse-reports", response_model=list[AdminAbuseReportOut])
def list_abuse_reports(
    status: str | None = Query(default=None, description="依狀態過濾（open/resolved/dismissed）"),
    limit: int = Query(default=100, ge=1, le=500),
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    q = db.query(AbuseReport)
    if status:
        q = q.filter(AbuseReport.status == status)
    reports = q.order_by(AbuseReport.created_at.desc()).limit(limit).all()
    return [AdminAbuseReportOut.model_validate(r) for r in reports]


@router.post("/abuse-reports/{report_id}:resolve", response_model=AdminAbuseReportOut)
def resolve_abuse_report(
    report_id: str,
    body: AbuseReportResolve,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    from datetime import datetime, timezone

    report = db.query(AbuseReport).filter(AbuseReport.id == report_id).one_or_none()
    if report is None:
        raise HTTPException(status_code=404, detail="檢舉不存在")
    if report.status != "open":
        raise HTTPException(status_code=409, detail=f"檢舉已處理（status={report.status}）")
    report.status = body.status
    report.handled_by = operator.sub
    report.resolved_at = datetime.now(timezone.utc)
    db.add(
        AuditLog(
            tenant_id=report.target_tenant_id,
            actor=operator.sub,
            action="abuse.report_resolved",
            target=report.id,
            detail={"status": body.status, "note": body.note},
        )
    )
    db.commit()
    db.refresh(report)
    return AdminAbuseReportOut.model_validate(report)


# ---------------------------------------------------------------------------
# 工作包 RP（限定 email 註冊）：自助註冊已由 Cognito PreSignUp Lambda 限定
# @asia.edu.tw／@live.asia.edu.tw 域名白名單（2026-12-17 需求更新；池维持
# AllowAdminCreateUserOnly=false）。此邀请端点为营运者补充管道：
# POST /v1/admin/invites → cognito-idp AdminCreateUser（经
# app.services.cognito_admin 可插拔后端），每次邀请写入 AuditLog
# （admin.invite_user）。
# ---------------------------------------------------------------------------


@router.post("/invites", response_model=InviteOut, status_code=201)
def create_invite(
    body: InviteCreate,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """邀请新用户（email）。回传 Cognito 建立的账号状态；不回传临时密码。"""
    from app.services.cognito_admin import CognitoAdminError, get_cognito_admin_client

    try:
        invited = get_cognito_admin_client().invite_user(body.email)
    except CognitoAdminError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    log = AuditLog(
        tenant_id=None,
        actor=operator.sub,
        action="admin.invite_user",
        target=invited.email,
        detail={"backend": invited.backend, "status": invited.status},
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return InviteOut(
        email=invited.email,
        username=invited.username,
        sub=invited.sub,
        status=invited.status,
        created_at=invited.created_at,
        backend=invited.backend,
        audit_log_id=log.id,
    )


# ---------------------------------------------------------------------------
# WORKPKG-PN1：殭屍／舊 Pod 清理（admin 手動按鈕；CronJob 路徑
# app.jobs.pod_cleanup 與本端點共用同一 service）。
# POST /v1/admin/cleanup — body {"dry_run": true}（預設 true）只列候選；
# explicit false 才實際刪除。候選規則僅限 app.services.pod_cleanup 定義的
# 四條（不擴大）：過舊 Failed／Succeeded Pod、孤兒 Pod、卡 Terminating Pod、
# 失敗 Job。每次呼叫寫 AuditLog（admin.cleanup）；K8s API 失敗轉 502。
# ---------------------------------------------------------------------------


@router.post("/cleanup", response_model=CleanupOut)
def cleanup_pods(
    body: CleanupRequest,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """殭屍／舊 Pod 清理：dry-run 先列候選，確認後再實際刪除。

    - ``dry_run=true``（預設）：只列候選（``deleted`` 為空），供前端預覽。
    - ``dry_run=false``：逐項實際刪除；個別失敗不中斷，記在
      ``deleted[].status=failed``＋``error``（如 SA 無 delete 權限）。

    孤兒檢查保守：只有 kubectl 明確回 NotFound 才視 owner 缺失；
    Forbidden 等無法確認者跳過並記在 ``errors``——絕不誤刪 owner 實際
    存在的 Pod（WORKPKG-BZ5 的 RBAC 收窄下 backend SA 可能無 owner 權限）。
    """
    try:
        result = run_cleanup(dry_run=body.dry_run)
    except (ClusterCommandError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"集群清理查詢失敗：{exc}") from exc
    log = AuditLog(
        tenant_id=None,
        actor=operator.sub,
        action="admin.cleanup",
        target=None,
        detail={
            "dry_run": body.dry_run,
            "candidate_count": len(result["candidates"]),
            "deleted_count": sum(1 for d in result["deleted"] if d["status"] == "deleted"),
            "candidates": result["candidates"][:50],
            "errors": result["errors"][:20],
        },
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return CleanupOut(audit_log_id=log.id, **result)
