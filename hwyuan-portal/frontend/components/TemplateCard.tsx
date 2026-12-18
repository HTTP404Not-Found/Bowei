import Link from 'next/link';
import type { AppTemplate } from '@/lib/types';

/** 商店項目：字母標記＋名稱＋一行說明＋架構與連接埠；上方細線分隔，不做卡片牆。 */
export default function TemplateCard({
  template,
  onDetails,
}: {
  template: AppTemplate;
  onDetails?: () => void;
}) {
  const mark = template.name.replace(/[^A-Za-z0-9]/g, '').slice(0, 2) || template.name.slice(0, 1);
  return (
    <article className="item">
      <span className="item__mark" aria-hidden="true">
        {mark}
      </span>
      <div>
        <div className="row row--tight">
          <h3 className="item__name">{template.name}</h3>
          {template.official && <span className="tag">官方</span>}
        </div>
        <p className="item__desc">{template.description}</p>
        <p className="item__meta">
          {template.archs.join(' · ')}
          {template.portLabel ? ` · ${template.portLabel}` : ''}
        </p>
        <div className="item__actions">
          <Link href={`/deploy?image=${encodeURIComponent(template.image ?? template.id)}&step=2`}>部署</Link>
          {onDetails ? (
            <button type="button" className="linkbtn" onClick={onDetails}>
              詳情
            </button>
          ) : (
            <Link href={`/deploy?image=${encodeURIComponent(template.image ?? template.id)}`}>詳情</Link>
          )}
        </div>
      </div>
    </article>
  );
}
