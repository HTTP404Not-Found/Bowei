/**
 * WORKPKG-BF1：映像位址解析（伺服端 route handler）。
 *
 * 前端商店頁「貼上映像位址」呼叫 `GET /api/image-resolve?image=<raw>`，
 * 由本 handler 在伺服端解析並查询 registry metadata（Docker Hub tags API／
 * ghcr.io registry API）後回傳正規化結果——瀏覽器直連 hub.docker.com／ghcr.io
 * 會被 CORS 擋（OPTIONS 405、無 Access-Control-Allow-Origin），故走同源代理。
 *
 * 支援輸入格式：
 *   - https://hub.docker.com/r/owner/repo[:tag]、https://hub.docker.com/_/repo
 *   - ghcr.io/owner/app[:tag]
 *   - docker.io/owner/app[:tag]、任意 registry.host/owner/app[:tag]
 *   - owner/repo[:tag]、repo[:tag]（預設 docker.io；無 namespace 補 library/）
 *   - 以上皆可附 @sha256:<digest>（digest 鎖定優先於 tag）
 *
 * 回應（200）：
 *   { registry, repo, tag, digest?, size_bytes?, last_pushed?,
 *     architectures?: [{architecture, digest?, size?}], source }
 * 失敗（4xx）：{ error: string }（原因如實回報：格式錯／404／registry 拒绝）。
 */
import { NextRequest, NextResponse } from 'next/server';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

interface ParsedRef {
  registry: string;
  repo: string;
  tag: string;
  digest?: string;
}

interface PlatformImage {
  architecture: string;
  digest?: string;
  size?: number;
}

/** 拆解 repo[:tag]／repo@digest；回傳 {repo, tag, digest}。 */
function splitRepoTagDigest(part: string): { repo: string; tag: string; digest?: string } {
  let repo = part;
  let tag = 'latest';
  let digest: string | undefined;
  const at = part.indexOf('@');
  if (at >= 0) {
    digest = part.slice(at + 1);
    const left = part.slice(0, at);
    const colon = left.lastIndexOf(':');
    if (colon > 0) {
      repo = left.slice(0, colon);
      tag = left.slice(colon + 1);
    } else {
      repo = left;
    }
  } else {
    const colon = part.lastIndexOf(':');
    // tag 不可含 '/'（避免把 registry:port 誤判為 tag）
    if (colon > 0 && !part.slice(colon + 1).includes('/')) {
      repo = part.slice(0, colon);
      tag = part.slice(colon + 1);
    }
  }
  return { repo: repo.replace(/\/+$/, ''), tag, digest };
}

/** 解析使用者輸入的映像位址 → registry/repo/tag/digest。格式錯回 {error}。 */
function parseImageRef(raw: string): ParsedRef | { error: string } {
  let s = (raw || '').trim();
  if (!s) return { error: '映像位址为空' };
  s = s.replace(/^(https?:)?\/\//i, '');
  // 去尾隨斜杠與 query
  s = s.split(/[?#]/)[0].replace(/\/+$/, '');

  // hub.docker.com/r/<repo> 或 hub.docker.com/_/<repo>（官方映像）
  const hub = s.match(/^hub\.docker\.com\/(?:r\/(.+)|_\/(.+))$/i);
  if (hub) {
    const part = hub[1] || hub[2] || '';
    const { repo, tag, digest } = splitRepoTagDigest(part);
    if (!repo) return { error: '无法从 Docker Hub URL 解析出仓库名' };
    return { registry: 'docker.io', repo, tag, digest };
  }

  // 一般格式：[registry/][repo[:tag]|repo[@digest]]
  const segs = s.split('/');
  let registry = 'docker.io';
  let rest = s;
  if (segs.length > 1 && (segs[0].includes('.') || segs[0].includes(':') || segs[0] === 'localhost')) {
    registry = segs[0];
    rest = segs.slice(1).join('/');
  }
  const { repo, tag, digest } = splitRepoTagDigest(rest);
  if (!repo) return { error: `无法解析「${raw.trim()}」为映像位址（格式：owner/repo:tag 或完整 URL）` };
  if (registry === 'docker.io' && !repo.includes('/')) {
    return { registry, repo: `library/${repo}`, tag, digest };
  }
  if ((registry === 'ghcr.io' || registry.endsWith('.azurecr.io')) && !repo.includes('/')) {
    return { error: `${registry} 需要 owner/repo 格式（含 namespace）` };
  }
  return { registry, repo, tag, digest };
}

async function fetchJson(url: string, init?: RequestInit): Promise<Response> {
  return fetch(url, { ...init, cache: 'no-store', signal: AbortSignal.timeout(15000) });
}

/** Docker Hub tags API：digest＋full_size＋各架構大小。 */
async function resolveDockerHub(parsed: ParsedRef) {
  const url = `https://hub.docker.com/v2/repositories/${parsed.repo}/tags/${encodeURIComponent(parsed.tag)}`;
  const res = await fetchJson(url, { headers: { Accept: 'application/json' } });
  if (res.status === 404) {
    throw new Error(`Docker Hub 查无 ${parsed.repo}:${parsed.tag}（仓库或 tag 不存在）`);
  }
  if (!res.ok) {
    throw new Error(`Docker Hub API 失败（HTTP ${res.status}）`);
  }
  const d = (await res.json()) as {
    digest?: string;
    full_size?: number;
    tag_last_pushed?: string;
    images?: { architecture?: string; digest?: string; size?: number }[];
  };
  const architectures: PlatformImage[] = (d.images || [])
    .filter((i) => i.architecture && i.architecture !== 'unknown')
    .map((i) => ({ architecture: i.architecture as string, digest: i.digest, size: i.size }));
  return {
    registry: 'docker.io',
    repo: parsed.repo,
    tag: parsed.tag,
    digest: parsed.digest || d.digest,
    size_bytes: d.full_size,
    last_pushed: d.tag_last_pushed,
    architectures,
    source: 'hub.docker.com/v2/repositories/…/tags/…',
  };
}

/** ghcr.io：匿名 token（公開 repo）＋ manifest list → digest＋平台清單。 */
async function resolveGhcr(parsed: ParsedRef) {
  const tokRes = await fetchJson(
    `https://ghcr.io/token?scope=repository:${parsed.repo}:pull&service=ghcr.io`,
  );
  if (!tokRes.ok) throw new Error(`ghcr.io token 取得失败（HTTP ${tokRes.status}）`);
  const { token } = (await tokRes.json()) as { token?: string };
  const ref = parsed.digest || parsed.tag;
  const manRes = await fetchJson(`https://ghcr.io/v2/${parsed.repo}/manifests/${encodeURIComponent(ref)}`, {
    headers: {
      Authorization: `Bearer ${token}`,
      Accept:
        'application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json',
    },
  });
  if (manRes.status === 401 || manRes.status === 403) {
    throw new Error(`ghcr.io ${parsed.repo}:${parsed.tag} 需要凭証（非公开映像或不存在）`);
  }
  if (manRes.status === 404) {
    throw new Error(`ghcr.io 查无 ${parsed.repo}:${parsed.tag}`);
  }
  if (!manRes.ok) throw new Error(`ghcr.io registry 失败（HTTP ${manRes.status}）`);
  const digest = manRes.headers.get('docker-content-digest') || undefined;
  const body = (await manRes.json()) as {
    manifests?: { platform?: { architecture?: string; os?: string }; digest?: string; size?: number }[];
    layers?: { size?: number }[];
    config?: { size?: number };
  };
  const architectures: PlatformImage[] = (body.manifests || [])
    .filter((m) => m.platform?.architecture && m.platform.architecture !== 'unknown')
    .map((m) => ({ architecture: `${m.platform?.os ?? '?'}/${m.platform?.architecture}`, digest: m.digest, size: m.size }));
  // 單一 manifest（非 list）：以 layers＋config 加總近似compressed size
  let sizeBytes: number | undefined;
  if (!body.manifests && body.layers) {
    sizeBytes =
      body.layers.reduce((sum, l) => sum + (l.size || 0), 0) + (body.config?.size || 0);
  }
  return {
    registry: 'ghcr.io',
    repo: parsed.repo,
    tag: parsed.tag,
    digest: parsed.digest || digest,
    size_bytes: sizeBytes,
    architectures,
    source: 'ghcr.io/v2/…/manifests/…（匿名 pull token）',
  };
}

export async function GET(request: NextRequest) {
  const raw = request.nextUrl.searchParams.get('image') || '';
  const parsed = parseImageRef(raw);
  if ('error' in parsed) {
    // detail 欄位：前端 ApiError 讀 body.detail 顯示原因（FastAPI 慣例一致）
    return NextResponse.json({ error: parsed.error, detail: parsed.error }, { status: 400 });
  }
  try {
    let result: Record<string, unknown>;
    if (parsed.registry === 'docker.io') {
      result = await resolveDockerHub(parsed);
    } else if (parsed.registry === 'ghcr.io') {
      result = await resolveGhcr(parsed);
    } else {
      // 其他 registry：僅回報解析結果（digest／size 需部署精靈 image-inspector）
      result = {
        registry: parsed.registry,
        repo: parsed.repo,
        tag: parsed.tag,
        digest: parsed.digest,
        size_bytes: undefined,
        architectures: [],
        source: 'parse-only（非 Docker Hub／ghcr.io；digest 由部署精靈 image-inspector 解析）',
      };
    }
    return NextResponse.json(result);
  } catch (e) {
    const message = e instanceof Error ? e.message : '解析失敗';
    return NextResponse.json({ error: message, detail: message }, { status: 502 });
  }
}