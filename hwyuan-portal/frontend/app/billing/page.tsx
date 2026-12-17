'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import { Empty, Notice, PageHead, Section, Stats } from '@/components/ui';
import {
  fetchBalance,
  fetchUsageSummary,
  formatDollars,
  ApiError,
  getAuthToken,
  type ApiBalance,
  type ApiUsageSummary,
} from '@/lib/api';

/**
 * 帳單：餘額與低餘額門檻 GET /v1/billing/balance；本月用量 GET /v1/usage/summary；CSV 由前端組裝。
 * 線上儲值依決策 A14（BZ1，2026-12-17）在 Demo 階段標示「尚未開放」，不呼叫任何儲值端點。
 *
 * 保留自既有實作的事實註記（WORKPKG-BZ1）：
 * - 每日費用圖：後端只有當月匯總（usage_records 只有當月），沒有 daily 明細端點，不畫假圖。
 * - 交易明細：後端沒有帳單明細／交易端點（付款 1.47、金流待選型）；CSV 由當月 usage_records 前端組裝。
 * - 低餘額提醒設定：balance API 僅回讀 low_balance_alert_cents，無 PATCH 端點（門檻唯讀）。
 * - 金流服務商待營運主體決定後另行評估（A14）。
 */

type Source = 'loading' | 'api' | 'unauthorized' | 'error';

export default function BillingPage() {
  const [source, setSource] = useState<Source>('loading');
  const [balance, setBalance] = useState<number | null>(null); // 元（dollars）
  const [lowBalanceAlert, setLowBalanceAlert] = useState<number | null>(null); // 元
  const [usage, setUsage] = useState<ApiUsageSummary | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    // WORKPKG-BE1：未登入（無 token）→ 直接顯示登入提示，不出請求
    if (!getAuthToken()) {
      setSource('unauthorized');
      return;
    }
    (async () => {
      try {
        const b: ApiBalance = await fetchBalance();
        if (cancelled) return;
        setBalance(b.balance_cents / 100);
        setLowBalanceAlert(b.low_balance_alert_cents / 100);
        setSource('api');
      } catch (e) {
        if (cancelled) return;
        setApiError(e instanceof Error ? e.message : '無法載入帳單。');
        // 去 mock：保持 null，畫面顯示「—」＋登入提示
        setBalance(null);
        setLowBalanceAlert(null);
        setSource(e instanceof ApiError && e.status === 401 ? 'unauthorized' : 'error');
      }
    })();
    // 當月用量聚合（獨立於餘額請求：未登入時這裡也會失敗，不影響版面）
    fetchUsageSummary()
      .then((u) => {
        if (!cancelled) setUsage(u);
      })
      .catch(() => {
        /* 保持 null：下方顯示「尚未支援／需登入」 */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const balanceText = balance === null ? (source === 'loading' ? '…' : '—') : formatDollars(Math.round(balance * 100));
  const alertText = lowBalanceAlert === null ? '—' : formatDollars(Math.round(lowBalanceAlert * 100));
  const monthUsedText = usage ? formatDollars(usage.totals.cost_cents) : '—';
  const monthEndText = usage && usage.estimated_total_cents ? formatDollars(usage.estimated_total_cents) : '—';

  // ---------- 匯出 CSV（前端組檔下載；API 模式用真實資料） ----------
  function exportCsv() {
    const rows: string[][] = [
      ['區塊', '應用／項目', 'CPU 時', '記憶體 GiB 時', '儲存 GiB 時', '流量 GB', '本月費用(USD)'],
    ];
    if (usage) {
      for (const a of usage.apps) {
        rows.push([
          '依應用',
          a.app_name,
          a.cpu_core_hours.toFixed(1),
          a.memory_gb_hours.toFixed(1),
          a.storage_gb_hours.toFixed(1),
          a.network_gb.toFixed(1),
          (a.cost_cents / 100).toFixed(2),
        ]);
      }
      rows.push([
        '總計',
        '全部應用',
        usage.totals.cpu_core_hours.toFixed(1),
        usage.totals.memory_gb_hours.toFixed(1),
        usage.totals.storage_gb_hours.toFixed(1),
        usage.totals.network_gb.toFixed(1),
        (usage.totals.cost_cents / 100).toFixed(2),
      ]);
      if (usage.plan_code) rows.push(['方案', usage.plan_code, '', '', '', '', '']);
    } else {
      rows.push(['說明', '目前沒有用量資料', '', '', '', '', '']);
    }
    const csv = rows
      .map((r) => r.map((cell) => `"${cell.replace(/"/g, '""')}"`).join(','))
      .join('\r\n');
    const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'hwyuan-billing.csv';
    a.click();
    URL.revokeObjectURL(url);
  }

  const unassigned = usage && usage.apps.length === 0 && usage.totals.cost_cents > 0;
  const periodText = usage ? `${usage.period_start?.slice(0, 10)} 至 ${usage.period_end?.slice(0, 10)}` : null;

  if (source === 'unauthorized') {
    return (
      <AppShell>
        <PageHead title="帳單" />
        <Empty title="登入後查看餘額與帳單" action={<Link href="/login" className="btn">登入</Link>} />
      </AppShell>
    );
  }

  return (
    <AppShell>
      <PageHead
        title="帳單"
        lead={periodText ? `本期 ${periodText}。費用依實際用量累計，從餘額扣除。` : '費用依實際用量累計，從餘額扣除。'}
        actions={
          <>
            <Link href="/usage" className="btn btn--quiet">
              用量趨勢
            </Link>
            <button type="button" className="btn btn--quiet" onClick={exportCsv} disabled={!usage}>
              匯出 CSV
            </button>
          </>
        }
      />

      {source === 'error' && <Notice tone="err">{apiError}</Notice>}

      <Stats
        items={[
          { label: '餘額', value: balanceText, note: lowBalanceAlert !== null ? `低於 ${alertText} 時寄 Email 提醒` : undefined },
          { label: '本期已用', value: monthUsedText },
          { label: '預估本期總額', value: monthEndText },
          {
            label: '方案',
            value: usage?.plan_code ?? '—',
            note: usage?.plan_code ? (usage.plan_base_price_cents ? `月費 ${formatDollars(usage.plan_base_price_cents)}` : '價格尚未公布') : usage ? '尚未選擇方案' : undefined,
          },
        ]}
      />

      <Section title="各應用費用">
        {!usage ? (
          <p className="caption muted">{source === 'loading' ? '載入中…' : '目前讀不到用量資料。'}</p>
        ) : usage.apps.length === 0 ? (
          <Empty title="本期還沒有應用用量">
            {unassigned
              ? `本期 ${formatDollars(usage.totals.cost_cents)} 的費用不屬於目前的任何應用，可能來自已刪除的應用或方案月費。`
              : '部署應用後，費用會依實際用量出現在這裡。'}
          </Empty>
        ) : (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>應用</th>
                  <th className="num">CPU 核心小時</th>
                  <th className="num">記憶體 GB 小時</th>
                  <th className="num">儲存 GB 小時</th>
                  <th className="num">流量 GB</th>
                  <th className="num">費用</th>
                </tr>
              </thead>
              <tbody>
                {usage.apps.map((a) => (
                  <tr key={a.app_id}>
                    <td>
                      <Link href={`/apps/${a.app_id}`} className="table__main">
                        {a.app_name}
                      </Link>
                    </td>
                    <td className="num">{a.cpu_core_hours.toFixed(1)}</td>
                    <td className="num">{a.memory_gb_hours.toFixed(1)}</td>
                    <td className="num">{a.storage_gb_hours.toFixed(1)}</td>
                    <td className="num">{a.network_gb.toFixed(1)}</td>
                    <td className="num">{formatDollars(a.cost_cents)}</td>
                  </tr>
                ))}
                <tr className="strong">
                  <td>合計</td>
                  <td className="num">{usage.totals.cpu_core_hours.toFixed(1)}</td>
                  <td className="num">{usage.totals.memory_gb_hours.toFixed(1)}</td>
                  <td className="num">{usage.totals.storage_gb_hours.toFixed(1)}</td>
                  <td className="num">{usage.totals.network_gb.toFixed(1)}</td>
                  <td className="num">{formatDollars(usage.totals.cost_cents)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <Section title="儲值">
        <div className="panel">
          <p className="strong">線上儲值尚未開放。</p>
          <p className="caption muted">目前是展示階段，餘額由營運人員設定。需要調整請聯絡營運人員。</p>
        </div>
      </Section>
    </AppShell>
  );
}
