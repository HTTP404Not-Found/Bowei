'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import TemplateCard from '@/components/TemplateCard';
import { Dialog, Empty, KV, Loading, Notice, PageHead, Section } from '@/components/ui';
import type { AppTemplate } from '@/lib/types';
import {
  searchCatalog,
  fetchCatalogTemplates,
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
 * 商店：精選範本（GET /v1/catalog/templates，分類走後端 category 參數）、
 * Docker Hub 搜尋（GET /v1/catalog/search）、貼上映像位址解析（/api/image-resolve）、
 * 私有憑證（GET /v1/registries）。範本詳情以 GET /v1/catalog/templates/{id} 取單筆，失敗退回列表快取。
 */

const CATEGORIES: { label: string; value: string }[] = [
  { label: '全部', value: '' },
  { label: '網站', value: 'web' },
  { label: '資料庫', value: 'database' },
  { label: '快取與佇列', value: 'queue' },
  { label: 'CI/CD', value: 'devops' },
  { label: '工具', value: 'tool' },
];

const CATEGORY_LABEL: Record<string, string> = Object.fromEntries(
  CATEGORIES.filter((c) => c.value).map((c) => [c.value, c.label]),
);

/** Docker Hub 搜尋結果的 `name` 常為空字串（倉庫在 `repo`），取第一個非空值。 */
function repoOf(h: CatalogHit): string {
  return String(h.repo || h.name || '').trim();
}

function starsOf(h: CatalogHit): number | undefined {
  if (typeof h.stars === 'number') return h.stars;
  const sc = h.star_count;
  return typeof sc === 'number' ? sc : undefined;
}

function fmtCount(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k`;
  return String(n);
}

/** 後端範本 → 檢視模型。優先用映像實際設定的連接埠；拿不到才用範本建議值。 */
function toViewTemplate(t: CatalogTemplate): AppTemplate {
  const resolved = t.ports_source === 'image_config' && (t.resolved_ports?.length ?? 0) > 0;
  const portList = resolved ? t.resolved_ports ?? [] : t.ports ?? [];
  const shown = portList.slice(0, 3).map((p) => `${p.protocol ?? 'tcp'} ${p.port}`).join('、');
  const portLabel = portList.length
    ? shown + (portList.length > 3 ? ` 等 ${portList.length} 個` : '') + (resolved ? '' : '（建議值）')
    : '';
  return {
    id: t.id,
    image: t.image,
    name: t.name ?? t.id,
    official: t.persistent === false,
    description: t.description ?? '',
    archs: ['amd64', 'arm64'],
    portLabel,
    suggestedPlan: t.plan ?? '—',
    category: t.category ?? '',
  };
}

type Source = 'loading' | 'api' | 'unauthorized' | 'error';
type EntryMode = 'paste' | 'search';

export default function StorePage() {
  const [source, setSource] = useState<Source>('loading');
  const [templates, setTemplates] = useState<AppTemplate[]>([]);
  const [detail, setDetail] = useState<AppTemplate | null>(null);
  const [rawById, setRawById] = useState<Record<string, CatalogTemplate>>({});
  const [authoritative, setAuthoritative] = useState<CatalogTemplate | null>(null);
  const [category, setCategory] = useState('');
  const [filter, setFilter] = useState('');
  const [apiError, setApiError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  const [registries, setRegistries] = useState<ApiRegistry[]>([]);
  const [selectedRegistry, setSelectedRegistry] = useState('');

  const [mode, setMode] = useState<EntryMode>('paste');
  const [searchQ, setSearchQ] = useState('');
  const [searching, setSearching] = useState(false);
  const [hits, setHits] = useState<CatalogHit[] | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);

  const [imageInput, setImageInput] = useState('');
  const [resolved, setResolved] = useState<ImageResolveOut | null>(null);
  const [resolving, setResolving] = useState(false);
  const [resolveError, setResolveError] = useState<string | null>(null);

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
        setApiError(e instanceof Error ? e.message : '無法載入範本。');
        setTemplates([]);
        setSource(e instanceof ApiError && e.status === 401 ? 'unauthorized' : 'error');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [category, reload]);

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

  async function runSearch(e?: React.FormEvent) {
    e?.preventDefault();
    const q = searchQ.trim();
    if (!q) return;
    setSearching(true);
    setSearchError(null);
    try {
      const out = await searchCatalog(q, 8);
      setHits(out.results);
    } catch (err) {
      setHits(null);
      setSearchError(err instanceof Error ? err.message : '搜尋失敗，請稍後再試。');
    } finally {
      setSearching(false);
    }
  }

  async function resolveImage(raw?: string) {
    const value = (raw ?? imageInput).trim();
    if (!value) return;
    setResolving(true);
    setResolveError(null);
    setResolved(null);
    try {
      setResolved(await resolveImageRef(value));
    } catch (err) {
      setResolveError(err instanceof Error ? err.message : '找不到這個映像。');
    } finally {
      setResolving(false);
    }
  }

  // 貼上即解析：停止輸入 600ms 後自動解析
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

  const rawDetail = authoritative ?? (detail ? rawById[detail.id] : undefined);

  useEffect(() => {
    if (!detail) {
      setAuthoritative(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const t = await fetchCatalogTemplate(detail.id);
        if (!cancelled) setAuthoritative(t);
      } catch {
        if (!cancelled) setAuthoritative(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [detail]);

  useEffect(() => {
    if (!detail) return;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setDetail(null);
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [detail]);

  const visible = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return templates;
    return templates.filter((t) => `${t.name} ${t.id} ${t.description}`.toLowerCase().includes(q));
  }, [templates, filter]);

  const deployHref = `/deploy?image=${encodeURIComponent(imageInput.trim())}${
    selectedRegistry ? `&registry=${encodeURIComponent(selectedRegistry)}` : ''
  }`;
  const archList = (resolved?.architectures ?? [])
    .map((a) => a.architecture)
    .filter((a) => a && a !== 'unknown');

  return (
    <AppShell>
      <PageHead title="商店" lead="從精選範本開始，或貼上任何映像位址直接部署。每個應用都會拿到自己的 https 網址。" />

      {source === 'unauthorized' && (
        <Notice action={<Link href="/login" className="btn btn--small">登入</Link>}>
          登入後才能看到精選範本。搜尋 Docker Hub 和解析映像位址不需要登入。
        </Notice>
      )}

      <Section flush>
        <div className="panel">
          <div className="tabs" role="tablist" aria-label="從映像開始">
            <button
              type="button"
              role="tab"
              className="tabs__tab"
              aria-selected={mode === 'paste'}
              onClick={() => setMode('paste')}
            >
              貼上映像位址
            </button>
            <button
              type="button"
              role="tab"
              className="tabs__tab"
              aria-selected={mode === 'search'}
              onClick={() => setMode('search')}
            >
              搜尋 Docker Hub
            </button>
          </div>

          {mode === 'paste' ? (
            <div className="stack">
              <div className="row row--top">
                <div className="field grow">
                  <label htmlFor="image-ref">映像位址</label>
                  <input
                    id="image-ref"
                    value={imageInput}
                    onChange={(e) => onImageInputChange(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && resolveImage()}
                    placeholder="ollama/ollama:latest、ghcr.io/owner/app:tag 或 Docker Hub 網址"
                    spellCheck={false}
                    autoComplete="off"
                  />
                </div>
                <div className="field">
                  <label htmlFor="registry">私有 Registry 憑證</label>
                  <select id="registry" value={selectedRegistry} onChange={(e) => setSelectedRegistry(e.target.value)}>
                    <option value="">不需要（公開映像）</option>
                    {registries.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name}（{r.registry_host}）
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {resolving && <Loading text="正在查詢映像…" />}
              {resolveError && <Notice tone="err">{resolveError}</Notice>}
              {resolved && (
                <div className="split">
                  <KV
                    rows={[
                      [
                        '映像',
                        <span className="mono" key="i">
                          {resolved.registry === 'docker.io' ? resolved.repo : `${resolved.registry}/${resolved.repo}`}:{resolved.tag}
                        </span>,
                      ],
                      [
                        'Digest',
                        resolved.digest ? (
                          <span className="mono" title={resolved.digest} key="d">
                            {resolved.digest.slice(0, 19)}…
                          </span>
                        ) : (
                          <span className="muted">此 registry 未提供</span>
                        ),
                      ],
                      ['架構', archList.length ? archList.join('、') : '—'],
                      [
                        '大小',
                        resolved.size_bytes != null ? `${(resolved.size_bytes / 1024 / 1024).toFixed(1)} MB（壓縮後）` : '—',
                      ],
                      ...(resolved.last_pushed
                        ? ([['最後更新', `${resolved.last_pushed.replace('T', ' ').slice(0, 16)} UTC`]] as [string, string][])
                        : []),
                    ]}
                  />
                  <div className="stack--tight">
                    <p className="caption muted">部署時會用 digest 鎖定版本，之後映像更新不會影響已部署的應用。</p>
                    <Link href={deployHref} className="btn">
                      用這個映像部署
                    </Link>
                  </div>
                </div>
              )}
              {!resolved && !resolving && imageInput.trim() && !resolveError && (
                <Link href={deployHref} className="btn btn--ghost">
                  直接用這個位址部署
                </Link>
              )}
            </div>
          ) : (
            <div className="stack">
              <form className="row row--top" onSubmit={runSearch} role="search">
                <div className="field grow">
                  <label htmlFor="hub-q">關鍵字</label>
                  <input
                    id="hub-q"
                    type="search"
                    value={searchQ}
                    onChange={(e) => setSearchQ(e.target.value)}
                    placeholder="nginx、postgres、wordpress…"
                  />
                </div>
                <div className="field">
                  <span className="field__label" aria-hidden="true">&nbsp;</span>
                  <button className="btn" type="submit" disabled={searching}>
                    {searching ? '搜尋中…' : '搜尋'}
                  </button>
                </div>
              </form>
              {searchError && <Notice tone="err">{searchError}</Notice>}
              {hits && hits.length === 0 && <p className="muted">找不到符合「{searchQ}」的映像。</p>}
              {hits && hits.length > 0 && (
                <div className="table-scroll">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>映像</th>
                        <th>說明</th>
                        <th className="num">星號</th>
                        <th className="actions">
                          <span className="sr-only">操作</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {hits.map((h, i) => {
                        const repo = repoOf(h);
                        const stars = starsOf(h);
                        return (
                          <tr key={`${repo}-${i}`}>
                            <td>
                              <span className="mono strong">{repo || '—'}</span>
                              {h.official && <> <span className="tag">官方</span></>}
                            </td>
                            <td className="muted">{String(h.description ?? '')}</td>
                            <td className="num">{stars !== undefined ? fmtCount(stars) : '—'}</td>
                            <td className="actions">
                              {repo && <Link href={`/deploy?image=${encodeURIComponent(repo)}`}>部署</Link>}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      </Section>

      <Section
        title="精選範本"
        hint="已設定好連接埠、環境變數與儲存空間，選了就能部署。"
        actions={
          <input
            type="search"
            aria-label="篩選範本"
            placeholder="篩選範本名稱"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        }
      >
        <div className="stack">
        <div className="chips" role="group" aria-label="分類">
          {CATEGORIES.map((c) => (
            <button
              key={c.value}
              type="button"
              className="chip"
              aria-pressed={category === c.value}
              onClick={() => setCategory(c.value)}
            >
              {c.label}
            </button>
          ))}
        </div>
          {source === 'loading' && <Loading text="載入範本中…" />}
          {source === 'error' && (
            <Notice tone="err" action={<button type="button" className="btn btn--quiet btn--small" onClick={() => setReload((n) => n + 1)}>重試</button>}>
              {apiError ?? '無法載入範本。'}
            </Notice>
          )}
          {source === 'api' && visible.length > 0 && (
            <div className="catalog">
              {visible.map((t) => (
                <TemplateCard key={t.id} template={t} onDetails={() => setDetail(t)} />
              ))}
            </div>
          )}
          {source === 'api' && visible.length === 0 && (
            <Empty title={filter ? `沒有符合「${filter}」的範本` : '這個分類還沒有範本'}>
              可以在上方貼上映像位址直接部署。
            </Empty>
          )}
        </div>
      </Section>

      {detail && (
        <Dialog title={detail.name} onClose={() => setDetail(null)}>
          <div className="stack">
            {detail.description && <p className="muted">{detail.description}</p>}
            <KV
              rows={[
                ['映像', <span className="mono" key="img">{rawDetail?.image ?? detail.id}</span>],
                ['分類', CATEGORY_LABEL[detail.category] ?? (detail.category || '—')],
                ['建議方案', detail.suggestedPlan],
                ['連接埠', detail.portLabel || '—'],
                ...(rawDetail?.persistent !== undefined
                  ? ([['資料保存', rawDetail.persistent ? '需要持久儲存空間' : '不保存資料（重啟後清空）']] as [string, string][])
                  : []),
                ...(rawDetail?.env && rawDetail.env.length > 0
                  ? ([
                      [
                        '環境變數',
                        <span className="mono" key="env">
                          {rawDetail.env.map((e) => e.key).join('、')}
                        </span>,
                      ],
                    ] as [string, React.ReactNode][])
                  : []),
                ...(rawDetail?.volume?.path
                  ? ([['掛載路徑', <span className="mono" key="vol">{rawDetail.volume.path}</span>]] as [string, React.ReactNode][])
                  : []),
              ]}
            />
            {rawDetail?.ports_error && <Notice tone="warn">無法讀取映像的連接埠設定，顯示的是範本建議值。</Notice>}
            <div className="form-actions">
              <Link href={`/deploy?image=${encodeURIComponent(detail.image ?? detail.id)}&step=2`} className="btn">
                用這個範本部署
              </Link>
            </div>
          </div>
        </Dialog>
      )}
    </AppShell>
  );
}
