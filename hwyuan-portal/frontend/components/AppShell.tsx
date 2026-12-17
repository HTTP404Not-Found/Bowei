'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { clearAuthToken, decodeJwtPayload, displayNameFromClaims, getStoredToken, isLoggedIn, isOperator } from '@/lib/auth';
import { fetchBalance, formatDollars } from '@/lib/api';

const NAV = [
  { href: '/', label: '商店' },
  { href: '/apps', label: '我的應用' },
  { href: '/deploy', label: '部署' },
  { href: '/compose', label: 'Compose' },
  // WORKPKG-BK2（2026-12-17）：自訂網域（任務 2.4，/v1/apps/{id}/domains）。
  { href: '/domains', label: '自訂網域' },
  // WORKPKG-BK3（2026-12-17）：映像建置（任務 2.7，/v1/builds）。
  { href: '/builds', label: '映像建置' },
  // WORKPKG-BK4（2026-12-17）：私有 registry 憑證管理（/v1/registries＋credentials）。
  { href: '/registries', label: '私有 Registry' },
  // WORKPKG-BK4（2026-12-17）：帳號與資料（/v1/export＋/v1/tenants/me/audit-logs）。
  { href: '/account', label: '帳號與資料' },
  { href: '/billing', label: '用量與帳單' },
  { href: '/usage', label: '用量儀表板' },
  { href: '/report', label: '檢舉濫用' },
];

/**
 * 共用版面（WORKPKG-RB2 重設計）：hwyuan-site 設計語言——
 * 白底、細分隔線導覽、68rem 版面、無陰影。
 *
 * - 帳號：從 localStorage token 的 JWT payload 解出顯示名稱（驗簽由後端做）。
 * - 餘額：GET /v1/billing/balance 即時值；未登入或失敗時顯示「—」（不用示意值）。
 * - 營運者 additionally 顯示「管理」入口（/admin）。
 */
export default function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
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
        /* 忽略：顯示退回未登入狀態 */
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

  const navItems = operator ? [...NAV, { href: '/admin', label: '管理' }] : NAV;

  return (
    <>
      <header className="top">
        <div className="wrap top__inner">
          <Link href="/" className="brand">
            hwyuan<span style={{ color: 'var(--muted)', fontWeight: 400 }}>console</span>
          </Link>
          <nav className="top__nav" aria-label="主選單">
            {navItems.map((n) => (
              <Link key={n.href} href={n.href} aria-current={pathname === n.href ? 'page' : undefined}>
                {n.label}
              </Link>
            ))}
          </nav>
          <div className="top__actions">
            {loggedIn ? (
              <>
                <span>餘額 {balanceText ?? '—'}</span>
                <span style={{ color: 'var(--ink)' }}>{userLabel}</span>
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
      <main className="main">
        <div className="wrap rise">{children}</div>
      </main>
      <footer className="foot">
        <div className="wrap foot__inner">
          <span>hwyuan 容器租借平台</span>
          <span className="foot__links">
            <a href="https://www.hwyuan.uk" target="_blank" rel="noreferrer">
              介紹網站
            </a>
            <Link href="/report">檢舉濫用</Link>
          </span>
        </div>
      </footer>
    </>
  );
}
