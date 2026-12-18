'use client';

import { Fragment, useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import AppState from '@/components/AppState';
import StackToolbar, { deleteStackService } from '@/components/StackToolbar';
import StackServiceEditor from '@/components/StackServiceEditor';
import TenantSetup from '@/components/TenantSetup';
import { Empty, Loading, Notice, PageHead, Section, Stats, Status, fmtDate } from '@/components/ui';
import {
  fetchApps,
  fetchStacks,
  fetchUsageSummary,
  formatDollars,
  ApiError,
  getAuthToken,
  type ApiApp,
  type ApiStack,
} from '@/lib/api';
import { portsToSpecs } from '@/lib/port-policy';
import { stackServices, stackStatusTone, STACK_STATUS_LABEL } from '@/lib/stacks';

/**
 * 我的應用：GET /v1/apps＋本月費用 GET /v1/usage/summary。
 * 未登入顯示登入提示；後端回 404「租戶尚未建立」時顯示建立租戶表單。
 *
 * WORKPKG-QE4：下方另加「堆疊服務」區（GET /v1/stacks，非 deleted）——
 * compose 堆疊及其服務列在那裡顯示；堆疊 fetch 失敗只影響該區，不影響應用表。
 */

/** 有公開網址且至少一個對外埠，網址才真的連得到；否則導去該應用的設定。 */
function isPubliclyReachable(a: ApiApp): boolean {
  if (!a.subdomain) return false;
  const ports = a.run_options?.ports;
  if (!Array.isArray(ports) || ports.length === 0) return true; // 舊資料沒有埠資訊：維持原行為
  return portsToSpecs(ports, typeof a.run_options?.primary_port === 'number' ? a.run_options.primary_port : null).some((p) => p.expose !== 'only-cluster');
}

export default function AppsPage() {
  const [apps, setApps] = useState<ApiApp[]>([]);
  const [source, setSource] = useState<'loading' | 'api' | 'unauthorized' | 'no-tenant' | 'error'>('loading');
  const [apiError, setApiError] = useState<string | null>(null);
  // 當月費用（GET /v1/usage/summary）：app_id → cost_cents；無資料顯示「—」
  const [monthlyCostCents, setMonthlyCostCents] = useState<Record<string, number>>({});
  const [monthTotalCents, setMonthTotalCents] = useState<number | null>(null);
  // WORKPKG-QE4：堆疊服務（GET /v1/stacks）。stacks=null 且無 error → 載入中；
  // collapsedStacks 收「收合中」的 stack id（預設全部展開，見 toggleStack）。
  const [stacks, setStacks] = useState<ApiStack[] | null>(null);
  const [stacksError, setStacksError] = useState<string | null>(null);
  // 正在就地編輯設定的服務（`${stackId}/${serviceName}`）
  const [editingSvc, setEditingSvc] = useState<string | null>(null);
  const [stacksTick, setStacksTick] = useState(0);
  const [collapsedStacks, setCollapsedStacks] = useState<Set<string>>(new Set());

  /** 收合／展開某個堆疊的服務列（預設展開）。 */
  function toggleStack(id: string) {
    setCollapsedStacks((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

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
    // WORKPKG-QE4：堆疊為加值資訊——平行 fetch，失敗只影響「堆疊服務」區，
    // 不影響應用表（租戶尚未建立時兩邊都會 404，該區不会渲染）。
    fetchStacks()
      .then((list) => {
        if (cancelled) return;
        setStacks(list);
      })
      .catch((e) => {
        if (cancelled) return;
        setStacksError(e instanceof Error ? e.message : '無法載入堆疊清單。');
      });
    return () => {
      cancelled = true;
    };
  }, [stacksTick]);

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
                      {isPubliclyReachable(a) ? (
                        <a href={`https://${a.subdomain}`} target="_blank" rel="noreferrer" className="mono">
                          {a.subdomain}
                        </a>
                      ) : (
                        <Link href={`/apps/${a.id}?tab=scaling`} className="muted" title="這個應用沒有對外服務，點此到它的設定頁調整連接埠">
                          {a.subdomain ? <span className="mono">{a.subdomain}</span> : '不對外'} · 前往設定
                        </Link>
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

      {/* WORKPKG-QE4：堆疊服務（GET /v1/stacks，非 deleted）。服務列似 app 列，
          但**不**連 /apps/{id}（堆疊不在 apps 表，連了會 404）；管理去 /compose。 */}
      {source === 'api' && (
        <Section
          title="堆疊服務"
          hint="Compose 部署的多服務堆疊。服務狀態與堆疊部署狀態一致；編輯、重部署與刪除請到 Compose 頁。"
          actions={
            <Link href="/compose" className="linkbtn">
              到 Compose 管理堆疊
            </Link>
          }
        >
          {stacksError && <Notice tone="err">{stacksError}</Notice>}
          {stacks === null && !stacksError && <p className="muted caption">堆疊載入中…</p>}
          {stacks !== null && stacks.length === 0 && !stacksError && (
            <p className="muted caption">
              還沒有堆疊。到{' '}
              <Link href="/compose" className="linkbtn">
                Compose
              </Link>{' '}
              貼上 compose 檔，建立第一個多服務堆疊。
            </p>
          )}
          {stacks !== null && stacks.length > 0 && (
            <div className="table-scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th>堆疊／服務</th>
                    <th>狀態</th>
                    <th>網址</th>
                    <th className="num">副本</th>
                    <th>每個副本</th>
                    <th className="num">本月費用</th>
                  </tr>
                </thead>
                <tbody>
                  {stacks.map((s) => {
                    const services = stackServices(s.definition);
                    const collapsed = collapsedStacks.has(s.id);
                    const statusLabel = STACK_STATUS_LABEL[s.status] ?? s.status;
                    const statusTone = stackStatusTone(s.status);
                    return (
                      <Fragment key={s.id}>
                        <tr>
                          <td>
                            <span className="table__main">{s.name}</span>{' '}
                            <button
                              type="button"
                              className="linkbtn"
                              aria-expanded={!collapsed}
                              onClick={() => toggleStack(s.id)}
                            >
                              {collapsed ? '展開服務' : '收合服務'}
                            </button>
                            <span className="table__sub">
                              {services.length} 個服務 · 最後更新 {fmtDate(s.updated_at)}
                            </span>
                            <StackToolbar stack={s} onChanged={() => setStacksTick((t) => t + 1)} />
                          </td>
                          <td>
                            <Status tone={statusTone}>{statusLabel}</Status>
                          </td>
                          <td>
                            <span className="muted">—</span>
                          </td>
                          <td className="num">
                            <span className="muted">—</span>
                          </td>
                          <td>
                            <span className="muted">—</span>
                          </td>
                          <td className="num">
                            <span className="muted">—</span>
                          </td>
                        </tr>
                        {!collapsed &&
                          services.map((svc) => (
                            <Fragment key={`${s.id}-${svc.name}`}>
                            <tr className="table__subrow">
                              <td className="table__indent">
                                <span className="table__main">{svc.name}</span>{' '}
                                <button
                                  type="button"
                                  className="linkbtn"
                                  aria-expanded={editingSvc === `${s.id}/${svc.name}`}
                                  onClick={() =>
                                    setEditingSvc(editingSvc === `${s.id}/${svc.name}` ? null : `${s.id}/${svc.name}`)
                                  }
                                >
                                  {editingSvc === `${s.id}/${svc.name}` ? '收起設定' : '設定'}
                                </button>{' '}
                                {services.length > 1 && (
                                  <button
                                    type="button"
                                    className="linkbtn linkbtn--danger"
                                    onClick={async () => {
                                      if (!window.confirm(`確定要從堆疊「${s.name}」刪除服務「${svc.name}」？它會停止並移除。`)) return;
                                      try {
                                        await deleteStackService(s, svc.name);
                                        setStacksTick((t) => t + 1);
                                      } catch (e) {
                                        window.alert(e instanceof Error ? `刪除失敗：${e.message}` : '刪除失敗。');
                                      }
                                    }}
                                  >
                                    刪除
                                  </button>
                                )}
                                <span className="table__sub mono">{svc.image}</span>
                              </td>
                              <td>
                                <Status tone={statusTone}>{statusLabel}</Status>
                              </td>
                              <td>
                                <span className="muted">—</span>
                              </td>
                              <td className="num">{svc.replicas}</td>
                              <td className="nowrap">
                                {svc.cpu_millicores / 1000} vCPU · {svc.memory_mb} MiB
                              </td>
                              <td className="num">
                                <span className="muted">—</span>
                              </td>
                            </tr>
                            {editingSvc === `${s.id}/${svc.name}` && (
                              <tr className="table__subrow">
                                <td colSpan={6} className="table__indent">
                                  <StackServiceEditor
                                    stack={s}
                                    serviceName={svc.name}
                                    onSaved={() => setStacksTick((t) => t + 1)}
                                  />
                                </td>
                              </tr>
                            )}
                            </Fragment>
                          ))}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Section>
      )}
    </AppShell>
  );
}
