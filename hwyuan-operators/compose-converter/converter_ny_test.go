package converter

// WORKPKG-NY（任務 1.57 × 1.36a 聯動）：image 直通契約測試。
//
// 1.57 DoD：「每個映像走 1.36 的解析與匯入」。converter 把 compose 的 image
// 引用原樣寫入 values["image"]，下游 image-importer（1.36a）以其為 ImportRequest
// 的 source 素材（Python 側對應 tests/test_linkage_157.py）。
// 本測試鎖住該契約，防止兩側各自演化導致聯動中斷：
//   - 有 image 的服務：values["image"] 必存在且與 compose 原文逐字相同；
//   - image 必非空、不含空白（importer 的 SOURCE_RE 不接受空白）；
//   - 無 image 的服務：values 不得憑空產生 image 欄位。

import (
	"encoding/json"
	"os"
	"strings"
	"testing"
)

func TestImagePassthroughContract(t *testing.T) {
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
		t.Fatalf("demo fixture should not be blocked: %+v", res.Report)
	}

	withImage := 0
	for name, svc := range cfg.Services {
		vals, ok := res.Values[name]
		if !ok {
			t.Errorf("service %q: values missing", name)
			continue
		}
		got, present := vals["image"]
		if svc.Image == "" {
			if present {
				t.Errorf("service %q: compose has no image but values contain image=%v", name, got)
			}
			continue
		}
		withImage++
		gotStr, isString := got.(string)
		if !isString {
			t.Errorf("service %q: values[image] is not a string: %T(%v)", name, got, got)
			continue
		}
		if gotStr != svc.Image {
			t.Errorf("service %q: image passthrough broken: values=%q compose=%q", name, gotStr, svc.Image)
		}
		if gotStr == "" || strings.TrimSpace(gotStr) != gotStr {
			t.Errorf("service %q: image reference must be non-empty and whitespace-free: %q", name, gotStr)
		}
	}
	if withImage == 0 {
		t.Errorf("fixture regression: demo-stack.json has no service with image; linkage test would be vacuous")
	}

	// 供 Python 側（image-importer/tests/test_linkage_157.py）比對的契約摘要。
	refs := make([]string, 0, len(res.Values))
	for name := range cfg.Services {
		if v, ok := res.Values[name]["image"].(string); ok && v != "" {
			refs = append(refs, v)
		}
	}
	t.Logf("image contract refs (verbatim from compose): %v", refs)
}

// 私有 registry＋自簽 CA 的映像引用（介面定義 17 允許 tenant 自建 registry 來源）
// 同樣直通；1.36a 據此走 tenants/<租戶>/mirror/ 與 SSL_CERT_FILE 前綴路徑。
func TestImagePassthroughPrivateRegistry(t *testing.T) {
	cfg := &ComposeConfig{
		Name: "privatest",
		Services: map[string]ServiceConfig{
			"app": {Image: "registry.corp.example/team/app:2.1.0"},
		},
	}
	res := Convert(cfg)
	got, ok := res.Values["app"]["image"].(string)
	if !ok || got != "registry.corp.example/team/app:2.1.0" {
		t.Errorf("private registry image must pass through verbatim, got %q (ok=%v)", got, ok)
	}
	if strings.ContainsAny(got, " \t") {
		t.Errorf("image reference must not contain whitespace: %q", got)
	}
}