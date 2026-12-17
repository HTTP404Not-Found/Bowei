import type { App, AppStatus, AppTemplate } from './types';

export const TEMPLATES: AppTemplate[] = [
  { id: 'nginx', name: 'nginx', official: true, description: '網頁伺服器、反向代理', archs: ['amd64', 'arm64'], portLabel: 'HTTP 80', suggestedPlan: '共享 S', category: 'website' },
  { id: 'postgres', name: 'postgres', official: true, description: '關聯式資料庫（持久化）', archs: ['amd64', 'arm64'], portLabel: 'TCP 5432', suggestedPlan: '共享 M + 持久卷', category: 'database' },
  { id: 'redis', name: 'redis', official: true, description: '快取、訊息佇列', archs: ['amd64', 'arm64'], portLabel: 'TCP 6379', suggestedPlan: '共享 S', category: 'cache' },
  { id: 'wordpress', name: 'wordpress', official: true, description: '部落格／內容管理系統', archs: ['amd64', 'arm64'], portLabel: 'HTTP 80', suggestedPlan: '共享 M + 持久卷', category: 'website' },
  { id: 'jenkins', name: 'jenkins', official: false, description: 'CI/CD 伺服器', archs: ['amd64'], portLabel: 'HTTP 8080', suggestedPlan: '共享 L', category: 'cicd' },
  { id: 'ollama', name: 'ollama', official: false, description: '本地 LLM 推論', archs: ['amd64'], portLabel: 'HTTP 11434', suggestedPlan: '專屬 GPU', category: 'ai' },
];

export const APPS: App[] = [
  {
    id: 'web',
    name: 'web',
    image: 'docker.io/library/nginx@sha256:3b1f...c9e2',
    status: 'running',
    replicas: 2,
    azReplicas: [ { az: 'a', count: 1 }, { az: 'b', count: 1 }, { az: 'c', count: 0 } ],
    plan: '共享 M',
    cpuPerReplica: '0.5 vCPU',
    memPerReplica: '512 MiB',
    url: 'https://web-alice.apps.hwyuan.uk',
    monthlyCost: 4.2,
  },
  {
    id: 'api',
    name: 'api',
    image: 'ghcr.io/hwyuan/api@sha256:9a01...7f33',
    status: 'scaling',
    replicas: 3,
    azReplicas: [ { az: 'a', count: 2 }, { az: 'b', count: 1 }, { az: 'c', count: 0 } ],
    plan: '共享 L',
    cpuPerReplica: '1 vCPU',
    memPerReplica: '1 GiB',
    url: 'https://api-alice.apps.hwyuan.uk',
    monthlyCost: 9.85,
  },
  {
    id: 'pg',
    name: 'pg',
    image: 'docker.io/library/postgres@sha256:77c2...01aa',
    status: 'waiting-capacity',
    replicas: 1,
    azReplicas: [ { az: 'a', count: 1 }, { az: 'b', count: 0 }, { az: 'c', count: 0 } ],
    plan: '共享 M + 持久卷',
    cpuPerReplica: '1 vCPU',
    memPerReplica: '2 GiB',
    url: '—（不對外）',
    monthlyCost: 6.1,
  },
  {
    id: 'blog',
    name: 'blog',
    image: 'docker.io/library/wordpress@sha256:be10...44ff',
    status: 'suspended',
    replicas: 0,
    azReplicas: [ { az: 'a', count: 0 }, { az: 'b', count: 0 }, { az: 'c', count: 0 } ],
    plan: '共享 M + 持久卷',
    cpuPerReplica: '0.5 vCPU',
    memPerReplica: '512 MiB',
    url: 'https://blog-alice.apps.hwyuan.uk',
    monthlyCost: 0,
  },
];

export const STATUS_LABELS: Record<AppStatus, string> = {
  deploying: '部署中',
  running: '執行中',
  scaling: '擴縮中',
  'waiting-capacity': '等待容量',
  moving: '搬移中',
  updating: '更新中',
  suspended: '已停用（欠費）',
  failed: '失敗',
};

export const BALANCE = 128.4;
