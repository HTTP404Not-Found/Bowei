'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import {
  buildCognitoLoginUrl,
  clearAuthToken,
  decodeJwtPayload,
  displayNameFromClaims,
  exchangeCodeForToken,
  getCognitoConfig,
  isCognitoConfigured,
  isOperator,
  isLoggedIn,
  saveAuthToken,
} from '@/lib/auth';

/**
 * Cognito 登入頁（任務 1.41；WORKPKG-RO 2026-12-17 改寫）。
 *
 * - 已設定 NEXT_PUBLIC_COGNITO_DOMAIN／CLIENT_ID：「使用 Cognito 登入」導向
 *   Hosted UI（Authorization Code + PKCE，response_type=code）；Cognito 回呼
 *   /login 帶 ?code=***&state=…，本頁核對 state 後 POST /oauth2/token
 *   （帶 code_verifier）換 id_token，存入 sessionStorage('hwyuan_id_token')，
 *   再導向來源頁——**token 不再出現在 URL**（舊 implicit flow 放在 fragment）。
 *   營運者帳號的 MFA 由 Cognito Hosted UI 強制（使用者池設定），前端不另行處理。
 * - 未設定（本地開發）：提供「開發模式」手動貼上 token 的欄位
 *   （後端 APP_ENV != production 時也接受 X-Test-Sub，見 backend/app/auth.py）。
 * - 已登入時顯示帳號資訊與登出按鈕。
 */
export default function LoginPage() {
  const router = useRouter();
  const [mounted, setMounted] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [noticeOk, setNoticeOk] = useState(false);
  const [devToken, setDevToken] = useState('');
  const [loggedIn, setLoggedIn] = useState(false);
  const [userLabel, setUserLabel] = useState<string | null>(null);
  const [operatorLabel, setOperatorLabel] = useState(false);

  const cognitoReady = isCognitoConfigured();
  const cfg = getCognitoConfig();

  // 掛載後：處理 Cognito 回呼 ?code（換 token）／檢查既有登入狀態
  useEffect(() => {
    setMounted(true);
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const params = new URLSearchParams(window.location.search);
    const code = params.get('code');
    const state = params.get('state');
    const oauthError = params.get('error');

    // 回呼網址立即清掉：code／state 不應留在網址列與瀏覽history
    if (code || state || oauthError) {
      window.history.replaceState(null, '', window.location.pathname);
    }

    async function run() {
      if (oauthError) {
        if (cancelled) return;
        setNoticeOk(false);
        setNotice(`Cognito 登入失敗：${params.get('error_description') ?? oauthError}`);
        return;
      }
      if (code) {
        setNotice('正在以授權碼換取 token…');
        try {
          const token = await exchangeCodeForToken(code, state);
          if (cancelled) return;
          const claims = decodeJwtPayload(token);
          setNoticeOk(true);
          setNotice(`✓ 登入成功（${displayNameFromClaims(claims)}），正在前往主畫面…`);
          setLoggedIn(true);
          setUserLabel(displayNameFromClaims(claims));
          setOperatorLabel(isOperator(claims));
          timer = setTimeout(() => router.push('/'), 800);
          return;
        } catch (e) {
          if (cancelled) return;
          setNoticeOk(false);
          setNotice(e instanceof Error ? e.message : '授權碼換取 token 失敗');
          return;
        }
      }
      if (!cancelled) setLoggedIn(isLoggedIn());
    }
    void run();

    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleCognitoLogin() {
    try {
      const url = await buildCognitoLoginUrl();
      window.location.assign(url);
    } catch (e) {
      setNoticeOk(false);
      setNotice(e instanceof Error ? e.message : '無法組出 Cognito 登入網址');
    }
  }

  function handleDevTokenSubmit(e: React.FormEvent) {
    e.preventDefault();
    const token = devToken.trim();
    if (!token) {
      setNoticeOk(false);
      setNotice('請貼上 token');
      return;
    }
    const claims = decodeJwtPayload(token);
    if (!claims) {
      setNoticeOk(false);
      setNotice('token 格式無法解析（應為 JWT：xxx.yyy.zzz）');
      return;
    }
    saveAuthToken(token);
    setNoticeOk(true);
    setNotice(`✓ 已存入 token（${displayNameFromClaims(claims)}）`);
    setLoggedIn(true);
    setUserLabel(displayNameFromClaims(claims));
    setOperatorLabel(isOperator(claims));
  }

  function handleLogout() {
    clearAuthToken();
    setLoggedIn(false);
    setUserLabel(null);
    setNoticeOk(false);
    setNotice('已登出（token 已清除）');
  }

  return (
    <main className="login-shell">
      <div className="login-card rise">
        <h1>登入 hwyuan</h1>
        <p className="lede">
          {cognitoReady
            ? `Cognito Hosted UI（${cfg?.domain}）；營運者帳號於 Hosted UI 強制 MFA。註冊僅限 @asia.edu.tw／@live.asia.edu.tw 邮箱（其他域名会被拒）。`
            : '尚未設定 Cognito（NEXT_PUBLIC_COGNITO_DOMAIN／NEXT_PUBLIC_COGNITO_CLIENT_ID）；可使用下方開發模式。註冊僅限 @asia.edu.tw／@live.asia.edu.tw 邮箱。'}
        </p>

        {mounted && loggedIn && (
          <div style={{ marginBottom: 20 }}>
            <p style={{ marginBottom: 8 }}>
              已登入：<strong>{userLabel}</strong>
              {operatorLabel && (
                <span style={{ marginLeft: 8, fontSize: 'var(--step-caption)', color: 'var(--muted)' }}>
                  （營運者）
                </span>
              )}
            </p>
            <p style={{ display: 'flex', gap: 12, margin: 0 }}>
              <button type="button" className="btn" style={{ flex: 1 }} onClick={() => router.push('/')}>
                前往主畫面
              </button>
              <button type="button" className="btn btn--ghost" onClick={handleLogout}>
                登出
              </button>
            </p>
          </div>
        )}

        {mounted && !loggedIn && (
          <>
            {cognitoReady && (
              <button
                type="button"
                className="btn"
                style={{ width: '100%', marginBottom: 20 }}
                onClick={handleCognitoLogin}
              >
                使用 Cognito 登入
              </button>
            )}

            <form onSubmit={handleDevTokenSubmit}>
              <label style={{ display: 'block', marginBottom: 6 }}>
                開發模式：手動貼上 JWT token
              </label>
              <textarea
                value={devToken}
                onChange={(e) => setDevToken(e.target.value)}
                rows={3}
                placeholder="eyJhbGciOi…"
                style={{ width: '100%' }}
              />
              <button type="submit" className="btn btn--ghost" style={{ width: '100%', marginTop: 10 }}>
                存入 token
              </button>
              <p style={{ marginTop: 8, fontSize: 'var(--step-caption)', color: 'var(--muted)' }}>
                token 存入 sessionStorage('hwyuan_id_token')（分頁關閉即清除），所有 /v1/*
                呼叫與 SSE 串流自動帶上 Authorization: *** getAuthToken()）。
              </p>
            </form>
          </>
        )}

        {notice && (
          <p className={`notice${noticeOk ? ' notice--ok' : ' notice--err'}`} style={{ marginTop: 16 }}>
            {notice}
          </p>
        )}
        <p style={{ marginTop: 20, fontSize: 'var(--step-caption)', color: 'var(--muted)' }}>
          尚未有帳號？租戶由營運側建立。
          <Link href="/" style={{ marginLeft: 6 }}>回商店頁</Link>
        </p>
      </div>
    </main>
  );
}
