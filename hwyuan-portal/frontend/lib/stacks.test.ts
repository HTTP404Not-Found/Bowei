/**
 * WORKPKG-QE4：lib/stacks.ts 服務清單抽取＋狀態對照測試。
 *
 * 執行：npm test（node --test --experimental-strip-types lib/*.test.ts）
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { stackServices, stackStatusTone, STACK_STATUS_LABEL } from './stacks.ts';

test('正常 definition 抽出服務並保留欄位', () => {
  const rows = stackServices({
    services: [
      { name: 'web', image: 'nginx:1.27', replicas: 2, cpu_millicores: 250, memory_mb: 512 },
      { name: 'db', image: 'mariadb:11' },
    ],
    volumes: [{ name: 'db-data' }],
  });
  assert.equal(rows.length, 2);
  assert.deepEqual(rows[0], {
    name: 'web',
    image: 'nginx:1.27',
    replicas: 2,
    cpu_millicores: 250,
    memory_mb: 512,
  });
  // 缺欄位 → schema 預設值（QD1：100m／256MiB、1 副本）
  assert.deepEqual(rows[1], {
    name: 'db',
    image: 'mariadb:11',
    replicas: 1,
    cpu_millicores: 100,
    memory_mb: 256,
  });
});

test('definition 缺失或怪 shape 回空陣列（呼叫端免防御）', () => {
  assert.deepEqual(stackServices(undefined), []);
  assert.deepEqual(stackServices(null), []);
  assert.deepEqual(stackServices({}), []);
  assert.deepEqual(stackServices({ services: 'nope' }), []);
  assert.deepEqual(stackServices({ services: [null, 42, { name: '' }, { image: 'x' }] }), []);
  // name 前后空白 → trim 後仍有效
  assert.equal(stackServices({ services: [{ name: ' cache ' }] })[0].name, 'cache');
});

test('非法數值（0／負數／字串）回落預設', () => {
  const rows = stackServices({
    services: [{ name: 'web', image: 'nginx', replicas: 0, cpu_millicores: -5, memory_mb: 'big' }],
  });
  assert.deepEqual(rows[0], {
    name: 'web',
    image: 'nginx',
    replicas: 1,
    cpu_millicores: 100,
    memory_mb: 256,
  });
});

test('狀態標籤與 tone', () => {
  assert.equal(STACK_STATUS_LABEL.running, '執行中');
  assert.equal(STACK_STATUS_LABEL.pending, '等待部署');
  assert.equal(STACK_STATUS_LABEL.error, '失敗');
  assert.equal(stackStatusTone('running'), 'on');
  assert.equal(stackStatusTone('error'), 'down');
  assert.equal(stackStatusTone('pending'), 'busy');
  assert.equal(stackStatusTone('deploying'), 'busy');
  assert.equal(stackStatusTone('active'), 'off');
  assert.equal(stackStatusTone('weird'), 'busy'); // 未知状态 → busy，標籤端回落原字串
});