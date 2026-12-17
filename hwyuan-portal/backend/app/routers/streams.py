"""WebSocket 日誌串流、網頁終端與 attach 路由（task 1.40）。

端點：
- ``GET  /v1/apps/{app_id}/logs``     REST 日誌快照（走 k8s_exec 的 streamer）
- ``WS  /v1/apps/{app_id}/logs``      日誌串流（session 檢查 + 串流幀）
- ``WS  /v1/apps/{app_id}/terminal``  網頁終端（production 一律真實 k8s exec；mock echo 僅限非 production 開發）
- ``POST /v1/apps/{app_id}/attach``   interactive 模式 attach（真實 k8s exec 未接線 → 501）

日誌後端由 ``K8S_LOG_BACKEND`` 環境變數切換（``mock`` 預設／``kubectl``）；
本機無叢集時預設走 mock，協定與前端不變。設計文件見
``docs/design-logs-terminal.md``。

協定（frame 均為 JSON，含 ``type`` 欄位）：

logs::

    server → {"type": "hello", "app_id": ...}
    server → {"type": "log", "timestamp": ..., "line": ..., "stream": ...}  × N
    server → {"type": "stream_end", "reason": "eof" | "closed"}

terminal::

    server → {"type": "hello", "app_id": ..., "pty": {"cols": 80, "rows": 24}}
    client → {"type": "stdin", "data": "..."}      （或純文字，視為 stdin）
    client → {"type": "resize", "cols": ..., "rows": ...}
    client → {"type": "close"}
    server → {"type": "output", "data": "..."}
    server → {"type": "closed", "reason": ...}

attach（REST）::

    200     → {"app_id": ..., "attached": true, "mode": ..., "pod": ...,
               "exit_code": ..., "timed_out": ..., "stdout": ..., "stderr": ...}
              （K8S_EXEC_BACKEND=kubernetes 時走真實 k8s exec/attach；
               有 command 時等待執行完成並附輸出，無 command 時為
               attach-to-main-process 探測）
    400     → 非 interactive 模式應用不允許 attach
    404     → 應用尚無 Running Pod（K8S_EXEC_BACKEND=kubernetes）
    501     → 預設 mock backend：真實 k8s exec 尚未接線
    502     → k8s API／WebSocket 連線失敗
    503     → exec client 無法設定（kubeconfig 缺失／kubernetes 套件未裝）

失敗時以 WebSocket close code 區分：4401 未認證、4403 非本租戶、
4404 應用不存在。session 檢查在 accept 之前完成（認證失敗直接拒絕握手）。
REST 端點沿用 HTTP 語意：401 未認證、404 應用不存在／非本租戶。
"""
from __future__ import annotations

import asyncio
import json
import os

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal, get_principal
from app.db import get_db
from app.models import App, AppMode, AuditLog, Tenant
from app.services import k8s_exec
from app.services.k8s_exec_real import (
    ExecClientConfigError,
    PodNotFoundError,
    PodNotReadyError,
)
from app.schemas import Principal

router = APIRouter(prefix="/v1/apps", tags=["streams"])

WS_AUTH_FAILED = 4401
WS_FORBIDDEN = 4403
WS_NOT_FOUND = 4404


def _tenant_for(db: Session, principal: Principal) -> Tenant | None:
    return (
        db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    )


def _app_for(db: Session, tenant: Tenant, app_id: str) -> App | None:
    return (
        db.query(App)
        .filter(App.id == app_id, App.tenant_id == tenant.id, App.deleted_at.is_(None))
        .one_or_none()
    )


def _bearer_from_websocket(websocket: WebSocket) -> HTTPAuthorizationCredentials | None:
    """從 WebSocket 握手請求解析 Bearer token（工作包 HD，修 GH 缺陷）。

    瀏覽器 WebSocket 無法自訂 ``Authorization`` 標頭，因此支援兩種來源
    （優先序）：

    1. ``Authorization: Bearer <token>`` 標頭（curl／websockets 等客戶端）；
    2. ``?token=<token>`` query 參數（前端 ``wsUrl()`` 帶 token 用）。

    注意：``?token=`` 會出現在 URL，可能落入存取 log；正式環境建議
    reverse proxy 清除 WS 路徑的 query log 或改用標頭。此處只讀取值，
    不記錄、不落地任何 token 內容。
    """
    auth = websocket.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[len("bearer ") :].strip()
        if token:
            return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    token = websocket.query_params.get("token")
    if token:
        return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    return None


async def _authorize(
    websocket: WebSocket, db: Session, app_id: str
) -> tuple[Principal, App] | None:
    """Session 檢查：回傳 (principal, app)；失敗時回傳 None 並已送出拒絕。

    認證失敗在 accept 前拒絕握手；租戶/應用歸屬檢查也在 accept 前完成，
    失敗時 close（未 accept 時 Starlette 會以 HTTP 403 拒絕握手）。

    身分來源：``Authorization: Bearer`` 標頭或 ``?token=`` query（見
    ``_bearer_from_websocket``）；``X-Test-Sub`` dev fallback 由
    ``get_principal`` 處理——WORKPKG-BZ2（P1）起預設拒絕，需
    ``ALLOW_TEST_SUB=1`` 且非 production 才接受。
    """
    try:
        principal = get_principal(
            websocket,  # type: ignore[arg-type]
            credentials=_bearer_from_websocket(websocket),
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            await websocket.close(code=WS_AUTH_FAILED)
        else:
            await websocket.close(code=WS_FORBIDDEN)
        return None

    tenant = _tenant_for(db, principal)
    if tenant is None:
        await websocket.close(code=WS_FORBIDDEN, reason="租戶尚未建立")
        return None
    app = _app_for(db, tenant, app_id)
    if app is None:
        await websocket.close(code=WS_NOT_FOUND, reason="應用不存在")
        return None
    return principal, app


# ---------------------------------------------------------------------------
# logs — REST snapshot + WebSocket stream
# ---------------------------------------------------------------------------


def _get_app_or_404(db: Session, principal: Principal, app_id: str) -> App:
    """REST 版租戶歸屬檢查：404 租戶尚未建立／應用不存在（含跨租戶）。"""
    tenant = _tenant_for(db, principal)
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    app = _app_for(db, tenant, app_id)
    if app is None:
        raise HTTPException(status_code=404, detail="應用不存在")
    return app


@router.get("/{app_id}/logs")
async def app_logs_snapshot(
    app_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
    tail: int = Query(default=100, ge=0, le=5000),
    since: str | None = Query(default=None, description="RFC3339 起時時間"),
    container: str | None = Query(default=None),
) -> dict:
    """REST 日誌快照（task 1.40）：收集 streamer 的 frames 一次回傳。

    後端由 ``K8S_LOG_BACKEND`` 決定（mock／kubectl）；``follow`` 在 REST
    語意下恆為 false（快照）。kubectl 後端失敗時回 502。
    """
    app = _get_app_or_404(db, principal, app_id)
    request = k8s_exec.LogStreamRequest(
        tail=tail, follow=False, since=since, container=container
    )
    lines: list[dict] = []
    try:
        streamer = k8s_exec.get_log_streamer()
        async for frame in streamer.stream(app, request):
            lines.append(
                {
                    "timestamp": frame.timestamp,
                    "line": frame.line,
                    "stream": frame.stream,
                }
            )
    except k8s_exec.KubectlCommandError as exc:
        raise HTTPException(status_code=502, detail=f"k8s 日誌讀取失敗：{exc}")
    return {"app_id": app.id, "count": len(lines), "lines": lines}


@router.websocket("/{app_id}/logs")
async def app_logs(
    websocket: WebSocket,
    app_id: str,
    db: Session = Depends(get_db),
    tail: int = Query(default=100, ge=0, le=5000),
    follow: bool = Query(default=True),
) -> None:
    """日誌串流：session 檢查後以 mock streamer 逐幀推送。"""
    session = await _authorize(websocket, db, app_id)
    if session is None:
        return
    _principal, app = session

    await websocket.accept()
    await websocket.send_json({"type": "hello", "app_id": app.id})

    request = k8s_exec.LogStreamRequest(tail=tail, follow=follow)
    reason = "eof"
    try:
        streamer = k8s_exec.get_log_streamer()
        async for frame in streamer.stream(app, request):
            await websocket.send_json(
                {
                    "type": "log",
                    "timestamp": frame.timestamp,
                    "line": frame.line,
                    "stream": frame.stream,
                }
            )
        # follow=True 時真實實作會保持 tail；骨架在此等待客戶端訊息，
        # 收到任何訊息（含 close 控制幀）即視為客戶端主動結束。
        if follow:
            try:
                await websocket.receive_text()
                reason = "closed"
            except WebSocketDisconnect:
                reason = "closed"
    except WebSocketDisconnect:
        reason = "closed"
    finally:
        try:
            await websocket.send_json({"type": "stream_end", "reason": reason})
            await websocket.close()
        except (WebSocketDisconnect, RuntimeError):
            pass


# ---------------------------------------------------------------------------
# terminal
# ---------------------------------------------------------------------------


@router.websocket("/{app_id}/terminal")
async def app_terminal(
    websocket: WebSocket,
    app_id: str,
    db: Session = Depends(get_db),
    cols: int = Query(default=80, ge=1, le=500),
    rows: int = Query(default=24, ge=1, le=200),
) -> None:
    """網頁終端（task 1.40；工作包 NZ 接線真實 exec；CE1 移除 production 模擬分支）。

    Backend 由 ``K8S_EXEC_BACKEND`` 決定：

    - ``kubernetes``：``client.open_session(app, command=["/bin/sh"], tty=True)``
      開啟互動 session；stdin 幀 → ``session.send_input``；輸出由背景泵
      ``session.receive_output`` → ``{"type": "output"}``；``resize`` 幀 →
      ``session.resize(cols, rows)``（k8s resize channel）；``close`` →
      ``session.close()``。**開啟失敗 → error 幀＋close(1011)，不再退回 mock**
      （CE1：避免「已連線但指令沒有輸出」的模擬路徑）。
    - ``mock``：僅 ``APP_ENV != "production"`` 時允許——客戶端每送一行 stdin，
      服務端以 ``{"type": "output", "data": "[mock] echo: <...>"}`` 回顯；
      production 直接 error＋close。

    客戶端 stdin 幃格式：``{"type": "stdin", "data": "<字串>"}``（純文字幃亦
    視為 stdin）。**PTY 以 CR（``\\r``）結尾才會執行指令**——前端 Enter 鍵送
    ``data + "\\r"``（CE1 修正：先前未附 CR，導致指令只回顯不執行）。

    ``resize`` 控制幃在兩種模式下都回 ``{"type": "resized", ...}`` 確認。
    """
    session = await _authorize(websocket, db, app_id)
    if session is None:
        return
    principal, app = session

    await websocket.accept()

    # 工作包 NZ（1.40）＋V4＋CE1：production 一律真實 exec，無模擬分支。
    # - kubernetes backend：開啟真實 session；開啟失敗 → error 幀＋close，
    #   不再 silent fallback 到 mock echo（CE1：杜絕「已連線卻沒輸出」）。
    # - mock backend：僅非 production（本機開發）允許 echo 骨架；production
    #   直接 error＋close。
    client = k8s_exec.get_exec_client()
    implemented = bool(getattr(client, "implements_real_exec", False))
    app_env = os.environ.get("APP_ENV", "development")
    exec_session = None
    pod_name = None
    open_error = None
    if implemented:
        try:
            exec_session = await client.open_session(
                app, command=["/bin/sh"], container=None, tty=True
            )
            pod_name = getattr(exec_session, "pod_name", None)
        except Exception as exc:
            exec_session = None
            open_error = f"{type(exc).__name__}: {exc}"
            db.add(
                AuditLog(
                    tenant_id=app.tenant_id,
                    actor=principal.sub,
                    action="app.terminal.attach",
                    target=app.id,
                    detail={
                        "cols": cols,
                        "rows": rows,
                        "mock": False,
                        "error": open_error,
                    },
                )
            )
            db.commit()
            await websocket.send_json(
                {"type": "error", "detail": f"無法開啟真實容器終端：{open_error}"}
            )
            try:
                await websocket.close(code=1011)
            except (WebSocketDisconnect, RuntimeError):
                pass
            return
    if not implemented and app_env == "production":
        await websocket.send_json(
            {
                "type": "error",
                "detail": "production 環境不提供模擬終端：K8S_EXEC_BACKEND 需為 kubernetes。",
            }
        )
        try:
            await websocket.close(code=1011)
        except (WebSocketDisconnect, RuntimeError):
            pass
        return

    await websocket.send_json(
        {
            "type": "hello",
            "app_id": app.id,
            "pty": {"cols": cols, "rows": rows},
            # V4：让前端明确显示「真 k8s exec」；CE1 起 production 只会是 kubernetes
            "exec": "kubernetes" if exec_session is not None else "mock",
            **({"pod": pod_name} if pod_name else {}),
            **({"error": open_error} if open_error else {}),
        }
    )

    # 審計：終端 attach 屬於敏感操作，寫入 audit_logs。
    db.add(
        AuditLog(
            tenant_id=app.tenant_id,
            actor=principal.sub,
            action="app.terminal.attach",
            target=app.id,
            detail={
                "cols": cols,
                "rows": rows,
                "mock": exec_session is None,
                **({"pod": pod_name} if pod_name else {}),
                **({"error": open_error} if open_error else {}),
            },
        )
    )
    db.commit()

    pump_task = None
    if exec_session is not None:

        async def _pump_output() -> None:
            try:
                while True:
                    chunk = await exec_session.receive_output()
                    if chunk is None:
                        break
                    await websocket.send_json({"type": "output", "data": chunk})
            except Exception:
                pass  # websocket 關閉／session 中斷：泵結束即可

        pump_task = asyncio.create_task(_pump_output())

    try:
        while True:
            message = await websocket.receive_text()
            try:
                control = json.loads(message)
            except json.JSONDecodeError:
                control = {"type": "stdin", "data": message}

            ctype = control.get("type", "stdin")
            if ctype == "stdin":
                data = str(control.get("data", ""))
                if exec_session is not None:
                    await exec_session.send_input(data)
                else:
                    await websocket.send_json(
                        {"type": "output", "data": f"[mock] echo: {data}\n"}
                    )
            elif ctype == "resize":
                new_cols = control.get("cols", cols)
                new_rows = control.get("rows", rows)
                if exec_session is not None and isinstance(new_cols, int) and isinstance(new_rows, int):
                    await exec_session.resize(new_cols, new_rows)
                await websocket.send_json(
                    {"type": "resized", "cols": new_cols, "rows": new_rows}
                )
            elif ctype == "close":
                await websocket.send_json({"type": "closed", "reason": "client"})
                break
            else:
                await websocket.send_json(
                    {"type": "error", "detail": f"未知的控制幀類型: {ctype}"}
                )
    except WebSocketDisconnect:
        pass
    finally:
        if pump_task is not None:
            pump_task.cancel()
            try:
                await pump_task
            except (asyncio.CancelledError, Exception):
                pass
        if exec_session is not None:
            try:
                await exec_session.close()
            except Exception:
                pass
        try:
            await websocket.close()
        except (WebSocketDisconnect, RuntimeError):
            pass


# ---------------------------------------------------------------------------
# attach — interactive 模式 attach（task 1.40 DoD）
# ---------------------------------------------------------------------------


@router.post("/{app_id}/attach")
async def app_attach(
    app_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
    container: str | None = Query(default=None),
    command: str | None = Query(default=None, description="attach 指令（空白分隔）"),
    timeout: float = Query(default=30.0, gt=0, le=300, description="指令模式等待上限（秒）"),
) -> dict:
    """interactive 模式 attach 入口（工作包 MK：真實 exec 已接線）。

    授權檢查完整執行（401／404 語意同其他 REST 端點）；attach 只允許
    ``mode=INTERACTIVE`` 的應用（其他模式回 400）。

    Backend 由 ``K8S_EXEC_BACKEND`` 決定（預設 ``mock``）：

    - ``mock``（預設）：``get_exec_client()`` 回傳
      ``NotImplementedExecClient`` → 授權通過後回 501，意圖寫入 audit
      （``app.attach``，``implemented: false``）。
    - ``kubernetes``：``KubernetesExecClient``（``k8s_exec_real.py``，
      kubernetes.aio WebSocket ``v4.channel.k8s.io``）解析 tenant
      namespace 內的 Running pod 後開啟 exec／attach session：
      * 有 ``command``：等待執行結束（``timeout`` 秒上限），回 200 附
        ``exit_code``／``timed_out``／``stdout``／``stderr``；
      * 無 ``command``：attach-to-main-process 探測（開啟即驗證、不讀
        串流），回 200。
      audit 記錄 ``implemented: true`` 與 pod／結束碼。

    錯誤映射：pod 不存在 → 404；k8s API／WS 連線失敗 → 502；
    kubeconfig 缺失／kubernetes 套件未裝 → 503。
    """
    app = _get_app_or_404(db, principal, app_id)

    # WORKPKG-CW1：attach 允許 interactive 模式，或「保持終端」的常駐應用
    # （run_options.stdin／tty——前端部署精靈的 keep-terminal 開關；後端
    # argocd_kubectl 會映射為 chart stdin＋tty）。
    _run_opts = app.run_options or {}
    keep_terminal = (
        app.mode == AppMode.INTERACTIVE
        or bool(_run_opts.get("stdin"))
        or bool(_run_opts.get("tty"))
    )
    if not keep_terminal:
        raise HTTPException(
            status_code=400,
            detail=f"attach 只適用於 interactive 模式或開啟「保持終端」的應用（目前 mode={app.mode.value}）",
        )

    client = k8s_exec.get_exec_client()
    implemented = bool(getattr(client, "implements_real_exec", False))

    # 審計：記錄 attach 意圖（actor、target、參數）；結果欄位成功後補記。
    audit = AuditLog(
        tenant_id=app.tenant_id,
        actor=principal.sub,
        action="app.attach",
        target=app.id,
        detail={
            "container": container,
            "command": command.split() if command else None,
            "implemented": implemented,
        },
    )
    db.add(audit)
    db.commit()

    try:
        session = await client.open_session(
            app,
            command=command.split() if command else [],
            container=container,
            tty=True,
        )
    except NotImplementedError as exc:
        raise HTTPException(
            status_code=501,
            detail=f"真實 k8s exec/attach 尚未接線：{exc}",
        )
    except PodNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"attach 失敗：{exc}")
    except PodNotReadyError as exc:
        # WORKPKG-CW1：pod 存在但非 Running（Pending／CrashLoopBackOff 等）→
        # 409＋清楚訊息（不再誤報 PodNotFound 404）。
        raise HTTPException(status_code=409, detail=f"attach 失敗：{exc}")
    except ExecClientConfigError as exc:
        raise HTTPException(status_code=503, detail=f"attach 失敗：{exc}")
    except Exception as exc:  # k8s API／WebSocket 等上遊失敗
        raise HTTPException(
            status_code=502,
            detail=f"k8s exec/attach 連線失敗（{type(exc).__name__}）：{exc}",
        )

    try:
        if session.command:
            try:
                exit_code = await session.wait_complete(timeout)
            except Exception as exc:  # 串流中斷等上遊失敗
                raise HTTPException(
                    status_code=502,
                    detail=f"k8s exec 串流失敗（{type(exc).__name__}）：{exc}",
                )
            body = {
                "app_id": app.id,
                "attached": True,
                "mode": session.mode,
                "pod": session.pod_name,
                "namespace": session.namespace,
                "exit_code": exit_code,
                "timed_out": session.timed_out,
                "stdout": session.stdout_text(),
                "stderr": session.stderr_text(),
            }
        else:
            # attach-to-main-process 探測：handshake 成功即視為 attached，
            # 不讀串流（REST 無長連線語意；互動式請用 terminal WS）。
            body = {
                "app_id": app.id,
                "attached": bool(session.is_open),
                "mode": session.mode,
                "pod": session.pod_name,
                "namespace": session.namespace,
            }
        audit.detail = {
            **audit.detail,
            "pod": session.pod_name,
            "result": body.get("exit_code"),
            "timed_out": body.get("timed_out"),
        }
        db.commit()
        return body
    finally:
        await session.close()
