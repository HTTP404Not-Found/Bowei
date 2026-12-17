package converter

import "testing"

// 任務 1.57 LW：〈介面定義 17〉剩餘欄位補填測試。
// 涵蓋：scale、legacy cpus／mem_limit／mem_reservation、jobs（triggers.manual／
// triggers.schedule.cron）、pre_start（per_replica 分流）、post_start／pre_stop
// （lifecycle hook）、提醒類（pull_policy、provider、isolation、oom_score_adj、
// mac_address、blkio_config）、遠端 include／extends 阻擋與本機 extends 已對應。
// links／os:windows／ulimits／pid·ipc 由 converter_aq_test.go 覆蓋（任務 1.57 AQ）。

const scaleFixture = `{
  "name": "scale-stack",
  "services": {
    "app": {"image": "example/app:1.0", "scale": 3}
  }
}`

const scaleAndReplicasFixture = `{
  "name": "scale-both-stack",
  "services": {
    "app": {"image": "example/app:1.0", "scale": 5, "deploy": {"replicas": 2}}
  }
}`

const legacyResourcesFixture = `{
  "name": "legacy-stack",
  "services": {
    "app": {"image": "example/app:1.0", "cpus": "0.5", "mem_limit": "512m", "mem_reservation": "256m"}
  }
}`

const legacyResourcesConflictFixture = `{
  "name": "legacy-conflict-stack",
  "services": {
    "app": {
      "image": "example/app:1.0",
      "cpus": "2",
      "deploy": {"resources": {"limits": {"cpus": "1"}}}
    }
  }
}`

const jobsFixture = `{
  "name": "jobs-stack",
  "services": {
    "app": {"image": "example/app:1.0"}
  },
  "jobs": {
    "migrate": {
      "image": "example/migrate:1.0",
      "command": ["migrate", "up"],
      "triggers": {"manual": true}
    },
    "sync": {
      "image": "example/sync:1.0",
      "environment": {"CRON_TZ": "Asia/Taipei"},
      "triggers": {"schedule": [{"cron": "*/5 * * * *", "timezone": "Asia/Taipei", "concurrency": "queue", "missed_fires": "skip"}]}
    }
  }
}`

const preStartFixture = `{
  "name": "prestart-stack",
  "services": {
    "app": {
      "image": "example/app:1.0",
      "pre_start": [
        {"command": ["sh", "-c", "first"], "per_replica": true},
        {"command": ["sh", "-c", "once"], "per_replica": false},
        {"command": ["sh", "-c", "third"]}
      ]
    }
  }
}`

const lifecycleFixture = `{
  "name": "lifecycle-stack",
  "services": {
    "app": {
      "image": "example/app:1.0",
      "post_start": [{"command": ["sh", "-c", "echo started"]}],
      "pre_stop": [{"command": ["sh", "-c", "echo stopping"]}]
    }
  }
}`

const reminderLWFixture = `{
  "name": "reminder-lw-stack",
  "services": {
    "app": {
      "image": "example/app:1.0",
      "pull_policy": "always",
      "provider": "azure",
      "isolation": "hyperv",
      "oom_score_adj": 500,
      "mac_address": "02:42:ac:11:00:02",
      "blkio_config": {"weight": 500}
    }
  }
}`

const remoteIncludeFixture = `{
  "name": "include-stack",
  "services": {
    "app": {"image": "example/app:1.0"}
  },
  "include": {"path": "https://example.com/other.yml"}
}`

const remoteExtendsFixture = `{
  "name": "extends-stack",
  "services": {
    "app": {
      "image": "example/app:1.0",
      "extends": {"file": "https://example.com/base.yml", "service": "base"}
    }
  }
}`

const localExtendsFixture = `{
  "name": "extends-local-stack",
  "services": {
    "app": {
      "image": "example/app:1.0",
      "extends": {"service": "base"}
    }
  }
}`

func TestScaleMapped(t *testing.T) {
	res := Convert(mustParse(t, scaleFixture))
	if res.Blocked {
		t.Fatalf("expected not blocked, got blocked")
	}
	if got := res.Values["app"]["replicas"]; got != 3 {
		t.Errorf("scale 3 → replicas 3, got %v", got)
	}
	if findEntry(res.Report, "app", "scale", StatusMapped) == nil {
		t.Errorf("expected scale → 已對應 report entry")
	}
}

func TestDeployReplicasTakesPriorityOverScale(t *testing.T) {
	res := Convert(mustParse(t, scaleAndReplicasFixture))
	if got := res.Values["app"]["replicas"]; got != 2 {
		t.Errorf("deploy.replicas 應優先於 scale，got %v", got)
	}
	if e := findEntry(res.Report, "app", "scale", StatusMapped); e != nil {
		t.Errorf("deploy.replicas 存在時 scale 不應另記已對應")
	}
}

func TestLegacyResourcesMapped(t *testing.T) {
	res := Convert(mustParse(t, legacyResourcesFixture))
	if res.Blocked {
		t.Fatalf("expected not blocked, got blocked")
	}
	v := res.Values["app"]
	resources, ok := v["resources"].(map[string]any)
	if !ok {
		t.Fatalf("expected resources key in values, got %T", v["resources"])
	}
	limits, ok := resources["limits"].(map[string]string)
	if !ok {
		t.Fatalf("expected limits map, got %T", resources["limits"])
	}
	if limits["cpus"] != "0.5" || limits["memory"] != "512m" {
		t.Errorf("limits 錯誤：%v", limits)
	}
	requests, ok := resources["requests"].(map[string]string)
	if !ok {
		t.Fatalf("expected requests map, got %T", resources["requests"])
	}
	if requests["memory"] != "256m" {
		t.Errorf("requests.memory 錯誤：%v", requests)
	}
	for _, field := range []string{"cpus", "mem_limit", "mem_reservation"} {
		if findEntry(res.Report, "app", field, StatusAdjusted) == nil {
			t.Errorf("expected %s → 已調整 report entry", field)
		}
	}
}

func TestLegacyResourcesDeployWins(t *testing.T) {
	res := Convert(mustParse(t, legacyResourcesConflictFixture))
	resources, ok := res.Values["app"]["resources"].(map[string]any)
	if !ok {
		t.Fatalf("expected resources key in values")
	}
	limits, ok := resources["limits"].(map[string]string)
	if !ok {
		t.Fatalf("expected limits map, got %T", resources["limits"])
	}
	if limits["cpus"] != "1" {
		t.Errorf("deploy.resources 同名鍵應優先，got %v", limits["cpus"])
	}
}

func TestJobsManualAndCron(t *testing.T) {
	res := Convert(mustParse(t, jobsFixture))
	if res.Blocked {
		t.Fatalf("expected not blocked, got blocked")
	}
	migrate := res.Values["migrate"]
	if migrate["mode"] != "job" {
		t.Errorf("triggers.manual → mode: job，got %v", migrate["mode"])
	}
	if migrate["image"] != "example/migrate:1.0" {
		t.Errorf("job image 錯誤：%v", migrate["image"])
	}
	cmd, ok := migrate["command"].([]any)
	if !ok || len(cmd) != 2 || cmd[0] != "migrate" || cmd[1] != "up" {
		t.Errorf("job command 錯誤：%v", migrate["command"])
	}
	sync := res.Values["sync"]
	if sync["mode"] != "cronjob" {
		t.Errorf("triggers.schedule → mode: cronjob，got %v", sync["mode"])
	}
	if sync["schedule"] != "*/5 * * * *" {
		t.Errorf("schedule 錯誤：%v", sync["schedule"])
	}
	env, ok := sync["env"].(map[string]string)
	if !ok || env["CRON_TZ"] != "Asia/Taipei" {
		t.Errorf("job environment 錯誤：%v", sync["env"])
	}
	if findEntry(res.Report, "migrate", "jobs", StatusMapped) == nil {
		t.Errorf("expected migrate jobs → 已對應 report entry")
	}
	if findEntry(res.Report, "sync", "jobs", StatusMapped) == nil {
		t.Errorf("expected sync jobs → 已對應 report entry")
	}
}

func TestPreStartInitContainersAndPreSync(t *testing.T) {
	res := Convert(mustParse(t, preStartFixture))
	if res.Blocked {
		t.Fatalf("expected not blocked, got blocked")
	}
	v := res.Values["app"]
	inits, ok := v["initContainers"].([]map[string]any)
	if !ok || len(inits) != 1 {
		t.Fatalf("expected 1 initContainer（per_replica: true），got %v", v["initContainers"])
	}
	// per_replica: true → initContainers；未宣告（Docker 預設 false）與 false → PreSync Job
	firstCmd, _ := inits[0]["command"].([]any)
	if len(firstCmd) == 0 || firstCmd[len(firstCmd)-1] != "first" {
		t.Errorf("initContainers 第 1 個應為 first：%v", inits[0])
	}
	if _, has := inits[0]["per_replica"]; has {
		t.Errorf("initContainers 不應保留 per_replica 鍵")
	}
	preSync, ok := v["preSyncJob"].(map[string]any)
	if !ok {
		t.Fatalf("expected preSyncJob key（per_replica: false／未宣告 → 部署前一次的 Job），got %T", v["preSyncJob"])
	}
	steps, ok := preSync["steps"].([]map[string]any)
	if !ok || len(steps) != 2 {
		t.Fatalf("expected 2 preSync steps（once＋third，依宣告順序），got %v", preSync["steps"])
	}
	onceCmd, _ := steps[0]["command"].([]any)
	if len(onceCmd) == 0 || onceCmd[len(onceCmd)-1] != "once" {
		t.Errorf("preSync step 1 應為 once：%v", steps[0])
	}
	thirdCmd, _ := steps[1]["command"].([]any)
	if len(thirdCmd) == 0 || thirdCmd[len(thirdCmd)-1] != "third" {
		t.Errorf("preSync step 2 應為 third：%v", steps[1])
	}
	if findEntry(res.Report, "app", "pre_start", StatusMapped) == nil {
		t.Errorf("expected pre_start → 已對應 report entry")
	}
}

func TestPreStartStepInheritsImage(t *testing.T) {
	fixture := `{
      "name": "prestart-image-stack",
      "services": {
        "app": {
          "image": "example/app:1.0",
          "pre_start": [{"command": ["sh", "-c", "warmup"], "per_replica": true}]
        }
      }
    }`
	res := Convert(mustParse(t, fixture))
	inits := res.Values["app"]["initContainers"].([]map[string]any)
	if inits[0]["image"] != "example/app:1.0" {
		t.Errorf("step 省略 image 應繼承父服務 image，got %v", inits[0]["image"])
	}
}

func TestLifecycleHooks(t *testing.T) {
	res := Convert(mustParse(t, lifecycleFixture))
	if res.Blocked {
		t.Fatalf("expected not blocked, got blocked")
	}
	lc, ok := res.Values["app"]["lifecycle"].(map[string]any)
	if !ok {
		t.Fatalf("expected lifecycle key, got %T", res.Values["app"]["lifecycle"])
	}
	if lc["postStart"] == nil {
		t.Errorf("expected postStart hook")
	}
	if lc["preStop"] == nil {
		t.Errorf("expected preStop hook")
	}
	if findEntry(res.Report, "app", "post_start", StatusMapped) == nil {
		t.Errorf("expected post_start → 已對應 report entry")
	}
	if findEntry(res.Report, "app", "pre_stop", StatusMapped) == nil {
		t.Errorf("expected pre_stop → 已對應 report entry")
	}
}

func TestReminderLWFieldsNoted(t *testing.T) {
	res := Convert(mustParse(t, reminderLWFixture))
	if res.Blocked {
		t.Errorf("提醒類欄位不應阻擋")
	}
	for _, field := range []string{"pull_policy", "provider", "isolation", "oom_score_adj", "mac_address", "blkio_config"} {
		if findEntry(res.Report, "app", field, StatusNoted) == nil {
			t.Errorf("expected %s → 提醒 report entry", field)
		}
	}
}

func TestRemoteIncludeBlocked(t *testing.T) {
	res := Convert(mustParse(t, remoteIncludeFixture))
	if !res.Blocked {
		t.Fatalf("remote include 應阻擋")
	}
	if findEntry(res.Report, "", "include", StatusBlocked) == nil {
		t.Errorf("expected include → 阻擋 report entry")
	}
}

func TestRemoteExtendsBlocked(t *testing.T) {
	res := Convert(mustParse(t, remoteExtendsFixture))
	if !res.Blocked {
		t.Fatalf("remote extends 應阻擋")
	}
	if findEntry(res.Report, "app", "extends", StatusBlocked) == nil {
		t.Errorf("expected extends → 阻擋 report entry")
	}
	if _, ok := res.Values["app"]; ok {
		t.Errorf("blocked 服務不應產生 values")
	}
}

func TestLocalExtendsMapped(t *testing.T) {
	res := Convert(mustParse(t, localExtendsFixture))
	if res.Blocked {
		t.Errorf("本機 extends 不應阻擋（由正規化階段處理）")
	}
	if findEntry(res.Report, "app", "extends", StatusMapped) == nil {
		t.Errorf("expected extends → 已對應 report entry")
	}
}

func TestLWBackwardCompatible(t *testing.T) {
	res := Convert(mustParse(t, fullFixture))
	if res.Blocked {
		t.Fatalf("existing fixture 不應被 LW 新欄位邏輯阻擋")
	}
	if len(res.Values) != 2 {
		t.Errorf("existing fixture 應只有 web／db 兩個 values，got %d", len(res.Values))
	}
	for name, v := range res.Values {
		for _, key := range []string{"initContainers", "preSyncJob", "lifecycle"} {
			if _, ok := v[key]; ok {
				t.Errorf("service %s 不應出現新鍵 %s", name, key)
			}
		}
	}
}
