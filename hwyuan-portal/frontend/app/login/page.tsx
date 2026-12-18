'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { AppUrl, Notice } from '@/components/ui';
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
 * 登入：Cognito Hosted UI（Authorization Code＋PKCE）。回呼帶 ?code 時換 id_token 存入 sessionStorage，
 * token 不出現在網址。未設定 NEXT_PUBLIC_COGNITO_* 時（本地開發）提供手動貼上 JWT 的開發模式。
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
        setNotice(`登入失敗：${params.get('error_description') ?? oauthError}`);
        return;
      }
      if (code) {
        setNotice('登入中…');
        try {
          const token = await exchangeCodeForToken(code, state);
          if (cancelled) return;
          const claims = decodeJwtPayload(token);
          setNoticeOk(true);
          setNotice('登入成功，正在前往商店…');
          setLoggedIn(true);
          setUserLabel(displayNameFromClaims(claims));
          setOperatorLabel(isOperator(claims));
          timer = setTimeout(() => router.push('/'), 800);
          return;
        } catch (e) {
          if (cancelled) return;
          setNoticeOk(false);
          setNotice(e instanceof Error ? e.message : '登入失敗，請再試一次。');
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
      setNotice(e instanceof Error ? e.message : '無法前往登入頁，請稍後再試。');
    }
  }

  function handleDevTokenSubmit(e: React.FormEvent) {
    e.preventDefault();
    const token = devToken.trim();
    if (!token) {
      setNoticeOk(false);
      setNotice('請貼上 token。');
      return;
    }
    const claims = decodeJwtPayload(token);
    if (!claims) {
      setNoticeOk(false);
      setNotice('這不是有效的 JWT。');
      return;
    }
    saveAuthToken(token);
    setNoticeOk(true);
    setNotice(`已用 ${displayNameFromClaims(claims)} 登入。`);
    setLoggedIn(true);
    setUserLabel(displayNameFromClaims(claims));
    setOperatorLabel(isOperator(claims));
  }

  function handleLogout() {
    clearAuthToken();
    setLoggedIn(false);
    setUserLabel(null);
    setNoticeOk(false);
    setNotice('已登出。');
  }

  return (
    <main className="login">
      <section className="login__intro">
        <Link href="/" className="brand">
          hwyuan<span className="brand__sub">console</span>
        </Link>
        <h1>
          <span className="phrase">部署任何 Docker 映像，</span>
          <span className="phrase">拿到自己的網址。</span>
        </h1>
        <AppUrl host="blog-wai.apps.hwyuan.uk" appName="blog" linked={false} />
        <p className="muted">
          從商店選範本、貼上映像，或上傳 docker-compose.yml。
          <a href="https://cloud.hwyuan.uk" target="_blank" rel="noreferrer">
            了解平台
          </a>
        </p>
      </section>

      <section className="login__form rise">
        <h2>登入</h2>
        {mounted && loggedIn ? (
          <div className="stack">
            <p>
              目前登入：<strong>{userLabel}</strong>
              {operatorLabel && <> <span className="tag">營運者</span></>}
            </p>
            <div className="form-actions">
              <button type="button" className="btn" onClick={() => router.push('/')}>
                前往商店
              </button>
              {operatorLabel && (
                <button type="button" className="btn btn--quiet" onClick={() => router.push('/admin')}>
                  營運後台
                </button>
              )}
              <button type="button" className="btn btn--quiet" onClick={handleLogout}>
                登出
              </button>
            </div>
          </div>
        ) : (
          mounted && (
            <div className="stack">
              {cognitoReady ? (
                <>
                  <p className="muted">使用 @asia.edu.tw 或 @live.asia.edu.tw 信箱登入；還沒有帳號的話，可以在下一頁註冊。</p>
                  <button type="button" className="btn" onClick={handleCognitoLogin}>
                    用學校信箱登入
                  </button>
                  <p className="caption muted">營運人員登入時需要多重驗證。</p>
                </>
              ) : (
                <Notice tone="warn">這個環境還沒設定登入服務，只能用下方的開發模式。</Notice>
              )}

              {!cognitoReady && (
                <form className="stack--tight" onSubmit={handleDevTokenSubmit}>
                  <label htmlFor="dev-token" className="field__label">
                    開發模式：貼上 JWT
                  </label>
                  <textarea id="dev-token" value={devToken} onChange={(e) => setDevToken(e.target.value)} rows={3} placeholder="eyJhbGciOi…" />
                  <div className="form-actions">
                    <button type="submit" className="btn btn--ghost">
                      登入
                    </button>
                  </div>
                  <p className="caption muted">token 只存在這個分頁，關閉分頁就會清除。</p>
                </form>
              )}
            </div>
          )
        )}

        {notice && (
          <div className="mt">
            <Notice tone={noticeOk ? 'ok' : 'err'}>{notice}</Notice>
          </div>
        )}
        <p className="caption muted mt">
          <Link href="/">先逛逛商店</Link>
        </p>
      </section>
    </main>
  );
}
