package converter

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// 任務 1.64：compose 相容性測試（Go 端）。
// 輸入：compose-normalizer/scripts/run_compat_fixtures.py 產出的
// testdata/compat/*.json（docker compose config --format json 正規化結果）
// 與 summary.json（missing_vars）。
// 判準見 docs/phase3/compose-compat-plan.md §3.3：F3 非阻擋、F4 分類一致、F5 缺變數。

type compatSummary struct {
	Fixtures map[string]struct {
		Services    []string `json:"services"`
		MissingVars []string `json:"missing_vars"`
	} `json:"fixtures"`
	Errors map[string]string `json:"errors"`
}

func loadCompatSummary(t *testing.T) compatSummary {
	t.Helper()
	data, err := os.ReadFile(filepath.Join("testdata", "compat", "summary.json"))
	if err != nil {
		t.Fatalf("read summary: %v（先執行 compose-normalizer/scripts/run_compat_fixtures.py）", err)
	}
	var s compatSummary
	if err := json.Unmarshal(data, &s); err != nil {
		t.Fatalf("unmarshal summary: %v", err)
	}
	if len(s.Errors) != 0 {
		t.Errorf("normalizer errors: %v", s.Errors)
	}
	if len(s.Fixtures) != 10 {
		t.Errorf("expected 10 fixtures in summary, got %d", len(s.Fixtures))
	}
	return s
}

func convertCompatFixture(t *testing.T, name string) *ConversionResult {
	t.Helper()
	data, err := os.ReadFile(filepath.Join("testdata", "compat", name+".json"))
	if err != nil {
		t.Fatalf("read fixture %s: %v", name, err)
	}
	var cfg ComposeConfig
	if err := json.Unmarshal(data, &cfg); err != nil {
		t.Fatalf("unmarshal %s: %v", name, err)
	}
	return Convert(&cfg)
}

// expectField 檢查 report 中存在 service+field（前綴比對）且狀態符合預期。
type expectField struct {
	Service string // ""＝任何服務
	Field   string // 前綴比對（如 "ports"、"volumes("）
	Status  ReportStatus
}

func check(t *testing.T, res *ConversionResult, wants []expectField, notWants []expectField) {
	t.Helper()
	for _, w := range wants {
		found := false
		for _, e := range res.Report {
			if (w.Service == "" || e.Service == w.Service) &&
				strings.HasPrefix(e.Field, w.Field) && e.Status == w.Status {
				found = true
				break
			}
		}
		if !found {
			t.Errorf("missing expected report entry {svc:%q field:%q status:%s}; got: %s",
				w.Service, w.Field, w.Status, dumpReport(res.Report))
		}
	}
	for _, nw := range notWants {
		for _, e := range res.Report {
			if (nw.Service == "" || e.Service == nw.Service) &&
				strings.HasPrefix(e.Field, nw.Field) && e.Status == nw.Status {
				t.Errorf("unexpected report entry {svc:%q field:%q status:%s}: %s",
					e.Service, e.Field, e.Status, e.Detail)
			}
		}
	}
}

func dumpReport(report []ReportEntry) string {
	var b strings.Builder
	for _, e := range report {
		fmt.Fprintf(&b, "\n  [%s/%s] %s: %s", e.Service, e.Status, e.Field, e.Detail)
	}
	return b.String()
}

// F3：10/10 fixture 非 Blocked（含 traefik docker.sock——converter 已於 1.57 調整為「已調整」）。
func TestCompatF3_NoFixtureBlocked(t *testing.T) {
	names := []string{"gitea", "grafana-prometheus", "minio", "mongo", "nextcloud",
		"nginx", "postgres", "redis", "traefik", "wordpress-mysql"}
	for _, name := range names {
		t.Run(name, func(t *testing.T) {
			res := convertCompatFixture(t, name)
			if res.Blocked {
				t.Errorf("%s should not be blocked: %s", name, dumpReport(res.Report))
			}
			if len(res.Values) == 0 {
				t.Errorf("%s produced no values", name)
			}
		})
	}
}

// F4：分類與 compose-compat-plan.md §4 預期表比對。
func TestCompatF4_ClassificationMatchesPlan(t *testing.T) {
	cases := []struct {
		name     string
		wants    []expectField
		notWants []expectField
	}{
		{
			name:  "nginx",
			wants: []expectField{{Field: "image", Status: StatusMapped}, {Service: "web", Field: "ports", Status: StatusAdjusted}, {Service: "web", Field: "healthcheck", Status: StatusMapped}},
		},
		{
			// x-hwyuan 經 docker compose config 正規化後被丟棄（見 STATUS 未做清單），
			// 故不預期 x-hwyuan 條目；ports 含變數已解析、具名卷→已調整。
			name:  "wordpress-mysql",
			wants: []expectField{{Service: "wordpress", Field: "ports", Status: StatusAdjusted}, {Service: "wordpress", Field: "volumes(", Status: StatusAdjusted}},
			// 缺陷候選：x-hwyuan 已對應條目不存在（正規化階段丟棄擴充欄位）。
			notWants: []expectField{{Field: "x-hwyuan", Status: StatusMapped}},
		},
		{
			name:  "redis",
			wants: []expectField{{Field: "image", Status: StatusMapped}, {Service: "cache", Field: "ports", Status: StatusAdjusted}, {Service: "cache", Field: "volumes(", Status: StatusAdjusted}},
		},
		{
			name:  "nextcloud",
			wants: []expectField{{Field: "image", Status: StatusMapped}, {Field: "ports", Status: StatusAdjusted}},
		},
		{
			// 絕對宿主路徑 mount → 已調整；environment 大量變數 → 提醒或已對應。
			name:  "gitea",
			wants: []expectField{{Service: "server", Field: "volumes(/", Status: StatusAdjusted}},
		},
		{
			name:  "postgres",
			wants: []expectField{{Service: "db", Field: "deploy.resources", Status: StatusAdjusted}, {Service: "db", Field: "ports", Status: StatusAdjusted}},
		},
		{
			name:  "mongo",
			wants: []expectField{{Field: "ports", Status: StatusAdjusted}, {Field: "healthcheck", Status: StatusMapped}},
		},
		{
			name:  "minio",
			wants: []expectField{{Field: "ports", Status: StatusAdjusted}, {Field: "command", Status: StatusMapped}},
		},
		{
			// docker.sock mount：converter 明示「已調整」，不得誤判為已對應（§4 缺陷判準）。
			name:     "traefik",
			wants:    []expectField{{Service: "reverse-proxy", Field: "volumes(/var/run/docker.sock)", Status: StatusAdjusted}},
			notWants: []expectField{{Service: "reverse-proxy", Field: "volumes(/var/run/docker.sock)", Status: StatusMapped}},
		},
		{
			name:  "grafana-prometheus",
			wants: []expectField{{Field: "ports", Status: StatusAdjusted}, {Field: "volumes(", Status: StatusAdjusted}},
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			res := convertCompatFixture(t, tc.name)
			check(t, res, tc.wants, tc.notWants)
		})
	}
}

// F5：缺變數清單——fixture 2 的 ${WEB_PORT:-8080} 有預設值，不得列入 missing。
func TestCompatF5_MissingVars(t *testing.T) {
	summary := loadCompatSummary(t)
	if mv, ok := summary.Fixtures["wordpress-mysql"]; ok {
		if len(mv.MissingVars) != 0 {
			t.Errorf("wordpress-mysql missing_vars should be empty (WEB_PORT has default), got %v", mv.MissingVars)
		}
	} else {
		t.Fatalf("wordpress-mysql not in summary")
	}
	for name, info := range summary.Fixtures {
		if len(info.MissingVars) != 0 {
			t.Errorf("%s missing_vars = %v", name, info.MissingVars)
		}
	}
	// converter 端也不得回報未解析變數（compose config 已解析 ${VAR:-default}）。
	for _, name := range []string{"wordpress-mysql", "gitea", "minio"} {
		res := convertCompatFixture(t, name)
		if len(res.MissingVariables) != 0 {
			t.Errorf("%s converter MissingVariables = %v", name, res.MissingVariables)
		}
	}
}

// 整合：docker-run-parser → dispatch-engine 管線不在本測試範圍；
// 此處驗證 converter 端到端（檔案 → ComposeConfig → values + 報告）與既有 demo fixture 一致。
func TestCompatEndToEndValuesShape(t *testing.T) {
	res := convertCompatFixture(t, "nginx")
	vals, ok := res.Values["web"]
	if !ok {
		t.Fatalf("nginx values missing service web: %v", res.Values)
	}
	if _, hasImage := vals["image"]; !hasImage {
		t.Errorf("nginx web values lack image: %v", vals)
	}
	if res.StackName != "fixture-nginx" {
		t.Errorf("stack name = %q, want fixture-nginx", res.StackName)
	}
}
