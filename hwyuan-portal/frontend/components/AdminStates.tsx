/**
 *  Admin 子頁共用狀態元件（WORKPKG-UA10 第二期／TB Follow-up，2026-12-17）。
 *
 *  背景：AdminShell 分頁拆真路由（/admin、/admin/nodes、/admin/tenants、
 *  /admin/abuse、/admin/audit）後，各頁一律「移除 mock fallback」——
 *  只有 loading／error／empty／data 四種狀態，任何狀態都不顯示示意資料。
 *
 *  - LoadingBox：載入中。
 *  - ErrorBox：API 失敗（401／403／404／409／網路錯誤）如實顯示訊息＋可重試。
 *  - EmptyBox：API 成功但無資料——如實顯示「尚無資料」＋可選缺口註記。
 *
 *  另提供 fmtTime（原 app/admin/page.tsx 內部函式，多頁共用）。
 */

export function LoadingBox({ text = '載入中…' }: { text?: string }) {
  return (
    <p style={{ color: 'var(--muted)', fontSize: 13, padding: '12px 0' }} data-testid="loading-box">
      {text}
    </p>
  );
}

export function ErrorBox({
  message,
  onRetry,
  testId = 'error-box',
}: {
  message: string;
  onRetry?: () => void;
  testId?: string;
}) {
  return (
    <div
      style={{ border: '1px solid var(--ink)', borderRadius: 'var(--radius)', padding: 12, margin: '12px 0' }}
      data-testid={testId}
    >
      <p style={{ fontSize: 13, margin: 0 }}>
        <strong>API 錯誤：</strong>
        {message}
        <span style={{ color: 'var(--muted)' }}>
          （本頁不顯示示意資料；請確認已通過 ALB Cognito 登入或於 sessionStorage 存放營運者 token）
        </span>
      </p>
      {onRetry && (
        <button type="button" onClick={onRetry} style={{ marginTop: 8, fontSize: 12 }}>
          重試
        </button>
      )}
    </div>
  );
}

export function EmptyBox({ text, note, testId = 'empty-box' }: { text: string; note?: string; testId?: string }) {
  return (
    <div
      style={{ border: '1px dashed var(--rule)', borderRadius: 'var(--radius)', padding: 12, margin: '12px 0' }}
      data-testid={testId}
    >
      <p style={{ fontSize: 13, margin: 0 }}>{text}</p>
      {note && (
        <p style={{ color: 'var(--muted)', fontSize: 12, margin: '6px 0 0' }}>{note}</p>
      )}
    </div>
  );
}

/** audit log created_at（ISO）→ HH:MM 簡短時間顯示。 */
export function fmtTime(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

/** ISO → 完整日期＋時間（稽核頁用）。 */
export function fmtDateTime(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  const p = (x: number) => String(x).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}