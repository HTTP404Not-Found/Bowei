"""映像解析端點（WORKPKG-BH1：部署精靈步驟 1 真資料來源）。

POST /v1/images/inspect — 給定映像引用（``nginx``、``ollama/ollama:latest``、
``repo@sha256:...``），向 registry（Docker Hub／一般 v2 registry）抓取
manifest list／manifest／config，以 image-inspector（任務 1.36，
``app/services/image_inspector.py`` 鏡像）解析回傳：

- digest（平台 manifest；部署一律釘選此 digest）
- OS／架構（含全部平台清單）
- 壓縮後大小（layers 總和，bytes）
- ExposedPorts、Volumes、Healthcheck、User、Entrypoint、Cmd、Env

抓取端（``app/services/image_registry.py``）含 SSRF 私網守衛；解析邏輯與
hwyuan-operators/image-inspector 一致（parity 測試把關，部署邊界：不跨 repo
import，同 docker-run-parser 模式）。

鑑權：與 POST /v1/docker-run/parse 一致需 Bearer token（端點會对外抓取，
不公開；未登入時前端顯示登入提示）。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.auth import CurrentPrincipal
from app.services import image_inspector, image_registry, image_suggest

router = APIRouter(prefix="/v1/images", tags=["images"])


class ImageInspectRequest(BaseModel):
    """部署精靈步驟 1 的解析請求。platform 預設 linux/amd64（多平台 index 時選取）。"""

    image: str
    platform: str = image_registry.DEFAULT_PLATFORM


@router.post("/inspect")
def inspect_image(
    body: ImageInspectRequest,
    _principal: CurrentPrincipal,
):
    """解析映像引用 → 真 digest／OS-arch／大小／ports／HEALTHCHECK／USER。

    錯誤語義（WORKPKG-BP1）：
    - 引用不合法／SSRF／Schema 拒絕 → 422
    - 上游 404（映像／tag／manifest 不存在）→ **404**
    - 上游 401/403（匿名被拒：Docker Hub 對「不存在或私有」repo 的匿名 token
      請求回 401、ghcr.io 等回 403——匿名存取下兩者無法區分）→ **404**
      「找不到映像或需登入」
    - 上游 5xx/429/非 JSON 等真故障、连线失败 → 502「上游故障」
    - 平台鉴權 401（缺 bearer token／token 過期）由 auth 依赖处理，不进本 handler
    """
    try:
        result = image_registry.inspect_image(body.image, platform=body.platform)
    except image_registry.ImageRefError as exc:
        raise HTTPException(status_code=422, detail=f"映像引用不合法：{exc}") from exc
    except image_registry.RegistryUpstreamError as exc:
        if exc.status_code == 404:
            reason = (f"registry 回 404：{exc.message}" if exc.message
                      else "registry 回 404")
            # WORKPKG-CF1：附 Docker Hub 同名查詢建議（例「你是不是要找：
            # n8nio/n8n？」）；無建議時 suffix 為空、維持原文案。
            hint = image_suggest.suggestion_hint(body.image)
            suffix = f"。{hint}" if hint else ""
            raise HTTPException(
                status_code=404,
                detail=f"找不到映像：{body.image}（{reason}，請確認映像引用與 tag 正確）{suffix}",
            ) from exc
        if exc.status_code in (401, 403):
            hint = image_suggest.suggestion_hint(body.image)
            suffix = f"。{hint}" if hint else ""
            raise HTTPException(
                status_code=404,
                detail=(f"找不到映像或需登入：{body.image} — registry 拒绝匿名存取"
                        f"（HTTP {exc.status_code}；映像可能不存在或为私有，"
                        f"私有映像请确认引用正确并具 pull 权限）{suffix}"),
            ) from exc
        raise HTTPException(
            status_code=502, detail=f"上游故障：{exc}") from exc
    except image_inspector.InspectorError as exc:
        # SSRF 守衛／Schema 1 拒絕／平台選不到／manifest 不合法
        raise HTTPException(status_code=422, detail=f"映像解析失敗：{exc}") from exc
    except Exception as exc:  # 網路層（DNS／timeout／TLS）
        raise HTTPException(status_code=502, detail=f"registry 连线失败：{exc}") from exc
    return result
