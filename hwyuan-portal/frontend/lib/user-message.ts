/**
 * HTTP 狀態 → 給使用者看的訊息（WORKPKG-CJ1）。
 *
 * 修正前：所有 >=500 一律回「伺服器暫時無法處理，請稍後再試。」，
 * 把 backend FastAPI 的 `detail`（例如「上游故障：Docker Hub 429…」
 * 「registry 连线失败：…」）整段丢弃，使用者與客服都無從判断原因。
 *
 * 修正後：
 *   - 5xx：有具體 detail → 「伺服器錯誤（HTTP {status}）：{detail}」；
 *     只有泛型 statusText（Internal Server Error 等）→ 狀態碼＋建議。
 *   - 502/503/504 無 detail 時明示「上游服務」語意（多為 Docker Hub／
 *     registry／K8s API 等上游暂时不可用）。
 *   - 其他狀態：有具體 detail 就显示 detail（不再只寫 Bad Request 特例）。
 *
 * 純函式、無依賴——可直接以 `node --test` 執行 lib/user-message.test.ts。
 */

/** res.statusText 的泛型英文 fallback（回應體非 JSON 時），無诊断價值。 */
const GENERIC_STATUS_TEXTS = new Set([
  'bad request',
  'unauthorized',
  'forbidden',
  'not found',
  'internal server error',
  'bad gateway',
  'service unavailable',
  'gateway time-out',
]);

function isInformative(detail: string): boolean {
  const d = (detail ?? '').trim();
  return d !== '' && !GENERIC_STATUS_TEXTS.has(d.toLowerCase());
}

export function userMessage(status: number, detail: string): string {
  if (status === 0) return detail.startsWith('請求逾時') ? detail : '連不上伺服器，請檢查網路後再試。';
  if (status === 401) return '登入已失效，請重新登入。';
  if (status === 403) return '這個帳號沒有權限執行此操作。';
  if (status === 404) return '找不到資料，可能已被刪除。';
  if (status === 429) return '操作太頻繁，請稍後再試。';
  if (status >= 500) {
    // WORKPKG-CJ1：透出 backend detail＋狀態碼，不再吞掉原因。
    if (isInformative(detail)) {
      return `伺服器錯誤（HTTP ${status}）：${detail.trim()}`;
    }
    if (status === 502 || status === 503 || status === 504) {
      return `上游服務暫時無法使用（HTTP ${status}），請稍後再試；若持續發生，請聯絡管理員。`;
    }
    return `伺服器錯誤（HTTP ${status}），請稍後再試；若持續發生，請聯絡管理員。`;
  }
  return isInformative(detail) ? detail.trim() : `請求失敗（${status}）。`;
}