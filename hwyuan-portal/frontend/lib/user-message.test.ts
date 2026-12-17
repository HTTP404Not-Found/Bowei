/**
 * WORKPKG-CJ1：lib/user-message.ts 單元測試。
 *
 * 執行：npm test（node --test --experimental-strip-types lib/*.test.ts）
 * Node ≥22.6 原生支援 type-stripping，无需额外依赖。
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { userMessage } from './user-message.ts';

test('5xx 有具體 detail → 透出原因＋狀態碼（不再只寫「稍後再試」）', () => {
  const m = userMessage(502, '上游故障：Docker Hub 回傳 429 Too Many Requests');
  assert.match(m, /502/);
  assert.match(m, /上游故障/);
  assert.match(m, /429/);
  assert.ok(!m.includes('伺服器暫時無法處理'));
});

test('500 有 detail → 显示 detail＋狀態碼', () => {
  const m = userMessage(500, 'templates.yaml 格式错误');
  assert.match(m, /500/);
  assert.match(m, /templates\.yaml/);
});

test('502 無具體 detail（泛型 statusText）→ 上游服務語意＋狀態碼', () => {
  const m = userMessage(502, 'Bad Gateway');
  assert.match(m, /上游服務/);
  assert.match(m, /502/);
});

test('503/504 無具體 detail → 上游服務語意', () => {
  assert.match(userMessage(503, 'Service Unavailable'), /上游服務/);
  assert.match(userMessage(504, 'Gateway Time-out'), /上游服務/);
});

test('500 無 detail（空字串）→ 狀態碼＋建議，不出現舊通用句', () => {
  const m = userMessage(500, '');
  assert.match(m, /500/);
  assert.ok(!m.includes('伺服器暫時無法處理'));
  assert.match(m, /稍後再試|聯絡管理員/);
});

test('401/403/404/429 维持既有語意', () => {
  assert.equal(userMessage(401, 'x'), '登入已失效，請重新登入。');
  assert.equal(userMessage(403, 'x'), '這個帳號沒有權限執行此操作。');
  assert.equal(userMessage(404, 'x'), '找不到資料，可能已被刪除。');
  assert.equal(userMessage(429, 'x'), '操作太頻繁，請稍後再試。');
});

test('status 0：逾時訊息原样透出；其他網路錯誤給檢查網路提示', () => {
  assert.equal(userMessage(0, '請求逾時（超過 15 秒），請稍後重試'), '請求逾時（超過 15 秒），請稍後重試');
  assert.equal(userMessage(0, 'Failed to fetch'), '連不上伺服器，請檢查網路後再試。');
});

test('4xx 有具體 detail → 显示 detail（後端原因可讀）', () => {
  assert.equal(userMessage(400, '配額不足'), '配額不足');
});

test('4xx 泛型 detail → 請求失敗（狀態碼）', () => {
  assert.equal(userMessage(400, 'Bad Request'), '請求失敗（400）。');
  assert.equal(userMessage(418, ''), '請求失敗（418）。');
});