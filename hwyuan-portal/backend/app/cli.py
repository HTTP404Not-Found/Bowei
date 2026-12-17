"""hwyuan CLI（任務 2.6；工作包 NZ）。

DoD：`hwyuan compose up -f docker-compose.yml`（經 /api/）；含 ``build:``
改用任務 2.7 的 Git 建置（``POST /v1/builds``）；評估 Compose OCI。

行為：
1. 讀取 compose YAML（pyyaml）。
2. 本機 validate（``compose_convert.validate_compose``，零網路）：
   含 ``build:`` 等受阻欄位 → 提示改走 ``POST /v1/builds``（任務 2.7），exit 1。
3. 無 ``--api-url``：本機 dry-run——顯示 convert-advanced 產生的 stack
   definition 摘要，exit 0（離線／Lab 環境可用）。
4. 有 ``--api-url``：POST ``{api}/v1/stacks:convert-advanced``（Bearer token）
   由 portal 端轉換／建 stack；HTTP 4xx → exit 1；網路錯誤 → exit 1。

Compose OCI 評估（DoD 第三項）：portal 現有 ``/v1/stacks``＋Argo CD gitops
已覆蓋「宣告式部署」需求；compose 檔案本身不做 OCI 打包（无官方规范落地、
增加 registry 依賴），评估结论记录于 docs/WORKPKG-NZ.md。

Exit codes：0 成功；1 受阻／API 錯誤；2 用法錯誤。
"""

from __future__ import annotations

import argparse
import sys
from typing import Callable, TextIO

import yaml

from app.services import compose_convert as cc_svc

Poster = Callable[[str, dict, str | None], tuple[int, str]]
"""(url, json_body, token) -> (status_code, response_text)；可注入（測試）。"""


def _default_poster(url: str, body: dict, token: str | None) -> tuple[int, str]:
    import httpx

    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        resp = httpx.post(url, json=body, headers=headers, timeout=30.0)
    except httpx.HTTPError as exc:
        return 0, f"API 連線失敗：{exc}"
    return resp.status_code, resp.text


def load_compose(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path} 不是有效的 compose YAML 物件")
    return data


def run_compose_up(
    path: str,
    api_url: str | None = None,
    token: str | None = None,
    *,
    poster: Poster = _default_poster,
    out: TextIO | None = None,
) -> int:
    """``compose up`` 主邏輯（純函式 seams，測試可注入 poster／out）。"""
    emit = (out is not None) and out.write or (lambda s: print(s))
    try:
        compose = load_compose(path)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        emit(f"錯誤：讀取 {path} 失敗：{exc}\n")
        return 1

    # 本機 validate（零網路）：build: 等受阻欄位 → 導向任務 2.7
    try:
        result = cc_svc.validate_compose(compose)
    except ValueError as exc:
        emit(f"錯誤：compose 驗證失敗：{exc}\n")
        return 1
    if result["blocked"]:
        emit("受阻：compose 含 portal 不支援的欄位：\n")
        for e in result["blocked"]:
            emit(f"  - {e['service'] or '(top-level)'}.{e['field']}：{e['detail']}\n")
        emit("含 build: 的服務請先走任務 2.7 Git 建置（POST /v1/builds），\n")
        emit("取得映像後再以 image: 引用部署。\n")
        return 1

    if not api_url:
        # 本機 dry-run：顯示 convert 結果摘要（離線可用）
        converted = cc_svc.convert_compose_advanced(compose)
        definition = converted["definition"]
        services = definition.get("services") or []
        emit(f"dry-run：{path} 通過驗證，可轉換為 stack definition。\n")
        emit(f"  services：{len(services)} 個\n")
        for s in services:
            emit(f"  - {s.get('name')}（image={s.get('image')}）\n")
        emit("（未指定 --api-url；未對 portal 送出任何請求）\n")
        return 0

    url = api_url.rstrip("/") + "/v1/stacks:convert-advanced"
    status, text = poster(url, compose, token)
    if status == 200:
        emit(f"OK：portal 已接受 {path}（convert-advanced 200）。\n")
        return 0
    if status == 0:
        emit(f"錯誤：{text}\n")
    else:
        emit(f"錯誤：portal 拒絕（HTTP {status}）：{text[:400]}\n")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hwyuan",
        description="hwyuan portal CLI（任務 2.6）",
        epilog=(
            "Compose OCI 評估：本 CLI 不做 compose OCI 打包；宣告式部署由 "
            "portal /v1/stacks＋Argo CD gitops 覆蓋（見 docs/WORKPKG-NZ.md）。"
        ),
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    compose = sub.add_parser("compose", help="compose 檔操作")
    csub = compose.add_subparsers(dest="sub", required=True)
    up = csub.add_parser("up", help="驗證並（可選）經 portal API 部署 compose 檔")
    up.add_argument("-f", "--file", required=True, help="docker-compose.yml 路徑")
    up.add_argument("--api-url", default=None, help="portal API base URL（省略＝本機 dry-run）")
    up.add_argument("--token", default=None, help="Bearer token（經 --api-url 时使用）")
    return parser


def main(argv: list[str] | None = None, *, out: TextIO | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cmd == "compose" and args.sub == "up":
        return run_compose_up(args.file, api_url=args.api_url, token=args.token, out=out)
    parser.error(f"未知子命令：{args.cmd} {args.sub}")
    return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())