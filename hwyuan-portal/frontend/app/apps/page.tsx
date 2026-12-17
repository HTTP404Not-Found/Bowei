'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import AppState from '@/components/AppState';
import TenantSetup from '@/components/TenantSetup';
import { Empty, Loading, PageHead, Stats } from '@/components/ui';
import {
  fetchApps,
  fetchUsageSummary,
  formatDollars,
  ApiError,
  getAuthToken,
  type ApiApp,
} from '@/lib/api';

/**
 * 我的應用：GET /v1/apps＋本月費用 GET /v1/usage/summary。
 * 未登入顯示登入提示；後端回 404「租戶尚未建立」時顯示建立租戶表單。
 */

export default function AppsPage() {
  const [apps, setApps] = useState<ApiApp[]>([]);
  const [source, setSource] = useState<'loading' | 'api' | 'unauthorized' | 'no-tenant' | 'error'>('loading');
  const [apiError, setApiError] = useState<string | null>(null);
  // 當月費用（GET /v1/usage/summary）：app_id → cost_cents；無資料顯示「—」
  const [monthlyCostCents, setMonthlyCostCents] = useState<Record<string, number>>({});
  const [monthTotalCents, setMonthTotalCents] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    // WORKPKG-BE1：未登入（無 token）→ 直接顯示登入提示，不出請求。
    // 後端對無 token 的 /v1/apps 回 401，但預检查避免多一次往返，且確保
    // 「未登入」態不依賴 fetch 成功完成（fetch 卡住时永遠停在載入中的根因之一）。
    if (!getAuthToken()) {
      setApiError(null);
      setSource('unauthorized');
      return;
    }
    (async () => {
      try {
        const list = await fetchApps();
        if (cancelled) return;
        setApps(list);
        setSource('api');
        // 用量聚合為加值資訊：失敗不影響主資料
        fetchUsageSummary()
          .then((s) => {
            if (cancelled) return;
            setMonthlyCostCents(Object.fromEntries(s.apps.map((a) => [a.app_id, a.cost_cents])));
            setMonthTotalCents(s.totals.cost_cents);
          })
          .catch(() => {
            /* 無用量資料時顯示「—」 */
          });
      } catch (e) {
        if (cancelled) return;
        const msg = e instanceof Error ? e.message : '無法載入應用清單。';
        setApiError(msg);
        if (e instanceof ApiError && e.status === 401) {
          setSource('unauthorized');
        } else if (e instanceof ApiError && e.status === 404 && e.detail.includes('租戶尚未建立')) {
          // WORKPKG-RN：租戶尚未建立 → 一鍵建租戶引导（非錯誤狀態）
          setSource('no-tenant');
        } else {
          setSource('error');
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const running = apps.filter((a) => a.status === 'running').length;
  const listedCost = apps.reduce((sum, a) => sum + (monthlyCostCents[a.id] ?? 0), 0);
  const costNote =
    monthTotalCents === null
      ? '尚無用量紀錄'
      : monthTotalCents > listedCost
        ? '含已刪除應用或方案月費'
        : '依實際用量累計';

  return (
    <AppShell>
      <PageHead
        title="我的應用"
        lead="所有部署中的應用、它們的網址與本月費用。"
        actions={
          source === 'api' && apps.length > 0 ? (
            <Link href="/deploy" className="btn">
              部署新應用
            </Link>
          ) : undefined
        }
      />

      {source === 'loading' && <Loading />}

      {source === 'unauthorized' && (
        <Empty
          title="登入後查看你的應用"
          action={
            <Link href="/login" className="btn">
              登入
            </Link>
          }
        >
          {apiError ?? '登入後就能看到應用的即時狀態。'}
        </Empty>
      )}

      {source === 'no-tenant' && <TenantSetup />}

      {source === 'error' && (
        <Empty
          title="無法載入應用清單"
          action={
            <Link href="/apps" className="btn btn--ghost">
              重試
            </Link>
          }
        >
          {apiError}
        </Empty>
      )}

      {source === 'api' && apps.length === 0 && (
        <Empty
          title="還沒有任何應用"
          action={
            <Link href="/" className="btn">
              到商店挑一個
            </Link>
          }
        >
          從商店選一個範本，或貼上映像位址開始部署。部署完成後，每個應用都有自己的 https 網址。
        </Empty>
      )}

      {source === 'api' && apps.length > 0 && (
        <div className="stack">
          <Stats
            items={[
              { label: '應用', value: apps.length },
              { label: '執行中', value: running, note: running < apps.length ? `${apps.length - running} 個未在執行` : '全部正常' },
              { label: '本月費用', value: monthTotalCents === null ? '—' : formatDollars(monthTotalCents), note: costNote },
            ]}
          />
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>應用</th>
                  <th>狀態</th>
                  <th>網址</th>
                  <th className="num">副本</th>
                  <th>每個副本</th>
                  <th className="num">本月費用</th>
                </tr>
              </thead>
              <tbody>
                {apps.map((a) => (
                  <tr key={a.id}>
                    <td>
                      <Link href={`/apps/${a.id}`} className="table__main">
                        {a.name}
                      </Link>
                      <span className="table__sub mono">{a.image}</span>
                    </td>
                    <td>
                      <AppState status={a.status} />
                    </td>
                    <td>
                      {a.subdomain ? (
                        <a href={`https://${a.subdomain}`} target="_blank" rel="noreferrer" className="mono">
                          {a.subdomain}
                        </a>
                      ) : (
                        <span className="muted">不對外</span>
                      )}
                    </td>
                    <td className="num">{a.replicas}</td>
                    <td className="nowrap">
                      {a.cpu_millicores / 1000} vCPU · {a.memory_mb} MiB
                    </td>
                    <td className="num">
                      {monthlyCostCents[a.id] !== undefined ? formatDollars(monthlyCostCents[a.id]) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </AppShell>
  );
}
