'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { clearAuthToken, decodeJwtPayload, displayNameFromClaims, getStoredToken, isOperator } from '@/lib/auth';

/**
 * 營運入口版面（WORKPKG-RB2 重設計）：與全站一致淺色設計語言
 * （白底、細分隔線、68rem 版面），不再用深色主題。
 *
 * admin.hwyuan.uk 的登入由 ALB 先要求 Cognito＋MFA（強制），portal-api 再驗證
 * 營運者群組（backend/app/auth.py require_operator；WORKPKG-TB 起另支援
 * ALB 中繼 x-amzn-oidc-accesstoken，operators 池 ops-admin 群組映射）。
 * 本 Shell 僅顯示目前 token 解出的帳號與群組狀態，並提供登出（清除 localStorage token）。
 *
 * WORKPKG-UA10 第二期（2026-12-17）：分頁拆真路由＋導航高亮——
 * 營運 /admin、節點總覽 /admin/nodes、租戶 /admin/tenants、
 * 濫用處理 /admin/abuse、稽核 /admin/audit（原全部死連結 href="/admin"）。
 */

/** 營運分頁（真路由；高亮以 pathname 精確比對）。 */
const ADMIN_NAV: { href: string; label: string }[] = [
  { href: '/admin', label: '營運' },
  { href: '/admin/nodes', label: '節點總覽' },
  { href: '/admin/tenants', label: '租戶' },
  { href: '/admin/abuse', label: '濫用處理' },
  { href: '/admin/audit', label: '稽核' },
  // WORKPKG-BK1（2026-12-17）：成本保護／法律保留／保留政策＋稽核匯出。
  { href: '/admin/cost-guard', label: '成本保護' },
  { href: '/admin/legal-holds', label: '法律保留' },
  { href: '/admin/retention', label: '保留政策' },
  // WORKPKG-BK2（2026-12-17）：DNS zone／記錄管理（任務 1.39／0.14，/v1/dns/*）。
  { href: '/admin/dns', label: '管理 DNS' },
];

export default function AdminShell({ children }: { children: React.ReactNode }) {
  const [userLabel, setUserLabel] = useState<string | null>(null);
  const [operatorLabel, setOperatorLabel] = useState<boolean | null>(null);
  const pathname = usePathname();

  useEffect(() => {
    try {
      const token = getStoredToken();
      if (token) {
        const claims = decodeJwtPayload(token);
        setUserLabel(displayNameFromClaims(claims));
        setOperatorLabel(isOperator(claims));
      }
    } catch {
      /* ignore */
    }
  }, []);

  function handleLogout() {
    clearAuthToken();
    setUserLabel(null);
    setOperatorLabel(null);
  }

  return (
    <>
      <header className="top">
        <div className="wrap top__inner">
          <Link href="/admin" className="brand">
            hwyuan<span style={{ color: 'var(--muted)', fontWeight: 400 }}>營運</span>
          </Link>
          <nav className="top__nav" aria-label="營運選單">
            {ADMIN_NAV.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                aria-current={pathname === item.href ? 'page' : undefined}
                data-active={pathname === item.href ? 'true' : undefined}
                style={pathname === item.href ? { fontWeight: 700, color: 'var(--ink)', textDecoration: 'underline' } : undefined}
              >
                {item.label}
              </Link>
            ))}
          </nav>
          <div className="top__actions">
            {userLabel ? (
              <>
                <span style={{ color: 'var(--ink)' }}>{userLabel}</span>
                <span>
                  {operatorLabel === false ? '非營運者群組：API 將回 403' : 'ALB Cognito＋MFA'}
                </span>
                <button type="button" className="btn btn--small btn--quiet" onClick={handleLogout}>
                  登出
                </button>
              </>
            ) : (
              <span>admin（MFA）</span>
            )}
          </div>
        </div>
      </header>
      <main className="main">
        <div className="wrap rise">{children}</div>
      </main>
      <footer className="foot">
        <div className="wrap foot__inner">
          <span className="mono">https://admin.hwyuan.uk</span>
          <Link href="/">返回 console</Link>
        </div>
      </footer>
    </>
  );
}
