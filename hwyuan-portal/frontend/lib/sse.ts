/**
 * SSE（Server-Sent Events）串流用戶端（任務 1.43d）。
 *
 * 為何不用原生 EventSource：EventSource 無法附加 Authorization header，
 * 而後端 /v1/events/stream 與 /v1/admin/events/stream 都需要 Cognito JWT
 * （見 backend/app/routers/events.py 的 CurrentPrincipal / require_operator）。
 * 因此以 fetch + ReadableStream 實作 SSE wire protocol：
 *   - `event:` / `data:` 欄位解析；以空行分隔事件
 *   - 以 `:` 開頭的行（heartbeat comment）忽略
 * 基址同樣走 NEXT_PUBLIC_API_BASE（lib/api.ts 的 API_BASE），
 * 未設定時為相對路徑（同源 reverse proxy）。
 *
 * 斷線後以指數退避自動重連（最多 maxRetries 次）。回傳關閉函數。
 *
 * 任務 1.43d 對齊（後端已實作，此為前端對應）：
 * - 心跳：後端每 20 秒（settings.sse_heartbeat_seconds）送 `:` comment 心跳，
 *   本檔 parseSseBlock 忽略 comment 行，ALB _idle 逾時前即有流量，不會斷線。
 * - 租戶事件：後端 sanitize 會移除 node/node_name/hostname 等節點識別欄位
 *   （backend/app/services/events.py），前端只顯示收到的 payload。
 * - /v1/admin/* 只在 admin.hwyuan.uk 使用（ALB 先要求 Cognito＋MFA）。
 */

import { API_BASE, getAuthToken } from './api';

export interface SseMessage {
  /** event 欄位；預設 'message'。 */
  event: string;
  /** data 欄位（多行以 \n 組接）。 */
  data: string;
}

export interface SseHandlers {
  onOpen?: () => void;
  onMessage?: (msg: SseMessage) => void;
  onError?: (err: Error) => void;
}

export interface SseOptions {
  /** 斷線自動重連（預設 true）。 */
  reconnect?: boolean;
  /** 最大重連次數（預設 5）。 */
  maxRetries?: number;
}

/** 解析一個事件區塊（空行分隔）為 SseMessage；無 data 回 null。 */
export function parseSseBlock(block: string): SseMessage | null {
  let event = 'message';
  const dataLines: string[] = [];
  for (const rawLine of block.split('\n')) {
    const line = rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine;
    if (!line || line.startsWith(':')) continue; // 空行／heartbeat comment
    const colon = line.indexOf(':');
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) value = value.slice(1);
    if (field === 'event') event = value;
    else if (field === 'data') dataLines.push(value);
  }
  if (dataLines.length === 0) return null;
  return { event, data: dataLines.join('\n') };
}

/**
 * 開啟 SSE 串流。回傳 close 函數（呼叫後中斷連線並停止重連）。
 *
 * @param path 後端路徑（例：'/v1/events/stream'、'/v1/admin/events/stream'）
 */
export function openSseStream(
  path: string,
  handlers: SseHandlers = {},
  opts: SseOptions = {},
): () => void {
  const controller = new AbortController();
  const maxRetries = opts.maxRetries ?? 5;
  let closed = false;
  let retries = 0;

  const run = async (): Promise<void> => {
    try {
      const token = getAuthToken();
      const res = await fetch(`${API_BASE}${path}`, {
        headers: {
          Accept: 'text/event-stream',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        throw new Error(`SSE ${path} 失敗（HTTP ${res.status}）`);
      }
      handlers.onOpen?.();
      retries = 0;

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      for (;;) {
        const { done, value } = await reader.read();
        if (done || closed) break;
        buffer += decoder.decode(value, { stream: true });
        let sep: number;
        // 事件以空行分隔（\n\n 或 \r\n\r\n）
        while ((sep = findBlockEnd(buffer)) >= 0) {
          const block = buffer.slice(0, sep);
          buffer = buffer.slice(sep).replace(/^(\r?\n)+/, '');
          const msg = parseSseBlock(block);
          if (msg) handlers.onMessage?.(msg);
        }
      }
      if (!closed) throw new Error(`SSE ${path} 連線結束`);
    } catch (e) {
      if (closed || controller.signal.aborted) return;
      handlers.onError?.(e instanceof Error ? e : new Error(String(e)));
      if (opts.reconnect !== false && retries < maxRetries) {
        retries += 1;
        const delay = Math.min(1000 * 2 ** (retries - 1), 15_000);
        setTimeout(() => void run(), delay);
      }
    }
  };

  void run();
  return () => {
    closed = true;
    controller.abort();
  };
}

/** 找區塊結束位置（\n\n 或 \r\n\r\n）；找不到回 -1。 */
function findBlockEnd(buffer: string): number {
  const a = buffer.indexOf('\n\n');
  const b = buffer.indexOf('\r\n\r\n');
  if (a === -1) return b;
  if (b === -1) return a;
  return Math.min(a, b);
}