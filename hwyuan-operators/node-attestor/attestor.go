// Package attestor 實作 node-attestor 的決策邏輯（任務 0.28 與 1.27a）。
//
// 依據 architecture.md〈介面定義 5〉：
//
//	node-attestor 驗證項目：providerID 對應的實例存在且 running；所屬 ASG 或
//	node-broker 紀錄；Launch Template ID 與版本；AMI ID；專屬節點的租戶 tag 與
//	訂閱一致。任何一項不符就保留 taint、通知 SNS、由 node-broker 終止實例。
//
// 任務 0.28 DoD：新節點的 providerID、ASG、Launch Template、AMI 都符合才設定
// node-restriction.kubernetes.io/pool 並移除 startup taint；手動在 ASG 外用
// agent token 加入的 EC2 不會被標記、SNS 收到告警。
//
// 任務 1.27a DoD：node-broker 在啟動前登錄預期的實例 ID 與租戶；attestor 比對
// 後設定 pool=dedicated 與 tenant=<租戶>；不在登錄表中的節點保留 taint 並告警。
//
// 本套件為純決策邏輯：Node 物件與 EC2 實例資訊為輸入參數，不連接任何叢集或
// AWS API；實際部署時由 controller 呼叫（見 manifests/node-attestor.yaml）。
package attestor

import (
	"fmt"
	"strings"
)

// 受限標籤前綴（NodeRestriction 只保護 node-restriction.kubernetes.io/ 前綴，
// kubelet 無法自行設定，因此可作為信任依據；見介面定義 5）。
const (
	PoolLabelKey   = "node-restriction.kubernetes.io/pool"
	TenantLabelKey = "node-restriction.kubernetes.io/tenant"

	// startup taint 使用 Cluster Autoscaler 的前綴，CA 模擬時會忽略它。
	StartupTaintPrefix = "startup-taint.cluster-autoscaler.kubernetes.io/"
)

// 節點池（介面定義 5）。
const (
	PoolControl   = "control"
	PoolShared    = "shared"
	PoolDedicated = "dedicated"
)

// Taint 對應 Kubernetes Taint 的決策所需欄位。
type Taint struct {
	Key    string
	Value  string
	Effect string
}

// NodeInfo 是待驗證的 Node 物件（只取決策需要的欄位）。
type NodeInfo struct {
	Name       string
	ProviderID string // 形如 aws:///<zone>/<instance-id>
	Labels     map[string]string
	Taints     []Taint
}

// EC2Instance 是 ec2:DescribeInstances 查詢結果（只取決策需要的欄位）。
type EC2Instance struct {
	InstanceID            string
	State                 string // running / stopped / ...
	AvailabilityZone      string
	ImageID               string // AMI
	AutoScalingGroup      string // 来自 tag aws:autoscaling:groupName；ASG 外手工加入者為空
	LaunchTemplateID      string
	LaunchTemplateVersion string
	TenantTag             string // 專屬節點的租戶 tag（node-broker 建立時打上）
}

// Registration 是 node-broker 的專屬節點登錄表項目（任務 1.27a：啟動前登錄）。
type Registration struct {
	InstanceID string
	Tenant     string
}

// Config 是平台預期的節點池定義（對應介面定義 13 的 ASG 與 Launch Template）。
type Config struct {
	ControlASG            string
	SharedASGs            []string
	LaunchTemplateID      string
	LaunchTemplateVersion string
	AMIID                 string
	// Dedicated 是 node-broker 登錄表：instanceID → 租戶。
	Dedicated map[string]Registration
}

// Alert 是要送到 SNS 的告警（任務 0.28 DoD：不符時 SNS 收到告警）。
type Alert struct {
	Severity string // critical / warning
	Type     string // 機器可讀的分類代碼
	Node     string
	Message  string
}

// Decision 是 attestor 的輸出：
//   - Attested 為 true 時，Labels 是要套用到 Node 的受限標籤，
//     TaintsToRemove 是要移除的 startup taint 鍵。
//   - Attested 為 false 時，Labels 與 TaintsToRemove 必為空（保留 taint），
//     Alert 不為 nil（通知 SNS，由 node-broker 處裡終止實例）。
type Decision struct {
	Attested       bool
	Pool           string
	Labels         map[string]string
	TaintsToRemove []string
	Reason         string
	Alert          *Alert
}

// ParseProviderID 解析 aws:///<zone>/<instance-id>。
func ParseProviderID(providerID string) (zone string, instanceID string, err error) {
	const prefix = "aws:///"
	if !strings.HasPrefix(providerID, prefix) {
		return "", "", fmt.Errorf("providerID 格式不符 aws:///<zone>/<instance-id>：%q", providerID)
	}
	rest := strings.TrimPrefix(providerID, prefix)
	parts := strings.Split(rest, "/")
	if len(parts) != 2 || parts[0] == "" || parts[1] == "" {
		return "", "", fmt.Errorf("providerID 缺少 zone 或 instance-id：%q", providerID)
	}
	return parts[0], parts[1], nil
}

// Attest 對單一 Node 執行全部驗證項目，回傳決策。
//
// 驗證順序（任何一項失敗即拒絕，保留 taint 並告警）：
//  1. providerID 格式正確，且對應的 EC2 實例存在、狀態為 running、可用區一致；
//  2. 專屬節點：存在於 node-broker 登錄表，且實例的租戶 tag 與登錄一致（1.27a）；
//  3. 共享／控制節點：實例屬於預期的 ASG（ASG 外手動加入的 EC2 不會被標記）；
//  4. Launch Template ID 與版本符合；
//  5. AMI ID 符合。
func Attest(node NodeInfo, inst *EC2Instance, cfg Config) Decision {
	reject := func(severity, alertType, format string, args ...any) Decision {
		return Decision{
			Attested: false,
			Reason:   fmt.Sprintf(format, args...),
			Alert: &Alert{
				Severity: severity,
				Type:     alertType,
				Node:     node.Name,
				Message:  fmt.Sprintf(format, args...),
			},
		}
	}

	// 1. providerID
	zone, instanceID, err := ParseProviderID(node.ProviderID)
	if err != nil {
		return reject("critical", "invalid-provider-id", "providerID 無效：%s", err)
	}

	// 1a. 實例存在且 running
	if inst == nil || inst.InstanceID != instanceID {
		return reject("critical", "instance-not-found",
			"providerID 指向的實例 %s 不存在（或查詢結果不符）", instanceID)
	}
	if inst.State != "running" {
		return reject("critical", "instance-not-running",
			"實例 %s 狀態為 %q，不是 running", instanceID, inst.State)
	}
	// 1b. providerID 的可用區與實例實際 AZ 一致
	if inst.AvailabilityZone != "" && inst.AvailabilityZone != zone {
		return reject("critical", "zone-mismatch",
			"providerID 可用區 %q 與實例 %s 的 %q 不符", zone, instanceID, inst.AvailabilityZone)
	}

	// 2. 專屬節點（任務 1.27a）：比對 node-broker 登錄表
	if reg, ok := cfg.Dedicated[instanceID]; ok {
		if inst.TenantTag != reg.Tenant {
			return reject("critical", "tenant-mismatch",
				"專屬節點 %s 的租戶 tag %q 與 node-broker 登錄的 %q 不符",
				instanceID, inst.TenantTag, reg.Tenant)
		}
		labels := map[string]string{
			PoolLabelKey:   PoolDedicated,
			TenantLabelKey: reg.Tenant,
		}
		return Decision{
			Attested:       true,
			Pool:           PoolDedicated,
			Labels:         labels,
			TaintsToRemove: startupTaintsToRemove(node),
			Reason:         fmt.Sprintf("專屬節點：實例 %s 在登錄表中且租戶 tag 一致（租戶 %s）", instanceID, reg.Tenant),
		}
	}

	// 3. ASG Membership：手動在 ASG 外用 agent token 加入的 EC2 不會被標記
	asg := inst.AutoScalingGroup
	if asg == "" {
		return reject("warning", "manual-join",
			"實例 %s 不屬於任何 ASG（疑似以 agent token 手動加入），不會被標記", instanceID)
	}
	isControl := cfg.ControlASG != "" && asg == cfg.ControlASG
	isShared := false
	for _, name := range cfg.SharedASGs {
		if asg == name {
			isShared = true
			break
		}
	}
	if !isControl && !isShared {
		return reject("critical", "unknown-asg",
			"實例 %s 所屬 ASG %q 不是預期的控制節點或共享池 ASG", instanceID, asg)
	}

	// 4. Launch Template ID 與版本
	if inst.LaunchTemplateID != cfg.LaunchTemplateID {
		return reject("critical", "launch-template-mismatch",
			"Launch Template ID %q 與預期 %q 不符", inst.LaunchTemplateID, cfg.LaunchTemplateID)
	}
	if inst.LaunchTemplateVersion != cfg.LaunchTemplateVersion {
		return reject("critical", "launch-template-version-mismatch",
			"Launch Template 版本 %q 與預期 %q 不符", inst.LaunchTemplateVersion, cfg.LaunchTemplateVersion)
	}

	// 5. AMI
	if inst.ImageID != cfg.AMIID {
		return reject("critical", "ami-mismatch",
			"AMI %q 與預期 %q 不符", inst.ImageID, cfg.AMIID)
	}

	// 全部符合：設定受限標籤並移除 startup taint
	pool := PoolShared
	if isControl {
		pool = PoolControl
	}
	labels := map[string]string{PoolLabelKey: pool}
	return Decision{
		Attested:       true,
		Pool:           pool,
		Labels:         labels,
		TaintsToRemove: startupTaintsToRemove(node),
		Reason:         fmt.Sprintf("實例 %s 通過全部驗證（ASG %s，pool=%s）", instanceID, asg, pool),
	}
}

// startupTaintsToRemove 回傳節點上所有 CA startup taint 的鍵。
// 只移除 startup-taint.cluster-autoscaler.kubernetes.io/ 前綴的 taint；
// 其他 taint（例如 platform.hwyuan.uk/pool）不在移除範圍。
func startupTaintsToRemove(node NodeInfo) []string {
	var keys []string
	for _, t := range node.Taints {
		if strings.HasPrefix(t.Key, StartupTaintPrefix) {
			keys = append(keys, t.Key)
		}
	}
	return keys
}
