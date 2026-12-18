/**
 * WORKPKG-PR1: event readability — type → Chinese label, detail JSON → readable text.
 *
 * The events area (detail page "Events & Settings" tab) has two sources: AuditLog
 * seeding (GET /v1/apps/{id}/events, type=action) and the SSE realtime stream
 * (/v1/events/stream). Before PR1 both printed raw type and JSON detail as-is
 * (e.g. app.deploy_stalled + {"sync":"Synced",...}), so users could not tell what
 * happened. This module is pure functions, tested with `node --test`.
 */

/** Known event type → Chinese label (covers AuditLog action and SSE Event type). */
export const EVENT_TYPE_LABELS: Record<string, string> = {
  'app.created': '已建立應用',
  'app.updated': '應用已更新',
  'app.status_running': '狀態：執行中',
  'app.status_error': '狀態：失敗',
  'app.status_stopped': '狀態：已停用',
  'app.deploy_stalled': '部署卡住',
  'app.image_mirrored': '映像已同步至 ECR',
  'app.image_unavailable': '映像無法使用',
  'app.reconcile_failed': '部署同步失敗',
  'app.restarted': '已重啟',
  'app.restart_started': '重啟中',
  'app.restart_pending': '重啟中（等待節點資源）',
  'app.restart_failed': '重啟失敗',
  'app.job_queued': '工作已排程',
  'app.job_started': '工作執行中',
  'app.job_finished': '工作完成',
  'app.pod_deleted': 'Pod 已刪除',
  'billing.notify': '帳單通知',
};

export function eventTypeLabel(type: string): string {
  return EVENT_TYPE_LABELS[type] ?? type;
}

const DETAIL_MESSAGE_KEYS = ['message', 'error', 'reason', 'note'] as const;

/**
 * detail (JSON string or plain text) → readable text.
 *
 * Prefers message/error/reason/note fields (PR1 backend writes readable Chinese
 * reasons into these fields); returns the original text when not JSON or when no
 * known field exists (keeps old behaviour for raw payloads).
 */
export function eventDetailText(detail: string): string {
  const trimmed = (detail ?? '').trim();
  if (!trimmed) return '';
  if (!trimmed.startsWith('{')) return trimmed;
  try {
    const parsed: unknown = JSON.parse(trimmed);
    if (parsed && typeof parsed === 'object') {
      const record = parsed as Record<string, unknown>;
      for (const key of DETAIL_MESSAGE_KEYS) {
        const value = record[key];
        if (typeof value === 'string' && value.trim()) return value;
      }
    }
  } catch {
    // not valid JSON → return as-is
  }
  return trimmed;
}
