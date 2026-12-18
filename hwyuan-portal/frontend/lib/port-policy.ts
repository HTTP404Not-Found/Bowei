/** WORKPKG-BQ1: 通用主埠選擇＋ExposedPorts 解析（後端 app/services/template_ports.py
 *  的前端鏡像——單一規則、無 per-image 特例）。
 *
 * 原則：ports 權威來自 image config（ExposedPorts）；templates.yaml 的 ports
 * 只是 fallback。主埠選擇：HTTP 候選埠優先 → 第一個非 SSH 埠 → 只剩 SSH 埠
 * 時回 null（呼叫端必須警告／報錯，不默默把 SSH 當 HTTP 對外）。
 */

/** 通用主埠候選（HTTP 服務埠，依優先序；與後端 HTTP_PRIMARY_CANDIDATES 一致）。 */
export const HTTP_PRIMARY_CANDIDATES: readonly number[] = [80, 8080, 8000, 3000, 8081, 443, 8443];

/** 本質为 SSH 的埠：不得作為对外主埠（與後端 SSH_PORTS 一致）。 */
export const SSH_PORTS: readonly number[] = [22];

/** 通用主埠選擇：HTTP 候選優先 → 升序第一個非 SSH 埠 → null。 */
export function selectPrimaryPort(
  ports: Array<number | { port?: number } | null | undefined> | null | undefined,
): number | null {
  const nums = new Set<number>();
  for (const p of ports ?? []) {
    if (p == null) continue;
    const n = typeof p === 'object' ? Number((p as { port?: number }).port) : Number(p);
    if (Number.isFinite(n) && n > 0) nums.add(Math.trunc(n));
  }
  for (const cand of HTTP_PRIMARY_CANDIDATES) {
    if (nums.has(cand)) return cand;
  }
  for (const n of [...nums].sort((a, b) => a - b)) {
    if (!SSH_PORTS.includes(n)) return n;
  }
  return null;
}

/** image inspect 的 ``exposed_ports``（``{'22/tcp': {...}}``）→ 升序埠號清單（去重）。 */
export function exposedPortNumbers(exposedPorts?: unknown): number[] {
  if (!exposedPorts || typeof exposedPorts !== 'object') return [];
  const nums = new Set<number>();
  for (const key of Object.keys(exposedPorts as Record<string, unknown>)) {
    const n = Number.parseInt(key.split('/')[0], 10);
    if (Number.isFinite(n) && n > 0) nums.add(n);
  }
  return [...nums].sort((a, b) => a - b);
}

// ---------- WORKPKG-PA3：多埠 PortSpec（階段 A；對應計畫 schemas.PortSpec） ----------

/** 協定（後端 PortSpec.protocol）。 */
export type PortProtocol = 'TCP' | 'UDP';

/** 對外型態（後端 PortSpec.expose；http＝HTTP 子網域、tls＝TLS SNI passthrough
 *  （WORKPKG-PA4：443 依 SNI 分流、憑證由應用提供）、tcp／udp＝對外（階段 B）、
 *  only-cluster＝僅叢集內 Service；後端詞彙為 none，送出前经 toPortSpec/後端
 *  normalize 對映）。 */
export type PortExpose = 'only-cluster' | 'http' | 'tls' | 'tcp' | 'udp';

/** 一個連接埠的完整設定（run_options.ports 的元素；舊資料為純 int，向下相容）。 */
export interface PortSpec {
  /** 可選名稱（ chart Service port 名稱；空由後端以穩定規則產生）。 */
  name?: string | null;
  /** 容器埠（1–65535）。 */
  container_port: number;
  protocol: PortProtocol;
  expose: PortExpose;
}

/** run_options.ports 的元素型別：舊 int 或新 PortSpec。 */
export type RunOptionPort = number | PortSpec;

export const PORT_PROTOCOLS: readonly PortProtocol[] = ['TCP', 'UDP'];

export const PORT_EXPOSES: readonly PortExpose[] = ['only-cluster', 'http', 'tls', 'tcp', 'udp'];

export const PORT_EXPOSE_LABELS: Record<PortExpose, string> = {
  'only-cluster': '僅叢集內',
  http: 'HTTP 子網域',
  tls: 'TLS SNI 直通',
  tcp: '對外 TCP',
  udp: '對外 UDP',
};

export function isPortSpec(p: RunOptionPort): p is PortSpec {
  return typeof p === 'object' && p !== null;
}

/** 取出任一形式 port 的容器埠號（無效值回 null）。 */
export function portContainerPort(p: RunOptionPort | null | undefined): number | null {
  if (p == null) return null;
  const n = isPortSpec(p) ? Number(p.container_port) : Number(p);
  return Number.isFinite(n) && n > 0 ? Math.trunc(n) : null;
}

/** 舊 int 形式（或任何 RunOptionPort）→ PortSpec。int 的語義（後端現行規則）：
 *  主埠＝http、其餘＝僅叢集內；協定固定 TCP。 */
export function toPortSpec(p: RunOptionPort, primaryPort?: number | null): PortSpec {
  if (isPortSpec(p)) {
    return {
      name: p.name ?? null,
      container_port: portContainerPort(p) ?? 0,
      protocol: p.protocol === 'UDP' ? 'UDP' : 'TCP',
      expose: PORT_EXPOSES.includes(p.expose) ? p.expose : 'only-cluster',
    };
  }
  const n = portContainerPort(p) ?? 0;
  return {
    name: null,
    container_port: n,
    protocol: 'TCP',
    expose: primaryPort != null && n === primaryPort ? 'http' : 'only-cluster',
  };
}

/** run_options.ports（混合舊新形式）→ 編輯用 PortSpec[]（依埠號升序、去重）。 */
export function portsToSpecs(ports: RunOptionPort[] | null | undefined, primaryPort?: number | null): PortSpec[] {
  const seen = new Set<number>();
  const out: PortSpec[] = [];
  for (const p of ports ?? []) {
    const spec = toPortSpec(p, primaryPort);
    if (!Number.isInteger(spec.container_port) || spec.container_port <= 0) continue;
    const key = spec.container_port * 2 + (spec.protocol === 'UDP' ? 1 : 0);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(spec);
  }
  return out.sort((a, b) => a.container_port - b.container_port || a.protocol.localeCompare(b.protocol));
}

/** 顯示用標籤：``80/TCP（HTTP 子網域）``；主埠加 ․主 標記由呼叫端處理。 */
export function formatPortLabel(p: RunOptionPort, primaryPort?: number | null): string {
  const spec = toPortSpec(p, primaryPort);
  const base = `${spec.container_port}/${spec.protocol}`;
  if (spec.expose === 'only-cluster') return base;
  return `${base}（${PORT_EXPOSE_LABELS[spec.expose]}）`;
}

/** 一條驗證問題：path 供 422 欄位對照（如 ``ports[0].container_port``）。 */
export interface PortIssue {
  path: string;
  message: string;
}

/** 即時驗證（沿用上方通用規則＋計畫 §3 階段 A 後端規則的前端鏡像）：
 *  範圍 1–65535、(埠,協定) 不得重複、SSH 埠不得為 http 主埠、最多 1 個 expose=http、
 *  主埠須在清單內且非 SSH、tcp／udp 對外埠數 ≤ maxExternalPorts（有提供時）。 */
export function validatePortSpecs(
  specs: PortSpec[],
  primaryPort: number | null,
  opts?: { maxExternalPorts?: number | null },
): PortIssue[] {
  const issues: PortIssue[] = [];
  const seen = new Set<string>();
  specs.forEach((s, i) => {
    const path = (f: string) => `ports[${i}].${f}`;
    if (!Number.isInteger(s.container_port) || s.container_port < 1 || s.container_port > 65535) {
      issues.push({ path: path('container_port'), message: '容器埠須為 1–65535 的整數。' });
    }
    const key = `${s.container_port}/${s.protocol}`;
    if (seen.has(key)) {
      issues.push({ path: path('container_port'), message: `連接埠 ${key} 重複。` });
    }
    seen.add(key);
    if (SSH_PORTS.includes(s.container_port) && s.expose === 'http') {
      issues.push({ path: path('expose'), message: `SSH 埠（${SSH_PORTS.join('、')}）不能設為 HTTP 子網域主埠。` });
    }
    if (s.expose === 'http' && primaryPort != null && primaryPort !== s.container_port) {
      issues.push({ path: path('expose'), message: 'HTTP 子網域埠必須同時是主埠。' });
    }
  });
  const httpRows = specs.filter((s) => s.expose === 'http');
  if (httpRows.length > 1) {
    issues.push({ path: 'ports', message: '最多只能有一個埠設為 HTTP 子網域。' });
  }
  if (primaryPort != null) {
    if (SSH_PORTS.includes(primaryPort)) {
      issues.push({ path: 'primary_port', message: 'SSH 埠不能作為主埠。' });
    } else if (!specs.some((s) => s.container_port === primaryPort)) {
      issues.push({ path: 'primary_port', message: '主埠必須在連接埠清單內。' });
    }
  }
  const external = specs.filter((s) => s.expose === 'tcp' || s.expose === 'udp' || s.expose === 'tls');
  const max = opts?.maxExternalPorts;
  if (max != null && external.length > max) {
    issues.push({
      path: 'ports',
      message: `對外 TCP／UDP／TLS 埠 ${external.length} 個，超過本方案上限 ${max} 個。`,
    });
  }
  return issues;
}

// ---------- WORKPKG-PA4：每埠对外網址（hostname／endpoint 生成） ----------
// 與後端 argocd_kubectl._helm_parameters 的 per-port hostname 規則鏡像：
// 主 http 埠＝<subdomain>（不变）；其余 http 埠与所有 tls 埠＝<port>-<subdomain>
//（例 8080-myapp-user1.apps.hwyuan.uk，wildcard *.apps.hwyuan.uk 已蓋）。

/** per-port 对外 hostname（http／tls 埠用；其他形態回 null）。 */
export function portHostname(
  spec: PortSpec,
  primaryPort: number | null,
  subdomain: string | null | undefined,
): string | null {
  const s = (subdomain ?? '').trim();
  if (!s) return null;
  if (spec.expose !== 'http' && spec.expose !== 'tls') return null;
  if (spec.expose === 'http' && primaryPort != null && spec.container_port === primaryPort) {
    return s; // 主 http 埠＝bare subdomain
  }
  return `${spec.container_port}-${s}`; // 其余 http／tls 埠＝<port>-<subdomain>
}

/** 每列对外 endpoint 文字（UI 顯示＋複製用）：
 *  http → ``https://<hostname>``；tls → ``tls://<hostname>:443``（SNI 直通）；
 *  tcp／udp → ``host:port``（NLB 階段 B 尚未配發，先顯示格式佔位）；
 *  only-cluster → null（僅叢集內、無对外網址）。subdomain 未定 → null。 */
export function portEndpoint(
  spec: PortSpec,
  primaryPort: number | null,
  subdomain?: string | null,
): string | null {
  switch (spec.expose) {
    case 'http':
    case 'tls': {
      const host = portHostname(spec, primaryPort, subdomain);
      if (!host) return null;
      return spec.expose === 'http' ? `https://${host}` : `tls://${host}:443`;
    }
    case 'tcp':
    case 'udp':
      return 'host:port';
    default:
      return null;
  }
}
