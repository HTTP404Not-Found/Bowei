// Package converter 實作 compose-converter（任務 1.57）。
//
// 輸入：正規化後的 compose JSON（`docker compose config --format json` 的結構，
// 由 compose-normalizer／任務 1.56 產生）。
// 輸出：每個服務對應到 generic-app values，以及依 architecture〈介面定義 17〉
// 分類的轉換報告：「已對應／已調整／提醒／阻擋」。
//
// 規則摘要（介面定義 17）：
//   - build:、external 網路、volumes_from、external secrets/configs、遠端
//     include/extends → 阻擋
//   - ports → 已調整：容器埠推測 HTTP 或 TCP（常見埠），主機埠不使用；
//     可用 x-hwyuan 覆寫
//   - 具名卷、相對路徑掛載、絕對宿主路徑、deploy.resources、gpus、
//     network_mode host 等 → 已調整
//   - deploy.placement、mode: global、update_config、labels、logging 等 → 提醒
//   - 其餘欄位 → 已對應
//   - x-hwyuan（平台擴充）→ 已對應：對外方式、方案、自動擴縮、自動搬移、子網域名稱
//   - environment 中無法解析的 ${VAR} → 列入缺少變數清單
package converter

import (
	"encoding/json"
	"fmt"
	"regexp"
	"sort"
	"strings"
)

// ReportStatus 是報告的四種分類（介面定義 17）。
type ReportStatus string

const (
	StatusMapped   ReportStatus = "已對應"
	StatusAdjusted ReportStatus = "已調整"
	StatusNoted    ReportStatus = "提醒"
	StatusBlocked  ReportStatus = "阻擋"
)

// ReportEntry 是報告中的一列。
type ReportEntry struct {
	Service string       // 服務名稱；top-level 欄位為空字串
	Field   string       // compose 欄位路径，例如 ports、deploy.resources.limits
	Status  ReportStatus // 已對應／已調整／提醒／阻擋
	Detail  string       // 說明
}

// ComposeConfig 是正規化後 compose JSON 的輸入結構（只取轉換需要的欄位）。
type ComposeConfig struct {
	Name     string                     `json:"name"`
	Services map[string]ServiceConfig   `json:"services"`
	Volumes  map[string]json.RawMessage `json:"volumes"` // top-level 具名卷
	Networks map[string]NetworkConfig   `json:"networks"`
	Secrets  map[string]SecretSource    `json:"secrets"`
	Configs  map[string]ConfigSource    `json:"configs"`
	Jobs     map[string]JobSpec         `json:"jobs"`    // Compose 實驗性功能（介面定義 17，任務 1.57 LW）
	Include  json.RawMessage            `json:"include"` // 遠端來源 → 阻擋（任務 1.57 LW）
}

// NetworkConfig 對應 top-level networks。
type NetworkConfig struct {
	External bool   `json:"external"`
	Name     string `json:"name"`
}

// SecretSource / ConfigSource 對應 top-level secrets/configs 的來源。
type SecretSource struct {
	External bool   `json:"external"`
	File     string `json:"file"`
	Name     string `json:"name"`
}

type ConfigSource struct {
	External bool   `json:"external"`
	File     string `json:"file"`
	Name     string `json:"name"`
}

// JobSpec 對應 top-level jobs（Compose 實驗性功能，介面定義 17）。
// triggers.manual → Job（入口網站「執行」）；triggers.schedule.cron → CronJob。
type JobSpec struct {
	Image       string            `json:"image"`
	Command     json.RawMessage   `json:"command"`
	Entrypoint  json.RawMessage   `json:"entrypoint"`
	Environment map[string]string `json:"environment"`
	Triggers    json.RawMessage   `json:"triggers"`
}

// JobTriggers 對應 jobs.<名稱>.triggers。
type JobTriggers struct {
	Manual   *bool         `json:"manual"`
	Schedule []JobSchedule `json:"schedule"`
}

// JobSchedule 為 triggers.schedule 陣列元素；cron 必填（五欄位，不支援 @daily 捷徑）。
type JobSchedule struct {
	Cron        string `json:"cron"`
	Timezone    string `json:"timezone"`
	Concurrency string `json:"concurrency"`
	MissedFires string `json:"missed_fires"`
}

// ServiceConfig 是正規化後的單一服務。
type ServiceConfig struct {
	Image           string                    `json:"image"`
	Build           json.RawMessage           `json:"build"` // 存在即阻擋
	Command         json.RawMessage           `json:"command"`
	Entrypoint      json.RawMessage           `json:"entrypoint"`
	WorkingDir      string                    `json:"working_dir"`
	User            string                    `json:"user"`
	StdinOpen       *bool                     `json:"stdin_open"`
	Tty             *bool                     `json:"tty"`
	StopSignal      string                    `json:"stop_signal"`
	StopGracePeriod string                    `json:"stop_grace_period"`
	Environment     map[string]string         `json:"environment"`
	EnvFile         json.RawMessage           `json:"env_file"`
	Ports           []PortBinding             `json:"ports"`
	Expose          []any                     `json:"expose"`
	Volumes         []MountSpec               `json:"volumes"`
	DependsOn       map[string]DependSpec     `json:"depends_on"`
	Deploy          *DeploySpec               `json:"deploy"`
	Restart         string                    `json:"restart"`
	Healthcheck     *Healthcheck              `json:"healthcheck"`
	Networks        map[string]ServiceNetwork `json:"networks"`
	ContainerName   string                    `json:"container_name"`
	Hostname        string                    `json:"hostname"`
	Privileged      bool                      `json:"privileged"`
	NetworkMode     string                    `json:"network_mode"`
	Tmpfs           json.RawMessage           `json:"tmpfs"`
	ShmSize         string                    `json:"shm_size"`
	ReadOnly        *bool                     `json:"read_only"`
	Init            *bool                     `json:"init"`
	CapAdd          []string                  `json:"cap_add"`
	CapDrop         []string                  `json:"cap_drop"`
	Sysctls         map[string]string         `json:"sysctls"`
	ExtraHosts      []string                  `json:"extra_hosts"`
	Devices         json.RawMessage           `json:"devices"`
	Gpus            json.RawMessage           `json:"gpus"`
	VolumesFrom     []string                  `json:"volumes_from"`
	Profiles        []string                  `json:"profiles"`
	Platform        string                    `json:"platform"`
	Labels          map[string]string         `json:"labels"`
	Logging         json.RawMessage           `json:"logging"`
	Secrets         []ServiceSecretRef        `json:"secrets"`
	Configs         []ServiceConfigRef        `json:"configs"`
	XHwyuan         map[string]any            `json:"x-hwyuan"`

	// 任務 1.57 補填（介面定義 17／3／4）
	Links   []string        `json:"links"`
	Ulimits json.RawMessage `json:"ulimits"`
	Os      string          `json:"os"`
	Pid     string          `json:"pid"`
	Ipc     string          `json:"ipc"`

	// 任務 1.57 LW 補填（介面定義 17）：scale、legacy 資源欄位、lifecycle hooks、extends
	Scale          *int            `json:"scale"`
	Cpus           flexString      `json:"cpus"`
	MemLimit       flexString      `json:"mem_limit"`
	MemReservation flexString      `json:"mem_reservation"`
	PreStart       json.RawMessage `json:"pre_start"`
	PostStart      json.RawMessage `json:"post_start"`
	PreStop        json.RawMessage `json:"pre_stop"`
	Extends        json.RawMessage `json:"extends"`

	// 提醒類（一律忽略但回報）
	Develop      json.RawMessage `json:"develop"`
	Attach       json.RawMessage `json:"attach"`
	SecurityOpt  json.RawMessage `json:"security_opt"`
	UsernsMode   string          `json:"userns_mode"`
	CgroupParent string          `json:"cgroup_parent"`
	Runtime      string          `json:"runtime"`
	StorageOpt   json.RawMessage `json:"storage_opt"`
	CPUShares    json.RawMessage `json:"cpu_shares"`
	PullPolicy   json.RawMessage `json:"pull_policy"`
	Provider     json.RawMessage `json:"provider"`
	Isolation    string          `json:"isolation"`
	OomScoreAdj  json.RawMessage `json:"oom_score_adj"`
	MacAddress   string          `json:"mac_address"`
	BlkioConfig  json.RawMessage `json:"blkio_config"`
}

// PortBinding 對應 config JSON 的 ports 項目（target 可能是數字或字串）。
type PortBinding struct {
	Target    any    `json:"target"`
	Published string `json:"published"`
	Protocol  string `json:"protocol"`
	Mode      string `json:"mode"`
}

// TargetPort 回傳容器埠號碼。
func (p PortBinding) TargetPort() int {
	switch v := p.Target.(type) {
	case float64:
		return int(v)
	case json.Number:
		n, _ := v.Int64()
		return int(n)
	case string:
		var n int
		fmt.Sscanf(v, "%d", &n)
		return n
	}
	return 0
}

// MountSpec 對應 volumes 的挂载（docker compose config 正規化後為長語法；
// 也容忍短語法字串）。
type MountSpec struct {
	Type     string `json:"type"` // volume / bind / tmpfs
	Source   string `json:"source"`
	Target   string `json:"target"`
	ReadOnly bool   `json:"read_only"`
	// 短語法解析後的結果
	ShortSyntax bool
}

// UnmarshalJSON 同時支援長語法物件與短語法字串。
func (m *MountSpec) UnmarshalJSON(data []byte) error {
	s := strings.TrimSpace(string(data))
	if strings.HasPrefix(s, `"`) {
		var short string
		if err := json.Unmarshal(data, &short); err != nil {
			return err
		}
		m.ShortSyntax = true
		parts := strings.Split(short, ":")
		if len(parts) >= 2 {
			m.Source, m.Target = parts[0], parts[1]
			if len(parts) >= 3 && parts[2] == "ro" {
				m.ReadOnly = true
			}
			if strings.HasPrefix(m.Source, "/") || strings.HasPrefix(m.Source, "./") ||
				strings.HasPrefix(m.Source, "../") || strings.HasPrefix(m.Source, "~") {
				m.Type = "bind"
			} else {
				m.Type = "volume"
			}
		} else {
			// 只給 target：匿名卷
			m.Target = parts[0]
			m.Type = "volume"
			m.Source = ""
		}
		return nil
	}
	type alias MountSpec
	var a alias
	if err := json.Unmarshal(data, &a); err != nil {
		return err
	}
	*m = MountSpec(a)
	return nil
}

// DependSpec 對應 depends_on 的條件物件。
type DependSpec struct {
	Condition string `json:"condition"` // service_started / service_healthy / service_completed_successfully / required
	Restart   *bool  `json:"restart"`
}

// UnmarshalJSON 容忍舊式的字串陣列寫法 {"db": []} 以外的形式已被正規化，
// 這裡只处理物件形式；若拿到字串，視為 service_started。
func (d *DependSpec) UnmarshalJSON(data []byte) error {
	s := strings.TrimSpace(string(data))
	if strings.HasPrefix(s, `"`) {
		d.Condition = "service_started"
		return nil
	}
	type alias DependSpec
	var a alias
	if err := json.Unmarshal(data, &a); err != nil {
		return err
	}
	*d = DependSpec(a)
	return nil
}

// DeploySpec 對應 deploy。
type DeploySpec struct {
	Replicas     *int            `json:"replicas"`
	Mode         string          `json:"mode"` // 例如 global
	Placement    json.RawMessage `json:"placement"`
	UpdateConfig json.RawMessage `json:"update_config"`
	Resources    *ResourceSpec   `json:"resources"`
}

// flexString 接受 JSON 字串或數字（docker compose config --format json 的
// deploy.resources 欄位可能輸出 number，例如 cpus: 0.5；1.64 相容性測試發現）。
type flexString string

func (f *flexString) UnmarshalJSON(data []byte) error {
	s := string(data)
	if s == "null" {
		*f = ""
		return nil
	}
	if len(s) >= 2 && s[0] == '"' {
		var out string
		if err := json.Unmarshal(data, &out); err != nil {
			return err
		}
		*f = flexString(out)
		return nil
	}
	*f = flexString(strings.Trim(s, " "))
	return nil
}

func (f flexString) String() string { return string(f) }

// ResourceSpec 對應 deploy.resources。
type ResourceSpec struct {
	Limits         map[string]flexString `json:"limits"`
	Reservations   *Reservations         `json:"reservations"`
	DeviceRequests json.RawMessage       `json:"device_requests"`
}

// Reservations 對應 deploy.resources.reservations（物件形式）。
type Reservations struct {
	CPUs    flexString      `json:"cpus"`
	Memory  flexString      `json:"memory"`
	Devices json.RawMessage `json:"devices"`
	Generic json.RawMessage `json:"generic_resources"`
}

// Healthcheck 對應 healthcheck。
type Healthcheck struct {
	Test        any    `json:"test"` // 字串或陣列
	Interval    string `json:"interval"`
	Timeout     string `json:"timeout"`
	Retries     int    `json:"retries"`
	StartPeriod string `json:"start_period"`
}

// ServiceNetwork 對應服務層 networks 的項目（aliases）。
type ServiceNetwork struct {
	Aliases []string `json:"aliases"`
}

// ServiceSecretRef / ServiceConfigRef 對應服務層 secrets/configs 引用。
type ServiceSecretRef struct {
	Source string `json:"source"`
	Target string `json:"target"`
}

type ServiceConfigRef struct {
	Source string `json:"source"`
	Target string `json:"target"`
}

// ConversionResult 是轉換器的輸出。
type ConversionResult struct {
	// Values：服務名稱 → generic-app values（見介面定義 3 的欄位）。
	Values map[string]map[string]any
	// Report：轉換報告，依「已對應／已調整／提醒／阻擋」分類。
	Report []ReportEntry
	// MissingVariables：environment 等欄位中無法解析的 ${VAR} 名稱（去排序）。
	MissingVariables []string
	// Blocked 為 true 表示有「阻擋」項，整個堆疊不能部署。
	Blocked bool
	// StackName：堆疊名稱（compose 專案名稱）。
	StackName string
}

// httpPorts 是用來推測 expose: http 的常見埠（可被 x-hwyuan 覆寫）。
var httpPorts = map[int]bool{
	80: true, 443: true, 3000: true, 5000: true,
	8000: true, 8080: true, 8443: true, 8888: true,
}

// varPattern 比對未解析的變數插值（${VAR}、${VAR:-default}、$VAR）。
var varPattern = regexp.MustCompile(`\$\{([A-Za-z_][A-Za-z0-9_]*)(?::[-?+][^}]*)?\}|\$([A-Za-z_][A-Za-z0-9_]*)`)

// Convert 把正規化後的 compose JSON 轉成 generic-app values 與轉換報告。
func Convert(cfg *ComposeConfig) *ConversionResult {
	res := &ConversionResult{
		Values:    make(map[string]map[string]any),
		StackName: cfg.Name,
	}
	report := func(service, field string, status ReportStatus, detail string) {
		res.Report = append(res.Report, ReportEntry{Service: service, Field: field, Status: status, Detail: detail})
	}

	// top-level name → 堆疊名稱
	if cfg.Name != "" {
		report("", "name", StatusMapped, fmt.Sprintf("堆疊名稱預設值：%s", cfg.Name))
	}

	// top-level 具名卷
	namedVolumes := map[string]bool{}
	for name := range cfg.Volumes {
		namedVolumes[name] = true
	}

	// top-level networks：external → 阻擋
	externalNetworks := map[string]bool{}
	for name, net := range cfg.Networks {
		if net.External {
			externalNetworks[name] = true
			report("", fmt.Sprintf("networks.%s.external", name), StatusBlocked,
				"external 網路不能部署；堆疊之間互通改用堆疊設定")
		}
	}

	// top-level secrets/configs：external → 阻擋
	externalSecrets := map[string]bool{}
	for name, s := range cfg.Secrets {
		if s.External {
			externalSecrets[name] = true
			report("", fmt.Sprintf("secrets.%s.external", name), StatusBlocked, "external secret 不能部署")
		}
	}
	externalConfigs := map[string]bool{}
	for name, c := range cfg.Configs {
		if c.External {
			externalConfigs[name] = true
			report("", fmt.Sprintf("configs.%s.external", name), StatusBlocked, "external config 不能部署")
		}
	}

	// top-level include：遠端來源 → 阻擋（介面定義 17，任務 1.57 LW）。
	// 本機 include 已由正規化階段展開，轉換輸入不應該出現；出現遠端來源即代表無法部署。
	if len(cfg.Include) > 0 && string(cfg.Include) != "null" && containsRemoteSource(cfg.Include) {
		report("", "include", StatusBlocked, "遠端 include 不能部署（本機檔案引用由正規化階段處理）")
		res.Blocked = true
	}

	// 服務名稱按字典序處理，讓報告順序穩定
	names := make([]string, 0, len(cfg.Services))
	for name := range cfg.Services {
		names = append(names, name)
	}
	sort.Strings(names)

	missingVars := map[string]bool{}

	for _, name := range names {
		svc := cfg.Services[name]
		values := map[string]any{}
		isWindows := strings.EqualFold(svc.Os, "windows")

		// ---- 阻擋項 ----
		if len(svc.Build) > 0 && string(svc.Build) != "null" {
			report(name, "build", StatusBlocked, "請先推映像到 ECR（Phase 2 支援從 Git 建置）")
			res.Blocked = true
			continue // 阻擋的服務不產生 values
		}
		if len(svc.VolumesFrom) > 0 {
			report(name, "volumes_from", StatusBlocked, "請改用具名卷")
			res.Blocked = true
			continue
		}
		// ---- 阻擋／已對應：extends（介面定義 17，任務 1.57 LW）----
		if len(svc.Extends) > 0 && string(svc.Extends) != "null" {
			if containsRemoteSource(svc.Extends) {
				report(name, "extends", StatusBlocked, "遠端 extends 不能部署（本機檔案引用由正規化階段處理）")
				res.Blocked = true
				continue
			}
			report(name, "extends", StatusMapped, "本機 extends 由正規化階段處理")
		}
		if isWindows && svc.Privileged {
			report(name, "privileged", StatusBlocked,
				"os: windows 不允許 privileged（介面定義 3）")
			res.Blocked = true
			continue
		}
		for netName := range svc.Networks {
			if externalNetworks[netName] {
				report(name, fmt.Sprintf("networks.%s", netName), StatusBlocked,
					"服務連到 external 網路，不能部署")
				res.Blocked = true
			}
		}
		if res.Blocked && hasBlockedForService(res.Report, name) {
			continue
		}
		for _, ref := range svc.Secrets {
			if externalSecrets[ref.Source] {
				report(name, fmt.Sprintf("secrets.%s", ref.Source), StatusBlocked, "external secret 不能部署")
				res.Blocked = true
			}
		}
		for _, ref := range svc.Configs {
			if externalConfigs[ref.Source] {
				report(name, fmt.Sprintf("configs.%s", ref.Source), StatusBlocked, "external config 不能部署")
				res.Blocked = true
			}
		}
		if res.Blocked && hasBlockedForService(res.Report, name) {
			continue
		}

		// ---- 已對應：image ----
		if svc.Image != "" {
			values["image"] = svc.Image
			report(name, "image", StatusMapped, "解析 digest、必要時匯入 ECR（與單一應用相同，任務 1.36）")
		}

		// ---- 已對應：os（介面定義 3，任務 1.57）----
		if isWindows {
			values["os"] = "windows"
			values["runtimeClassName"] = "windows-2022"
			report(name, "os", StatusMapped,
				"spec.os.name: windows；runtimeClassName: windows-2022（Phase 2 專屬 Windows 節點）")
		}

		// ---- 已對應：command/entrypoint/working_dir/user/stdin_open/tty/stop_* ----
		if len(svc.Command) > 0 && string(svc.Command) != "null" {
			values["command"] = jsonRawToAny(svc.Command)
			report(name, "command", StatusMapped, "values 同名欄位")
		}
		if len(svc.Entrypoint) > 0 && string(svc.Entrypoint) != "null" {
			values["entrypoint"] = jsonRawToAny(svc.Entrypoint)
			report(name, "entrypoint", StatusMapped, "values 同名欄位")
		}
		if svc.WorkingDir != "" {
			values["workingDir"] = svc.WorkingDir
			report(name, "working_dir", StatusMapped, "values 同名欄位")
		}
		if svc.User != "" {
			values["user"] = svc.User
			report(name, "user", StatusMapped, "values 同名欄位（使用者名稱需轉成 UID）")
		}
		if svc.StdinOpen != nil && *svc.StdinOpen {
			values["stdin"] = true
			report(name, "stdin_open", StatusMapped, "interactive 模式")
		}
		if svc.Tty != nil && *svc.Tty {
			values["tty"] = true
			report(name, "tty", StatusMapped, "interactive 模式")
		}
		if svc.StopSignal != "" {
			values["stopSignal"] = svc.StopSignal
			report(name, "stop_signal", StatusMapped, "values 同名欄位")
		}
		if svc.StopGracePeriod != "" {
			values["stopGracePeriod"] = svc.StopGracePeriod
			report(name, "stop_grace_period", StatusMapped, "values 同名欄位")
		}

		// ---- 已對應：environment（含缺少變數清單）----
		if len(svc.Environment) > 0 {
			env := map[string]string{}
			for k, v := range svc.Environment {
				for _, mv := range extractVars(v) {
					missingVars[mv] = true
					report(name, fmt.Sprintf("environment.%s", k), StatusNoted,
						fmt.Sprintf("缺少變數 ${%s}，由精靈要求填寫", mv))
				}
				env[k] = v
			}
			values["env"] = env
			report(name, "environment", StatusMapped, "環境變數；標為機密的值存 Secrets Manager")
		}
		if len(svc.EnvFile) > 0 && string(svc.EnvFile) != "null" {
			report(name, "env_file", StatusNoted, "env_file 由正規化階段展開；未解析變數列入缺少清單")
		}

		// ---- 已調整：ports（推測 HTTP/TCP，主機埠不使用）----
		if len(svc.Ports) > 0 {
			exposeList, notes := convertPorts(name, svc.Ports, svc.XHwyuan)
			values["expose"] = exposeList
			for _, note := range notes {
				report(name, "ports", StatusAdjusted, note)
			}
			report(name, "ports", StatusAdjusted, "主機埠不使用；容器埠推測 HTTP 或 TCP，可在報告或 x-hwyuan 改")
		}

		// ---- 已對應：expose（堆疊內可連的埠）----
		if len(svc.Expose) > 0 {
			values["internalExpose"] = svc.Expose
			report(name, "expose", StatusMapped, "只在堆疊內可連的埠")
		}

		// ---- 已對應：healthcheck → readinessProbe ----
		if svc.Healthcheck != nil {
			values["healthcheck"] = healthcheckToValues(svc.Healthcheck)
			report(name, "healthcheck", StatusMapped,
				"readinessProbe（與單一應用相同）；預設不設 livenessProbe")
		}

		// ---- 已對應：depends_on → sync wave ----
		if len(svc.DependsOn) > 0 {
			waves := map[string]any{}
			depNames := make([]string, 0, len(svc.DependsOn))
			for dep := range svc.DependsOn {
				depNames = append(depNames, dep)
			}
			sort.Strings(depNames)
			for _, dep := range depNames {
				spec := svc.DependsOn[dep]
				condition := spec.Condition
				if condition == "" {
					condition = "service_started"
				}
				if condition == "service_completed_successfully" {
					waves[dep] = "job"
					report(name, fmt.Sprintf("depends_on.%s", dep), StatusMapped,
						"service_completed_successfully 依賴轉成 Job")
				} else {
					waves[dep] = condition
					report(name, fmt.Sprintf("depends_on.%s", dep), StatusMapped,
						"Argo CD sync wave 決定部署順序，另加 initContainer 等待依賴端點")
				}
				if spec.Restart != nil && *spec.Restart {
					report(name, fmt.Sprintf("depends_on.%s.restart", dep), StatusNoted,
						"restart: true 僅為提醒（平台一律自動重啟）")
				}
			}
			values["dependsOn"] = waves
		}

		// ---- 已對應：deploy.replicas、scale（任務 1.57 LW：scale 為 legacy 欄位，deploy.replicas 優先）----
		if svc.Deploy != nil && svc.Deploy.Replicas != nil {
			values["replicas"] = *svc.Deploy.Replicas
			report(name, "deploy.replicas", StatusMapped, "副本數")
		}
		if svc.Scale != nil && *svc.Scale > 0 &&
			(svc.Deploy == nil || svc.Deploy.Replicas == nil) {
			values["replicas"] = *svc.Scale
			report(name, "scale", StatusMapped, "副本數")
		}

		// ---- 已調整：deploy.resources / cpus / mem_limit / mem_reservation ----
		limits := map[string]string{}
		requests := map[string]string{}
		if svc.Deploy != nil && svc.Deploy.Resources != nil {
			for k, v := range svc.Deploy.Resources.Limits {
				limits[k] = v.String()
			}
			if r := svc.Deploy.Resources.Reservations; r != nil {
				if r.CPUs.String() != "" {
					requests["cpu"] = r.CPUs.String()
				}
				if r.Memory.String() != "" {
					requests["memory"] = r.Memory.String()
				}
			}
			report(name, "deploy.resources", StatusAdjusted, "limits／requests，受方案上限；未設定時套用方案預設")
		}
		// legacy v1 欄位（介面定義 17，任務 1.57 LW）：deploy.resources 同名鍵優先
		if svc.Cpus.String() != "" {
			if _, ok := limits["cpus"]; !ok {
				limits["cpus"] = svc.Cpus.String()
			}
			report(name, "cpus", StatusAdjusted, "limits，受方案上限（legacy 欄位，deploy.resources 優先）")
		}
		if svc.MemLimit.String() != "" {
			if _, ok := limits["memory"]; !ok {
				limits["memory"] = svc.MemLimit.String()
			}
			report(name, "mem_limit", StatusAdjusted, "limits，受方案上限（legacy 欄位，deploy.resources 優先）")
		}
		if svc.MemReservation.String() != "" {
			if _, ok := requests["memory"]; !ok {
				requests["memory"] = svc.MemReservation.String()
			}
			report(name, "mem_reservation", StatusAdjusted, "requests，受方案上限（legacy 欄位，deploy.resources 優先）")
		}
		resources := map[string]any{}
		if len(limits) > 0 {
			resources["limits"] = limits
		}
		if len(requests) > 0 {
			resources["requests"] = requests
		}
		if len(resources) > 0 {
			values["resources"] = resources
		}

		// ---- 已調整：gpus → 專屬 GPU 節點 ----
		if hasGPU(svc) {
			values["nodeSelector"] = map[string]string{"node-restriction.kubernetes.io/pool": "dedicated"}
			values["runtimeClassName"] = "nvidia"
			report(name, "gpus", StatusAdjusted, "改派專屬 GPU 節點（runtimeClassName: nvidia）")
		}

		// ---- 提醒：deploy.placement、mode: global、update_config ----
		if svc.Deploy != nil {
			if len(svc.Deploy.Placement) > 0 && string(svc.Deploy.Placement) != "null" {
				report(name, "deploy.placement", StatusNoted, "忽略此欄位")
			}
			if svc.Deploy.Mode == "global" {
				report(name, "deploy.mode", StatusNoted, "mode: global 忽略；請以 DaemonSet 需求提出")
			}
			if len(svc.Deploy.UpdateConfig) > 0 && string(svc.Deploy.UpdateConfig) != "null" {
				report(name, "deploy.update_config", StatusNoted, "忽略此欄位")
			}
		}

		// ---- 已調整：restart ----
		if svc.Restart != "" && svc.Restart != "no" {
			values["restartPolicy"] = "Always"
			report(name, "restart", StatusAdjusted,
				"長時間執行的服務一律自動重啟")
		} else if svc.Restart == "no" {
			report(name, "restart", StatusAdjusted,
				"restart: no 且被當成 service_completed_successfully 依賴時轉成 Job，否則一律自動重啟")
		}

		// ---- 卷：具名卷／相對路徑／絕對宿主路徑 ----
		volValues := []map[string]any{}
		for _, mount := range svc.Volumes {
			switch {
			case mount.Type == "volume" && mount.Source != "" && namedVolumes[mount.Source]:
				volValues = append(volValues, map[string]any{
					"type":      "persistent",
					"claim":     fmt.Sprintf("%s-%s", name, mount.Source),
					"mountPath": mount.Target,
					"readOnly":  mount.ReadOnly,
				})
				report(name, fmt.Sprintf("volumes(%s)", mount.Source), StatusAdjusted,
					"具名卷 → PVC（大小預設依方案）；共用同一具名卷的服務以 podAffinity 排在同一節點")
			case mount.Type == "volume" && mount.Source == "":
				volValues = append(volValues, map[string]any{
					"type": "emptyDir", "mountPath": mount.Target, "readOnly": mount.ReadOnly,
				})
				report(name, "volumes(anonymous)", StatusMapped, "匿名卷 → emptyDir（重建即清空）")
			case mount.Type == "bind" && isRelativePath(mount.Source):
				volValues = append(volValues, map[string]any{
					"type": "configFile", "source": mount.Source,
					"mountPath": mount.Target, "readOnly": mount.ReadOnly,
				})
				report(name, fmt.Sprintf("volumes(%s)", mount.Source), StatusAdjusted,
					"專案壓縮檔中的檔案轉成 ConfigMap，經 volume-seed initContainer 放到目標路徑（Kata 不支援 subPath）；單檔 ≤ 1 MiB")
			case mount.Type == "bind" && strings.HasPrefix(mount.Source, "/var/run/docker.sock"):
				if isWindows {
					report(name, "volumes(/var/run/docker.sock)", StatusAdjusted,
						"os: windows 不產生 dind（介面定義 3），忽略此掛載")
				} else {
					values["runOptions"] = map[string]any{"dockerSocket": true}
					report(name, "volumes(/var/run/docker.sock)", StatusAdjusted,
						"轉成 Pod 內私有 dind（只在 Kata VM 內，不開 TCP 埠）")
				}
			case mount.Type == "bind":
				volValues = append(volValues, map[string]any{
					"type": "hostPath", "source": mount.Source,
					"mountPath": mount.Target, "readOnly": mount.ReadOnly,
				})
				report(name, fmt.Sprintf("volumes(%s)", mount.Source), StatusAdjusted,
					"絕對宿主路徑轉成持久卷並提醒；只限專屬節點")
			}
		}
		if len(volValues) > 0 {
			values["volumes"] = volValues
		}

		// ---- 已對應或改派：docker run 對應欄位（介面定義 4）----
		runOptions := map[string]any{}
		if len(svc.Tmpfs) > 0 && string(svc.Tmpfs) != "null" {
			runOptions["tmpfs"] = jsonRawToAny(svc.Tmpfs)
			report(name, "tmpfs", StatusMapped, "Memory emptyDir")
		}
		if svc.ShmSize != "" {
			runOptions["shmSize"] = svc.ShmSize
			report(name, "shm_size", StatusMapped, "/dev/shm 掛 Memory emptyDir（計入記憶體）")
		}
		if svc.ReadOnly != nil && *svc.ReadOnly {
			values["readOnlyRootFilesystem"] = true
			report(name, "read_only", StatusMapped, "readOnlyRootFilesystem: true")
		}
		if svc.Init != nil && *svc.Init {
			values["shareProcessNamespace"] = true
			report(name, "init", StatusMapped, "shareProcessNamespace: true")
		}
		if len(svc.CapAdd) > 0 {
			runOptions["capAdd"] = svc.CapAdd
			report(name, "cap_add", StatusMapped, "securityContext.capabilities.add")
		}
		if len(svc.CapDrop) > 0 {
			runOptions["capDrop"] = svc.CapDrop
			report(name, "cap_drop", StatusMapped, "securityContext.capabilities.drop")
		}
		if len(svc.Sysctls) > 0 {
			runOptions["sysctls"] = svc.Sysctls
			report(name, "sysctls", StatusMapped, "securityContext.sysctls（node 層級參數走 Kata kernelTuning）")
		}
		if len(svc.Ulimits) > 0 && string(svc.Ulimits) != "null" {
			runOptions["ulimits"] = jsonRawToAny(svc.Ulimits)
			report(name, "ulimits", StatusMapped,
				"runOptions.ulimits（全域走 containerd base_runtime_spec、個別走 shell 包裝 ulimit，介面定義 4）")
		}
		if len(svc.ExtraHosts) > 0 {
			values["hostAliases"] = svc.ExtraHosts
			report(name, "extra_hosts", StatusMapped, "hostAliases")
		}
		if svc.Hostname != "" {
			values["hostname"] = svc.Hostname
			report(name, "hostname", StatusMapped, "hostname")
		}
		if svc.Privileged {
			values["privileged"] = true
			report(name, "privileged", StatusMapped,
				"privileged: true；只在共享 Kata（VM 內）或專屬 Linux 允許")
		}
		if len(svc.Devices) > 0 && string(svc.Devices) != "null" {
			runOptions["devices"] = jsonRawToAny(svc.Devices)
			report(name, "devices", StatusMapped, "Kata 客體裝置或專屬節點 device plugin")
		}
		if len(runOptions) > 0 {
			if existing, ok := values["runOptions"].(map[string]any); ok {
				for k, v := range runOptions {
					existing[k] = v
				}
			} else {
				values["runOptions"] = runOptions
			}
		}

		// ---- 已調整：network_mode / pid / ipc host ----
		if svc.NetworkMode == "host" {
			values["hostNetwork"] = true
			report(name, "network_mode: host", StatusAdjusted, "改派專屬節點")
		} else if strings.HasPrefix(svc.NetworkMode, "service:") {
			values["sidecarOf"] = strings.TrimPrefix(svc.NetworkMode, "service:")
			report(name, "network_mode", StatusMapped,
				fmt.Sprintf("併入 %s 的同一個 Pod（sidecar，共用網路）", strings.TrimPrefix(svc.NetworkMode, "service:")))
		}
		if svc.Pid == "host" {
			values["hostPID"] = true
			report(name, "pid: host", StatusAdjusted, "改派專屬節點")
		}
		if svc.Ipc == "host" {
			values["hostIPC"] = true
			report(name, "ipc: host", StatusAdjusted, "改派專屬節點")
		}

		// ---- 已對應：networks（aliases）----
		if len(svc.Networks) > 0 {
			netNames := make([]string, 0, len(svc.Networks))
			for n := range svc.Networks {
				netNames = append(netNames, n)
			}
			sort.Strings(netNames)
			var aliases []string
			for _, n := range netNames {
				aliases = append(aliases, svc.Networks[n].Aliases...)
			}
			values["networks"] = netNames
			report(name, "networks", StatusMapped,
				"NetworkPolicy 只允許同網路的服務互連；aliases 建立額外 headless Service")
			if len(aliases) > 0 {
				values["serviceAliases"] = aliases
				report(name, "networks.aliases", StatusMapped, "aliases 建立額外 headless Service")
			}
		}

		// ---- 已對應：links / container_name（任務 1.57）----
		if len(svc.Links) > 0 {
			var links []map[string]any
			for _, l := range svc.Links {
				target, alias, hasAlias := strings.Cut(l, ":")
				entry := map[string]any{"service": target}
				if hasAlias && alias != "" {
					entry["alias"] = alias
				}
				links = append(links, entry)
			}
			values["linkedServices"] = links
			report(name, "links", StatusMapped,
				"links → 額外的 headless Service 名稱（含 alias）")
		}
		if svc.ContainerName != "" {
			values["containerName"] = svc.ContainerName
			report(name, "container_name", StatusMapped, "額外 headless Service 名稱")
		}

		// ---- 已對應：secrets/configs（file 來源）----
		for _, ref := range svc.Secrets {
			target := ref.Target
			if target == "" {
				target = "/run/secrets/" + ref.Source
			}
			values["secretMounts"] = appendMount(values, "secretMounts",
				map[string]any{"name": ref.Source, "path": target})
			report(name, fmt.Sprintf("secrets.%s", ref.Source), StatusMapped,
				"Secret 掛在 compose 的預設路徑 /run/secrets/<名稱>")
		}
		for _, ref := range svc.Configs {
			values["configMounts"] = appendMount(values, "configMounts",
				map[string]any{"name": ref.Source, "path": ref.Target})
			report(name, fmt.Sprintf("configs.%s", ref.Source), StatusMapped, "ConfigMap 掛在指定路徑")
		}

		// ---- 已對應：pre_start / post_start / pre_stop（介面定義 17，任務 1.57 LW）----
		if len(svc.PreStart) > 0 && string(svc.PreStart) != "null" {
			initContainers, preSyncSteps := preStartSteps(svc.PreStart, svc.Image)
			if len(initContainers) > 0 {
				values["initContainers"] = initContainers
			}
			if len(preSyncSteps) > 0 {
				values["preSyncJob"] = map[string]any{"steps": preSyncSteps}
			}
			report(name, "pre_start", StatusMapped,
				"initContainers（依宣告順序）；per_replica: false 改為部署前執行一次的 Job（Argo CD PreSync）［待實測］")
		}
		lifecycle := map[string]any{}
		if len(svc.PostStart) > 0 && string(svc.PostStart) != "null" {
			lifecycle["postStart"] = jsonRawToAny(svc.PostStart)
			report(name, "post_start", StatusMapped, "容器 lifecycle hook［待實測］")
		}
		if len(svc.PreStop) > 0 && string(svc.PreStop) != "null" {
			lifecycle["preStop"] = jsonRawToAny(svc.PreStop)
			report(name, "pre_stop", StatusMapped, "容器 lifecycle hook［待實測］")
		}
		if len(lifecycle) > 0 {
			values["lifecycle"] = lifecycle
		}

		// ---- 提醒：一律忽略的欄位 ----
		noted := map[string]json.RawMessage{
			"develop": svc.Develop, "attach": svc.Attach, "security_opt": svc.SecurityOpt,
			"storage_opt": svc.StorageOpt, "cpu_shares": svc.CPUShares,
			"pull_policy": svc.PullPolicy, "provider": svc.Provider,
			"oom_score_adj": svc.OomScoreAdj, "blkio_config": svc.BlkioConfig,
		}
		for field, raw := range noted {
			if len(raw) > 0 && string(raw) != "null" {
				report(name, field, StatusNoted, "忽略此欄位")
			}
		}
		for field, val := range map[string]string{
			"userns_mode": svc.UsernsMode, "cgroup_parent": svc.CgroupParent,
			"runtime": svc.Runtime, "isolation": svc.Isolation, "mac_address": svc.MacAddress,
		} {
			if val != "" {
				report(name, field, StatusNoted, "忽略此欄位")
			}
		}
		if len(svc.Labels) > 0 {
			report(name, "labels", StatusNoted, "忽略此欄位（compose labels 不上 Kubernetes labels）")
		}
		if len(svc.Logging) > 0 && string(svc.Logging) != "null" {
			report(name, "logging", StatusNoted, "忽略此欄位")
		}
		if len(svc.Profiles) > 0 {
			report(name, "profiles", StatusMapped, "只部署預設 profile 與租戶勾選的 profile")
			values["profiles"] = svc.Profiles
		}
		if svc.Platform != "" {
			report(name, "platform", StatusMapped, "參與架構派送")
			values["platform"] = svc.Platform
		}

		// ---- 已對應：x-hwyuan ----
		if len(svc.XHwyuan) > 0 {
			applyXHwyuan(name, svc.XHwyuan, values, report)
		}

		res.Values[name] = values
	}

	// ---- 已對應：jobs（Compose 實驗性功能，介面定義 17，任務 1.57 LW）----
	// triggers.manual → Job（入口網站「執行」）；triggers.schedule.cron → CronJob。
	// jobs 與服務一樣產生一組 values（mode: job／cronjob），名稱依字典序穩定輸出。
	jobNames := make([]string, 0, len(cfg.Jobs))
	for jn := range cfg.Jobs {
		jobNames = append(jobNames, jn)
	}
	sort.Strings(jobNames)
	for _, jn := range jobNames {
		job := cfg.Jobs[jn]
		jvalues := map[string]any{}
		if job.Image != "" {
			jvalues["image"] = job.Image
			report(jn, "jobs.image", StatusMapped, "解析 digest、必要時匯入 ECR（與單一應用相同）")
		}
		if len(job.Command) > 0 && string(job.Command) != "null" {
			jvalues["command"] = jsonRawToAny(job.Command)
		}
		if len(job.Entrypoint) > 0 && string(job.Entrypoint) != "null" {
			jvalues["entrypoint"] = jsonRawToAny(job.Entrypoint)
		}
		if len(job.Environment) > 0 {
			jvalues["env"] = job.Environment
			report(jn, "jobs.environment", StatusMapped, "環境變數；缺少的變數由精靈要求填寫")
		}
		triggers := parseJobTriggers(job.Triggers)
		if len(triggers.Schedule) > 0 {
			jvalues["mode"] = "cronjob"
			jvalues["schedule"] = triggers.Schedule[0].Cron
			if len(triggers.Schedule) > 1 {
				report(jn, "jobs.triggers.schedule", StatusNoted,
					fmt.Sprintf("僅使用第一個 cron（%s）；其餘 %d 個排程忽略（generic-app 排程為單值）",
						triggers.Schedule[0].Cron, len(triggers.Schedule)-1))
			}
			report(jn, "jobs", StatusMapped, "triggers.schedule.cron → CronJob")
		} else {
			jvalues["mode"] = "job"
			report(jn, "jobs", StatusMapped, "triggers.manual → Job（入口網站「執行」）")
		}
		res.Values[jn] = jvalues
	}

	// 缺少變數清單（去排序）
	for v := range missingVars {
		res.MissingVariables = append(res.MissingVariables, v)
	}
	sort.Strings(res.MissingVariables)

	if res.Blocked {
		report("", "conversion", StatusBlocked, "堆疊含有阻擋項，不能部署")
	}

	return res
}

// preStartSteps 把 pre_start 步驟分成兩類（介面定義 17，任務 1.57 LW）：
//   - per_replica: true → initContainers（每副本執行一次，依宣告順序）
//   - per_replica: false（Docker 預設值）→ 部署前執行一次的 Job（Argo CD PreSync）
//
// 步驟省略 image 時繼承父服務的 image（Docker 官方：step 為完整 container spec，
// 繼承所有未宣告的 service 屬性）。無法解析時回傳空清單（報告仍記 pre_start 已對應）。
func preStartSteps(raw json.RawMessage, serviceImage string) (initContainers, preSync []map[string]any) {
	var steps []map[string]any
	if err := json.Unmarshal(raw, &steps); err != nil {
		return nil, nil
	}
	for _, step := range steps {
		perReplica, _ := step["per_replica"].(bool)
		delete(step, "per_replica")
		if img, ok := step["image"].(string); !ok || img == "" {
			if serviceImage != "" {
				step["image"] = serviceImage
			}
		}
		if perReplica {
			initContainers = append(initContainers, step)
		} else {
			preSync = append(preSync, step)
		}
	}
	return initContainers, preSync
}

// parseJobTriggers 解析 jobs.<名稱>.triggers；無法解析時回傳空 triggers（視為手動 Job）。
func parseJobTriggers(raw json.RawMessage) JobTriggers {
	var t JobTriggers
	if len(raw) > 0 && string(raw) != "null" {
		if err := json.Unmarshal(raw, &t); err != nil {
			return JobTriggers{}
		}
	}
	return t
}

// containsRemoteSource 檢查 JSON 值是否含遠端來源（oci://、https://、git:: 等）。
// 介面定義 17：遠端 include／extends 阻擋；本機引用由正規化階段處理。
func containsRemoteSource(raw json.RawMessage) bool {
	var v any
	if err := json.Unmarshal(raw, &v); err != nil {
		s := string(raw)
		return strings.Contains(s, "://") || strings.Contains(s, "git::")
	}
	return scanRemote(v)
}

// scanRemote 走訪 JSON 值，任何字串含遠端來源樣式即為 true。
func scanRemote(v any) bool {
	switch t := v.(type) {
	case string:
		return strings.Contains(t, "://") || strings.HasPrefix(t, "git::")
	case []any:
		for _, item := range t {
			if scanRemote(item) {
				return true
			}
		}
	case map[string]any:
		for _, item := range t {
			if scanRemote(item) {
				return true
			}
		}
	}
	return false
}

// hasBlockedForService 檢查報告中是否已有該服務的阻擋項。
func hasBlockedForService(report []ReportEntry, service string) bool {
	for _, e := range report {
		if e.Status == StatusBlocked && e.Service == service {
			return true
		}
	}
	return false
}

// appendMount 把項目附加到 values 的陣列欄位。
func appendMount(values map[string]any, key string, item map[string]any) []map[string]any {
	list, _ := values[key].([]map[string]any)
	return append(list, item)
}

// extractVars 回傳字串中未解析的變數名稱。
func extractVars(s string) []string {
	matches := varPattern.FindAllStringSubmatch(s, -1)
	var out []string
	for _, m := range matches {
		name := m[1]
		if name == "" {
			name = m[2]
		}
		out = append(out, name)
	}
	return out
}

// isRelativePath 判斷 bind 挂载來源是否為相對路徑（專案壓縮檔內）。
func isRelativePath(source string) bool {
	return strings.HasPrefix(source, "./") || strings.HasPrefix(source, "../") ||
		(!strings.HasPrefix(source, "/") && source != "" && !strings.Contains(source, "~"))
}

// convertPorts 把 ports 轉成 expose 清單，並回傳調整說明。
// 推測規則：UDP → tcp/udp；常見 HTTP 埠 → http；其他 → tcp。
// x-hwyuan.expose 或 x-hwyuan.ports 可覆寫。
func convertPorts(name string, ports []PortBinding, xhwyuan map[string]any) ([]map[string]any, []string) {
	var notes []string
	override := map[int]string{} // 容器埠 → 覆寫的 expose 類型
	if xhwyuan != nil {
		if all, ok := xhwyuan["expose"].(string); ok {
			// 全部埠用同一類型
			for _, p := range ports {
				override[p.TargetPort()] = all
			}
			notes = append(notes, fmt.Sprintf("x-hwyuan.expose=%s 覆寫全部埠的類型", all))
		}
		if perPort, ok := xhwyuan["ports"].(map[string]any); ok {
			for portStr, kind := range perPort {
				var n int
				fmt.Sscanf(portStr, "%d", &n)
				if k, ok := kind.(string); ok {
					override[n] = k
				}
			}
			if len(override) > 0 {
				notes = append(notes, "x-hwyuan.ports 覆寫指定埠的類型")
			}
		}
	}

	var list []map[string]any
	for _, p := range ports {
		port := p.TargetPort()
		kind, ok := override[port]
		if !ok {
			proto := strings.ToLower(p.Protocol)
			if proto == "udp" {
				kind = "udp"
			} else if httpPorts[port] {
				kind = "http"
			} else {
				kind = "tcp"
			}
		}
		list = append(list, map[string]any{"port": port, "expose": kind})
		notes = append(notes, fmt.Sprintf("容器埠 %d → expose: %s（主機埠 %s 不使用）",
			port, kind, orDash(p.Published)))
	}
	return list, notes
}

func orDash(s string) string {
	if s == "" {
		return "—"
	}
	return s
}

// healthcheckToValues 把 healthcheck 轉成 generic-app 的探針值。
func healthcheckToValues(h *Healthcheck) map[string]any {
	out := map[string]any{}
	switch t := h.Test.(type) {
	case string:
		out["test"] = t
	case []any:
		out["test"] = t
	case nil:
	default:
		out["test"] = h.Test
	}
	if h.Interval != "" {
		out["interval"] = h.Interval
	}
	if h.Timeout != "" {
		out["timeout"] = h.Timeout
	}
	if h.Retries > 0 {
		out["retries"] = h.Retries
	}
	if h.StartPeriod != "" {
		out["startPeriod"] = h.StartPeriod
	}
	return out
}

// hasGPU 判斷服務是否要求 GPU（gpus 欄位或 deploy.resources.reservations.devices）。
func hasGPU(svc ServiceConfig) bool {
	if len(svc.Gpus) > 0 && string(svc.Gpus) != "null" {
		return true
	}
	if svc.Deploy == nil || svc.Deploy.Resources == nil {
		return false
	}
	if r := svc.Deploy.Resources.Reservations; r != nil {
		if len(r.Devices) > 0 && string(r.Devices) != "null" && string(r.Devices) != "[]" {
			return true
		}
		if strings.Contains(string(r.Generic), "nvidia.com/gpu") {
			return true
		}
	}
	return false
}

// applyXHwyuan 處理平台擴充欄位：對外方式、方案、自動擴縮、自動搬移、子網域名稱。
func applyXHwyuan(name string, x map[string]any, values map[string]any,
	report func(string, string, ReportStatus, string)) {
	if v, ok := x["expose"].(string); ok && v != "" {
		values["hwyuanExpose"] = v
		report(name, "x-hwyuan.expose", StatusMapped, fmt.Sprintf("對外方式：%s", v))
	}
	if v, ok := x["plan"].(string); ok && v != "" {
		values["plan"] = v
		report(name, "x-hwyuan.plan", StatusMapped, fmt.Sprintf("方案：%s", v))
	}
	if v, ok := x["autoscaling"].(map[string]any); ok && len(v) > 0 {
		values["autoscaling"] = v
		report(name, "x-hwyuan.autoscaling", StatusMapped, "自動擴縮設定")
	}
	if v, ok := x["rebalance"].(map[string]any); ok && len(v) > 0 {
		values["rebalance"] = v
		report(name, "x-hwyuan.rebalance", StatusMapped, "自動搬移設定")
	}
	if v, ok := x["subdomain"].(string); ok && v != "" {
		values["subdomain"] = v
		report(name, "x-hwyuan.subdomain", StatusMapped, fmt.Sprintf("子網域名稱：%s", v))
	}
	report(name, "x-hwyuan", StatusMapped,
		"Compose 會忽略 x- 開頭的欄位，同一份檔案在本機照樣能用")
}

// jsonRawToAny 把 json.RawMessage 轉成一般值（供 values 使用）。
func jsonRawToAny(raw json.RawMessage) any {
	var v any
	if err := json.Unmarshal(raw, &v); err != nil {
		return string(raw)
	}
	return v
}
