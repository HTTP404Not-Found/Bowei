import type { BackendAppStatus } from '@/lib/api';
import { Status } from './ui';

/** 後端應用狀態 → 狀態燈。 */
export const APP_STATUS_LABEL: Record<BackendAppStatus, string> = {
  creating: '部署中',
  running: '執行中',
  stopped: '已停止',
  error: '失敗',
  deleting: '刪除中',
};

export default function AppState({ status }: { status: BackendAppStatus }) {
  const tone =
    status === 'running' ? 'on' : status === 'error' ? 'down' : status === 'stopped' ? 'off' : 'busy';
  return <Status tone={tone}>{APP_STATUS_LABEL[status] ?? status}</Status>;
}
