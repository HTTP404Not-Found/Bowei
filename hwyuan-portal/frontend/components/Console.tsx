'use client';

import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { Status } from './ui';

/* ------------------------------------------------------------------ */
/* 日誌檢視器                                                           */
/* ------------------------------------------------------------------ */

export interface LogLine {
  ts: string;
  stream: string;
  line: string;
}

export type LogState = 'off' | 'connecting' | 'open' | 'ended' | 'error';

const LOG_STATE: Record<LogState, { tone: 'on' | 'busy' | 'off' | 'down'; label: string }> = {
  off: { tone: 'off', label: '未連線' },
  connecting: { tone: 'busy', label: '連線中…' },
  open: { tone: 'on', label: '即時串流中' },
  ended: { tone: 'off', label: '串流已結束' },
  error: { tone: 'down', label: '連線中斷' },
};

/** ISO 時間 → HH:MM:SS（本地時區）；解析不了就保留原字串前 8 碼。 */
function clock(ts: string): string {
  if (!ts) return '';
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts.slice(0, 8);
  const p = (x: number) => String(x).padStart(2, '0');
  return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

function highlight(text: string, q: string): ReactNode {
  if (!q) return text;
  const lower = text.toLowerCase();
  const needle = q.toLowerCase();
  const out: ReactNode[] = [];
  let i = 0;
  let k = 0;
  while (i < text.length) {
    const at = lower.indexOf(needle, i);
    if (at < 0) {
      out.push(text.slice(i));
      break;
    }
    if (at > i) out.push(text.slice(i, at));
    out.push(<mark key={k++}>{text.slice(at, at + needle.length)}</mark>);
    i = at + needle.length;
  }
  return out;
}

export function LogViewer({
  appName,
  lines,
  state,
  error,
  message,
  snapshotBusy,
  onStart,
  onStop,
  onSnapshot,
  onClear,
}: {
  appName: string;
  lines: LogLine[];
  state: LogState;
  error: string | null;
  message: string | null;
  snapshotBusy: boolean;
  onStart: () => void;
  onStop: () => void;
  onSnapshot: () => void;
  onClear: () => void;
}) {
  const [query, setQuery] = useState('');
  const [stream, setStream] = useState<'all' | 'stdout' | 'stderr'>('all');
  const [follow, setFollow] = useState(true);
  const [wrap, setWrap] = useState(false);
  const bodyRef = useRef<HTMLDivElement | null>(null);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return lines.filter(
      (l) => (stream === 'all' || l.stream === stream) && (!q || l.line.toLowerCase().includes(q)),
    );
  }, [lines, query, stream]);

  const errCount = useMemo(() => lines.filter((l) => l.stream === 'stderr').length, [lines]);

  // 自動捲到最新一行
  useEffect(() => {
    if (!follow) return;
    const el = bodyRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [shown, follow]);

  // 使用者往上捲時暫停自動捲動，捲回底部再恢復
  function onScroll() {
    const el = bodyRef.current;
    if (!el) return;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
    if (!atBottom && follow) setFollow(false);
    if (atBottom && !follow) setFollow(true);
  }

  function download() {
    const text = lines.map((l) => `${l.ts} ${l.stream} ${l.line}`).join('\n');
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `${appName}-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '')}.log`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const live = state === 'open' || state === 'connecting';
  const st = state === 'off' && lines.length > 0 ? { tone: 'off' as const, label: '快照（未即時更新）' } : LOG_STATE[state];

  return (
    <div className={wrap ? 'console console--wrap' : 'console'}>
      <div className="console__bar">
        <div className="row">
          <Status tone={st.tone}>{st.label}</Status>
          <span className="caption muted num">
            {shown.length === lines.length ? `${lines.length} 行` : `顯示 ${shown.length}／${lines.length} 行`}
            {errCount > 0 && stream !== 'stderr' && (
              <>
                <span className="sep" />
                <button type="button" className="linkbtn linkbtn--danger" onClick={() => setStream('stderr')}>
                  {errCount} 行錯誤輸出
                </button>
              </>
            )}
          </span>
        </div>
        <div className="row row--tight">
          {live ? (
            <button type="button" className="btn btn--small btn--quiet" onClick={onStop}>
              停止串流
            </button>
          ) : (
            <button type="button" className="btn btn--small" onClick={onStart}>
              {state === 'off' ? '開始即時串流' : '重新連線'}
            </button>
          )}
          <button type="button" className="btn btn--small btn--quiet" onClick={onSnapshot} disabled={snapshotBusy}>
            {snapshotBusy ? '讀取中…' : '最近 100 行'}
          </button>
          <button type="button" className="btn btn--small btn--quiet" onClick={download} disabled={lines.length === 0}>
            下載
          </button>
          <button type="button" className="btn btn--small btn--quiet" onClick={onClear} disabled={lines.length === 0}>
            清空
          </button>
        </div>
      </div>

      <div className="console__tools">
        <input
          type="search"
          className="console__search"
          placeholder="搜尋日誌"
          aria-label="搜尋日誌"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <div className="chips" role="group" aria-label="輸出來源">
          {(['all', 'stdout', 'stderr'] as const).map((s) => (
            <button key={s} type="button" className="chip" aria-pressed={stream === s} onClick={() => setStream(s)}>
              {s === 'all' ? '全部' : s === 'stdout' ? '標準輸出' : '錯誤輸出'}
            </button>
          ))}
        </div>
        <label className="check caption">
          <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
          跟隨最新
        </label>
        <label className="check caption">
          <input type="checkbox" checked={wrap} onChange={(e) => setWrap(e.target.checked)} />
          自動換行
        </label>
      </div>

      {(error || message) && (
        <div className={error ? 'console__msg console__msg--err' : 'console__msg'} role={error ? 'alert' : 'status'}>
          {error ?? message}
        </div>
      )}

      <div className="console__body" ref={bodyRef} onScroll={onScroll} role="log" aria-live="polite" aria-label="容器日誌">
        {lines.length === 0 ? (
          <div className="console__empty">
            <p>還沒有日誌。</p>
            <p>開始即時串流，或讀取最近 100 行。</p>
          </div>
        ) : shown.length === 0 ? (
          <div className="console__empty">
            <p>沒有符合條件的行。</p>
          </div>
        ) : (
          shown.map((l, i) => (
            <div key={i} className={l.stream === 'stderr' ? 'logline logline--err' : 'logline'}>
              <span className="logline__ts" title={l.ts}>
                {clock(l.ts)}
              </span>
              <span className="logline__msg">{highlight(l.line, query.trim())}</span>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* 網頁終端                                                             */
/* ------------------------------------------------------------------ */

export type TermState = 'off' | 'connecting' | 'open' | 'closed' | 'error';

/** 終端輸出：kind 決定顏色——sys 系統訊息、cmd 使用者輸入、out 程式輸出、err 錯誤。 */
export interface TermLine {
  kind: 'sys' | 'cmd' | 'out' | 'err';
  text: string;
  /** out 行已遇到換行（之後的輸出另起新行）；未設定表示行尚未結束，可續接。 */
  closed?: boolean;
}

const TERM_STATE: Record<TermState, { tone: 'on' | 'busy' | 'off' | 'down'; label: string }> = {
  off: { tone: 'off', label: '未連線' },
  connecting: { tone: 'busy', label: '連線中…' },
  open: { tone: 'on', label: '已連線' },
  closed: { tone: 'off', label: '已中斷' },
  error: { tone: 'down', label: '連線失敗' },
};

/** CE1：容器 PTY 的輸出含 ANSI 控制序列（ls 顏色等）。本面板以純文字渲染，
 *  需先剝掉 CSI／OSC 序列與孤立 ESC 字元，否則畫面出現 `[1;34m` 類亂碼。 */
const stripAnsi = (s: string): string =>
  s
    .replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, '')
    .replace(/\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)/g, '')
    .replace(/\x1b/g, '');

export function TerminalPanel({
  appName,
  target,
  lines,
  state,
  input,
  onInput,
  onOpen,
  onClose,
  onSend,
  onClear,
  footer,
}: {
  appName: string;
  /** 連上的容器名稱（真實終端時才有） */
  target: string | null;
  lines: TermLine[];
  state: TermState;
  input: string;
  onInput: (v: string) => void;
  onOpen: () => void;
  onClose: () => void;
  onSend: () => void;
  onClear: () => void;
  footer?: ReactNode;
}) {
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [history, setHistory] = useState<string[]>([]);
  const [cursor, setCursor] = useState<number | null>(null);

  useEffect(() => {
    const el = bodyRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [lines, state]);

  useEffect(() => {
    if (state === 'open') inputRef.current?.focus();
  }, [state]);

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter') {
      e.preventDefault();
      if (!input.trim()) return;
      setHistory((h) => [...h.filter((x) => x !== input), input].slice(-50));
      setCursor(null);
      onSend();
    } else if (e.key === 'ArrowUp') {
      if (history.length === 0) return;
      e.preventDefault();
      const next = cursor === null ? history.length - 1 : Math.max(0, cursor - 1);
      setCursor(next);
      onInput(history[next]);
    } else if (e.key === 'ArrowDown') {
      if (cursor === null) return;
      e.preventDefault();
      const next = cursor + 1;
      if (next >= history.length) {
        setCursor(null);
        onInput('');
      } else {
        setCursor(next);
        onInput(history[next]);
      }
    } else if (e.key === 'l' && e.ctrlKey) {
      e.preventDefault();
      onClear();
    }
  }

  const st = TERM_STATE[state];
  const connected = state === 'open';

  return (
    <div className="console term">
      <div className="console__bar">
        <div className="row">
          <span className="term__title">
            sh <span className="muted">·</span> {target ?? appName}
          </span>
          <Status tone={st.tone}>{st.label}</Status>
        </div>
        <div className="row row--tight">
          {connected || state === 'connecting' ? (
            <button type="button" className="btn btn--small btn--quiet" onClick={onClose}>
              中斷連線
            </button>
          ) : (
            <button type="button" className="btn btn--small" onClick={onOpen}>
              {state === 'off' ? '連線' : '重新連線'}
            </button>
          )}
          <button type="button" className="btn btn--small btn--quiet" onClick={onClear} disabled={lines.length === 0}>
            清除畫面
          </button>
        </div>
      </div>

      <div
        className="console__body term__body"
        ref={bodyRef}
        onClick={() => connected && inputRef.current?.focus()}
        role="log"
        aria-label="終端輸出"
      >
        {state === 'off' && lines.length === 0 ? (
          <div className="console__empty">
            <p>在第一個執行中的副本開啟 shell。</p>
            <button type="button" className="btn btn--small" onClick={onOpen}>
              連線
            </button>
            <p className="term__hint">每次連線都會寫入稽核紀錄。</p>
          </div>
        ) : (
          <>
            {lines.map((l, i) => (
              <div key={i} className={`term__line term__line--${l.kind}`}>
                {l.kind === 'cmd' ? (
                  <>
                    <span className="term__ps1">$</span> {stripAnsi(l.text)}
                  </>
                ) : (
                  stripAnsi(l.text)
                )}
              </div>
            ))}
            {connected && (
              <div className="term__prompt">
                <span className="term__ps1" aria-hidden="true">
                  $
                </span>
                <input
                  ref={inputRef}
                  type="text"
                  className="term__input"
                  value={input}
                  onChange={(e) => onInput(e.target.value)}
                  onKeyDown={onKeyDown}
                  aria-label="輸入指令"
                  spellCheck={false}
                  autoComplete="off"
                  autoCapitalize="off"
                />
              </div>
            )}
          </>
        )}
      </div>

      <div className="console__foot">
        <span>
          <kbd>Enter</kbd> 送出　<kbd>↑</kbd> <kbd>↓</kbd> 歷史指令　<kbd>Ctrl</kbd>+<kbd>L</kbd> 清除畫面
        </span>
        {footer}
      </div>
    </div>
  );
}
