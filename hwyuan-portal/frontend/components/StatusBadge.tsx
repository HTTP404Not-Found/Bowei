import type { AppStatus } from '@/lib/types';

/**
 * 狀態徽章（WORKPKG-RB2 重設計）：狀態燈造型——
 * 「執行中」用狀態燈綠圓點；其他狀態用深藍黑／淺灰圓點＋次要文字，
 * 不用多色徽章（全站強調色只有連結藍與狀態燈綠）。
 * 標籤內嵌於此，不再依賴 lib/mock-data。
 */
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
  const running = status === 'running';
  const dotClass = running ? 'dot' : status === 'failed' || status === 'suspended' ? 'dot dot--warn' : 'dot dot--off';
  return (
    <span className={`status${running ? ' status--running' : ''}`}>
      <span className={dotClass} aria-hidden="true" />
      {LABELS[status] ?? status}
    </span>
  );
}
