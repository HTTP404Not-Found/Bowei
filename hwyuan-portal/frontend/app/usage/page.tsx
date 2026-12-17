'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import { Empty, Loading, Notice, PageHead, Section, Stats } from '@/components/ui';
import {
  fetchUsageSummary,
  formatDollars,
  ApiError,
  getAuthToken,
  type ApiUsageSummary,
} from '@/lib/api';

/**
 * 用量：GET /v1/usage/summary（period_start／period_end，UTC）。依應用聚合 CPU、記憶體、儲存、流量與費用。
 * 每個應用的逐期趨勢在應用詳情「用量」分頁（GET /v1/apps/{id}/metrics）。
 */

type Source = 'loading' | 'api' | 'unauthorized' | 'error';

/** 預設窗口選項（本地日期；送出時補 UTC 時分秒）。 */
type Preset = 'this_month' | 'last_month' | 'last_7d' | 'last_30d' | 'custom';

function pad(n: number): string {
  return String(n).padStart(2, '0');
}

function toYmd(d: Date): string {
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
}

/** 預設窗口 → {start, end}（UTC 日期字串 YYYY-MM-DD）。 */
function presetRange(preset: Preset, customStart: string, customEnd: string): { start: string; end: string } | null {
  const now = new Date();
  if (preset === 'this_month') {
    return { start: `${now.getUTCFullYear()}-${pad(now.getUTCMonth() + 1)}-01`, end: toYmd(now) };
  }
  if (preset === 'last_month') {
    const first = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1));
    const last = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 0));
    return { start: toYmd(first), end: toYmd(last) };
  }
  if (preset === 'last_7d') {
    return { start: toYmd(new Date(now.getTime() - 6 * 86400_000)), end: toYmd(now) };
  }
  if (preset === 'last_30d') {
    return { start: toYmd(new Date(now.getTime() - 29 * 86400_000)), end: toYmd(now) };
  }
  // custom：日期輸入框给 YYYY-MM-DD；起＞訖由後端 400 把關，前端也先擋
  if (!customStart || !customEnd) return null;
  if (customStart > customEnd) return null;
  return { start: customStart, end: customEnd };
}

const PRESET_LABELS: Record<Preset, string> = {
  this_month: '本月',
  last_month: '上月',
  last_7d: '最近 7 天',
  last_30d: '最近 30 天',
  custom: '自訂',
};

export default function UsagePage() {
  const [preset, setPreset] = useState<Preset>('this_month');
  const [customStart, setCustomStart] = useState('');
  const [customEnd, setCustomEnd] = useState('');

  const [source, setSource] = useState<Source>('loading');
  const [usage, setUsage] = useState<ApiUsageSummary | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const range = presetRange(preset, customStart, customEnd);
  const rangeInvalid = preset === 'custom' && (customStart || customEnd) && range === null;

  useEffect(() => {
    // 自訂窗口：輸入-complete 前不送請求（避免 400 洗版）
    if (preset === 'custom' && (!customStart || !customEnd || customStart > customEnd)) return;
    let cancelled = false;
    // WORKPKG-BE1：未登入（無 token）→ 直接顯示登入提示，不出請求
    if (!getAuthToken()) {
      setSource('unauthorized');
      return;
    }
    (async () => {
      setSource('loading');
      setApiError(null);
      try {
        const r = presetRange(preset, customStart, customEnd);
        const u = await fetchUsageSummary(
          r ? { periodStart: `${r.start}T00:00:00Z`, periodEnd: `${r.end}T23:59:59Z` } : {},
        );
        if (cancelled) return;
        setUsage(u);
        setSource('api');
      } catch (e) {
        if (cancelled) return;
        setUsage(null);
        setApiError(e instanceof Error ? e.message : '無法載入用量。');
        setSource(e instanceof ApiError && e.status === 401 ? 'unauthorized' : 'error');
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preset, customStart, customEnd, reloadKey]);

  const hasData = source === 'api' && usage !== null;
  const isEmpty = hasData && usage!.apps.length === 0 && usage!.totals.cost_cents === 0;

  const maxCost = hasData ? Math.max(1, ...usage!.apps.map((a) => a.cost_cents)) : 1;

  return (
    <AppShell>
      <PageHead
        title="用量儀表板"
        lead="選一段期間，看每個應用用了多少資源、花了多少錢。"
        actions={
          <Link href="/billing" className="btn btn--quiet">
            帳單
          </Link>
        }
      />

      <div className="row row--between">
        <div className="chips" role="group" aria-label="期間">
          {(Object.keys(PRESET_LABELS) as Preset[]).map((p) => (
            <button key={p} type="button" className="chip" aria-pressed={preset === p} onClick={() => setPreset(p)}>
              {PRESET_LABELS[p]}
            </button>
          ))}
        </div>
        {preset === 'custom' ? (
          <div className="row row--tight">
            <input type="date" value={customStart} max={customEnd || undefined} onChange={(e) => setCustomStart(e.target.value)} aria-label="開始日期" />
            <span className="muted">至</span>
            <input type="date" value={customEnd} min={customStart || undefined} onChange={(e) => setCustomEnd(e.target.value)} aria-label="結束日期" />
          </div>
        ) : (
          range && <span className="caption muted num">{range.start} 至 {range.end}（UTC）</span>
        )}
      </div>
      {rangeInvalid && <Notice tone="err">開始日期不能晚於結束日期。</Notice>}

      <div className="mt">
        {source === 'unauthorized' && (
          <Empty title="登入後查看用量" action={<Link href="/login" className="btn">登入</Link>} />
        )}
        {source === 'error' && (
          <Notice tone="err" action={<button type="button" className="btn btn--quiet btn--small" onClick={() => setReloadKey((k) => k + 1)}>重試</button>}>
            {apiError}
          </Notice>
        )}
        {source === 'loading' && <Loading />}
      </div>

      {hasData && (
        <>
          <Stats
            items={[
              { label: '期間費用', value: formatDollars(usage!.totals.cost_cents) },
              { label: 'CPU', value: usage!.totals.cpu_core_hours.toFixed(1), note: '核心小時' },
              { label: '記憶體', value: usage!.totals.memory_gb_hours.toFixed(1), note: 'GB 小時' },
              { label: '儲存', value: usage!.totals.storage_gb_hours.toFixed(1), note: 'GB 小時' },
              { label: '流量', value: usage!.totals.network_gb.toFixed(1), note: 'GB' },
            ]}
          />
          {(usage!.estimated_total_cents || usage!.plan_code) && (
            <p className="caption muted mt">
              {usage!.plan_code && <>方案 {usage!.plan_code}</>}
              {usage!.plan_base_price_cents ? `（月費 ${formatDollars(usage!.plan_base_price_cents)}）` : ''}
              {usage!.estimated_total_cents ? (
                <>
                  {usage!.plan_code && <span className="sep" />}
                  預估本月總額 {formatDollars(usage!.estimated_total_cents)}
                </>
              ) : null}
            </p>
          )}

          <Section title="各應用用量">
            {isEmpty ? (
              <Empty title="這段期間沒有用量">換一段期間，或部署應用後再回來看。</Empty>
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
                      <th>占比</th>
                    </tr>
                  </thead>
                  <tbody>
                    {usage!.apps.map((a) => (
                      <tr key={a.app_id}>
                        <td>
                          <Link href={`/apps/${a.app_id}`} className="table__main">
                            {a.app_name || a.app_id}
                          </Link>
                        </td>
                        <td className="num">{a.cpu_core_hours.toFixed(1)}</td>
                        <td className="num">{a.memory_gb_hours.toFixed(1)}</td>
                        <td className="num">{a.storage_gb_hours.toFixed(1)}</td>
                        <td className="num">{a.network_gb.toFixed(1)}</td>
                        <td className="num">{formatDollars(a.cost_cents)}</td>
                        <td className="bar-cell">
                          <span className="bar" style={{ width: `${Math.round((a.cost_cents / maxCost) * 100)}%` }} />
                        </td>
                      </tr>
                    ))}
                    <tr className="strong">
                      <td>合計</td>
                      <td className="num">{usage!.totals.cpu_core_hours.toFixed(1)}</td>
                      <td className="num">{usage!.totals.memory_gb_hours.toFixed(1)}</td>
                      <td className="num">{usage!.totals.storage_gb_hours.toFixed(1)}</td>
                      <td className="num">{usage!.totals.network_gb.toFixed(1)}</td>
                      <td className="num">{formatDollars(usage!.totals.cost_cents)}</td>
                      <td />
                    </tr>
                  </tbody>
                </table>
              </div>
            )}
            {!isEmpty && usage!.apps.length === 0 && (
              <p className="caption muted mt">
                這段期間的 {formatDollars(usage!.totals.cost_cents)} 不屬於目前的任何應用，可能來自已刪除的應用或方案月費。
              </p>
            )}
            <p className="caption muted mt">每個應用的逐期趨勢，請到應用詳情的「用量」分頁查看。</p>
          </Section>
        </>
      )}
    </AppShell>
  );
}
