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
