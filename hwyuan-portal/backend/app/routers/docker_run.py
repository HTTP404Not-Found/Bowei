"""docker run 解析＋派送決策端點（工作包 JE／任務 1.37a 前端精靈整合）。

POST /v1/docker-run/parse — 解析一行 `docker run` 指令，並用 dispatch-engine
（任務 1.37）的決策流程計算節點池改派。部署精靈步驟 4 以此為權威來源；
解析器／引擎為 hwyuan-operators 對應套件的鏡像（部署邊界：portal backend
不跨 repo import，一致性由 tests/test_docker_run.py 的 parity 測試把關）。

純本地邏輯，無網路呼叫、無子行程。
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth import CurrentPrincipal
from app.schemas import DockerRunParseOut, DockerRunParseRequest
from app.services import docker_run_parser, dispatch_engine

router = APIRouter(prefix="/v1/docker-run", tags=["docker-run"])

# 未提供 image_info 時的預設假設：平台節點池以 linux/amd64 為主。
# 精靈若已知映像平台（image-inspector 風格 dict），應一併送來避免誤判。
DEFAULT_IMAGE_INFO = {
    "os": "linux",
    "architectures": ["linux/amd64"],
    "schema_version": 2,
}


@router.post("/parse", response_model=DockerRunParseOut)
def parse_docker_run(
    body: DockerRunParseRequest,
    principal: CurrentPrincipal,
):
    """解析 docker run 指令＋計算派送決策（host 參數自動改派專屬節點）。"""
    run_options = docker_run_parser.parse(body.command)
    image_info = body.image_info if body.image_info else DEFAULT_IMAGE_INFO
    dispatch = dispatch_engine.decide_dict(image_info, run_options)
    return DockerRunParseOut(
        run_options=run_options,
        dispatch=dispatch,
        assumed_image=body.image_info is None,
    )


# ---------- 工作包 JE：建立應用時的派送決策（供 apps router 共用） ----------
class DispatchResult(BaseModel):
    """create_app 內嵌的派送決策結果（寫入 run_options["dispatch"]）。"""

    run_options: dict
    dispatch: dict


def decide_dispatch_for_app(
    docker_run_command: str,
    app_os: str,
    image_info: dict | None = None,
) -> DispatchResult:
    """權威派送決策：解析 docker run 指令＋依應用 OS 組 image_info。

    - linux：預設 linux/amd64（平台 x86 節點池）
    - windows：無 os_version 時引擎會以「非 Windows Server 2022」拒絕，
      屬預期行為（圖 2：Windows 非 2022 → 拒絕部署）
    """
    run_options = docker_run_parser.parse(docker_run_command)
    if image_info is None:
        if app_os == "windows":
            image_info = {"os": "windows", "schema_version": 2}
        else:
            image_info = dict(DEFAULT_IMAGE_INFO)
    dispatch = dispatch_engine.decide_dict(image_info, run_options)
    return DispatchResult(run_options=run_options, dispatch=dispatch)