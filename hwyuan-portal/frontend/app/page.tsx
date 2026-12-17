'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import TemplateCard from '@/components/TemplateCard';
import type { AppTemplate } from '@/lib/types';
import {
  searchCatalog,
  fetchCatalogTemplates,
  // WORKPKG-BK5：dead 函式接回 UI（詳情 modal 取權威單筆範本）
  fetchCatalogTemplate,
  fetchRegistries,
  resolveImageRef,
  ApiError,
  type ApiRegistry,
  type CatalogHit,
  type CatalogTemplate,
  type ImageResolveOut,
} from '@/lib/api';

/**
 * 商店頁（任務 1.41；WORKPKG-RB2 重設計＋修 401）：
 * - 精選範本：GET /v1/catalog/templates（分類篩選走後端 category 參數；
 *   失敗顯示錯誤／未登入提示，不再 fallback mock）
 * - Docker Hub 搜尋：GET /v1/catalog/search?q=
 * - 貼映像位址＋解析：以映像倉庫名走 catalog/search 解析，並導向部署精靈
 * - 私有憑證下拉：GET /v1/registries（真實租戶 registry 清單；未登入或失敗時僅顯示「無」）
 * - 映像詳情（WORKPKG-MV）：範本卡「詳情」開啟詳情 modal
 *   （catalog 原始欄位：映像／持久性／環境變數／卷）
 */

const CATEGORIES: { label: string; value: string }[] = [
  { label: '全部', value: '' },
  { label: '網站', value: 'web' },
  { label: '資料庫', value: 'database' },
  { label: '快取／佇列', value: 'queue' },
  { label: 'CI/CD', value: 'devops' },
  { label: '工具', value: 'tool' },
];

/** 從 catalog 搜尋_hit_ 取仓库名：Docker Hub 搜尋回傳的 `name` 常為空字串
 *  （實際倉庫在 `repo`），`??` 不會 fallback 空字串，故以 `||` 取第一个非空值。 */
function repoOf(h: CatalogHit): string {
  return String(h.repo || h.name || '').trim();
}

/** 星號數：後端 catalog 回傳 `star_count`（前端型別另見 `stars`），二者取一。 */
function starsOf(h: CatalogHit): number | undefined {
  if (typeof h.stars === 'number') return h.stars;
  const sc = h.star_count;
  return typeof sc === 'number' ? sc : undefined;
}

/** 後端範本 → 前端 TemplateCard 檢視模型。 */
function toViewTemplate(t: CatalogTemplate): AppTemplate {
  // WORKPKG-BQ1: 優先顯示 image config 真 ports（resolved_ports，後端動態解析）；
  // 解析失敗 → 用範本建議埠並明確標示「未校驗」，不裝作權威資料、不預設 80。
  const resolved = t.ports_source === 'image_config' && (t.resolved_ports?.length ?? 0) > 0;
  const portList = resolved ? t.resolved_ports ?? [] : t.ports ?? [];
  const portLabel = portList.length
    ? portList.map((p) => `${p.protocol ?? 'tcp'} ${p.port}`).join('、')
      + (resolved ? '' : '（範本建議，未经映像解析校验）')
    : t.ports_source === 'template_fallback'
      ? '—（映像解析失敗）'
      : '—';
  return {
    id: t.id,
    name: t.name ?? t.id,
    official: t.persistent === false,
    description: t.description ?? '',
    archs: ['amd64', 'arm64'], // templates.yaml 未標架構，預設雙架構
    portLabel,
    suggestedPlan: t.plan ?? '—',
    category: t.category ?? '',
  };
}

type Source = 'loading' | 'api' | 'unauthorized' | 'error';

export default function StorePage() {
  const [source, setSource] = useState<Source>('loading');
  const [templates, setTemplates] = useState<AppTemplate[]>([]);
  // 映像詳情 modal（WORKPKG-MV）：selected 範本＋catalog 原始欄位
  const [detail, setDetail] = useState<AppTemplate | null>(null);
  const [rawById, setRawById] = useState<Record<string, CatalogTemplate>>({});
  // WORKPKG-BK5：詳情 modal 開啟時以 GET /v1/catalog/templates/{id} 取權威單筆資料；
  // 404 或失敗時 fallback 回列表快取 rawById。
  const [authoritative, setAuthoritative] = useState<CatalogTemplate | null>(null);
  const [authLoading, setAuthLoading] = useState(false);
  const [category, setCategory] = useState('');
  const [apiError, setApiError] = useState<string | null>(null);

  // 私有憑證（GET /v1/registries）；未登入或失敗時保持空清單，下拉僅顯示「無」
  const [registries, setRegistries] = useState<ApiRegistry[]>([]);
  const [selectedRegistry, setSelectedRegistry] = useState('');

  const [searchQ, setSearchQ] = useState('');
  const [searching, setSearching] = useState(false);
  const [hits, setHits] = useState<CatalogHit[] | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);

  const [imageInput, setImageInput] = useState('');
  // WORKPKG-BF1：解析結果改為結構化（image/tag/digest/size/architectures）
  const [resolved, setResolved] = useState<ImageResolveOut | null>(null);
  const [resolving, setResolving] = useState(false);
  const [resolveError, setResolveError] = useState<string | null>(null);

  // 範本載入：分類篩選走後端 category 參數；401 顯示登入提示，其他錯誤顯示訊息
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const out = await fetchCatalogTemplates(category ? { category } : {});
        if (cancelled) return;
        setTemplates(out.templates.map(toViewTemplate));
        setRawById(Object.fromEntries(out.templates.map((t) => [t.id, t])));
        setSource('api');
        setApiError(null);
      } catch (e) {
        if (cancelled) return;
        setApiError(e instanceof ApiError ? e.message : '未知錯誤');
        setTemplates([]);
        setSource(e instanceof ApiError && e.status === 401 ? 'unauthorized' : 'error');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [category]);

  // 私有憑證清單：best-effort，失敗不影響商店頁其他功能
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await fetchRegistries();
        if (!cancelled) setRegistries(list);
      } catch {
        if (!cancelled) setRegistries([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  async function runSearch() {
    const q = searchQ.trim();
    if (!q) return;
    setSearching(true);
    setSearchError(null);
    try {
      const out = await searchCatalog(q, 8);
      setHits(out.results);
    } catch (e) {
      setHits(null);
      setSearchError(e instanceof ApiError ? e.message : '搜尋失敗');
    } finally {
      setSearching(false);
    }
  }

  /** WORKPKG-BF1：解析映像位址——走自有 route handler `/api/image-resolve`
   *  （伺服端代理 Docker Hub tags API／ghcr.io manifest API；瀏覽器直連會被 CORS 擋）。
   *  支援：Docker Hub URL（https://hub.docker.com/r/ollama/ollama）、owner/repo:tag、
   *  @sha256 digest、ghcr.io/owner/app:tag；失敗顯示原因。 */
  async function resolveImage(raw?: string) {
    const value = (raw ?? imageInput).trim();
    if (!value) return;
    setResolving(true);
    setResolveError(null);
    setResolved(null);
    try {
      const out = await resolveImageRef(value);
      setResolved(out);
    } catch (e) {
      setResolveError(e instanceof ApiError ? e.message : '解析失敗');
    } finally {
      setResolving(false);
    }
  }

  // 貼上即解析：輸入停止 600ms 後自動解析（不需按「解析」）
  const resolveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  function onImageInputChange(value: string) {
    setImageInput(value);
    if (resolveTimer.current) clearTimeout(resolveTimer.current);
    const trimmed = value.trim();
    if (!trimmed) {
      setResolved(null);
      setResolveError(null);
      return;
    }
    resolveTimer.current = setTimeout(() => void resolveImage(trimmed), 600);
  }

  // 詳情 modal 的 catalog 原始欄位（WORKPKG-MV）；WORKPKG-BK5：優先權威單筆（GET /v1/catalog/templates/{id}）
  const rawDetail = authoritative ?? (detail ? rawById[detail.id] : undefined);

  // WORKPKG-BK5：modal 開啟時抓單筆權威範本；關閉或切換範本時清空
  useEffect(() => {
    if (!detail) {
      setAuthoritative(null);
      return;
    }
    let cancelled = false;
    (async () => {
      setAuthLoading(true);
      try {
        const t = await fetchCatalogTemplate(detail.id);
        if (!cancelled) setAuthoritative(t);
      } catch {
        // 404／網路錯誤：保持 null，UI fallback 回列表快取 rawById
        if (!cancelled) setAuthoritative(null);
      } finally {
        if (!cancelled) setAuthLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [detail]);

  return (
    <AppShell>
      <div className="pagehead">
        <h1>商店</h1>
        <p className="pagehead__lead">
          精選範本與 Docker Hub 映像；貼上位址即可解析並部署。來源：GET /v1/catalog/templates。
        </p>
      </div>

      {source === 'unauthorized' && (
        <p className="notice">
          尚未登入或登入已過期（{apiError}）。<Link href="/login">前往登入</Link>
          後範本清單即為即時資料。搜尋與解析仍可使用。
        </p>
      )}
      {source === 'error' && (
        <p className="notice notice--err">後端 API 無法使用（{apiError}）。範本清單暫空，稍後重新整理。</p>
      )}
      {source === 'loading' && <p style={{ color: 'var(--muted)' }}>載入範本中…</p>}

      <section style={{ marginBottom: 28 }}>
        <p style={{ marginBottom: 8 }}>搜尋 Docker Hub：</p>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <input
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && runSearch()}
            placeholder="例如 nginx、postgres、wordpress ..."
            style={{ flex: 1, minWidth: 240, maxWidth: 480 }}
          />
          <button className="btn btn--small" onClick={runSearch} disabled={searching}>
            {searching ? '搜尋中…' : '搜尋'}
          </button>
        </div>
        {searchError && <p className="notice notice--err">{searchError}</p>}
        {hits && (
          <div style={{ marginTop: 12, background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12 }}>
            {hits.length === 0 && <p style={{ color: 'var(--muted)' }}>查無結果</p>}
            {hits.map((h, i) => (
              <div key={i} style={{ display: 'flex', gap: 12, alignItems: 'baseline', padding: '6px 0', borderBottom: i < hits.length - 1 ? '1px solid var(--mist)' : 'none' }}>
                <strong style={{ minWidth: 220 }} className="mono">{repoOf(h) || '—'}</strong>
                <span style={{ color: 'var(--muted)', fontSize: 'var(--step-caption)', flex: 1 }}>{String(h.description ?? '')}</span>
                {starsOf(h) !== undefined && <span style={{ color: 'var(--muted)', fontSize: 'var(--step-caption)' }}>★ {starsOf(h)}</span>}
                <Link href={`/deploy?image=${encodeURIComponent(repoOf(h))}`} style={{ fontSize: 'var(--step-caption)' }}>部署</Link>
              </div>
            ))}
            <p style={{ color: 'var(--muted)', fontSize: 'var(--step-caption)' }}>來源：GET /v1/catalog/search（Docker Hub）</p>
          </div>
        )}
      </section>

      <section style={{ marginBottom: 28 }}>
        <p style={{ marginBottom: 8 }}>或貼上映像位址：</p>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <input
            value={imageInput}
            onChange={(e) => onImageInputChange(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && resolveImage()}
            placeholder="貼上即解析：https://hub.docker.com/r/ollama/ollama、ollama/ollama:latest、ghcr.io/owner/app:tag"
            style={{ flex: 1, minWidth: 240, maxWidth: 480 }}
          />
          <select
            value={selectedRegistry}
            onChange={(e) => setSelectedRegistry(e.target.value)}
            title={registries.length > 0 ? '來源：GET /v1/registries' : '尚未登入或後端無私有憑證'}
          >
            <option value="">私有憑證：無</option>
            {registries.map((r) => (
              <option key={r.id} value={r.id}>
                私有憑證：{r.name}（{r.registry_host}）
              </option>
            ))}
          </select>
          <button className="btn btn--small" onClick={() => resolveImage()} disabled={resolving}>
            {resolving ? '解析中…' : '解析'}
          </button>
        </div>
        {resolving && !resolved && <p style={{ color: 'var(--muted)', marginTop: 8 }}>解析中…</p>}
        {resolved && (
          <div style={{ marginTop: 12, background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12 }}>
            <p className="notice notice--ok" style={{ margin: '0 0 8px' }}>
              ✓ 解析成功：<span className="mono">{resolved.registry}/{resolved.repo}:{resolved.tag}</span>
            </p>
            <dl style={{ display: 'grid', gridTemplateColumns: '96px 1fr', rowGap: 4, fontSize: 'var(--step-caption)', margin: 0 }}>
              <dt style={{ color: 'var(--muted)' }}>image</dt>
              <dd><code>{resolved.registry === 'docker.io' ? resolved.repo : `${resolved.registry}/${resolved.repo}`}</code></dd>
              <dt style={{ color: 'var(--muted)' }}>tag</dt>
              <dd><code>{resolved.tag}</code></dd>
              <dt style={{ color: 'var(--muted)' }}>digest</dt>
              <dd>{resolved.digest ? <code>{resolved.digest}</code> : '—（此 registry 未提供）'}</dd>
              <dt style={{ color: 'var(--muted)' }}>大小</dt>
              <dd>{resolved.size_bytes != null ? `${(resolved.size_bytes / 1024 / 1024).toFixed(1)} MB（compressed）` : '—'}</dd>
              {resolved.last_pushed && (
                <>
                  <dt style={{ color: 'var(--muted)' }}>推送時間</dt>
                  <dd>{resolved.last_pushed.replace('T', ' ').slice(0, 19)} UTC</dd>
                </>
              )}
              {resolved.architectures && resolved.architectures.length > 0 && (
                <>
                  <dt style={{ color: 'var(--muted)' }}>架构</dt>
                  <dd>{resolved.architectures.map((a) => a.architecture).join('、')}</dd>
                </>
              )}
            </dl>
            <p style={{ color: 'var(--muted)', fontSize: 'var(--step-caption)', margin: '8px 0 0' }}>
              來源：{resolved.source}
            </p>
          </div>
        )}
        {resolveError && <p className="notice notice--err">解析失敗：{resolveError}</p>}
        {imageInput.trim() && (
          <p style={{ marginTop: 8 }}>
            <Link
              href={`/deploy?image=${encodeURIComponent(imageInput.trim())}${selectedRegistry ? `&registry=${encodeURIComponent(selectedRegistry)}` : ''}`}
            >
              以「{imageInput.trim()}」開始部署 →
            </Link>
          </p>
        )}
        <p style={{ color: 'var(--muted)', fontSize: 'var(--step-caption)', marginTop: 8 }}>
          支援任何 registry；選了私有憑證時走 image-importer（憑證清單來源：GET /v1/registries，明文 credential 由呼叫端轉送 Secrets Manager，API 永不回傳）。
        </p>
      </section>

      <section style={{ marginBottom: 16 }}>
        <span style={{ marginRight: 12, color: 'var(--muted)', fontSize: 'var(--step-caption)' }}>分類：</span>
        {CATEGORIES.map((c) => (
          <button
            key={c.value}
            className="btn btn--small btn--quiet"
            aria-current={category === c.value ? 'true' : undefined}
            onClick={() => setCategory(c.value)}
            style={{ marginRight: 8, fontWeight: category === c.value ? 700 : 400, color: category === c.value ? 'var(--ink)' : 'var(--muted)' }}
          >
            {c.label}
          </button>
        ))}
      </section>

      <section>
        <h2>精選範本</h2>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
            gap: 16,
            marginTop: 12,
          }}
        >
          {templates.map((t) => (
            <TemplateCard key={t.id} template={t} onDetails={() => setDetail(t)} />
          ))}
        </div>
        {source === 'api' && templates.length === 0 && (
          <div className="empty" style={{ marginTop: 12 }}>
            <h3>此分類目前沒有範本</h3>
            <p>可直接在上方貼映像位址部署，或至「檢舉濫用」頁反映缺少的範本。</p>
          </div>
        )}
      </section>

      {/* 映像詳情 modal（WORKPKG-MV） */}
      {detail && (
        <div
          style={{ position: 'fixed', inset: 0, background: 'rgba(21,33,44,.45)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 50 }}
          onClick={() => setDetail(null)}
        >
          <div
            style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 24, maxWidth: 520, width: '92%', maxHeight: '84vh', overflowY: 'auto' }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
              <h2 style={{ margin: 0 }}>
                映像詳情：{detail.name}
                {detail.official && (
                  <span style={{ fontSize: 'var(--step-caption)', color: 'var(--muted)', marginLeft: 8 }}>[官方]</span>
                )}
              </h2>
              <button onClick={() => setDetail(null)} style={{ border: 'none', background: 'none', fontSize: 18, cursor: 'pointer' }} aria-label="關閉">✕</button>
            </div>
            <dl style={{ display: 'grid', gridTemplateColumns: '96px 1fr', rowGap: 6, fontSize: 'var(--step-caption)', marginTop: 12 }}>
              <dt style={{ color: 'var(--muted)' }}>範本 ID</dt><dd><code>{detail.id}</code></dd>
              <dt style={{ color: 'var(--muted)' }}>映像</dt><dd><code>{rawDetail?.image ?? `docker.io/library/${detail.id}:latest`}</code></dd>
              <dt style={{ color: 'var(--muted)' }}>說明</dt><dd>{detail.description || '—'}</dd>
              <dt style={{ color: 'var(--muted)' }}>分類</dt><dd>{detail.category || '—'}</dd>
              <dt style={{ color: 'var(--muted)' }}>建議方案</dt><dd>{detail.suggestedPlan}</dd>
              <dt style={{ color: 'var(--muted)' }}>架構</dt><dd>{detail.archs.join(', ')}</dd>
              <dt style={{ color: 'var(--muted)' }}>連接埠</dt><dd>{detail.portLabel}</dd>
              {rawDetail?.ports_error && (
                <>
                  <dt style={{ color: 'var(--muted)' }}>埠解析</dt>
                  <dd style={{ color: 'var(--ink)' }}>⚠ {rawDetail.ports_error}</dd>
                </>
              )}
              {rawDetail?.persistent !== undefined && (
                <>
                  <dt style={{ color: 'var(--muted)' }}>持久性</dt>
                  <dd>{rawDetail.persistent ? '需持久卷' : '臨時（不持久）'}</dd>
                </>
              )}
              {rawDetail?.env && rawDetail.env.length > 0 && (
                <>
                  <dt style={{ color: 'var(--muted)' }}>環境變數</dt><dd>{rawDetail.env.map((e) => e.key).join('、')}</dd>
                </>
              )}
              {rawDetail?.volume?.path && (
                <>
                  <dt style={{ color: 'var(--muted)' }}>卷</dt><dd><code>{rawDetail.volume.path}</code></dd>
                </>
              )}
              <dt style={{ color: 'var(--muted)' }}>Digest</dt><dd>部署時以 digest 鎖定（image-inspector 解析見部署精靈步驟 1）</dd>
            </dl>
            <p style={{ marginTop: 16, display: 'flex', gap: 12, alignItems: 'center' }}>
              <Link href={`/deploy?image=${encodeURIComponent(detail.id)}&step=2`} className="btn btn--small">以此範本部署 →</Link>
              <button className="btn btn--small btn--quiet" onClick={() => setDetail(null)}>關閉</button>
            </p>
            <p style={{ color: 'var(--muted)', fontSize: 'var(--step-caption)', marginTop: 8 }}>
              （來源：{authLoading ? 'GET /v1/catalog/templates/{id} 載入中…' : authoritative ? 'GET /v1/catalog/templates/{id}（權威單筆）' : 'GET /v1/catalog/templates（列表快取）'}）
            </p>
          </div>
        </div>
      )}
    </AppShell>
  );
}
