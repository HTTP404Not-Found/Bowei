import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'hwyuan 容器租借平台',
  description: '商店、部署精靈、我的應用、帳單與用量',
};

/**
 * WORKPKG-RO：nonce 型 CSP（middleware.ts）要求所有頁面 dynamic rendering——
 * statically pre-rendered 頁面的快取 HTML 不會带 per-request nonce，inline
 * scripts 會被 CSP 封鎖。force-dynamic 讓每個請求都走 SSR，app-render 即可
 * 把 nonce 注入 inline flight scripts。
 */
export const dynamic = 'force-dynamic';

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-Hant">
      <body>{children}</body>
    </html>
  );
}