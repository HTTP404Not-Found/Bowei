/**
 * 營運後台共用狀態：載入中、錯誤（可重試）、無資料。
 * 各頁只有 loading／error／empty／data 四種狀態，不顯示示意資料。
 */
import { fmtDate } from './ui';

export function LoadingBox({ text = '載入中…' }: { text?: string }) {
  return (
    <p className="loading" role="status" data-testid="loading-box">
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
    <div className="notice notice--err" role="alert" data-testid={testId}>
      <div className="notice__body">
        <p>{message}</p>
      </div>
      {onRetry && (
        <button type="button" className="btn btn--quiet btn--small" onClick={onRetry}>
          重試
        </button>
      )}
    </div>
  );
}

export function EmptyBox({ text, note, testId = 'empty-box' }: { text: string; note?: string; testId?: string }) {
  return (
    <div className="empty" data-testid={testId}>
      <h3>{text}</h3>
      {note && <p>{note}</p>}
    </div>
  );
}

/** ISO → HH:MM（本地時區）。 */
export function fmtTime(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

/** ISO → YYYY-MM-DD HH:MM。 */
export function fmtDateTime(iso: string | null): string {
  return fmtDate(iso);
}
