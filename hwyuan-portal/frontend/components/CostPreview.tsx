/**
 * 費用預覽（工作包 UC 改造，2026-12-17）。
 *
 * 两种形態：
 * - `currentHourly`／`maxHourly` 為數字 → 顯示每小时估算（旧行為；
 *   /apps/[id] 详情頁仍用此形態，數字來源该頁自行负责）。
 * - 為 `null`（WORKPKG-UB 审計：/deploy 頁 0.017/hr 硬編碼已移除）→
 *   顯示 `pendingNote` 空狀態（如「方案月費尚未公布」），**不**自造數字。
 *   價格數據源：GET /v1/plans 的 price_cents（plans.yaml，現况全部 null，
 *   任務 3.10 待 owner 確认）；定案後传數字即自動切換。
 */
export default function CostPreview({
  currentHourly,
  maxHourly,
  replicas,
  maxReplicas,
  pendingNote,
}: {
  currentHourly: number | null;
  maxHourly: number | null;
  replicas: number;
  maxReplicas: number;
  pendingNote?: string | null;
}) {
  if (currentHourly == null || maxHourly == null) {
    return (
      <div style={{ background: 'var(--mist)', borderRadius: 'var(--radius)', padding: 16, marginTop: 16 }}>
        <h3 style={{ margin: 0, fontSize: 15 }}>預估費用</h3>
        <p style={{ margin: '8px 0 0' }}>
          {pendingNote ?? '價格未定案——方案月費尚未公布（data/plans.yaml price_cents 為 null，任務 3.10 待 owner 確認）'}
        </p>
        <p style={{ margin: '4px 0 0', color: 'var(--muted)', fontSize: 13 }}>
          目前 {replicas} 副本 × 所選方案；部署後的用量計費于／billing 頁顯示（真實數據源）。
        </p>
      </div>
    );
  }
  return (
    <div style={{ background: 'var(--mist)', borderRadius: 'var(--radius)', padding: 16, marginTop: 16 }}>
      <h3 style={{ margin: 0, fontSize: 15 }}>預估費用</h3>
      <p style={{ margin: '8px 0 0' }}>
        目前 {replicas} 副本約 ${currentHourly.toFixed(3)} / 小時；擴到 {maxReplicas} 副本時最多 $
        {maxHourly.toFixed(3)} / 小時（示意）
      </p>
    </div>
  );
}