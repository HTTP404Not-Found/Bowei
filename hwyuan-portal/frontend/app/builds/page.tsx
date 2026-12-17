'use client';

import { useCallback, useEffect, useState } from 'react';
import AppShell from '@/components/AppShell';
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
 * 映像建置頁（WORKPKG-BK3，2026-12-17；任務 2.7 前端入口網站）。
 *
 * 資料來源：
 * - 列表：GET /v1/builds（當前租戶的建置任務）
 * - 詳情：GET /v1/builds/{job_id}
 * - 建立：POST /v1/builds（repo_url 僅接受公開 GitHub HTTPS；400＝格式不符）
 * - 取消：POST /v1/builds/{job_id}:cancel（僅 queued 可取消；其餘 409）
 *
 * 狀態機（後端 models.BuildStatus）：
 * queued → building → pushing → succeeded｜failed；queued → cancelled。
 *
 * 誠實原則（無 mock）：
 * - loading／unauthorized（無 token 或 401 → 登入提示）／error／empty／data 五態。
 * - 後端 dispatch_build 為同步派工：BuildKit 已接時，POST 會阻塞到建置結束
 *   （可能超過前端 15 秒逾時——逾時不代表失敗，工作列表重新整理即見結果）。
 * - 未接 runner 時 job 維持 queued 並帶 error_message（如實顯示）。
 * - 進行中任務（queued／building／pushing）每 5 秒自動刷新列表。
 */

type Source = 'loading' | 'api' | 'unauthorized' | 'error';

const ACTIVE_STATUSES = new Set(['queued', 'building', 'pushing']);

function statusColor(status: string): string {
  if (status === 'succeeded') return 'var(--ok)';
  if (status === 'failed') return 'var(--ink)';
  return 'var(--muted)';
}

function fmtTime(iso: string | null): string {
  if (!iso) return '—';
  // 去毫秒、T→空白；後端回 UTC ISO 8601（如 2026-12-17T08:00:00.123456+00:00）
  return iso.replace('T', ' ').replace(/\.\d+/, '');
}

export default function BuildsPage() {
  const [source, setSource] = useState<Source>('loading');
  const [builds, setBuilds] = useState<ApiBuild[] | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  // 建立表單
  const [repoUrl, setRepoUrl] = useState('');
  const [repoRef, setRepoRef] = useState('main');
  const [context, setContext] = useState('.');
  const [dockerfile, setDockerfile] = useState('');
  const [imageName, setImageName] = useState('app');
  const [creating, setCreating] = useState(false);
  const [createMsg, setCreateMsg] = useState<{ ok: boolean; text: string } | null>(null);

  // 詳情
  const [detailId, setDetailId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ApiBuild | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);

  // 取消中的 job id（避免重複送）
  const [cancelingId, setCancelingId] = useState<string | null>(null);
  const [cancelMsg, setCancelMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  useEffect(() => {
    let cancelled = false;
    // 未登入（無 token）→ 直接顯示登入提示，不出請求（與 /usage 一致）
    if (!getAuthToken()) {
      setApiError('未偵測到登入 token');
      setSource('unauthorized');
      return;
    }
    (async () => {
      setSource('loading');
      setApiError(null);
      try {
        const list = await fetchBuilds();
        if (cancelled) return;
        setBuilds(list);
        setSource('api');
      } catch (e) {
        if (cancelled) return;
        setBuilds(null);
        setApiError(e instanceof ApiError ? e.message : '未知錯誤');
        setSource(e instanceof ApiError && e.status === 401 ? 'unauthorized' : 'error');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  // 進行中任務自動刷新（5 秒）
  const hasActive = (builds ?? []).some((b) => ACTIVE_STATUSES.has(b.status));
  useEffect(() => {
    if (!hasActive) return;
    const t = setInterval(reload, 5000);
    return () => clearInterval(t);
  }, [hasActive, reload]);

  // 詳情載入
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
        setDetailError(e instanceof ApiError ? e.message : '未知錯誤');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [detailId]);

  async function handleCreate() {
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
      setCreateMsg({ ok: true, text: `✓ 已建立建置任務 ${job.id}（狀態：${job.status}）` });
      setRepoUrl('');
      reload();
    } catch (e) {
      const text =
        e instanceof ApiError
          ? e.status === 401
            ? '建立失敗：未登入或 token 失效（HTTP 401）。'
            : e.status === 0
              ? `送出逾時——後端為同步派工，工作可能仍在進行；請重新整理列表確認（${e.message}）`
              : `建立失敗：${e.message}`
          : '建立失敗';
      setCreateMsg({ ok: false, text });
      if (e instanceof ApiError && e.status === 0) reload();
    } finally {
      setCreating(false);
    }
  }

  async function handleCancel(jobId: string) {
    setCancelingId(jobId);
    setCancelMsg(null);
    try {
      await cancelBuild(jobId);
      setCancelMsg({ ok: true, text: `✓ 已取消 ${jobId}` });
      reload();
    } catch (e) {
      setCancelMsg({
        ok: false,
        text: e instanceof ApiError ? `取消失敗：${e.message}` : '取消失敗',
      });
    } finally {
      setCancelingId(null);
    }
  }

  return (
    <AppShell>
      <h1>映像建置</h1>
      <p style={{ color: 'var(--muted)', fontSize: 13 }}>
        從公開 GitHub repo 建置容器映像並推送至平台 registry（任務 2.7）。
        來源：GET /v1/builds、GET /v1/builds/&#123;job_id&#125;、POST /v1/builds、
        POST /v1/builds/&#123;job_id&#125;:cancel。
        後端派工為同步：BuildKit 已接時建立請求會等待建置完成，可能超過 15 秒——逾時不代表失敗，重新整理列表即可看到結果。
      </p>

      {/* ---------- 建立 ---------- */}
      <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 24 }}>
        <h2 style={{ fontSize: 16, marginTop: 0 }}>建立建置任務</h2>
        <p style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap', fontSize: 13 }}>
          <label>
            repo_url（必填，公開 GitHub HTTPS）
            <br />
            <input value={repoUrl} onChange={(e) => setRepoUrl(e.target.value)} placeholder="https://github.com/org/repo" style={{ padding: 6, minWidth: 320 }} />
          </label>
          <label>
            repo_ref
            <br />
            <input value={repoRef} onChange={(e) => setRepoRef(e.target.value)} style={{ padding: 6, width: 100 }} />
          </label>
          <label>
            context
            <br />
            <input value={context} onChange={(e) => setContext(e.target.value)} style={{ padding: 6, width: 100 }} />
          </label>
          <label>
            dockerfile（選填）
            <br />
            <input value={dockerfile} onChange={(e) => setDockerfile(e.target.value)} placeholder="Dockerfile" style={{ padding: 6, width: 140 }} />
          </label>
          <label>
            image_name
            <br />
            <input value={imageName} onChange={(e) => setImageName(e.target.value)} style={{ padding: 6, width: 120 }} />
          </label>
          <button
            onClick={handleCreate}
            disabled={creating || !repoUrl.trim()}
            style={{ border: '1px solid var(--ink)', borderRadius: 'var(--radius)', background: creating ? 'var(--mist)' : 'var(--ink)', color: 'var(--paper)', padding: '6px 16px', cursor: creating || !repoUrl.trim() ? 'not-allowed' : 'pointer' }}
          >
            {creating ? '送出中（同步派工，可能較久）…' : '建立'}
          </button>
        </p>
        {createMsg && (
          <p style={{ fontSize: 13, color: createMsg.ok ? 'var(--ok)' : 'var(--ink)' }}>{createMsg.text}</p>
        )}
      </section>

      {/* ---------- 列表 ---------- */}
      <section style={{ background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 16 }}>
        <h2 style={{ fontSize: 16, marginTop: 0 }}>
          建置任務
          {hasActive && <span style={{ color: 'var(--muted)', fontSize: 12, fontWeight: 400 }}>（有進行中任務，每 5 秒自動刷新）</span>}
          {' '}
          <button onClick={reload} style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', padding: '2px 10px', cursor: 'pointer', fontSize: 12 }}>
            重新整理
          </button>
        </h2>

        {source === 'loading' && <p style={{ color: 'var(--muted)' }}>載入中…</p>}
        {source === 'unauthorized' && (
          <p style={{ color: 'var(--ink)', fontSize: 13 }}>
            未登入或 token 失效（{apiError}）。請先登入再重新整理。
          </p>
        )}
        {source === 'error' && (
          <p style={{ color: 'var(--ink)', fontSize: 13 }}>
            載入失敗：{apiError}。<button onClick={reload} style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', padding: '2px 10px', cursor: 'pointer' }}>重試</button>
          </p>
        )}
        {source === 'api' && builds && builds.length === 0 && (
          <p style={{ color: 'var(--muted)' }}>尚無建置任務。於上方建立第一個。</p>
        )}
        {source === 'api' && builds && builds.length > 0 && (
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--rule)' }}>
                <th style={{ padding: 6 }}>id</th>
                <th style={{ padding: 6 }}>repo</th>
                <th style={{ padding: 6 }}>ref</th>
                <th style={{ padding: 6 }}>映像</th>
                <th style={{ padding: 6 }}>狀態</th>
                <th style={{ padding: 6 }}>建立時間</th>
                <th style={{ padding: 6 }}>操作</th>
              </tr>
            </thead>
            <tbody>
              {builds.map((b) => (
                <tr key={b.id} style={{ borderBottom: '1px solid var(--mist)', fontSize: 13 }}>
                  <td style={{ padding: 6 }}><code>{b.id.slice(0, 8)}</code></td>
                  <td style={{ padding: 6, maxWidth: 280, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={b.repo_url}>{b.repo_url}</td>
                  <td style={{ padding: 6 }}>{b.repo_ref}</td>
                  <td style={{ padding: 6 }}>{b.image_name}</td>
                  <td style={{ padding: 6, color: statusColor(b.status) }}>{b.status}</td>
                  <td style={{ padding: 6 }}>{fmtTime(b.created_at)}</td>
                  <td style={{ padding: 6 }}>
                    <button onClick={() => setDetailId(detailId === b.id ? null : b.id)} style={{ marginRight: 8, border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', padding: '2px 10px', cursor: 'pointer' }}>
                      {detailId === b.id ? '收合詳情' : '詳情'}
                    </button>
                    {b.status === 'queued' && (
                      <button
                        onClick={() => handleCancel(b.id)}
                        disabled={cancelingId === b.id}
                        style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', background: 'var(--paper)', padding: '2px 10px', cursor: cancelingId === b.id ? 'wait' : 'pointer' }}
                      >
                        {cancelingId === b.id ? '取消中…' : '取消'}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {cancelMsg && (
          <p style={{ fontSize: 13, color: cancelMsg.ok ? 'var(--ok)' : 'var(--ink)' }}>{cancelMsg.text}</p>
        )}

        {/* ---------- 詳情 ---------- */}
        {detailId && (
          <div style={{ marginTop: 16, border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12, background: 'var(--mist)' }}>
            <h3 style={{ fontSize: 14, marginTop: 0 }}>詳情：{detailId}</h3>
            {detailError && <p style={{ fontSize: 13 }}>載入詳情失敗：{detailError}</p>}
            {!detailError && !detail && <p style={{ color: 'var(--muted)', fontSize: 13 }}>載入中…</p>}
            {detail && (
              <dl style={{ fontSize: 13, display: 'grid', gridTemplateColumns: '10rem 1fr', rowGap: 4, margin: 0 }}>
                <dt style={{ color: 'var(--muted)' }}>id</dt><dd style={{ margin: 0 }}><code>{detail.id}</code></dd>
                <dt style={{ color: 'var(--muted)' }}>tenant_id</dt><dd style={{ margin: 0 }}><code>{detail.tenant_id}</code></dd>
                <dt style={{ color: 'var(--muted)' }}>repo_url</dt><dd style={{ margin: 0, wordBreak: 'break-all' }}>{detail.repo_url}</dd>
                <dt style={{ color: 'var(--muted)' }}>repo_ref</dt><dd style={{ margin: 0 }}>{detail.repo_ref}</dd>
                <dt style={{ color: 'var(--muted)' }}>context</dt><dd style={{ margin: 0 }}>{detail.context}</dd>
                <dt style={{ color: 'var(--muted)' }}>dockerfile</dt><dd style={{ margin: 0 }}>{detail.dockerfile ?? '—'}</dd>
                <dt style={{ color: 'var(--muted)' }}>image_name</dt><dd style={{ margin: 0 }}>{detail.image_name}</dd>
                <dt style={{ color: 'var(--muted)' }}>狀態</dt><dd style={{ margin: 0, color: statusColor(detail.status) }}>{detail.status}</dd>
                <dt style={{ color: 'var(--muted)' }}>image_digest</dt><dd style={{ margin: 0, wordBreak: 'break-all' }}>{detail.image_digest ?? '—'}</dd>
                <dt style={{ color: 'var(--muted)' }}>error_message</dt><dd style={{ margin: 0, wordBreak: 'break-all' }}>{detail.error_message ?? '—'}</dd>
                <dt style={{ color: 'var(--muted)' }}>started_at</dt><dd style={{ margin: 0 }}>{fmtTime(detail.started_at)}</dd>
                <dt style={{ color: 'var(--muted)' }}>finished_at</dt><dd style={{ margin: 0 }}>{fmtTime(detail.finished_at)}</dd>
                <dt style={{ color: 'var(--muted)' }}>created_at</dt><dd style={{ margin: 0 }}>{fmtTime(detail.created_at)}</dd>
              </dl>
            )}
          </div>
        )}

        <p style={{ color: 'var(--muted)', fontSize: 13, marginBottom: 0 }}>
          （來源：GET /v1/builds；详情：GET /v1/builds/&#123;job_id&#125;；建立：POST /v1/builds；
          取消：POST /v1/builds/&#123;job_id&#125;:cancel——僅 queued 可取消，其餘狀態回 409 如實顯示）
        </p>
      </section>
    </AppShell>
  );
}