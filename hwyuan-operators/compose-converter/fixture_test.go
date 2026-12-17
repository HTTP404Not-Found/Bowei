package converter

import (
	"encoding/json"
	"os"
	"testing"
)

// 17. 從 testdata fixture 檔載入並轉換（端到端：檔案 → ComposeConfig → values + 報告）
func TestConvertFromFixtureFile(t *testing.T) {
	data, err := os.ReadFile("testdata/demo-stack.json")
	if err != nil {
		t.Fatalf("read fixture: %v", err)
	}
	var cfg ComposeConfig
	if err := json.Unmarshal(data, &cfg); err != nil {
		t.Fatalf("unmarshal fixture: %v", err)
	}
	res := Convert(&cfg)

	if res.Blocked {
		t.Errorf("demo fixture should not be blocked; report: %+v", res.Report)
	}
	if len(res.Values) != 2 {
		t.Errorf("expected 2 services, got %d", len(res.Values))
	}
	// 報告四類都應有內容（此 fixture 涵蓋 已對應/已調整/提醒）
	counts := map[ReportStatus]int{}
	for _, e := range res.Report {
		counts[e.Status]++
	}
	if counts[StatusMapped] == 0 || counts[StatusAdjusted] == 0 || counts[StatusNoted] == 0 {
		t.Errorf("report categories empty: %v", counts)
	}
	t.Logf("report counts: mapped=%d adjusted=%d noted=%d blocked=%d",
		counts[StatusMapped], counts[StatusAdjusted], counts[StatusNoted], counts[StatusBlocked])
	t.Logf("missing variables: %v", res.MissingVariables)
}
