/**
 * Per-request CSP nonce（WORKPKG-RO，2026-12-17）。
 *
 * 背景：舊 CSP（next.config.mjs headers()）以 script-src 'self' 'unsafe-inline'
 *  accommodating Next.js App Router 的 inline flight scripts（self.__next_f.push(…)）。
 * 本包改為 nonce 型：
 *   1. 每個請求產生隨機 nonce；
 *   2. 設進 **request** header 的 Content-Security-Policy——Next.js app-render
 *      （parseRequestHeaders → getScriptNonceFromHeader）會解析它，自動替所有
 *      inline script 加上 nonce 屬性；
 *   3. 同時設進 **response** header，供瀏覽器執行。
 * 因此 script-src 變成 'self' 'nonce-…'，拿掉 'unsafe-inline'。
 *
 * 前提：所有頁面必須 dynamic rendering（app/layout.tsx 已加
 * export const dynamic = 'force-dynamic'）——statically pre-rendered 頁面的
 * 快取 HTML 不會带 per-request nonce，會被 CSP 全數封鎖。
 *
 * style-src 保留 'unsafe-inline'：應用大量使用 React style={{…}} inline style
 * 屬性；CSP nonce 不適用 style 屬性（只適用 <style> 元素），拿掉會全站破版。
 *
 * connect-src 必須放行 Cognito domain：登入回呼會 POST
 * https://{COGNITO_DOMAIN}/oauth2/token 換 token（CORS 已實測放行，
 * 2026-12-17）。domain 由 runtime env NEXT_PUBLIC_COGNITO_DOMAIN 讀取
 * （Dockerfile runtime stage 已加 ENV）。
 */
import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

function randomNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin);
}

export function middleware(request: NextRequest) {
  // WORKPKG-BZ9（2026-12-17）：admin API 拆出——console（租戶入口）不轉 admin API。
  // 背景：next.config.mjs 的 /v1/:path*、/api/:path* rewrite 整包轉給後端，
  // 使 console.hwyuan.uk 也能打到 /v1/admin/*（營運 API）。admin.hwyuan.uk 的
  // 真路由是 ALB authenticate-cognito → traefik-admin IngressRoute：
  // `/v1/*` 直接到 backend（不經 frontend）、`/`→`/admin` 頁到 frontend
  // （hwyuan-gitops/platform/traefik-admin/admin-ingressroute.yaml）。因此
  // frontend 攔下 admin API 前綴不影響 admin 網域，只擋 console 側的誤轉。
  // middleware 先於 rewrites 執行（local build 實測），回純 404、不轉 back。
  const { pathname } = request.nextUrl;
  const adminBlocked =
    pathname === '/v1/admin' || pathname.startsWith('/v1/admin/') ||
    pathname === '/api/admin' || pathname.startsWith('/api/admin/') ||
    pathname === '/api/v1/admin' || pathname.startsWith('/api/v1/admin/');
  if (adminBlocked) {
    return new NextResponse(null, { status: 404 });
  }

  const nonce = randomNonce();
  const domain = (process.env.NEXT_PUBLIC_COGNITO_DOMAIN ?? '')
    .replace(/^https?:\/\//, '')
    .replace(/\/$/, '');
  const connectSrc = domain ? `'self' https://${domain}` : `'self'`;
  // BZ1（2026-12-17）：'unsafe-eval' 只在開發模式加——next dev 的 HMR／dev-overlay
  // 依賴 eval；production bundle 不需要，CSP 維持無 eval（最小权限）。
  const isDev = process.env.NODE_ENV !== 'production';
  const scriptSrc = isDev
    ? `'self' 'nonce-${nonce}' 'unsafe-eval'`
    : `'self' 'nonce-${nonce}'`;
  const csp = [
    "default-src 'self'",
    `script-src ${scriptSrc}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    `connect-src ${connectSrc}`,
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "object-src 'none'",
  ].join('; ');

  // request header：給 Next.js app-render 解析 nonce，套用到 inline flight scripts
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set('Content-Security-Policy', csp);

  const response = NextResponse.next({ request: { headers: requestHeaders } });
  // response header：供瀏覽器執行
  response.headers.set('Content-Security-Policy', csp);
  return response;
}

export const config = {
  // 静态资源不跑 middleware（省 overhead）；所有頁面／RSC／API 路徑都套 CSP
  matcher: ['/((?!_next/static|_next/image|favicon.ico).*)'],
};