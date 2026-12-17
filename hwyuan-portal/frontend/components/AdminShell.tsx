'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { clearAuthToken, decodeJwtPayload, displayNameFromClaims, getStoredToken, isOperator } from '@/lib/auth';

/**
 * 營運後台版面：與租戶 console 同一套淺色設計語言。
 * 登入由 ALB＋Cognito（強制 MFA）把關；後端再驗營運者群組。
 */
const PRIMARY = [
  { href: '/admin', label: '總覽' },
  { href: '/admin/nodes', label: '節點' },
  { href: '/admin/tenants', label: '租戶' },
  { href: '/admin/abuse', label: '濫用處理' },
];
const MORE = [
  { href: '/admin/audit', label: '稽核紀錄' },
  { href: '/admin/cost-guard', label: '成本保護' },
  { href: '/admin/legal-holds', label: '法律保留' },
  { href: '/admin/retention', label: '保留政策' },
  { href: '/admin/dns', label: 'DNS' },
];

export default function AdminShell({ children }: { children: React.ReactNode }) {
  const [userLabel, setUserLabel] = useState<string | null>(null);
  const [operator, setOperator] = useState<boolean | null>(null);
  const pathname = usePathname() ?? '/admin';

  useEffect(() => {
    try {
      const token = getStoredToken();
      if (token) {
        const claims = decodeJwtPayload(token);
        setUserLabel(displayNameFromClaims(claims));
        setOperator(isOperator(claims));
      }
    } catch {
      /* 解不出來就只顯示登出 */
    }
  }, []);

  function handleLogout() {
    clearAuthToken();
    setUserLabel(null);
    setOperator(null);
  }

  const moreActive = MORE.some((m) => m.href === pathname);

  return (
    <>
      <a href="#main" className="skip">
        跳到主要內容
      </a>
      <header className="top">
        <div className="wrap top__inner">
          <Link href="/admin" className="brand">
            hwyuan<span className="brand__sub">營運後台</span>
          </Link>
          <nav className="nav" aria-label="營運選單">
            {PRIMARY.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                className="nav__link"
                aria-current={pathname === item.href ? 'page' : undefined}
              >
                {item.label}
              </Link>
            ))}
            <details key={pathname} className={moreActive ? 'menu menu--active' : 'menu'}>
              <summary>更多</summary>
              <div className="menu__panel">
                {MORE.map((item) => (
                  <Link key={item.href} href={item.href} aria-current={pathname === item.href ? 'page' : undefined}>
                    {item.label}
                  </Link>
                ))}
              </div>
            </details>
          </nav>
          <div className="top__actions">
            {userLabel ? (
              <>
                {operator === false && <span className="text-down">此帳號不是營運者</span>}
                <span className="top__user">{userLabel}</span>
                <button type="button" className="btn btn--small btn--quiet" onClick={handleLogout}>
                  登出
                </button>
              </>
            ) : (
              <span className="muted">需要營運者登入</span>
            )}
          </div>
        </div>
      </header>
      <main className="main" id="main">
        <div className="wrap rise">{children}</div>
      </main>
      <footer className="foot">
        <div className="wrap foot__inner">
          <span>hwyuan 營運後台</span>
          <span className="foot__links">
            <Link href="/">回租戶 console</Link>
          </span>
        </div>
      </footer>
    </>
  );
}
