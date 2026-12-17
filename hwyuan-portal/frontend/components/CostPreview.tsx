/**
 * 費用預覽。currentHourly／maxHourly 為 null 時（方案價格尚未公布）只說明現況，不自造數字。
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
  return (
    <div className="panel">
      <h3>預估費用</h3>
      {currentHourly == null || maxHourly == null ? (
        <div className="stack--tight">
          <p>{pendingNote ?? '方案價格尚未公布。'}</p>
          <p className="caption muted">
            目前 {replicas} 個副本。部署後的實際用量會顯示在「帳單」頁。
          </p>
        </div>
      ) : (
        <p>
          目前 {replicas} 個副本約 <strong className="num">${currentHourly.toFixed(3)}</strong> ／小時；
          擴到 {maxReplicas} 個副本時最多 <strong className="num">${maxHourly.toFixed(3)}</strong> ／小時。
        </p>
      )}
    </div>
  );
}
