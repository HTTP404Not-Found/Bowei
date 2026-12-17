import Link from 'next/link';
import type { AppTemplate } from '@/lib/types';

/**
 * 精選範本卡（WORKPKG-RB2 重設計）：細分隔線＋淺灰藍底，无陰影、圓角 6px。
 * 「詳情」（WORKPKG-MV）：提供 onDetails 時開啟商店頁的映像詳情檢視；
 * 未提供時退回導向 /deploy。「部署」進精靈步驟 2。
 */
export default function TemplateCard({
  template,
  onDetails,
}: {
  template: AppTemplate;
  onDetails?: () => void;
}) {
  return (
    <div
      style={{
        border: '1px solid var(--rule)',
        borderRadius: 'var(--radius)',
        padding: '1.1rem 1.25rem',
        background: 'var(--paper)',
        display: 'flex',
        flexDirection: 'column',
        gap: 6,
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8 }}>
        <strong style={{ fontSize: 'var(--step-0)' }}>{template.name}</strong>
        {template.official && (
          <span style={{ fontSize: 'var(--step-caption)', color: 'var(--muted)' }}>[官方]</span>
        )}
      </div>
      <div style={{ color: 'var(--muted)', fontSize: 'var(--step-caption)' }}>{template.description}</div>
      <div style={{ color: 'var(--muted)', fontSize: 'var(--step-caption)' }} className="mono">
        {template.archs.join(' ')}　{template.portLabel}
      </div>
      <div style={{ fontSize: 'var(--step-caption)' }}>建議：{template.suggestedPlan}</div>
      <div style={{ display: 'flex', gap: 16, marginTop: 6 }}>
        {onDetails ? (
          <button
            onClick={onDetails}
            style={{
              color: 'var(--link)',
              background: 'none',
              border: 'none',
              padding: 0,
              cursor: 'pointer',
              fontSize: 'var(--step-caption)',
              textDecoration: 'underline',
              textUnderlineOffset: '0.2em',
            }}
          >
            詳情
          </button>
        ) : (
          <Link href={`/deploy?image=${template.id}`} style={{ fontSize: 'var(--step-caption)' }}>
            詳情
          </Link>
        )}
        <Link href={`/deploy?image=${template.id}&step=2`} style={{ fontSize: 'var(--step-caption)' }}>
          部署
        </Link>
      </div>
    </div>
  );
}
