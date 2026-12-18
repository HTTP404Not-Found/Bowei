/** WORKPKG-PR1: event readability pure-function tests. Run: npm test */
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { eventTypeLabel, eventDetailText } from './event-message.ts';

test('eventTypeLabel maps known types', () => {
  assert.equal(eventTypeLabel('app.deploy_stalled'), '部署卡住');
  assert.equal(eventTypeLabel('app.status_error'), '狀態：失敗');
  assert.equal(eventTypeLabel('app.status_stopped'), '狀態：已停用');
  assert.equal(eventTypeLabel('app.status_running'), '狀態：執行中');
});

test('eventTypeLabel falls back to raw type', () => {
  assert.equal(eventTypeLabel('app.unknownThing'), 'app.unknownThing');
});

test('eventDetailText prefers message field', () => {
  const detail = JSON.stringify({
    sync: 'Synced',
    health: 'Progressing',
    message: '等待節點資源：CPU 不足',
  });
  assert.equal(eventDetailText(detail), '等待節點資源：CPU 不足');
});

test('eventDetailText falls back to error/reason/note', () => {
  assert.equal(eventDetailText(JSON.stringify({ error: '404 PAGE NOT FOUND' })), '404 PAGE NOT FOUND');
  assert.equal(eventDetailText(JSON.stringify({ reason: 'pod 未就緒' })), 'pod 未就緒');
  assert.equal(
    eventDetailText(JSON.stringify({ note: 'replicas=0（帳單停用）' })),
    'replicas=0（帳單停用）',
  );
});

test('eventDetailText returns plain text and raw JSON as-is', () => {
  assert.equal(eventDetailText('plain text'), 'plain text');
  assert.equal(eventDetailText('{"a":1}'), '{"a":1}');
  assert.equal(eventDetailText(''), '');
});
