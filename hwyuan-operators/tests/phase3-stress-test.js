// Phase 3.7 壓力測試 k6 腳本（任務 3.7）
//
// 目標：對入口網站／租戶服務 NodePort（http://<node ip>:30080）做 ramping VU 壓測，
//       觸發 HPA 擴 Pod → Cluster Autoscaler 擴節點 → node-attestor 標記新節點。
// 設計依據：docs/phase3/chaos-tests.md 3.7 節、docs/phase3/stress-test-plan.md。
//
// 用法：
//   NODE_URL=http://<node ip>:30080 k6 run phase3-stress-test.js
//   可选环境变量：
//     NODE_URL   目标 URL（必填建议值；缺省 http://localhost:30080）
//     ENDPOINT   压测路径（预设 /healthz；换成实际 API 路径，如 /api/v1/...）
//     METHOD     HTTP 方法（预设 GET）
//     PAYLOAD    METHOD=POST/PUT 时的请求体（JSON 字串）
//     VUS_MAX    最高 VU（预设 100）
//     SUSTAIN    达到最高 VU 后的持续时长（预设 10m）
//     PROTO=tcp  若 30080 是 tcp-gateway 的纯 TCP listener（非 HTTP），
//                改用 k6 TCP API 做连线压测（见下方 tcpScenario）。
//
// 注意：压测期间须同步监控 HPA／节点／attestor，步骤见 stress-test-plan.md。

import http from 'k6/http';
import net from 'k6/net';
import { check, sleep } from 'k6';
import { Rate, Trend } from 'k6/metrics';

const NODE_URL = __ENV.NODE_URL || 'http://localhost:30080';
const ENDPOINT = __ENV.ENDPOINT || '/healthz';
const METHOD = (__ENV.METHOD || 'GET').toUpperCase();
const PAYLOAD = __ENV.PAYLOAD || null;
const VUS_MAX = parseInt(__ENV.VUS_MAX || '100', 10);
const SUSTAIN = __ENV.SUSTAIN || '10m';
const USE_TCP = __ENV.PROTO === 'tcp';

const errorRate = new Rate('errors');
const latency = new Trend('latency_ms', true);

// ramping 阶段：10 VU 起，每 30 秒 +10 VU，直到 VUS_MAX；再持续 SUSTAIN；最后降压。
function buildStages() {
  const stages = [{ duration: '30s', target: 10 }];
  for (let v = 20; v <= VUS_MAX; v += 10) {
    stages.push({ duration: '30s', target: v });
  }
  stages.push({ duration: SUSTAIN, target: VUS_MAX });
  stages.push({ duration: '1m', target: 0 });
  return stages;
}

export const options = {
  stages: buildStages(),
  thresholds: {
    // DoD 判準（chaos-tests.md 3.7）：错误率 < 1%、p95 < 500ms（门槛以 cost-model／SLA 为准）
    errors: ['rate<0.01'],
    latency_ms: ['p(95)<500'],
  },
};

// HTTP 情境（30080 为 HTTP 服务时）
function httpScenario() {
  const url = NODE_URL + ENDPOINT;
  const params = {
    headers: { 'Content-Type': 'application/json' },
    timeout: '10s',
  };
  const res =
    METHOD === 'GET'
      ? http.get(url, params)
      : http.request(METHOD, url, PAYLOAD, params);

  const ok = check(res, {
    'status is 2xx/3xx': (r) => r.status >= 200 && r.status < 400,
    'response time < 10s': (r) => r.timings.duration < 10000,
  });
  errorRate.add(!ok);
  latency.add(res.timings.duration);
  sleep(0.1); // 每 VU 的请求间隔，避免纯打满；依目标服务调整
}

// TCP 情境（30080 为 tcp-gateway listener 时）：只做连线建立＋基本收发，
// 目的在让 gateway→NodePort 路径承载并发连线，观察扩容链路。
function tcpScenario() {
  const host = NODE_URL.replace(/^https?:\/\//, '').split(':')[0];
  const port = parseInt(NODE_URL.split(':')[2] || '30080', 10);
  const conn = net.dial(host, port, { timeout: '5s' });
  const connected = check(conn, { 'tcp connect ok': (c) => c !== null });
  errorRate.add(!connected);
  if (connected) {
    conn.close();
  }
  sleep(0.1);
}

// 单一 default 入口：依 PROTO 環境變數分派（HTTP 或 TCP）
export default function () {
  if (USE_TCP) {
    tcpScenario();
  } else {
    httpScenario();
  }
}

// setup/teardown：记录压测起止时间戳，供 plan 中 Pending→Ready 时间对照。
export function setup() {
  console.log(`[phase3-stress] start at ${new Date().toISOString()}`);
  console.log(`[phase3-stress] target=${NODE_URL}${ENDPOINT} proto=${USE_TCP ? 'tcp' : 'http'} vus_max=${VUS_MAX}`);
  return { startedAt: Date.now() };
}

export function teardown(data) {
  console.log(`[phase3-stress] end at ${new Date().toISOString()} (elapsed ${(Date.now() - data.startedAt) / 1000}s)`);
}
