'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import StatusBadge from '@/components/StatusBadge';
import TenantSetup from '@/components/TenantSetup';
import {
  fetchApps,
  fetchUsageSummary,
  formatDollars,
  ApiError,
  getAuthToken,
  type ApiApp,
  type BackendAppStatus,
} from '@/lib/api';

/**
 * 我的應用（WORKPKG-RB2 重設計）：全部接真 API（GET /v1/apps＋/v1/usage/summary）。
 * 不再 fallback mock——未登入（401）顯示登入提示、無资料显示空狀態、
 * 其他錯誤顯示錯誤訊息。
 *
 * WORKPKG-RN：後端以 JWT sub 歸屬租戶，DB 無租戶時 GET /v1/apps 回
 * 404「租戶尚未建立」——此狀態改顯示 TenantSetup 一鍵建租戶引导頁
 * （建完自動 reload → 空清單 200 []），不再顯示一般錯誤。
 */

const STATUS_LABEL: Record<BackendAppStatus, string> = {
  creating: '部署中',
  running: '執行中',
  stopped: '已停止',
  error: '失敗',
  deleting: '刪除中',
};

export default function AppsPage() {
  const [apps, setApps] = useState<ApiApp[]>([]);
  const [source, setSource] = useState<'loading' | 'api' | 'unauthorized' | 'no-tenant' | 'error'>('loading');
  const [apiError, setApiError] = useState<string | null>(null);
  // 當月費用（GET /v1/usage/summary）：app_id → cost_cents；無資料顯示「—」
  const [monthlyCostCents, setMonthlyCostCents] = useState<Record<string, number>>({});

  useEffect(() => {
    let cancelled = false;
    // WORKPKG-BE1：未登入（無 token）→ 直接顯示登入提示，不出請求。
    // 後端對無 token 的 /v1/apps 回 401，但預检查避免多一次往返，且確保
    // 「未登入」態不依賴 fetch 成功完成（fetch 卡住时永遠停在載入中的根因之一）。
    if (!getAuthToken()) {
      setApiError('未偵測到登入 token');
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
          })
          .catch(() => {
            /* 無用量資料時顯示「—」 */
          });
      } catch (e) {
        if (cancelled) return;
        const msg = e instanceof ApiError ? e.message : '未知錯誤';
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

  return (
    <AppShell>
      <div className="pagehead">
        <div className="pagehead__row">
          <h1>我的應用</h1>
          <Link href="/deploy" className="btn btn--small">從商店部署</Link>
        </div>
        <p className="pagehead__lead">
          來源：GET /v1/apps；本月費用來自 GET /v1/usage/summary。
        </p>
      </div>

      {source === 'loading' && <p style={{ color: 'var(--muted)' }}>載入中…</p>}

      {source === 'unauthorized' && (
        <div className="empty">
          <h3>尚未登入</h3>
          <p>登入後即可看到你的應用即時狀態。（{apiError}）</p>
          <Link href="/login" className="btn">前往登入</Link>
        </div>
      )}

      {source === 'no-tenant' && <TenantSetup />}

      {source === 'error' && (
        <div className="empty">
          <h3>無法載入應用清單</h3>
          <p>{apiError}</p>
          <Link href="/apps" className="btn btn--ghost">重試</Link>
        </div>
      )}

      {source === 'api' && apps.length === 0 && (
        <div className="empty">
          <h3>還沒有任何應用</h3>
          <p>從商店選一個範本，或貼上映像位址開始部署。</p>
          <Link href="/deploy" className="btn">開始部署</Link>
        </div>
      )}

      {source === 'api' && apps.length > 0 && (
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>名稱</th>
                <th>狀態</th>
                <th>副本</th>
                <th>資源</th>
                <th>本月費用</th>
                <th>網址</th>
              </tr>
            </thead>
            <tbody>
              {apps.map((a) => (
                <tr key={a.id}>
                  <td>
                    <Link href={`/apps/${a.id}`}><strong>{a.name}</strong></Link>
                    <div className="mono" style={{ color: 'var(--muted)', fontSize: 'var(--step-caption)' }}>
                      {a.image}
                    </div>
                  </td>
                  <td>
                    <span className={`status${a.status === 'running' ? ' status--running' : ''}`}>
                      <span
                        className={
                          a.status === 'running' ? 'dot'
                          : a.status === 'error' || a.status === 'stopped' ? 'dot dot--warn'
                          : 'dot dot--off'
                        }
                        aria-hidden="true"
                      />
                      {STATUS_LABEL[a.status] ?? a.status}
                    </span>
                  </td>
                  <td>{a.replicas}</td>
                  <td className="mono">{a.cpu_millicores / 1000} vCPU / {a.memory_mb} MiB</td>
                  <td>
                    {monthlyCostCents[a.id] !== undefined ? formatDollars(monthlyCostCents[a.id]) : '—'}
                  </td>
                  <td className="mono" style={{ fontSize: 'var(--step-caption)' }}>
                    {a.subdomain ?? '—（不對外）'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </AppShell>
  );
}
