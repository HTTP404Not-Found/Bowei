"""bootstrap token 生命週期（DoD 1.27）。

- 實例 running 後以 `rke2 token create --ttl 15m` 建 token；
- 經 SSM Run Command 寫入 token-file 並啟動 agent；
- Node 出現後立即刪除 token；
- 超過 TTL 的 token 拒絕交付。
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field

from .errors import TokenExpiredError, TokenTTLExceededError
from .ssm import SSMClientProtocol

#: `--ttl 15m` ＝ 900 秒（DoD 1.27 固定值）。
TOKEN_TTL_SECONDS = 15 * 60


def validate_ttl_seconds(ttl_seconds: object) -> int:
    """client-side TTL 上限驗証（双層守；WORKPKG-KU.md 未解決事項 4）。

    rke2 server **不**強制 900s 上限（`--ttl` 接受任意時長、default 24h），
    因此上限必须由 node-broker client-side 政策強制。規則：

    - 必须為整數（不接受 bool／float／字串）；
    - 必须 > 0；
    - 不得超過 `TOKEN_TTL_SECONDS`（900 秒）。

    違反任一規則拋 `TokenTTLExceededError`（同时是 `ValueError`）。
    """
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int):
        raise TokenTTLExceededError(
            f"token TTL 必須為整數秒（實際：{ttl_seconds!r}）"
        )
    if ttl_seconds <= 0:
        raise TokenTTLExceededError(
            f"token TTL 必须大于 0 秒（實際：{ttl_seconds}）"
        )
    if ttl_seconds > TOKEN_TTL_SECONDS:
        raise TokenTTLExceededError(
            f"token TTL 不得超過 {TOKEN_TTL_SECONDS} 秒（15m），"
            f"實際：{ttl_seconds} 秒——rke2 server 不強制此上限，"
            "由 node-broker client-side 政策拒絕"
        )
    return ttl_seconds

_TOKEN_SEQ = itertools.count(1)


@dataclass
class BootstrapToken:
    token_id: str
    secret: str  # mock 字串；真實環境為 rke2 token 內容，不落盤、不寫入日誌
    ttl_seconds: int
    created_at: float
    revoked: bool = False
    delivered_via: str | None = None  # SSM command id


@dataclass
class TokenService:
    ssm: SSMClientProtocol
    clock: object = field(default_factory=lambda: time)
    tokens: dict[str, BootstrapToken] = field(default_factory=dict)
    create_commands: list[str] = field(default_factory=list)

    def create(self, *, ttl_seconds: int = TOKEN_TTL_SECONDS) -> BootstrapToken:
        """模擬 `rke2 token create --ttl 15m`；TTL 不得超過 15 分鐘。

        第一層守：建立當下以 `validate_ttl_seconds` 強制 client-side 上限
        （rke2 server 不強制 900s，default 24h——WORKPKG-KU.md 未解決事項 4）。
        """
        validate_ttl_seconds(ttl_seconds)
        self.create_commands.append(f"rke2 token create --ttl {ttl_seconds // 60}m")
        tok = BootstrapToken(
            token_id=f"tok-{next(_TOKEN_SEQ):04d}",
            secret=f"kubernetes-the-safe-word.{next(_TOKEN_SEQ):04d}",  # mock
            ttl_seconds=ttl_seconds,
            created_at=self.clock.time(),
        )
        self.tokens[tok.token_id] = tok
        return tok

    def is_expired(self, tok: BootstrapToken, *, now: float | None = None) -> bool:
        now = self.clock.time() if now is None else now
        return (now - tok.created_at) >= tok.ttl_seconds

    def deliver(self, tok: BootstrapToken, instance_id: str, *, instance_tags: dict) -> str:
        """經 SSM Run Command 寫入 token-file 並啟動 agent；過期即拒。

        第二層守：交付前再次驗証 token 自身的 TTL 中繼資料——即使 token
        物件是绕过 `create()` 注入的（外部來源、反序列化、測試樁），
        TTL 超過 900s 上限仍拒絕交付（fail-closed）。
        """
        if tok.revoked:
            raise TokenExpiredError(f"token {tok.token_id} 已刪除")
        validate_ttl_seconds(tok.ttl_seconds)
        if self.is_expired(tok):
            raise TokenExpiredError(
                f"token {tok.token_id} 已超過 TTL（{tok.ttl_seconds}s），拒絕交付"
            )
        cmd = self.ssm.send_command(
            instance_ids=(instance_id,),
            instance_tags=instance_tags,
            document="AWS-RunShellScript",
            parameters={
                "commands": [
                    # WORKPKG-UA6 真 SSM E2E 實測修正（兩處）：
                    # 1. AWS-RunShellScript 在 Ubuntu 節點以 /bin/sh（dash）執行，
                    #    `<<<` here-string 是 bash 語法，會拋 "Syntax error:
                    #    redirection unexpected"→ 改用 POSIX 相容写法。
                    # 2. 實測 Worker 節點上 `/etc/rke2` 目錄不存在（RKE2 組態在
                    #    /etc/rancher/rke2），直接寫檔會 "cannot create ...
                    #    Directory nonexistent" → 先 `mkdir -p`。
                    f"mkdir -p /etc/rke2 && printf '%s\\n' '{tok.secret}' "
                    "> /etc/rke2/token-file && chmod 600 /etc/rke2/token-file",
                    "systemctl restart rke2-agent",
                ],
            },
        )
        tok.delivered_via = cmd.command_id
        return cmd.command_id

    def revoke(self, token_id: str) -> None:
        """Node 出現後立即刪除 token（DoD 1.27）。"""
        tok = self.tokens.get(token_id)
        if tok is not None:
            tok.revoked = True

    def active_tokens(self) -> list[BootstrapToken]:
        return [t for t in self.tokens.values() if not t.revoked]