# VERIFY — Cognito JWT 驗証模組（backend）

日期：2026-12-16。範圍：`/home/ubuntu/hwyuan/hwyuan-portal/backend/`。
依據：`/home/ubuntu/hwyuan/lab/COGNITO-TEST.md` §6。

## 交付內容

| 檔案 | 狀態 | 說明 |
|---|---|---|
| `app/cognito_jwt.py` | ✅ 新增 | `CognitoJwtVerifier`＋`JwksProvider`＋FastAPI dependency `get_current_user`（失敗 401） |
| `tests/test_cognito_jwt.py` | ✅ 新增 | 15 個測試，全部本地 key/JWKS fixture，不打網路 |
| `app/auth.py` | ✅ 修改（hook） | `_get_jwk_client()` 优先讀 `COGNITO_JWKS_URI` 環境變數；無則沿用 region+pool id 組合 |
| `requirements.txt` | 未改 | `pyjwt[crypto]>=2.8` 已在；venv 实測 pyjwt 2.15.1 + cryptography 51.0.1 已装 |

未碰 `catalog.py`、`models.py`（其他子代理使用中）。未 push。

## 環境變數（值来自 COGNITO-TEST.md §6，不入庫、不寫金鑰）

| 變數 | 值 |
|---|---|
| `COGNITO_ISSUER` | `https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1` |
| `COGNITO_CLIENT_ID` | `43imsqu445q9202lagpnidgnu1` |
| `COGNITO_JWKS_URI` | `https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1/.well-known/jwks.json` |

## 验証規則实作

- 演算法固定 `RS256`（`algorithms=["RS256"]`；`alg=none` 降級被拒，有測試）。
- 以 header `kid` 從 JWKS 挑 RSA key；未知 kid → 401；支援 key rotation（多 kid JWKS，有測試）。
- 验 `exp`、`iss`；`verify_aud=False`（AccessToken 無 `aud` claim，依 COGNITO-TEST.md §6）。
- JWKS fetch 可注入：`JwksProvider(fetch=...)`；production 走 `urllib` 打公開 JWKS（無 secret、無 auth header），快取生效（fetch 呼叫次数有測試）。

## 測試結果（实跑）

```
$ .venv/bin/python -m pytest tests/test_cognito_jwt.py -q
15 passed

$ .venv/bin/python -m pytest -q          # 全套回归
129 passed
```

覆盖案例：合法 AccessToken（無 aud）✅、過期（直接抛 `ExpiredSignatureError`＋dependency 401）、錯 iss（`InvalidIssuerError`＋401）、錯簽章（另一把 key 簽，`InvalidSignatureError`）、`alg=none` 拒收、未知 kid 401、缺 Bearer header 401、JWKS 注入＋快取、key rotation 第二把 kid、`from_env` 缺變數抛 `ValueError`／讀環境變數、claims→`Principal`（groups 字串轉清單）。

## 使用方式

```python
from app.cognito_jwt import get_current_user
from app.schemas import Principal
from fastapi import Depends

@app.get("/me")
def me(user: Principal = Depends(get_current_user)):
    return {"sub": user.sub}
```

測試注入：`set_verifier(CognitoJwtVerifier(..., jwks_provider=JwksProvider(fetch=lambda: local_jwks)))`，或 `app.dependency_overrides[get_current_user] = ...`。

## 未解決事項

1. 未用真实 Cognito pool 的 live token 端到端实测（token 属敏感值，依全域規則不寫入檔案；SRP live 验章已由 COGNITO-TEST.md §4.2 完成）。
2. `get_current_user` 未验 `token_use`／`scope`（COGNITO-TEST.md §6 建議項）；如需区分 IdToken/AccessToken 可后续加。
3. JWKS 快取为进程内永久快取；key rotation 后需重啟或加 TTL（現為簡化实作，标注【推定】）。
4. `app/auth.py` 的 `get_principal` 仍走旧路径（`X-Test-Sub` fallback 保留）；新旧两 dependency 并存，迁移时机待运营决定。
