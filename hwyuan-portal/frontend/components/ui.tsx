import Link from 'next/link';
import type { ReactNode } from 'react';

/**
 * 共用版面元件：頁首、區塊、提示、空狀態、數字列、拆解網址。
 * 樣式全在 app/globals.css，元件本身不帶 inline style。
 */

export function PageHead({
  title,
  lead,
  actions,
  back,
}: {
  title: ReactNode;
  lead?: ReactNode;
  actions?: ReactNode;
  back?: { href: string; label: string };
}) {
  return (
    <header className="pagehead">
      {back && (
        <Link href={back.href} className="pagehead__back">
          ← {back.label}
        </Link>
      )}
      <div className="pagehead__row">
        <div>
          <h1>{title}</h1>
          {lead && <p className="pagehead__lead">{lead}</p>}
        </div>
        {actions && <div className="pagehead__actions">{actions}</div>}
      </div>
    </header>
  );
}

export function Section({
  title,
  hint,
  actions,
  children,
  id,
  flush,
}: {
  title?: ReactNode;
  hint?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  id?: string;
  flush?: boolean;
}) {
  return (
    <section className={flush ? 'section section--flush' : 'section'} id={id} aria-labelledby={id ? `${id}-title` : undefined}>
      {(title || actions) && (
        <div className="section__head">
          <div>
            {title && <h2 id={id ? `${id}-title` : undefined}>{title}</h2>}
            {hint && <p className="section__hint">{hint}</p>}
          </div>
          {actions && <div className="row">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export type Tone = 'info' | 'ok' | 'warn' | 'err';

export function Notice({
  tone = 'info',
  children,
  action,
  testId,
}: {
  tone?: Tone;
  children: ReactNode;
  action?: ReactNode;
  testId?: string;
}) {
  const cls = tone === 'info' ? 'notice' : `notice notice--${tone}`;
  return (
    <div className={cls} role={tone === 'err' ? 'alert' : 'status'} data-testid={testId}>
      <div className="notice__body">{children}</div>
      {action}
    </div>
  );
}

export function Empty({ title, children, action }: { title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function Loading({ text = '載入中…' }: { text?: string }) {
  return (
    <p className="loading" role="status">
      {text}
    </p>
  );
}

export function Stats({ items }: { items: { label: ReactNode; value: ReactNode; note?: ReactNode }[] }) {
  return (
    <dl className="stats">
      {items.map((it, i) => (
        <div className="stat" key={i}>
          <dt>{it.label}</dt>
          <dd>
            {it.value}
            {it.note && <span className="stat__note">{it.note}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function KV({ rows }: { rows: [ReactNode, ReactNode][] }) {
  return (
    <dl className="kv">
      {rows.map(([k, v], i) => (
        <div key={i}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** 狀態燈：on＝綠、busy＝藍、warn＝黃褐、down＝紅、off＝灰。 */
export function Status({ tone, children }: { tone: 'on' | 'busy' | 'warn' | 'down' | 'off'; children: ReactNode }) {
  const dot = tone === 'on' ? 'dot' : `dot dot--${tone}`;
  return (
    <span className={tone === 'on' ? 'status status--on' : 'status'}>
      <span className={dot} aria-hidden="true" />
      {children}
    </span>
  );
}

/**
 * 拆解開來的應用網址（與介紹網站主視覺同一套語彙）。
 * host 例：probe-demo.apps.hwyuan.uk；若已知應用名稱，會把第一段拆成「應用」與「帳號」。
 */
export function AppUrl({ host, appName, linked = true }: { host: string; appName?: string; linked?: boolean }) {
  const dot = host.indexOf('.');
  const first = dot > 0 ? host.slice(0, dot) : host;
  const rest = dot > 0 ? host.slice(dot) : '';
  const parts: { text: string; tag: string; host?: boolean }[] = [];
  if (appName && first.startsWith(`${appName}-`) && first.length > appName.length + 1) {
    parts.push({ text: appName, tag: '應用' });
    parts.push({ text: `-${first.slice(appName.length + 1)}`, tag: '帳號' });
  } else {
    parts.push({ text: first, tag: '子網域' });
  }
  if (rest) parts.push({ text: rest, tag: '平台網域', host: true });
  const body = (
    <>
      <span className="appurl__scheme">https://</span>
      {parts.map((p, i) => (
        <span key={i} className={p.host ? 'appurl__seg appurl__seg--host' : 'appurl__seg'}>
          <span className="appurl__text">{p.text}</span>
          <span className="appurl__tag">{p.tag}</span>
        </span>
      ))}
    </>
  );
  return (
    <div className="appurl">
      {linked ? (
        <a className="appurl__link" href={`https://${host}`} target="_blank" rel="noreferrer" aria-label={`開啟 https://${host}`}>
          {body}
        </a>
      ) : (
        body
      )}
    </div>
  );
}

/** 對話框外框（點背景或按 Esc 由呼叫端處理關閉）。 */
export function Dialog({
  title,
  onClose,
  children,
}: {
  title: ReactNode;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <div className="dialog-backdrop" role="presentation" onClick={onClose}>
      <div className="dialog" role="dialog" aria-modal="true" aria-label={typeof title === 'string' ? title : undefined} onClick={(e) => e.stopPropagation()}>
        <div className="dialog__head">
          <h2>{title}</h2>
          <button type="button" className="btn btn--quiet btn--small" onClick={onClose}>
            關閉
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

/** 錯誤物件 → 使用者看得懂的一句話（ApiError 的 message 已是使用者文字）。 */
export function errorText(e: unknown, fallback = '發生錯誤，請稍後再試。'): string {
  if (e instanceof Error && e.message) return e.message;
  if (typeof e === 'string' && e) return e;
  return fallback;
}

/** ISO 時間 → YYYY-MM-DD HH:MM（本地時區）。 */
export function fmtDate(iso: string | null | undefined, withTime = true): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const p = (x: number) => String(x).padStart(2, '0');
  const date = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  return withTime ? `${date} ${p(d.getHours())}:${p(d.getMinutes())}` : date;
}
