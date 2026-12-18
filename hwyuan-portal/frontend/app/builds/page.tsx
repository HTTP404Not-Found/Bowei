'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/AppShell';
import { Dialog, Empty, KV, Loading, Notice, PageHead, Section, Status, fmtDate } from '@/components/ui';
import {
  fetchBuilds,
  fetchBuild,
  createBuild,
  cancelBuild,
  ApiError,
  getAuthToken,
  type ApiBuild,
} from '@/lib/api';

/**
 * 映像建置：從公開 GitHub repo 建置映像並推送到平台 registry。
 * 清單 GET /v1/builds；詳情 GET /v1/builds/{id}；建立 POST /v1/builds；取消 POST /v1/builds/{id}:cancel（僅 queued）。
 * 狀態：queued → building → pushing → succeeded｜failed；queued → cancelled。
 * 後端同步派工，建立請求可能超過前端逾時；逾時不代表失敗，重新整理清單即可。進行中任務每 5 秒自動刷新。
 */

type Source = 'loading' | 'api' | 'unauthorized' | 'error';

const ACTIVE_STATUSES = new Set(['queued', 'building', 'pushing']);

const BUILD_STATUS: Record<string, { label: string; tone: 'on' | 'busy' | 'warn' | 'down' | 'off' }> = {
  queued: { label: '排隊中', tone: 'warn' },
  building: { label: '建置中', tone: 'busy' },
  pushing: { label: '推送中', tone: 'busy' },
  succeeded: { label: '完成', tone: 'on' },
  failed: { label: '失敗', tone: 'down' },
  cancelled: { label: '已取消', tone: 'off' },
};

function BuildStatus({ status }: { status: string }) {
  const s = BUILD_STATUS[status] ?? { label: status, tone: 'off' as const };
  return <Status tone={s.tone}>{s.label}</Status>;
}

function repoShort(url: string): string {
  return url.replace(/^https?:\/\/(www\.)?github\.com\//, '').replace(/\.git$/, '');
}

/**
 * 工作包 QD3（2026-12-18）：建置清單「最新在上」——created_at desc，
 * 相同時間以 id desc 當 tie-breaker。後端 GET /v1/builds 已 ORDER BY
 * created_at DESC, id DESC；前端再 defensive sort 一層，即使打到舊版
 * 後端（ascending）顯示次序也正確。
 */
function sortBuildsNewestFirst(list: ApiBuild[]): ApiBuild[] {
  return [...list].sort((a, b) => {
    const t = Date.parse(b.created_at) - Date.parse(a.created_at);
    if (Number.isFinite(t) && t !== 0) return t;
    return b.id.localeCompare(a.id);
  });
}

/**
 * 工作包 CU1：成功建置 →「以此映像部署」入口。
 * 後端 ``image_uri``＝完整 ECR 引用（``<registry>/tenants/<ns>/<image>@<digest>``，
 * digest 已釘選）；舊後端無此欄位時退回 ``image_name``（用戶仍需自貼 URI）。
 */
function deployHref(b: ApiBuild): string | null {
  if (b.status !== 'succeeded') return null;
  const ref = b.image_uri || b.image_name;
  return `/deploy?image=${encodeURIComponent(ref)}`;
}

/**
 * 工作包 CQ1：解析 GitHub subdirectory URL ``/tree/<ref>[/<path>]``。
 * 與後端 ``services/builds.parse_github_repo_url`` 同規則（純字串）；
 * 貼這種 URL 時自動預填「分支或標籤／建置目錄／Dockerfile 路徑」。
 */
const TREE_URL_RE =
  /^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+(?:\.git)?\/tree\/([^/]+)(?:\/((?:[A-Za-z0-9._-]+\/)*[A-Za-z0-9._-]+))?\/?$/;

function parseTreeUrl(url: string): { ref: string; subpath: string | null } | null {
  const m = TREE_URL_RE.exec(url.trim());
  if (!m) return null;
  return { ref: m[1], subpath: m[2] ?? null };
}

export default function BuildsPage() {
  const [source, setSource] = useState<Source>('loading');
  const [builds, setBuilds] = useState<ApiBuild[] | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [repoUrl, setRepoUrl] = useState('');
  const [repoRef, setRepoRef] = useState('main');
  const [context, setContext] = useState('.');
  const [dockerfile, setDockerfile] = useState('');
  const [imageName, setImageName] = useState('app');
  const [urlHint, setUrlHint] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [createMsg, setCreateMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const [detailId, setDetailId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ApiBuild | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [cancelingId, setCancelingId] = useState<string | null>(null);
  const [cancelMsg, setCancelMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  /** CQ1：貼 /tree/<ref>/<path> URL 時自動預填進階設定（使用者仍可改）。 */
  function handleRepoUrlChange(value: string) {
    setRepoUrl(value);
    const parsed = parseTreeUrl(value);
    if (!parsed) {
      setUrlHint(null);
      return;
    }
    setRepoRef(parsed.ref);
    if (parsed.subpath) {
      const segs = parsed.subpath.split('/');
      if (segs[segs.length - 1].toLowerCase() === 'docker') {
        // 末段 docker → Dockerfile 在 <subpath>/Dockerfile、context 為 repo 根
        setContext('.');
        setDockerfile(`${parsed.subpath}/Dockerfile`);
        setUrlHint(`已識別 subdirectory URL（分支 ${parsed.ref}）：預填 Dockerfile＝${parsed.subpath}/Dockerfile、建置目錄＝repo 根；可在「進階設定」修改。`);
      } else {
        setContext(parsed.subpath);
        setDockerfile('');
        setUrlHint(`已識別 subdirectory URL（分支 ${parsed.ref}）：預填建置目錄＝${parsed.subpath}（Dockerfile 預設其根目錄）；可在「進階設定」修改。`);
      }
    } else {
      setUrlHint(`已識別 subdirectory URL：預填分支＝${parsed.ref}；可在「進階設定」修改。`);
    }
  }

  useEffect(() => {
    let cancelled = false;
    if (!getAuthToken()) {
      setSource('unauthorized');
      return;
    }
    (async () => {
      setApiError(null);
      try {
        const list = await fetchBuilds();
        if (cancelled) return;
        setBuilds(sortBuildsNewestFirst(list));
        setSource('api');
      } catch (e) {
        if (cancelled) return;
        setBuilds(null);
        setApiError(e instanceof Error ? e.message : '無法載入建置任務。');
        setSource(e instanceof ApiError && e.status === 401 ? 'unauthorized' : 'error');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const hasActive = (builds ?? []).some((b) => ACTIVE_STATUSES.has(b.status));
  useEffect(() => {
    if (!hasActive) return;
    const t = setInterval(reload, 5000);
    return () => clearInterval(t);
  }, [hasActive, reload]);

  useEffect(() => {
    if (!detailId) {
      setDetail(null);
      setDetailError(null);
      return;
    }
    let cancelled = false;
    (async () => {
      setDetailError(null);
      try {
        const b = await fetchBuild(detailId);
        if (!cancelled) setDetail(b);
      } catch (e) {
        if (cancelled) return;
        setDetail(null);
        setDetailError(e instanceof Error ? e.message : '無法載入詳情。');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [detailId]);

  async function handleCreate(e?: React.FormEvent) {
    e?.preventDefault();
    setCreating(true);
    setCreateMsg(null);
    try {
      const job = await createBuild({
        repo_url: repoUrl.trim(),
        repo_ref: repoRef.trim() || 'main',
        context: context.trim() || '.',
        dockerfile: dockerfile.trim() || null,
        image_name: imageName.trim() || 'app',
      });
      setCreateMsg({ ok: true, text: `已送出建置：${repoShort(job.repo_url)}（${BUILD_STATUS[job.status]?.label ?? job.status}）。` });
      setRepoUrl('');
      reload();
    } catch (err) {
      const text =
        err instanceof ApiError && err.status === 401
          ? '登入已失效，請重新登入。'
          : err instanceof ApiError && err.status === 0
            ? '等待回應逾時。建置可能仍在進行，稍後看下方清單。'
            : err instanceof Error
              ? `建立失敗：${err.message}`
              : '建立失敗。';
      setCreateMsg({ ok: false, text });
      if (err instanceof ApiError && err.status === 0) reload();
    } finally {
      setCreating(false);
    }
  }

  async function handleCancel(jobId: string) {
    setCancelingId(jobId);
    setCancelMsg(null);
    try {
      await cancelBuild(jobId);
      setCancelMsg({ ok: true, text: '已取消建置。' });
      reload();
    } catch (e) {
      setCancelMsg({ ok: false, text: e instanceof Error ? `取消失敗：${e.message}` : '取消失敗。' });
    } finally {
      setCancelingId(null);
    }
  }

  return (
    <AppShell>
      <PageHead title="映像建置" lead="從公開的 GitHub repo 建置映像，完成後可以直接拿去部署。" />

      {source === 'unauthorized' ? (
        <Empty title="登入後使用映像建置" action={<Link href="/login" className="btn">登入</Link>}>
          {apiError ?? undefined}
        </Empty>
      ) : (
        <>
          <Section flush>
            <form className="panel stack" onSubmit={handleCreate}>
              <div className="form-section">
                <h3 className="form-section__title">基本設定</h3>
                <div className="grid-2">
                  <div className="field">
                    <label htmlFor="repo">GitHub repo 網址</label>
                    <input
                      id="repo"
                      type="url"
                      value={repoUrl}
                      onChange={(e) => handleRepoUrlChange(e.target.value)}
                      placeholder="https://github.com/org/repo（或 …/tree/main/子目錄）"
                      spellCheck={false}
                      required
                    />
                    <span className="field__hint">
                      {urlHint ?? '目前只支援公開 repo；可直接貼 repo 或 /tree/<分支>/<路徑> 網址。'}
                    </span>
                  </div>
                  <div className="field">
                    <label htmlFor="image-name">映像名稱</label>
                    <input id="image-name" value={imageName} onChange={(e) => setImageName(e.target.value)} spellCheck={false} />
                    <span className="field__hint">建置完成後會以這個名稱推送到平台 registry。</span>
                  </div>
                </div>
              </div>
              <div className="form-section">
                <h3 className="form-section__title">進階設定</h3>
                <div className="grid-3">
                  <div className="field">
                    <label htmlFor="ref">分支或標籤</label>
                    <input id="ref" value={repoRef} onChange={(e) => setRepoRef(e.target.value)} spellCheck={false} />
                  </div>
                  <div className="field">
                    <label htmlFor="ctx">建置目錄</label>
                    <input id="ctx" value={context} onChange={(e) => setContext(e.target.value)} spellCheck={false} />
                  </div>
                  <div className="field">
                    <label htmlFor="df">Dockerfile 路徑</label>
                    <input id="df" value={dockerfile} onChange={(e) => setDockerfile(e.target.value)} placeholder="Dockerfile" spellCheck={false} />
                  </div>
                </div>
              </div>
              <div className="form-actions">
                <button type="submit" className="btn" disabled={creating || !repoUrl.trim()}>
                  {creating ? '送出中…' : '開始建置'}
                </button>
                {creating && <span className="caption muted">建置可能需要幾分鐘。</span>}
              </div>
              {createMsg && <Notice tone={createMsg.ok ? 'ok' : 'err'}>{createMsg.text}</Notice>}
            </form>
          </Section>

          <Section
            title="建置紀錄"
            actions={
              <>
                {hasActive && <span className="caption muted">有建置進行中，自動更新</span>}
                <button type="button" className="btn btn--quiet btn--small" onClick={reload}>
                  重新整理
                </button>
              </>
            }
          >
            {source === 'loading' && <Loading />}
            {source === 'error' && (
              <Notice tone="err" action={<button type="button" className="btn btn--quiet btn--small" onClick={reload}>重試</button>}>
                {apiError}
              </Notice>
            )}
            {cancelMsg && <Notice tone={cancelMsg.ok ? 'ok' : 'err'}>{cancelMsg.text}</Notice>}
            {source === 'api' && builds && builds.length === 0 && <Empty title="還沒有建置紀錄">在上方填入 repo 網址開始第一次建置。</Empty>}
            {source === 'api' && builds && builds.length > 0 && (
              <div className="table-scroll">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Repo</th>
                      <th>映像</th>
                      <th>狀態</th>
                      <th>開始時間</th>
                      <th className="actions">
                        <span className="sr-only">操作</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {builds.map((b) => (
                      <tr key={b.id}>
                        <td>
                          <span className="table__main mono" title={b.repo_url}>
                            {repoShort(b.repo_url)}
                          </span>
                          <span className="table__sub">{b.repo_ref}</span>
                        </td>
                        <td className="mono">{b.image_name}</td>
                        <td>
                          <BuildStatus status={b.status} />
                          {b.error_message && <span className="table__sub text-down">{b.error_message}</span>}
                        </td>
                        <td className="nowrap tnum">{fmtDate(b.created_at)}</td>
                        <td className="actions">
                          <button type="button" className="linkbtn" onClick={() => setDetailId(b.id)}>
                            詳情
                          </button>
                          {deployHref(b) && (
                            <Link href={deployHref(b)!} className="linkbtn">
                              以此映像部署
                            </Link>
                          )}
                          {b.status === 'queued' && (
                            <button type="button" className="linkbtn linkbtn--danger" onClick={() => handleCancel(b.id)} disabled={cancelingId === b.id}>
                              {cancelingId === b.id ? '取消中…' : '取消'}
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Section>
        </>
      )}

      {detailId && (
        <Dialog title="建置詳情" onClose={() => setDetailId(null)}>
          {detailError && <Notice tone="err">{detailError}</Notice>}
          {!detailError && !detail && <Loading />}
          {detail && (
            <KV
              rows={[
                ['狀態', <BuildStatus key="s" status={detail.status} />],
                ['Repo', <span key="r" className="mono">{detail.repo_url}</span>],
                ['分支或標籤', detail.repo_ref],
                ['建置目錄', <span key="c" className="mono">{detail.context}</span>],
                ['Dockerfile', <span key="d" className="mono">{detail.dockerfile ?? 'Dockerfile'}</span>],
                ['映像名稱', <span key="i" className="mono">{detail.image_name}</span>],
                ['Digest', detail.image_digest ? <span key="g" className="mono">{detail.image_digest}</span> : '—'],
                ['映像引用', detail.image_uri ? <span key="u" className="mono">{detail.image_uri}</span> : '—'],
                ['錯誤訊息', detail.error_message ?? '—'],
                ['開始', fmtDate(detail.started_at)],
                ['結束', fmtDate(detail.finished_at)],
              ]}
            />
          )}
          {detail?.status === 'succeeded' && deployHref(detail) && (
            <div className="form-actions">
              <Link href={deployHref(detail)!} className="btn">
                以此映像部署
              </Link>
            </div>
          )}
        </Dialog>
      )}
    </AppShell>
  );
}
