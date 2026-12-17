package converter

import "testing"

// 任務 1.57：介面定義表補填 links / os: windows / ulimits（＋pid/ipc host）。

const linksFixture = `{
  "name": "aq-links",
  "services": {
    "web": {
      "image": "nginx:1.27",
      "links": ["db:database", "cache"]
    },
    "db": {"image": "postgres:16"},
    "cache": {"image": "redis:7"}
  }
}`

const ulimitsFixture = `{
  "name": "aq-ulimits",
  "services": {
    "app": {
      "image": "app:1",
      "ulimits": {"nofile": {"soft": 1024, "hard": 4096}, "nproc": 512}
    }
  }
}`

const windowsFixture = `{
  "name": "aq-windows",
  "services": {
    "win": {
      "image": "mcr.microsoft.com/windows/servercore:ltsc2022",
      "os": "windows",
      "volumes": [{"type": "bind", "source": "/var/run/docker.sock", "target": "C:\\ProgramData\\docker.sock"}]
    }
  }
}`

const windowsPrivilegedFixture = `{
  "name": "aq-win-priv",
  "services": {
    "win": {
      "image": "mcr.microsoft.com/windows/servercore:ltsc2022",
      "os": "windows",
      "privileged": true
    }
  }
}`

const pidIpcFixture = `{
  "name": "aq-hostns",
  "services": {
    "mon": {
      "image": "monitor:1",
      "pid": "host",
      "ipc": "host"
    }
  }
}`

// links → linkedServices（含 alias 解析）＋已對應報告
func TestLinksMapped(t *testing.T) {
	res := Convert(mustParse(t, linksFixture))
	web := res.Values["web"]
	links, ok := web["linkedServices"].([]map[string]any)
	if !ok || len(links) != 2 {
		t.Fatalf("web linkedServices = %v", web["linkedServices"])
	}
	if links[0]["service"] != "db" || links[0]["alias"] != "database" {
		t.Errorf("links[0] = %v, want service=db alias=database", links[0])
	}
	if links[1]["service"] != "cache" {
		t.Errorf("links[1] = %v, want service=cache（無 alias）", links[1])
	}
	if _, hasAlias := links[1]["alias"]; hasAlias {
		t.Errorf("links[1] 不應有 alias 欄位: %v", links[1])
	}
	if findEntry(res.Report, "web", "links", StatusMapped) == nil {
		t.Error("expected links 已對應 entry")
	}
	if res.Blocked {
		t.Error("links 不應造成阻擋")
	}
}

// ulimits → runOptions.ulimits＋已對應報告
func TestUlimitsMapped(t *testing.T) {
	res := Convert(mustParse(t, ulimitsFixture))
	app := res.Values["app"]
	runOptions, ok := app["runOptions"].(map[string]any)
	if !ok {
		t.Fatalf("app runOptions = %v", app["runOptions"])
	}
	ulimits, ok := runOptions["ulimits"].(map[string]any)
	if !ok {
		t.Fatalf("runOptions.ulimits = %v", runOptions["ulimits"])
	}
	nofile, ok := ulimits["nofile"].(map[string]any)
	if !ok || nofile["soft"] != float64(1024) || nofile["hard"] != float64(4096) {
		t.Errorf("ulimits.nofile = %v", ulimits["nofile"])
	}
	if findEntry(res.Report, "app", "ulimits", StatusMapped) == nil {
		t.Error("expected ulimits 已對應 entry")
	}
}

// os: windows → os/runtimeClassName＋已對應；docker.sock 不產生 dind
func TestOsWindowsMapped(t *testing.T) {
	res := Convert(mustParse(t, windowsFixture))
	win := res.Values["win"]
	if win["os"] != "windows" {
		t.Errorf("os = %v, want windows", win["os"])
	}
	if win["runtimeClassName"] != "windows-2022" {
		t.Errorf("runtimeClassName = %v, want windows-2022", win["runtimeClassName"])
	}
	if findEntry(res.Report, "win", "os", StatusMapped) == nil {
		t.Error("expected os 已對應 entry")
	}
	// 不產生 dind：runOptions 不得有 dockerSocket
	if runOptions, ok := win["runOptions"].(map[string]any); ok {
		if ds, _ := runOptions["dockerSocket"].(bool); ds {
			t.Error("os: windows 不應產生 dind（dockerSocket）")
		}
	}
	e := findEntry(res.Report, "win", "volumes(/var/run/docker.sock)", StatusAdjusted)
	if e == nil {
		t.Error("expected docker.sock 已調整 entry（忽略掛載）")
	}
	if res.Blocked {
		t.Error("windows 一般服務不應造成阻擋")
	}
}

// os: windows + privileged → 阻擋
func TestOsWindowsPrivilegedBlocked(t *testing.T) {
	res := Convert(mustParse(t, windowsPrivilegedFixture))
	if !res.Blocked {
		t.Error("os: windows + privileged 應阻擋")
	}
	if findEntry(res.Report, "win", "privileged", StatusBlocked) == nil {
		t.Error("expected privileged 阻擋 entry")
	}
	if _, ok := res.Values["win"]; ok {
		t.Error("阻擋的服務不應產生 values")
	}
}

// pid: host / ipc: host → hostPID/hostIPC＋已調整（改派專屬節點）
func TestPidIpcHostAdjusted(t *testing.T) {
	res := Convert(mustParse(t, pidIpcFixture))
	mon := res.Values["mon"]
	if mon["hostPID"] != true {
		t.Errorf("hostPID = %v, want true", mon["hostPID"])
	}
	if mon["hostIPC"] != true {
		t.Errorf("hostIPC = %v, want true", mon["hostIPC"])
	}
	if findEntry(res.Report, "mon", "pid: host", StatusAdjusted) == nil {
		t.Error("expected pid: host 已調整 entry")
	}
	if findEntry(res.Report, "mon", "ipc: host", StatusAdjusted) == nil {
		t.Error("expected ipc: host 已調整 entry")
	}
}

// 既有 fixture 不受新欄位影響（無 links/ulimits/os 時行為不變）
func TestNewFieldsBackwardCompatible(t *testing.T) {
	res := Convert(mustParse(t, fullFixture))
	if _, ok := res.Values["web"]["linkedServices"]; ok {
		t.Error("無 links 時不應产生 linkedServices")
	}
	if runOptions, ok := res.Values["web"]["runOptions"].(map[string]any); ok {
		if _, has := runOptions["ulimits"]; has {
			t.Error("無 ulimits 時不應产生 runOptions.ulimits")
		}
	}
	if _, ok := res.Values["web"]["os"]; ok {
		t.Error("無 os 時不應产生 os 欄位")
	}
	if res.Blocked {
		t.Error("fullFixture 不應因新欄位被阻擋")
	}
}