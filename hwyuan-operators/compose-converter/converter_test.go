package converter

import (
	"encoding/json"
	"testing"
)

const fullFixture = `{
  "name": "demo-stack",
  "services": {
    "web": {
      "image": "nginx:1.27",
      "ports": [
        {"target": 80, "published": "8080", "protocol": "tcp"},
        {"target": 9000, "published": "9000", "protocol": "tcp"}
      ],
      "environment": {"APP_MODE": "production", "DB_URL": "postgres://${DB_HOST}:5432/app"},
      "depends_on": {"db": {"condition": "service_healthy"}},
      "healthcheck": {"test": ["CMD", "curl", "-f", "http://localhost/"], "interval": "30s", "retries": 3},
      "volumes": [{"type": "bind", "source": "./nginx.conf", "target": "/etc/nginx/nginx.conf", "read_only": true}],
      "networks": {"frontend": {"aliases": ["web-alias"]}},
      "labels": {"com.example": "x"},
      "x-hwyuan": {"plan": "starter", "subdomain": "demo"}
    },
    "db": {
      "image": "postgres:16",
      "volumes": [{"type": "volume", "source": "pgdata", "target": "/var/lib/postgresql/data"}],
      "deploy": {"replicas": 1, "resources": {"limits": {"memory": "512M"}, "reservations": {"cpus": "0.25", "memory": "256M"}}},
      "restart": "always"
    }
  },
  "volumes": {"pgdata": {}},
  "networks": {"frontend": {}}
}`

func mustParse(t *testing.T, raw string) *ComposeConfig {
	t.Helper()
	var cfg ComposeConfig
	if err := json.Unmarshal([]byte(raw), &cfg); err != nil {
		t.Fatalf("parse fixture: %v", err)
	}
	return &cfg
}

func findEntry(report []ReportEntry, service, field string, status ReportStatus) *ReportEntry {
	for i, e := range report {
		if e.Service == service && e.Field == field && e.Status == status {
			return &report[i]
		}
	}
	return nil
}

// 1. ports 推測：常見埠 → http、其他 → tcp、主機埠不使用
func TestPortsInference(t *testing.T) {
	cfg := mustParse(t, fullFixture)
	res := Convert(cfg)

	web := res.Values["web"]
	expose, ok := web["expose"].([]map[string]any)
	if !ok || len(expose) != 2 {
		t.Fatalf("web expose = %v", web["expose"])
	}
	if expose[0]["port"] != 80 || expose[0]["expose"] != "http" {
		t.Errorf("port 80 → %v, want http", expose[0])
	}
	if expose[1]["port"] != 9000 || expose[1]["expose"] != "tcp" {
		t.Errorf("port 9000 → %v, want tcp", expose[1])
	}
	if findEntry(res.Report, "web", "ports", StatusAdjusted) == nil {
		t.Error("expected ports 已調整 entry")
	}
}

// 2. x-hwyuan 覆寫 ports 類型與平台擴充欄位
func TestXHwyuanOverride(t *testing.T) {
	raw := `{
      "name": "s",
      "services": {"api": {
        "image": "api:1",
        "ports": [{"target": 9000, "protocol": "tcp"}],
        "x-hwyuan": {"ports": {"9000": "http"}, "plan": "pro", "autoscaling": {"min": 2, "max": 5}, "rebalance": {"enabled": true}}
      }}
    }`
	res := Convert(mustParse(t, raw))
	api := res.Values["api"]

	expose := api["expose"].([]map[string]any)
	if expose[0]["expose"] != "http" {
		t.Errorf("x-hwyuan.ports override failed: %v", expose[0])
	}
	if api["plan"] != "pro" {
		t.Errorf("plan = %v", api["plan"])
	}
	if api["autoscaling"] == nil || api["rebalance"] == nil {
		t.Errorf("autoscaling/rebalance missing: %v", api)
	}
	if findEntry(res.Report, "api", "x-hwyuan.plan", StatusMapped) == nil {
		t.Error("expected x-hwyuan.plan 已對應 entry")
	}
}

// 3. 缺少變數：${DB_HOST} 列入 MissingVariables 並回報提醒
func TestMissingVariables(t *testing.T) {
	res := Convert(mustParse(t, fullFixture))
	found := false
	for _, v := range res.MissingVariables {
		if v == "DB_HOST" {
			found = true
		}
	}
	if !found {
		t.Errorf("MissingVariables = %v, want DB_HOST", res.MissingVariables)
	}
	if findEntry(res.Report, "web", "environment.DB_URL", StatusNoted) == nil {
		t.Error("expected environment.DB_URL 提醒 entry")
	}
}

// 4. build: → 阻擋，且該服務不產生 values
func TestBuildBlocked(t *testing.T) {
	raw := `{"name": "s", "services": {"app": {"build": {"context": "."}, "image": "app:latest"}}}`
	res := Convert(mustParse(t, raw))
	if !res.Blocked {
		t.Fatal("expected Blocked")
	}
	if _, ok := res.Values["app"]; ok {
		t.Error("blocked service must not produce values")
	}
	if findEntry(res.Report, "app", "build", StatusBlocked) == nil {
		t.Error("expected build 阻擋 entry")
	}
}

// 5. 具名卷 → PVC（已調整）；匿名卷 → emptyDir（已對應）
func TestNamedAndAnonymousVolumes(t *testing.T) {
	cfg := mustParse(t, fullFixture)
	res := Convert(cfg)

	db := res.Values["db"]
	vols, ok := db["volumes"].([]map[string]any)
	if !ok || len(vols) != 1 {
		t.Fatalf("db volumes = %v", db["volumes"])
	}
	if vols[0]["type"] != "persistent" || vols[0]["claim"] != "db-pgdata" {
		t.Errorf("named volume → %v, want persistent PVC db-pgdata", vols[0])
	}
	if findEntry(res.Report, "db", "volumes(pgdata)", StatusAdjusted) == nil {
		t.Error("expected 具名卷 已調整 entry")
	}

	// 匿名卷
	raw := `{"name":"s","services":{"a":{"image":"x","volumes":["/data"]}}}`
	res2 := Convert(mustParse(t, raw))
	vols2 := res2.Values["a"]["volumes"].([]map[string]any)
	if vols2[0]["type"] != "emptyDir" {
		t.Errorf("anonymous volume → %v, want emptyDir", vols2[0])
	}
}

// 6. depends_on：service_healthy → sync wave；restart: true → 提醒
func TestDependsOn(t *testing.T) {
	raw := `{
      "name": "s",
      "services": {
        "web": {"image": "w", "depends_on": {"db": {"condition": "service_healthy", "restart": true}}},
        "db": {"image": "d"}
      }
    }`
	res := Convert(mustParse(t, raw))
	web := res.Values["web"]
	deps, ok := web["dependsOn"].(map[string]any)
	if !ok || deps["db"] != "service_healthy" {
		t.Fatalf("dependsOn = %v", web["dependsOn"])
	}
	if findEntry(res.Report, "web", "depends_on.db", StatusMapped) == nil {
		t.Error("expected depends_on 已對應 entry")
	}
	if findEntry(res.Report, "web", "depends_on.db.restart", StatusNoted) == nil {
		t.Error("expected restart 提醒 entry")
	}
}

// 7. service_completed_successfully 依賴 → 轉成 Job
func TestCompletedSuccessfullyBecomesJob(t *testing.T) {
	raw := `{
      "name": "s",
      "services": {
        "runner": {"image": "r", "depends_on": {"init": {"condition": "service_completed_successfully"}}},
        "init": {"image": "i", "restart": "no"}
      }
    }`
	res := Convert(mustParse(t, raw))
	deps := res.Values["runner"]["dependsOn"].(map[string]any)
	if deps["init"] != "job" {
		t.Errorf("dependsOn init = %v, want job", deps["init"])
	}
	if res.Values["init"]["restartPolicy"] == nil {
		// restart: no → 提醒轉 Job（不設 restartPolicy Always）
		if findEntry(res.Report, "init", "restart", StatusAdjusted) == nil {
			t.Error("expected restart: no 已調整 entry")
		}
	}
}

// 8. external 網路 → 阻擋；volumes_from → 阻擋；external secret → 阻擋
func TestBlockedConstructs(t *testing.T) {
	raw := `{
      "name": "s",
      "services": {
        "a": {"image": "a", "networks": {"extnet": {}}},
        "b": {"image": "b", "volumes_from": ["a"]},
        "c": {"image": "c", "secrets": [{"source": "extsecret"}]}
      },
      "networks": {"extnet": {"external": true}},
      "secrets": {"extsecret": {"external": true}}
    }`
	res := Convert(mustParse(t, raw))
	if !res.Blocked {
		t.Fatal("expected Blocked")
	}
	for _, svc := range []string{"a", "b", "c"} {
		if _, ok := res.Values[svc]; ok {
			t.Errorf("blocked service %s must not produce values", svc)
		}
	}
	if findEntry(res.Report, "", "networks.extnet.external", StatusBlocked) == nil {
		t.Error("expected external network 阻擋 entry")
	}
	if findEntry(res.Report, "b", "volumes_from", StatusBlocked) == nil {
		t.Error("expected volumes_from 阻擋 entry")
	}
	if findEntry(res.Report, "", "secrets.extsecret.external", StatusBlocked) == nil {
		t.Error("expected external secret 阻擋 entry")
	}
}

// 9. /var/run/docker.sock → 私有 dind（已調整）；絕對宿主路徑 → hostPath 提醒調整
func TestHostMounts(t *testing.T) {
	raw := `{
      "name": "s",
      "services": {
        "docker": {"image": "d", "volumes": [{"type": "bind", "source": "/var/run/docker.sock", "target": "/var/run/docker.sock"}]},
        "logs": {"image": "l", "volumes": [{"type": "bind", "source": "/var/log/app", "target": "/var/log/app"}]}
      }
    }`
	res := Convert(mustParse(t, raw))
	if res.Values["docker"]["runOptions"].(map[string]any)["dockerSocket"] != true {
		t.Errorf("docker socket → %v", res.Values["docker"])
	}
	if findEntry(res.Report, "docker", "volumes(/var/run/docker.sock)", StatusAdjusted) == nil {
		t.Error("expected docker.sock 已調整 entry")
	}
	logsVols := res.Values["logs"]["volumes"].([]map[string]any)
	if logsVols[0]["type"] != "hostPath" {
		t.Errorf("absolute host path → %v, want hostPath", logsVols[0])
	}
}

// 10. 相對路徑掛載 → ConfigMap＋volume-seed（已調整）
func TestRelativeBindMount(t *testing.T) {
	res := Convert(mustParse(t, fullFixture))
	vols := res.Values["web"]["volumes"].([]map[string]any)
	if vols[0]["type"] != "configFile" || vols[0]["source"] != "./nginx.conf" {
		t.Errorf("relative bind → %v, want configFile", vols[0])
	}
	if findEntry(res.Report, "web", "volumes(./nginx.conf)", StatusAdjusted) == nil {
		t.Error("expected 相對路徑掛載 已調整 entry")
	}
}

// 11. GPU（gpus 欄位與 reservations.devices）→ 改派專屬節點（已調整）
func TestGpuReassignment(t *testing.T) {
	raw := `{
      "name": "s",
      "services": {
        "train": {"image": "t", "gpus": [{"capabilities": [["gpu"]]}]},
        "infer": {"image": "i", "deploy": {"resources": {"reservations": {"devices": [{"driver": "nvidia", "count": 1}]}}}}
      }
    }`
	res := Convert(mustParse(t, raw))
	for _, svc := range []string{"train", "infer"} {
		ns := res.Values[svc]["nodeSelector"].(map[string]string)
		if ns["node-restriction.kubernetes.io/pool"] != "dedicated" {
			t.Errorf("%s nodeSelector = %v", svc, ns)
		}
		if findEntry(res.Report, svc, "gpus", StatusAdjusted) == nil {
			t.Errorf("%s: expected gpus 已調整 entry", svc)
		}
	}
}

// 12. 提醒類欄位：labels、logging、deploy.placement、mode: global、update_config
func TestNotedFields(t *testing.T) {
	raw := `{
      "name": "s",
      "services": {"a": {
        "image": "a",
        "labels": {"k": "v"},
        "logging": {"driver": "syslog"},
        "deploy": {"placement": {}, "mode": "global", "update_config": {"parallelism": 2}}
      }}
    }`
	res := Convert(mustParse(t, raw))
	for _, field := range []string{"labels", "logging", "deploy.placement", "deploy.mode", "deploy.update_config"} {
		if findEntry(res.Report, "a", field, StatusNoted) == nil {
			t.Errorf("expected %s 提醒 entry", field)
		}
	}
}

// 13. 基本欄位直接對應：image、command、working_dir、healthcheck、replicas、deploy.resources
func TestBasicFieldMapping(t *testing.T) {
	raw := `{
      "name": "s",
      "services": {"a": {
        "image": "alpine:3",
        "command": ["sh", "-c", "echo hi"],
        "working_dir": "/app",
        "user": "1000",
        "healthcheck": {"test": "CMD-SHELL", "interval": "1m"},
        "deploy": {"replicas": 3, "resources": {"limits": {"memory": "1G"}}}
      }}
    }`
	res := Convert(mustParse(t, raw))
	a := res.Values["a"]
	if a["image"] != "alpine:3" || a["workingDir"] != "/app" || a["user"] != "1000" {
		t.Errorf("basic fields: %v", a)
	}
	if a["replicas"] != 3 {
		t.Errorf("replicas = %v", a["replicas"])
	}
	if res.Values["a"]["healthcheck"] == nil {
		t.Error("healthcheck missing")
	}
	for _, f := range []string{"image", "command", "working_dir", "user", "healthcheck", "deploy.replicas"} {
		if findEntry(res.Report, "a", f, StatusMapped) == nil {
			t.Errorf("expected %s 已對應 entry", f)
		}
	}
}

// 14. network_mode: service:<名稱> → sidecar（已對應）
func TestNetworkModeServiceSidecar(t *testing.T) {
	raw := `{
      "name": "s",
      "services": {
        "main": {"image": "m"},
        "side": {"image": "s", "network_mode": "service:main"}
      }
    }`
	res := Convert(mustParse(t, raw))
	if res.Values["side"]["sidecarOf"] != "main" {
		t.Errorf("sidecarOf = %v", res.Values["side"]["sidecarOf"])
	}
	if findEntry(res.Report, "side", "network_mode", StatusMapped) == nil {
		t.Error("expected network_mode 已對應 entry")
	}
}

// 15. docker run 對應欄位：read_only、init、cap_add、shm_size、extra_hosts、hostname
func TestDockerRunOptions(t *testing.T) {
	raw := `{
      "name": "s",
      "services": {"a": {
        "image": "a",
        "read_only": true,
        "init": true,
        "cap_add": ["NET_ADMIN"],
        "shm_size": "64mb",
        "extra_hosts": ["example:1.2.3.4"],
        "hostname": "myhost"
      }}
    }`
	res := Convert(mustParse(t, raw))
	a := res.Values["a"]
	if a["readOnlyRootFilesystem"] != true || a["shareProcessNamespace"] != true {
		t.Errorf("run options: %v", a)
	}
	if a["hostname"] != "myhost" {
		t.Errorf("hostname = %v", a["hostname"])
	}
	ro := a["runOptions"].(map[string]any)
	if ro["shmSize"] != "64mb" {
		t.Errorf("shmSize = %v", ro["shmSize"])
	}
	caps, _ := ro["capAdd"].([]string)
	if len(caps) != 1 || caps[0] != "NET_ADMIN" {
		t.Errorf("capAdd = %v", ro["capAdd"])
	}
}

// 16. top-level name → 堆疊名稱（已對應）
func TestStackName(t *testing.T) {
	res := Convert(mustParse(t, fullFixture))
	if res.StackName != "demo-stack" {
		t.Errorf("StackName = %q", res.StackName)
	}
	if findEntry(res.Report, "", "name", StatusMapped) == nil {
		t.Error("expected name 已對應 entry")
	}
}
