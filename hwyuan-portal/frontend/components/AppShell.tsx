'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { clearAuthToken, decodeJwtPayload, displayNameFromClaims, getStoredToken, isLoggedIn, isOperator } from '@/lib/auth';
import { fetchBalance, formatDollars } from '@/lib/api';

/** 主要導覽：最常用的幾項（映像建置排在「更多」前）；其餘收進「更多」。帳單與帳號放右上角。 */
const PRIMARY = [
  { href: '/', label: '商店' },
  { href: '/apps', label: '我的應用' },
  { href: '/deploy', label: '部署' },
  { href: '/compose', label: 'Compose' },
  { href: '/builds', label: '映像建置' },
];
const MORE = [
  { href: '/domains', label: '自訂網域' },
  { href: '/registries', label: '私有 Registry' },
  { href: '/usage', label: '用量儀表板' },
  { href: '/billing', label: '帳單' },
  { href: '/account', label: '帳號與資料' },
  { href: '/report', label: '檢舉濫用' },
];

function isActive(pathname: string, href: string): boolean {
  if (href === '/') return pathname === '/';
  return pathname === href || pathname.startsWith(`${href}/`);
}

export default function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() ?? '/';
  const [userLabel, setUserLabel] = useState<string | null>(null);
  const [loggedIn, setLoggedIn] = useState(false);
  const [operator, setOperator] = useState(false);
  const [balanceText, setBalanceText] = useState<string | null>(null);

  useEffect(() => {
    if (isLoggedIn()) {
      setLoggedIn(true);
      try {
        const raw = getStoredToken();
        const claims = raw ? decodeJwtPayload(raw) : null;
        setUserLabel(displayNameFromClaims(claims));
        setOperator(isOperator(claims));
      } catch {
        /* 解不出來就只顯示登出 */
      }
      fetchBalance()
        .then((b) => setBalanceText(formatDollars(b.balance_cents)))
        .catch(() => setBalanceText(null));
    }
  }, [pathname]);

  function handleLogout() {
    clearAuthToken();
    setLoggedIn(false);
    setUserLabel(null);
    setOperator(false);
    setBalanceText(null);
  }

  const moreActive = MORE.some((m) => isActive(pathname, m.href));

  return (
    <>
      <a href="#main" className="skip">
        跳到主要內容
      </a>
      <header className="top">
        <div className="wrap top__inner">
          <Link href="/" className="brand">
            hwyuan<span className="brand__sub">console</span>
          </Link>
          <nav className="nav" aria-label="主選單">
            {PRIMARY.map((n) => (
              <Link
                key={n.href}
                href={n.href}
                className="nav__link"
                aria-current={isActive(pathname, n.href) ? 'page' : undefined}
              >
                {n.label}
              </Link>
            ))}
            <details key={pathname} className={moreActive ? 'menu menu--active' : 'menu'}>
              <summary>更多</summary>
              <div className="menu__panel">
                {MORE.map((n) => (
                  <Link key={n.href} href={n.href} aria-current={isActive(pathname, n.href) ? 'page' : undefined}>
                    {n.label}
                  </Link>
                ))}
              </div>
            </details>
          </nav>
          <div className="top__actions">
            {loggedIn ? (
              <>
                <Link href="/billing" className="top__balance" title="帳單與儲值狀態">
                  餘額 <strong>{balanceText ?? '—'}</strong>
                </Link>
                {operator && (
                  <Link href="/admin" className="top__user">
                    營運後台
                  </Link>
                )}
                <Link href="/account" className="top__user" title="帳號與資料">
                  {userLabel ?? '我的帳號'}
                </Link>
                <button type="button" className="btn btn--small btn--quiet" onClick={handleLogout}>
                  登出
                </button>
              </>
            ) : (
              <Link href="/login" className="btn btn--small">
                登入
              </Link>
            )}
          </div>
        </div>
      </header>
      <main className="main" id="main">
        <div className="wrap rise">{children}</div>
      </main>
      <footer className="foot">
        <div className="wrap foot__inner">
          <span>hwyuan 容器租借平台</span>
          <span className="foot__links">
            <a href="https://cloud.hwyuan.uk" target="_blank" rel="noreferrer">
              介紹網站
            </a>
            <Link href="/report">檢舉濫用</Link>
          </span>
        </div>
      </footer>
    </>
  );
}
