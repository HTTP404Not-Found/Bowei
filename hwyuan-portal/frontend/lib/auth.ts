/**
 * Cognito 登入用戶端（任務 1.41；WORKPKG-RO 2026-12-17 改寫）。
 *
 * 後端（backend/app/auth.py）只驗 JWT、不簽發 token——沒有 /v1/auth 端點。
 * 因此登入走 Cognito Hosted UI，採 **Authorization Code + PKCE（S256）**：
 *   1. buildCognitoLoginUrl() 產生 code_verifier／code_challenge（S256）與 state，
 *      將 verifier／state 存 sessionStorage，導向
 *      {COGNITO_DOMAIN}/oauth2/authorize?response_type=code&code_challenge=…
 *        &code_challenge_method=S256&state=…
 *   2. Cognito 回呼 redirect_uri（/login）帶 ?code=***&state=…——
 *      **token 不再出現在 URL**（舊 implicit flow 把 token 放在 fragment
 *      #id_token=…，會留在瀏覽器歷史、referrer 與存取 log）。
 *   3. exchangeCodeForToken() POST {COGNITO_DOMAIN}/oauth2/token
 *      （grant_type=authorization_code＋code＋code_verifier；public client
 *      無 secret），取得 id_token 存入 sessionStorage('hwyuan_id_token')。
 *   4. lib/api.ts 的 getAuthToken() 與 lib/sse.ts 會自動為所有 /v1/* 呼叫
 *      與 SSE 串流加上 Authorization: Bearer ***
 *
 * Token 儲存（WORKPKG-RO）：localStorage → sessionStorage。
 *   - 分頁關閉即清除、不同分頁不共享，降低暴露面；
 *   - getStoredToken() 會一次性把舊版 localStorage token 搬進 sessionStorage
 *     並刪除舊副本（存量使用者平滑過渡）。
 *   注意：sessionStorage 仍是同源 JS 可讀（XSS 面縮小但未根除）；根除需
 *   httpOnly cookie＋伺服端 session，列為後續工作包候選（見 docs/WORKPKG-RO.md）。
 *
 * 環境變數（皆為公開值，不含金鑰）：
 *   NEXT_PUBLIC_COGNITO_DOMAIN     例：hwyuan-console.auth.us-west-2.amazoncognito.com
 *   NEXT_PUBLIC_COGNITO_CLIENT_ID  App client id（public client，無 secret）
 *   NEXT_PUBLIC_COGNITO_SCOPES     預設 'openid email profile'
 *
 * 未設定 domain/client_id 時 isCognitoConfigured() 回 false，
 * 登入頁提供「開發模式」：手動貼上 token（本地測試用）。
 */

const TOKEN_KEY = 'hwyuan_id_token';
const PKCE_VERIFIER_KEY = 'hwyu...er';
const PKCE_STATE_KEY = 'hwyu...e';

export interface CognitoConfig {
  domain: string;
  clientId: string;
  scopes: string;
}

/** 讀取 Cognito Hosted UI 設定；任一關鍵值缺失回 null。 */
export function getCognitoConfig(): CognitoConfig | null {
  const domain = process.env.NEXT_PUBLIC_COGNITO_DOMAIN ?? '';
  const clientId = process.env.NEXT_PUBLIC_COGNITO_CLIENT_ID ?? '';
  if (!domain || !clientId) return null;
  return {
    domain: domain.replace(/^https?:\/\//, '').replace(/\/$/, ''),
    clientId,
    scopes: process.env.NEXT_PUBLIC_COGNITO_SCOPES ?? 'openid email profile',
  };
}

export function isCognitoConfigured(): boolean {
  return getCognitoConfig() !== null;
}

/** Cognito 回呼位址（導向 /login，由用戶端解析 ?code）。 */
export function getCognitoRedirectUri(): string {
  if (typeof window === 'undefined') return '';
  return `${window.location.origin}/login`;
}

/* ---------- PKCE（RFC 7636，S256） ---------- */

function base64UrlEncode(bytes: Uint8Array): string {
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

/** 產生 code_verifier：32 隨機字節 → base64url（43 字元；RFC 7636 要求 43–128）。 */
export function generateCodeVerifier(): string {
  return base64UrlEncode(crypto.getRandomValues(new Uint8Array(32)));
}

/** code_challenge = BASE64URL(SHA-256(code_verifier))（S256）。 */
export async function computeCodeChallengeS256(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
  return base64UrlEncode(new Uint8Array(digest));
}

/** 隨機 state（CSRF 防护），16 字節 base64url。 */
export function generateState(): string {
  return base64UrlEncode(crypto.getRandomValues(new Uint8Array(16)));
}

/**
 * 組出 Cognito Hosted UI authorize 網址（Authorization Code + PKCE）。
 * 同時把 code_verifier／state 存入 sessionStorage，供回呼時換 token 與核對 state。
 */
export async function buildCognitoLoginUrl(): Promise<string> {
  const cfg = getCognitoConfig();
  if (!cfg) throw new Error('Cognito 尚未設定（NEXT_PUBLIC_COGNITO_DOMAIN／NEXT_PUBLIC_COGNITO_CLIENT_ID）');
  const verifier = generateCodeVerifier();
  const challenge = await computeCodeChallengeS256(verifier);
  const state = generateState();
  try {
    window.sessionStorage.setItem(PKCE_VERIFIER_KEY, verifier);
    window.sessionStorage.setItem(PKCE_STATE_KEY, state);
  } catch {
    /* sessionStorage 不可用（無痕等）：稍後換 token 會失敗，提示重新登入 */
  }
  const params: Array<[string, string]> = [
    ['response_type', 'code'],
    ['client_id', cfg.clientId],
    ['redirect_uri', getCognitoRedirectUri()],
    ['scope', cfg.scopes],
    ['code_challenge', challenge],
    ['code_challenge_method', 'S256'],
    ['state', state],
  ];
  const qs = params.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&');
  return `https://${cfg.domain}/oauth2/authorize?${qs}`;
}

/**
 * 以授權碼換 token（POST /oauth2/token，帶 code_verifier；public client 無 secret）。
 * 核對 state（CSRF）；成功後把 id_token（退而求其次 access_token）存入
 * sessionStorage 並回傳。任何失敗拋 Error（呼叫端顯示訊息）。
 */
export async function exchangeCodeForToken(code: string, state?: string | null): Promise<string> {
  const cfg = getCognitoConfig();
  if (!cfg) throw new Error('Cognito 尚未設定');
  let verifier: string | null = null;
  let storedState: string | null = null;
  try {
    verifier = window.sessionStorage.getItem(PKCE_VERIFIER_KEY);
    storedState = window.sessionStorage.getItem(PKCE_STATE_KEY);
  } catch {
    /* ignore */
  }
  if (!verifier) throw new Error('缺少 PKCE code_verifier（登入工作階段失效，請重新登入）');
  if (!storedState || !state || storedState !== state) {
    throw new Error('state 核對失敗（可能為 CSRF 或工作階段失效），請重新登入');
  }
  try {
    window.sessionStorage.removeItem(PKCE_VERIFIER_KEY);
    window.sessionStorage.removeItem(PKCE_STATE_KEY);
  } catch {
    /* ignore */
  }
  const body = new URLSearchParams({
    grant_type: 'authorization_code',
    client_id: cfg.clientId,
    code,
    code_verifier: verifier,
    redirect_uri: getCognitoRedirectUri(),
  });
  let res: Response;
  try {
    res = await fetch(`https://${cfg.domain}/oauth2/token`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body,
    });
  } catch (e) {
    throw new Error(`無法連接 Cognito token 端點：${e instanceof Error ? e.message : '網路錯誤'}`);
  }
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const j = (await res.json()) as { error?: string; error_description?: string };
      if (j.error_description) detail = j.error_description;
      else if (j.error) detail = j.error;
    } catch {
      /* 非 JSON 回應體，沿用 HTTP status */
    }
    throw new Error(`Cognito token 交換失敗：${detail}`);
  }
  const json = (await res.json()) as { id_token?: string; access_token?: string };
  const token = json.id_token ?? json.access_token;
  if (!token) throw new Error('Cognito 回應缺少 id_token／access_token');
  saveAuthToken(token);
  return token;
}

/* ---------- Token 儲存（sessionStorage；WORKPKG-RO） ---------- */

/**
 * 讀取登入 token。優先 sessionStorage；為相容舊版（implicit flow 時期），
 * 一次性把 localStorage('hwyuan_id_token') 搬進 sessionStorage 並刪除舊副本。
 */
export function getStoredToken(): string | undefined {
  if (typeof window === 'undefined') return undefined;
  try {
    const cur = window.sessionStorage.getItem(TOKEN_KEY);
    if (cur) return cur;
    const legacy = window.localStorage.getItem(TOKEN_KEY);
    if (legacy) {
      window.sessionStorage.setItem(TOKEN_KEY, legacy);
      window.localStorage.removeItem(TOKEN_KEY);
      return legacy;
    }
  } catch {
    /* 儲存不可用（無痕等）：視為未登入 */
  }
  return undefined;
}

/** 存入登入 token（所有 API／SSE 呼叫自動帶上）。 */
export function saveAuthToken(token: string): void {
  if (typeof window === 'undefined') return;
  try {
    window.sessionStorage.setItem(TOKEN_KEY, token);
    // 清掉舊 localStorage 副本（舊 implicit flow 的儲存位置）
    window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* sessionStorage 不可用（無痕等）：略過，API 呼叫將 401 */
  }
}

/** 清除登入 token 與 PKCE 中繼資料（登出）。 */
export function clearAuthToken(): void {
  if (typeof window === 'undefined') return;
  try {
    window.sessionStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(TOKEN_KEY);
    window.sessionStorage.removeItem(PKCE_VERIFIER_KEY);
    window.sessionStorage.removeItem(PKCE_STATE_KEY);
  } catch {
    /* ignore */
  }
}

/** 是否已登入（sessionStorage 有 token 且未過期）。 */
export function isLoggedIn(): boolean {
  const token = getStoredToken();
  return !!token && !isTokenExpired(token);
}

/** JWT payload（僅解碼、不驗簽——驗簽是後端 get_principal 的工作）。 */
export interface JwtClaims {
  sub?: string;
  email?: string;
  'cognito:username'?: string;
  'cognito:groups'?: string[] | string;
  name?: string;
  exp?: number;
  [key: string]: unknown;
}

/** base64url → JSON；失敗回 null。 */
function decodeSegment(seg: string): unknown | null {
  try {
    const b64 = seg.replace(/-/g, '+').replace(/_/g, '/');
    const padded = b64 + '='.repeat((4 - (b64.length % 4)) % 4);
    const json = atob(padded);
    // 非 ASCII 安全解碼
    const bytes = Uint8Array.from(json, (c) => c.charCodeAt(0));
    return JSON.parse(new TextDecoder().decode(bytes));
  } catch {
    return null;
  }
}

/** 解碼 JWT 的 payload 區段（不驗簽）。 */
export function decodeJwtPayload(token: string): JwtClaims | null {
  const parts = token.split('.');
  if (parts.length !== 3) return null;
  const claims = decodeSegment(parts[1]);
  return claims && typeof claims === 'object' ? (claims as JwtClaims) : null;
}

/** token 是否已過期（exp，緩衝 30 秒）。 */
export function isTokenExpired(token: string): boolean {
  const claims = decodeJwtPayload(token);
  if (!claims?.exp) return false; // 無 exp 欄位：不判定過期
  return claims.exp * 1000 < Date.now() + 30_000;
}

/** 顯示用帳號名稱：cognito:username → email → sub 截斷。 */
export function displayNameFromClaims(claims: JwtClaims | null): string {
  if (!claims) return '未知帳號';
  return claims['cognito:username'] ?? claims.email ?? (claims.sub ? claims.sub.slice(0, 8) : '未知帳號');
}

/**
 * 從 JWT claims 推導建租戶用的 username（WORKPKG-RN）。
 * 規則對齊後端 validate_username：[a-z0-9]{3,20}、不含 '-'。
 * 優先序：email 本地部分（@ 前面）→ cognito:username；不合法時以 sub（去 '-'）補綴。
 */
export function suggestTenantUsername(claims: JwtClaims | null): string {
  const clean = (v: unknown) => String(v ?? '').split('@')[0].toLowerCase().replace(/[^a-z0-9]/g, '');
  const fromEmail = clean(claims?.email);
  if (fromEmail.length >= 3 && fromEmail.length <= 20) return fromEmail;
  const fromUser = clean(claims?.['cognito:username']);
  if (fromUser.length >= 3 && fromUser.length <= 20) return fromUser;
  const local = fromEmail || fromUser;
  const sub = String(claims?.sub ?? '').replace(/-/g, '').toLowerCase();
  const base = local || 'user';
  return (base + sub).slice(0, 20).padEnd(3, '0');
}

/** 是否為營運者（cognito:groups 含 operator；後端 settings.operator_group 預設 'operators'）。 */
export function isOperator(claims: JwtClaims | null): boolean {
  const groups = claims?.['cognito:groups'];
  const list = Array.isArray(groups) ? groups : typeof groups === 'string' ? [groups] : [];
  return list.includes('operators') || list.includes('operator');
}