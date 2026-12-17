import type { AppStatus } from '@/lib/types';
import { Status } from './ui';

/** 應用狀態：執行中＝綠燈；進行中＝藍燈；暫停＝黃褐；失敗＝紅燈。 */
const LABELS: Record<AppStatus, string> = {
  deploying: '部署中',
  running: '執行中',
  scaling: '擴展中',
  'waiting-capacity': '等待容量',
  moving: '搬移中',
  updating: '更新中',
  suspended: '已暫停',
  failed: '失敗',
};

export default function StatusBadge({ status }: { status: AppStatus }) {
  const tone =
    status === 'running'
      ? 'on'
      : status === 'failed'
        ? 'down'
        : status === 'suspended' || status === 'waiting-capacity'
          ? 'warn'
          : 'busy';
  return <Status tone={tone}>{LABELS[status] ?? status}</Status>;
}
