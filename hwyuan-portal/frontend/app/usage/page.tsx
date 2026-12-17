'use client';

import { useEffect, useState } from 'react';
import AppShell from '@/components/AppShell';
import {
  fetchUsageSummary,
  formatDollars,
  ApiError,
  getAuthToken,
  type ApiUsageSummary,
} from '@/lib/api';

/**
 * 用量儀表板（WORKPKG-AA4，2026-12-17；任務 2.5 前端入口網站顯示部分）。
 *
 * 資料來源：GET /v1/usage/summary
 * - 視窗參數：period_start／period_end（backend UA8 暴露，ISO 8601；
 *   格式錯或起＞訖回 400——錯誤 detail 如實顯示）。
 * - 回傳：period_start／period_end（實際統計窗口）、totals（CPU 時／
 *   記憶體 GiB 時／儲存 GiB 時／流量 GB／費用 cents）、apps[]（依應用聚合）、
 *   plan_code／plan_base_price_cents／estimated_total_cents。
 *
 * 誠實原則（無 mock）：
 * - loading／unauthorized（401 → 登入提示）／error（400 等 → detail 如實顯示＋重試）
 *   ／empty（窗口內無用量記錄）／data 五態。
 * - 不帶數字時顯示「—」，不以示意值填充。
 * - 用量曲線：WORKPKG-BK4 已接 GET /v1/apps/{id}/metrics（計費週期聚合序列，見應用詳情「用量曲線」分頁）；
 *   後端仍無即時叢集指標端點，本頁呈現聚合數字（與 /apps/[id] 註記一致）。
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
  custom: '自訂窗口',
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
      setApiError('未偵測到登入 token');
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
        setApiError(e instanceof ApiError ? e.message : '未知錯誤');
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

  return (
    <AppShell>
      <h1>用量儀表板</h1>
      <p style={{ color: 'var(--muted)', fontSize: 13 }}>
        來源：GET /v1/usage/summary（後端聚合 usage_records）。
        用量曲線：GET /v1/apps/&#123;id&#125;/metrics 已接於應用詳情「用量曲線」分頁（WORKPKG-BK4，計費週期聚合、非即時）；
        後端無即時叢集指標端點——即時曲線不在本頁範圍。
        視窗由 period_start／period_end 指定；不指定時後端以當月曆月為預設。
      </p>

      {/* ---------- 窗口選擇 ---------- */}
      <section
        style={{
          background: 'var(--paper)',
          border: '1px solid var(--rule)',
          borderRadius: 'var(--radius)',
          padding: 16,
          marginBottom: 24,
          display: 'flex',
          flexWrap: 'wrap',
          gap: 12,
          alignItems: 'center',
        }}
      >
        <strong style={{ fontSize: 13 }}>統計窗口</strong>
        {(Object.keys(PRESET_LABELS) as Preset[]).map((p) => (
          <label key={p} style={{ fontSize: 13, display: 'flex', alignItems: 'center', gap: 4 }}>
            <input
              type="radio"
              name="preset"
              checked={preset === p}
              onChange={() => setPreset(p)}
            />
            {PRESET_LABELS[p]}
          </label>
        ))}
        {preset === 'custom' && (
          <span style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
            <input
              type="date"
              value={customStart}
              max={customEnd || undefined}
              onChange={(e) => setCustomStart(e.target.value)}
              aria-label="窗口起（UTC）"
            />
            ～
            <input
              type="date"
              value={customEnd}
              min={customStart || undefined}
              onChange={(e) => setCustomEnd(e.target.value)}
              aria-label="窗口訖（UTC）"
            />
          </span>
        )}
        {rangeInvalid && (
          <span style={{ color: 'var(--err, #b00020)', fontSize: 13 }}>
            窗口起不可晚於訖（後端亦會回 400）
          </span>
        )}
        {preset !== 'custom' && range && (
          <span style={{ color: 'var(--muted)', fontSize: 12 }}>
            （{range.start} ～ {range.end}，UTC）
          </span>
        )}
      </section>

      {/* ---------- 狀態列 ---------- */}
      {source === 'unauthorized' && (
        <p className="notice">
          尚未登入或登入已過期（{apiError}）。<a href="/login">前往登入</a>後即顯示即時用量。
        </p>
      )}
      {source === 'error' && (
        <p className="notice notice--err">
          用量查詢失敗：{apiError}（GET /v1/usage/summary）。
          <button style={{ marginLeft: 8 }} onClick={() => setReloadKey((k) => k + 1)}>重試</button>
        </p>
      )}

      {/* ---------- KPI 卡 ---------- */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
          gap: 16,
          marginBottom: 24,
        }}
      >
        {[
          {
            label: '窗口費用',
            value: hasData ? formatDollars(usage!.totals.cost_cents) : '—',
            sub: hasData ? 'totals.cost_cents' : '（需登入：/v1/usage/summary）',
          },
          {
            label: '預估月底',
            value: hasData && usage!.estimated_total_cents ? formatDollars(usage!.estimated_total_cents) : '—',
            sub: hasData ? 'estimated_total_cents（方案基礎費＋用量費推估）' : '—',
          },
          {
            label: '方案',
            value: hasData ? (usage!.plan_code ?? '—') : '—',
            sub: hasData && usage!.plan_base_price_cents
              ? `基礎月費 ${formatDollars(usage!.plan_base_price_cents)}`
              : hasData ? '（無方案或基礎費 0）' : '（需登入）',
          },
          {
            label: '實際統計窗口',
            value: hasData ? `${usage!.period_start?.slice(0, 10)} ～ ${usage!.period_end?.slice(0, 10)}` : '—',
            sub: hasData ? '（後端回傳 period_start／period_end）' : '—',
          },
        ].map((c) => (
          <div
            key={c.label}
            style={{
              background: 'var(--paper)',
              border: '1px solid var(--rule)',
              borderRadius: 'var(--radius)',
              padding: 16,
            }}
          >
            <div style={{ color: 'var(--muted)', fontSize: 13 }}>{c.label}</div>
            <div style={{ fontSize: 22, fontWeight: 700 }}>{c.value}</div>
            <div style={{ color: 'var(--muted)', fontSize: 12 }}>{c.sub}</div>
          </div>
        ))}
      </div>

      {/* ---------- 資源總量 ---------- */}
      <section
        style={{
          background: 'var(--paper)',
          border: '1px solid var(--rule)',
          borderRadius: 'var(--radius)',
          padding: 16,
          marginBottom: 24,
        }}
      >
        <h2 style={{ marginTop: 0 }}>資源總量（窗口內）</h2>
        {source === 'loading' ? (
          <p style={{ color: 'var(--muted)', fontSize: 13 }}>載入中…</p>
        ) : (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))',
              gap: 12,
            }}
          >
            {[
              { label: 'CPU', value: hasData ? `${usage!.totals.cpu_core_hours.toFixed(1)} core-hours` : '—' },
              { label: '記憶體', value: hasData ? `${usage!.totals.memory_gb_hours.toFixed(1)} GB-hours` : '—' },
              { label: '儲存', value: hasData ? `${usage!.totals.storage_gb_hours.toFixed(1)} GB-hours` : '—' },
              { label: '流量', value: hasData ? `${usage!.totals.network_gb.toFixed(1)} GB` : '—' },
            ].map((c) => (
              <div key={c.label} style={{ border: '1px solid var(--mist)', borderRadius: 'var(--radius)', padding: 12 }}>
                <div style={{ color: 'var(--muted)', fontSize: 12 }}>{c.label}</div>
                <div style={{ fontSize: 18, fontWeight: 600 }}>{c.value}</div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* ---------- 依應用費用表 ---------- */}
      <section
        style={{
          background: 'var(--paper)',
          border: '1px solid var(--rule)',
          borderRadius: 'var(--radius)',
          padding: 16,
          marginBottom: 24,
        }}
      >
        <h2 style={{ marginTop: 0 }}>依應用用量</h2>
        {source === 'loading' && <p style={{ color: 'var(--muted)', fontSize: 13 }}>載入中…</p>}
        {(source === 'unauthorized' || source === 'error') && (
          <p style={{ color: 'var(--muted)', fontSize: 13 }}>（查詢失敗或未登入——無資料可顯示）</p>
        )}
        {isEmpty && (
          <p
            style={{
              color: 'var(--muted)',
              fontSize: 13,
              background: 'var(--mist)',
              border: '1px solid var(--rule)',
              borderRadius: 'var(--radius)',
              padding: 10,
            }}
          >
            此窗口內尚無用量記錄（apps[] 為空、totals 全 0）。後端合約：無記錄時仍回 summary（零值），
            本頁如實呈現，不以示意數字填充。
          </p>
        )}
        {hasData && !isEmpty && (
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)' }}>
                <th style={{ padding: 6 }}>應用</th>
                <th style={{ padding: 6 }}>CPU 時</th>
                <th style={{ padding: 6 }}>記憶體 GiB 時</th>
                <th style={{ padding: 6 }}>儲存 GiB 時</th>
                <th style={{ padding: 6 }}>流量 GB</th>
                <th style={{ padding: 6 }}>費用</th>
              </tr>
            </thead>
            <tbody>
              {usage!.apps.map((a) => (
                <tr key={a.app_id} style={{ borderBottom: '1px solid var(--mist)' }}>
                  <td style={{ padding: 6 }}>
                    <a href={`/apps/${a.app_id}`}>{a.app_name || a.app_id}</a>
                  </td>
                  <td style={{ padding: 6 }}>{a.cpu_core_hours.toFixed(1)}</td>
                  <td style={{ padding: 6 }}>{a.memory_gb_hours.toFixed(1)}</td>
                  <td style={{ padding: 6 }}>{a.storage_gb_hours.toFixed(1)}</td>
                  <td style={{ padding: 6 }}>{a.network_gb.toFixed(1)}</td>
                  <td style={{ padding: 6 }}>{formatDollars(a.cost_cents)}</td>
                </tr>
              ))}
              <tr style={{ borderTop: '2px solid var(--rule)', fontWeight: 600 }}>
                <td style={{ padding: 6 }}>總計</td>
                <td style={{ padding: 6 }}>{usage!.totals.cpu_core_hours.toFixed(1)}</td>
                <td style={{ padding: 6 }}>{usage!.totals.memory_gb_hours.toFixed(1)}</td>
                <td style={{ padding: 6 }}>{usage!.totals.storage_gb_hours.toFixed(1)}</td>
                <td style={{ padding: 6 }}>{usage!.totals.network_gb.toFixed(1)}</td>
                <td style={{ padding: 6 }}>{formatDollars(usage!.totals.cost_cents)}</td>
              </tr>
            </tbody>
          </table>
        )}
        <p style={{ color: 'var(--muted)', fontSize: 12 }}>
          （來源：GET /v1/usage/summary；已刪除應用顯示「(已刪除)」——後端聚合時標註）
        </p>
      </section>
    </AppShell>
  );
}