'use client';

import { useEffect, useState } from 'react';
import AppShell from '@/components/AppShell';
import {
  fetchBalance,
  fetchUsageSummary,
  topupBalance,
  formatDollars,
  ApiError,
  getAuthToken,
  type ApiBalance,
  type ApiUsageSummary,
} from '@/lib/api';

/**
 * 帳單與用量頁（任務 1.43b；WORKPKG-RB2 去 mock）。
 *
 * 已接後端：
 * - 餘額／低額警示門檻：GET /v1/billing/balance（未登入或錯誤時顯示「—」，不用示意值）。
 * - 本月已用／預估月底／依應用費用表：GET /v1/usage/summary
 *   （totals.cost_cents、estimated_total_cents、apps[]，任務 2.5）。
 * - 儲值：POST /v1/billing/topup。
 * - 匯出 CSV：前端把「依應用費用表＋總計」組成 CSV 下載（後端無 CSV 端點）。
 *
 * 後端無端點（明確標示「尚未支援」）：
 * - 每日費用圖：usage_records 僅有當月聚合，無逐日明細端點。
 * - 交易紀錄：無帳單明細／交易端點（金流 1.47 待確認服務商）。
 * - 低餘額提醒設定：balance API 僅回讀 low_balance_alert_cents，無 PATCH 端點。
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
      setApiError('未偵測到登入 token');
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
        setApiError(e instanceof ApiError ? e.message : '未知錯誤');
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

  // ---------- 儲值（POST /v1/billing/topup） ----------
  const [topupDollars, setTopupDollars] = useState('50');
  const [topupBusy, setTopupBusy] = useState(false);
  const [topupMsg, setTopupMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function handleTopup() {
    const dollars = Number.parseFloat(topupDollars);
    if (!Number.isFinite(dollars) || dollars <= 0) {
      setTopupMsg({ ok: false, text: '請輸入有效的儲值金額' });
      return;
    }
    setTopupBusy(true);
    setTopupMsg(null);
    try {
      const b = await topupBalance(Math.round(dollars * 100));
      setBalance(b.balance_cents / 100);
      setLowBalanceAlert(b.low_balance_alert_cents / 100);
      setTopupMsg({ ok: true, text: `✓ 已儲值 ${formatDollars(Math.round(dollars * 100))}，目前餘額 ${formatDollars(b.balance_cents)}` });
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : '未知錯誤';
      setTopupMsg({
        ok: false,
        text: e instanceof ApiError && e.status === 401
          ? '儲值失敗：未登入或 token 失效（HTTP 401）。'
          : `儲值失敗：${msg}`,
      });
    } finally {
      setTopupBusy(false);
    }
  }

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
      rows.push(['说明', '後端 usage/summary 不可用（未登入或 API 錯誤）；無資料可匯出', '', '', '', '', '']);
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

  return (
    <AppShell>
      <h1>帳單與用量</h1>
      {source === 'unauthorized' && (
        <p className="notice">
          尚未登入或登入已過期（{apiError}）。<a href="/login">前往登入</a>後即顯示即時餘額與用量。
        </p>
      )}
      {source === 'error' && (
        <p className="notice notice--err">後端 API 無法使用（{apiError}）。稍後重新整理。</p>
      )}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 16, marginBottom: 24 }}>
        {[
          { label: '餘額', value: balanceText, sub: source === 'api' ? '（即時：/v1/billing/balance）' : '（需登入）' },
          { label: '本月已用', value: monthUsedText, sub: usage ? `期間 ${usage.period_start?.slice(0, 10)} ～ ${usage.period_end?.slice(0, 10)}` : '（需登入：/v1/usage/summary）' },
          { label: '預估月底', value: monthEndText, sub: usage ? '（estimated_total_cents）' : '—' },
          { label: '方案', value: usage?.plan_code ?? '—', sub: usage?.plan_base_price_cents ? `基礎月費 ${formatDollars(usage.plan_base_price_cents)}` : '（需登入）' },
        ].map((c) => (
          <div key={c.label} style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
            <div style={{ color: 'var(--muted)', fontSize: 13 }}>{c.label}</div>
            <div style={{ fontSize: 22, fontWeight: 700 }}>{c.value}</div>
            <div style={{ color: 'var(--muted)', fontSize: 12 }}>{c.sub}</div>
          </div>
        ))}
      </div>

      <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 24 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between' }}>
          <h2 style={{ margin: 0 }}>依應用費用（當月）</h2>
          <button onClick={exportCsv}>匯出 CSV</button>
        </div>
        {!usage ? (
          <p style={{ color: 'var(--muted)', fontSize: 13 }}>
            （需登入：GET /v1/usage/summary 提供當月聚合；未登入或 API 錯誤時無資料）
          </p>
        ) : usage.apps.length === 0 ? (
          <p style={{ color: 'var(--muted)', fontSize: 13 }}>當月尚無用量記錄。</p>
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)' }}>
                <th style={{ padding: 6 }}>應用</th>
                <th style={{ padding: 6 }}>CPU 時</th>
                <th style={{ padding: 6 }}>記憶體 GiB 時</th>
                <th style={{ padding: 6 }}>儲存 GiB 時</th>
                <th style={{ padding: 6 }}>流量 GB</th>
                <th style={{ padding: 6 }}>本月</th>
              </tr>
            </thead>
            <tbody>
              {usage.apps.map((a) => (
                <tr key={a.app_id} style={{ borderBottom: '1px solid var(--mist)' }}>
                  <td style={{ padding: 6 }}>{a.app_name}</td>
                  <td style={{ padding: 6 }}>{a.cpu_core_hours.toFixed(1)}</td>
                  <td style={{ padding: 6 }}>{a.memory_gb_hours.toFixed(1)}</td>
                  <td style={{ padding: 6 }}>{a.storage_gb_hours.toFixed(1)}</td>
                  <td style={{ padding: 6 }}>{a.network_gb.toFixed(1)}</td>
                  <td style={{ padding: 6 }}>{formatDollars(a.cost_cents)}</td>
                </tr>
              ))}
              <tr style={{ borderTop: '2px solid var(--rule)', fontWeight: 600 }}>
                <td style={{ padding: 6 }}>總計</td>
                <td style={{ padding: 6 }}>{usage.totals.cpu_core_hours.toFixed(1)}</td>
                <td style={{ padding: 6 }}>{usage.totals.memory_gb_hours.toFixed(1)}</td>
                <td style={{ padding: 6 }}>{usage.totals.storage_gb_hours.toFixed(1)}</td>
                <td style={{ padding: 6 }}>{usage.totals.network_gb.toFixed(1)}</td>
                <td style={{ padding: 6 }}>{formatDollars(usage.totals.cost_cents)}</td>
              </tr>
            </tbody>
          </table>
        )}
        <p style={{ color: 'var(--muted)', fontSize: 12 }}>（來源：GET /v1/usage/summary；CSV 為前端組檔下載）</p>
      </section>

      <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 24 }}>
        <h2>每日費用圖・交易紀錄</h2>
        <p style={{ color: 'var(--ink)', fontSize: 13, background: 'var(--mist)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 10 }}>
          尚未支援：後端無逐日費用明細端點（usage_records 僅當月聚合）與交易紀錄端點
          （金流串接任務 1.47 待確認服務商）。billing-worker 每 5 分鐘預估扣款、每小時 OpenCost
          對帳的明細需待後端提供查詢端點。
        </p>
      </section>

      <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
        <h2>提醒</h2>
        <p>
          餘額低於 {alertText} 時寄 Email　欠費寬限期 [待確認]
          {source === 'api' && <span style={{ color: 'var(--muted)', fontSize: 12 }}>（門檻來自 /v1/billing/balance 的 low_balance_alert_cents）</span>}
        </p>
        <p style={{ color: 'var(--muted)', fontSize: 13 }}>
          低餘額提醒門檻目前為唯讀（後端無 PATCH 端點）；修改需待後端支援。
        </p>
        <hr style={{ border: 'none', borderTop: '1px solid var(--rule)', margin: '12px 0' }} />
        <h3>儲值</h3>
        <p>
          金額（USD）：<input type="number" min="1" step="1" value={topupDollars} onChange={(e) => setTopupDollars(e.target.value)} style={{ width: 90, padding: 6 }} />{' '}
          <button onClick={handleTopup} disabled={topupBusy}>{topupBusy ? '處理中…' : '儲值'}</button>
        </p>
        {topupMsg && (
          <p style={{ fontSize: 13, color: topupMsg.ok ? 'var(--ok)' : 'var(--ink)' }}>{topupMsg.text}</p>
        )}
        <p style={{ color: 'var(--muted)', fontSize: 13 }}>（送出 POST /v1/billing/topup；需要已登入的 id token）</p>
      </section>
    </AppShell>
  );
}
