/**
 * WORKPKG-QE4：堆疊（compose）資料解析——從 StackOut.definition 抽服務清單。
 *
 * GET /v1/stacks 回 StackOut[]（backend/app/routers/stacks.py），其中
 * definition = {services: [...], volumes: [...]}。services 建立時經
 * schemas.StackServiceIn 正規化（name／image／replicas／cpu_millicores／
 * memory_mb／…），但舊資料或編輯器手動改過可能缺欄位，這裡一律防禦性
 * 正規化，給 UI 穩定shape（/apps 頁「堆疊服務」區用）。
 */

/** 堆疊內一個服務列（從 definition.services 抽出，供 /apps 頁顯示）。 */
export interface StackServiceRow {
  name: string;
  image: string;
  replicas: number;
  cpu_millicores: number;
  memory_mb: number;
}

/** 與 schemas.StackServiceIn 預設一致（WORKPKG-QD1：預設預留 100m／256MiB）。 */
const DEFAULT_CPU_MILLICORES = 100;
const DEFAULT_MEMORY_MB = 256;

/**
 * 從 stack definition 抽出服務清單。
 * definition 缺失、services 非陣列、或元素非物件／無 name 時回 []，
 * 呼叫端不需要再防御。
 */
export function stackServices(
  definition: Record<string, unknown> | null | undefined,
): StackServiceRow[] {
  const services = definition?.services;
  if (!Array.isArray(services)) return [];
  const rows: StackServiceRow[] = [];
  for (const raw of services) {
    if (!raw || typeof raw !== 'object') continue;
    const svc = raw as Record<string, unknown>;
    const name = typeof svc.name === 'string' ? svc.name.trim() : '';
    if (!name) continue;
    rows.push({
      name,
      image: typeof svc.image === 'string' && svc.image ? svc.image : '—',
      replicas: typeof svc.replicas === 'number' && svc.replicas >= 1 ? svc.replicas : 1,
      cpu_millicores:
        typeof svc.cpu_millicores === 'number' && svc.cpu_millicores > 0
          ? svc.cpu_millicores
          : DEFAULT_CPU_MILLICORES,
      memory_mb:
        typeof svc.memory_mb === 'number' && svc.memory_mb > 0 ? svc.memory_mb : DEFAULT_MEMORY_MB,
    });
  }
  return rows;
}

/** 堆疊狀態 → 中文標籤（BZ7 狀態機：pending → running／error；active 為旧預設）。 */
export const STACK_STATUS_LABEL: Record<string, string> = {
  running: '執行中',
  pending: '等待部署',
  deploying: '部署中',
  error: '失敗',
  active: '已建立', // 旧資料：入庫但未真部署（BZ7 前的預設值）
};

/** 堆疊狀態 → 狀態燈 tone（與 AppState 同色系）。 */
export function stackStatusTone(status: string): 'on' | 'busy' | 'down' | 'off' {
  if (status === 'running') return 'on';
  if (status === 'error') return 'down';
  if (status === 'active') return 'off';
  return 'busy';
}