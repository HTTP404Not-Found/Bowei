/**
 * WORKPKG-PA4：lib/port-policy.ts 的 per-port 对外網址生成＋tls 計數測試。
 *
 * 執行：npm test（node --test --experimental-strip-types lib/*.test.ts）
 * Node ≥22.6 原生支援 type-stripping，无需额外依赖。
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  portHostname,
  portEndpoint,
  validatePortSpecs,
  toPortSpec,
  type PortExpose,
  type PortProtocol,
  type PortSpec,
  type RunOptionPort,
} from './port-policy.ts';

const SUB = 'myapp-user1.apps.hwyuan.uk';

function spec(container_port: number, expose: PortExpose, protocol: PortProtocol = 'TCP'): PortSpec {
  return { container_port, protocol, expose };
}

// ---------- portHostname：與後端 _helm_parameters 規則鏡像 ----------

test('主 http 埠＝bare subdomain（PA4 前行为不变）', () => {
  assert.equal(portHostname(spec(8080, 'http'), 8080, SUB), SUB);
});

test('其余 http 埠＝<port>-<subdomain>', () => {
  assert.equal(portHostname(spec(3000, 'http'), 8080, SUB), `3000-${SUB}`);
});

test('tls 埠＝<port>-<subdomain>（即使埠號＝主埠也不拿 bare）', () => {
  assert.equal(portHostname(spec(5432, 'tls'), 8080, SUB), `5432-${SUB}`);
  assert.equal(portHostname(spec(8080, 'tls'), 8080, SUB), `8080-${SUB}`);
});

test('tcp／udp／only-cluster 無 hostname', () => {
  assert.equal(portHostname(spec(3000, 'tcp'), 8080, SUB), null);
  assert.equal(portHostname(spec(5353, 'udp'), 8080, SUB), null);
  assert.equal(portHostname(spec(9000, 'only-cluster'), 8080, SUB), null);
});

test('subdomain 未定（空／null）→ null', () => {
  assert.equal(portHostname(spec(8080, 'http'), 8080, ''), null);
  assert.equal(portHostname(spec(8080, 'http'), 8080, null), null);
  assert.equal(portHostname(spec(8080, 'http'), 8080, undefined), null);
});

test('primary 未定時 http 埠仍加前綴（無主埠可比）', () => {
  assert.equal(portHostname(spec(8080, 'http'), null, SUB), `8080-${SUB}`);
});

// ---------- portEndpoint：UI 显示文字 ----------

test('http → https://<hostname>', () => {
  assert.equal(portEndpoint(spec(8080, 'http'), 8080, SUB), `https://${SUB}`);
  assert.equal(portEndpoint(spec(3000, 'http'), 8080, SUB), `https://3000-${SUB}`);
});

test('tls → tls://<hostname>:443', () => {
  assert.equal(portEndpoint(spec(5432, 'tls'), 8080, SUB), `tls://5432-${SUB}:443`);
});

test('tcp／udp → host:port 佔位（NLB 阶段 B）', () => {
  assert.equal(portEndpoint(spec(3000, 'tcp'), 8080, SUB), 'host:port');
  assert.equal(portEndpoint(spec(5353, 'udp'), 8080, null), 'host:port');
});

test('only-cluster → null（仅集群内、无对外网址）', () => {
  assert.equal(portEndpoint(spec(9000, 'only-cluster'), 8080, SUB), null);
});

test('http／tls 但 subdomain 未定 → null（UI 显示「命名后生成网址」）', () => {
  assert.equal(portEndpoint(spec(8080, 'http'), 8080, null), null);
  assert.equal(portEndpoint(spec(5432, 'tls'), 8080, ''), null);
});

// ---------- validatePortSpecs：tls 計入对外配額 ----------

test('tls 計入 max_external_ports', () => {
  const specs = [spec(8080, 'http'), spec(5432, 'tls')];
  assert.deepEqual(validatePortSpecs(specs, 8080, { maxExternalPorts: 1 }), []);
  const issues = validatePortSpecs(specs, 8080, { maxExternalPorts: 0 });
  assert.equal(issues.length, 1);
  assert.match(issues[0].message, /TCP／UDP／TLS/);
});

test('only-cluster 不计对外配額；两个 http 埠仍挡（PA1 规则不变）', () => {
  assert.deepEqual(validatePortSpecs([spec(8080, 'http'), spec(9000, 'only-cluster')], 8080, { maxExternalPorts: 0 }), []);
  const issues = validatePortSpecs([spec(8080, 'http'), spec(3000, 'http')], 8080, { maxExternalPorts: 5 });
  assert.ok(issues.some((it) => it.path === 'ports' && it.message.includes('最多只能有一個埠設為 HTTP 子網域')));
});

// ---------- toPortSpec：向下相容 ----------

test('toPortSpec 保留後端 tls 形态（读回已部署应用不丢失）', () => {
  const tls = toPortSpec({ container_port: 5432, protocol: 'TCP', expose: 'tls' } as unknown as RunOptionPort);
  assert.equal(tls.expose, 'tls');
  // 後端詞彙 none 不在前端列舉 → 读回时回落 only-cluster（语义等价：仅集群内）
  const none = toPortSpec({ container_port: 9000, protocol: 'TCP', expose: 'none' } as unknown as RunOptionPort);
  assert.equal(none.expose, 'only-cluster');
  // 未知形态回落 only-cluster（旧规则不变）
  const weird = toPortSpec({ container_port: 9001, protocol: 'TCP', expose: 'weird' } as unknown as RunOptionPort);
  assert.equal(weird.expose, 'only-cluster');
  // int 旧形式：主埠→http、其余→only-cluster（PA3 行为不变）
  assert.equal(toPortSpec(8080, 8080).expose, 'http');
  assert.equal(toPortSpec(3000, 8080).expose, 'only-cluster');
});