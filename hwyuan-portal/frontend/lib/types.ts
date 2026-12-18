export type AppStatus =
  | 'deploying'
  | 'running'
  | 'scaling'
  | 'waiting-capacity'
  | 'moving'
  | 'updating'
  | 'suspended'
  | 'failed';

export interface AppTemplate {
  id: string;
  /** PJ1：真實映像引用（如 n8nio/n8n:latest）；部署連結應帶此值而非 id。 */
  image?: string;
  name: string;
  official: boolean;
  description: string;
  archs: string[];
  portLabel: string;
  suggestedPlan: string;
  category: string;
}

export interface App {
  id: string;
  name: string;
  image: string;
  status: AppStatus;
  replicas: number;
  azReplicas: { az: string; count: number }[];
  plan: string;
  cpuPerReplica: string;
  memPerReplica: string;
  url: string;
  monthlyCost: number;
}
