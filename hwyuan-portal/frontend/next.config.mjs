/**
 * Next.js 設定：console.hwyuan.uk 同源 API proxy（BL-065／WORKPKG-FQ）。
 *
 * 背景：瀏覽器端 lib/api.ts 以 NEXT_PUBLIC_API_BASE 為基底（預設空字串＝同源
 * 相對路徑），實際請求 /health 與 /v1/*；後端 FastAPI 位於叢集內
 * http://backend.hwyuan-portal.svc.cluster.local:8000（無 /api 前綴）。
 * 沒有 rewrites 時，這些路徑會落到 Next.js 本體而回 404。
 *
 * 這裡把下列路徑代理到後端（destination 在 `next build` 時寫入
 * .next/routes-manifest.json，屬 build-time 設定；修改後需重建 frontend 映像）：
 *   - /api                → 後端 /health（健康檢查別名；讓 console.hwyuan.uk/api 不再 404）
 *   - /api/:path*         → 後端 /:path*（去掉 /api 前綴；/api/health → /health、/api/v1/apps → /v1/apps）
 *   - /v1/:path*          → 後端 /v1/:path*（frontend 現行相對路徑呼叫）
 *   - /health、/healthz   → 後端 /health
 *
 * BACKEND_URL 僅伺服端（build 時）使用，不會進瀏覽器 bundle。
 * 預設值即目前叢集內 Service 位址；可用 build arg／環境變數覆寫。
 * 注意：Next.js rewrites 不代理 WebSocket upgrade；WS 路徑（/v1/apps/{id}/logs、
 * /terminal）需另行處理（見 docs/WORKPKG-FQ.md）。
 *
 * JG-08（WORKPKG-MD，2026-12-16）：安全標頭與堆疊指紋-hide。
 * - ``poweredByHeader: false``：不再輸出 ``X-Powered-By: Next.js``。
 * - ``headers()``：HSTS、X-Content-Type-Options、X-Frame-Options、
 *   Referrer-Policy（source ``/:path*`` 涵蓋所有路由，含 rewrite 代理路徑；
 *   是否套用到代理回應以 live 重測為準，後端另有 --no-server-header）。
 *
 * WORKPKG-RO（2026-12-17）：CSP 自此处移至 ``middleware.ts``——per-request
 * nonce，script-src 變成 ``'self' 'nonce-…'``（移除 'unsafe-inline'）；
 * style-src 保留 'unsafe-inline'（React style={{…}} inline style 屬性；
 * CSP nonce 不適用 style 屬性）。詳見 middleware.ts 與 docs/WORKPKG-RO.md。
 *
 * WORKPKG-BZ9（2026-12-17）：admin API 拆出——下列 rewrite 仍整包轉給後端，
 * 但 ``middleware.ts`` 先於 rewrites 攔下 ``/v1/admin*``、``/api/admin*``、
 * ``/api/v1/admin*`` 回 404（不轉 back）：console（租戶入口）不再暴露營運 API；
 * admin.hwyuan.uk 不受影響（其 ``/v1/*`` 由 traefik-admin IngressRoute 直接
 * 路由到 backend，不經本 frontend；詳見 docs/WORKPKG-BZ9.md 與
 * hwyuan-gitops/platform/traefik-admin/admin-ingressroute.yaml）。
 */
const backendUrl = (process.env.BACKEND_URL || 'http://backend.hwyuan-portal.svc.cluster.local:8000').replace(/\/+$/, '');

/** @type {import('next').NextConfig} */
const nextConfig = {
  // JG-08：隱藏 X-Powered-By: Next.js
  poweredByHeader: false,
  async rewrites() {
    return [
      { source: '/api', destination: `${backendUrl}/health` },
      { source: '/api/:path*', destination: `${backendUrl}/:path*` },
      { source: '/v1/:path*', destination: `${backendUrl}/v1/:path*` },
      { source: '/health', destination: `${backendUrl}/health` },
      { source: '/healthz', destination: `${backendUrl}/health` },
    ];
  },
  // JG-08：安全標頭（HSTS/XCTO/XFO/Referrer-Policy）；
  // WORKPKG-RO：CSP 移至 middleware.ts（per-request nonce）。
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          {
            key: 'Strict-Transport-Security',
            value: 'max-age=31536000; includeSubDomains',
          },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
        ],
      },
    ];
  },
};

export default nextConfig;
