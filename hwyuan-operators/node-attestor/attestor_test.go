package attestor

import "testing"

func testConfig() Config {
	return Config{
		ControlASG:            "hwyuan-control",
		SharedASGs:            []string{"hwyuan-shared-a", "hwyuan-shared-b", "hwyuan-shared-c"},
		LaunchTemplateID:      "lt-0123456789abcdef0",
		LaunchTemplateVersion: "3",
		AMIID:                 "ami-0123456789abcdef0",
		Dedicated: map[string]Registration{
			"i-dedicated00001": {InstanceID: "i-dedicated00001", Tenant: "tenant-acme"},
		},
	}
}

func sharedNode() NodeInfo {
	return NodeInfo{
		Name:       "ip-10-0-1-10.ec2.internal",
		ProviderID: "aws:///ap-northeast-1a/i-0shared0000001",
		Taints: []Taint{
			{Key: StartupTaintPrefix + "unverified", Value: "true", Effect: "NoSchedule"},
			{Key: "platform.hwyuan.uk/pool", Value: "shared", Effect: "NoSchedule"},
		},
	}
}

func sharedInstance() *EC2Instance {
	return &EC2Instance{
		InstanceID:            "i-0shared0000001",
		State:                 "running",
		AvailabilityZone:      "ap-northeast-1a",
		ImageID:               "ami-0123456789abcdef0",
		AutoScalingGroup:      "hwyuan-shared-a",
		LaunchTemplateID:      "lt-0123456789abcdef0",
		LaunchTemplateVersion: "3",
	}
}

// 1. 符合：共享工作節點全部驗證通過 → pool=shared + 移除 startup taint（保留其他 taint）
func TestAttestSharedNodeOK(t *testing.T) {
	node := sharedNode()
	d := Attest(node, sharedInstance(), testConfig())

	if !d.Attested {
		t.Fatalf("expected attested, got reason=%s alert=%+v", d.Reason, d.Alert)
	}
	if d.Pool != PoolShared {
		t.Errorf("pool = %q, want %q", d.Pool, PoolShared)
	}
	if got := d.Labels[PoolLabelKey]; got != PoolShared {
		t.Errorf("label %s = %q, want %q", PoolLabelKey, got, PoolShared)
	}
	if len(d.Labels) != 1 {
		t.Errorf("expected exactly 1 label, got %v", d.Labels)
	}
	// 只移除 startup taint；platform taint 保留
	want := []string{StartupTaintPrefix + "unverified"}
	if len(d.TaintsToRemove) != len(want) || d.TaintsToRemove[0] != want[0] {
		t.Errorf("TaintsToRemove = %v, want %v", d.TaintsToRemove, want)
	}
	if d.Alert != nil {
		t.Errorf("expected no alert, got %+v", d.Alert)
	}
}

// 2. 符合：控制節點 ASG 的實例 → pool=control
func TestAttestControlNodeOK(t *testing.T) {
	node := NodeInfo{
		Name:       "ip-10-0-0-5.ec2.internal",
		ProviderID: "aws:///ap-northeast-1a/i-0control000001",
		Taints: []Taint{
			{Key: StartupTaintPrefix + "unverified", Value: "true", Effect: "NoSchedule"},
			{Key: "platform.hwyuan.uk/pool", Value: "control", Effect: "NoSchedule"},
		},
	}
	inst := sharedInstance()
	inst.InstanceID = "i-0control000001"
	inst.AutoScalingGroup = "hwyuan-control"

	d := Attest(node, inst, testConfig())
	if !d.Attested || d.Pool != PoolControl {
		t.Fatalf("expected attested control node, got %+v", d)
	}
	if d.Labels[PoolLabelKey] != PoolControl {
		t.Errorf("label = %q, want %q", d.Labels[PoolLabelKey], PoolControl)
	}
}

// 3. 不符合：缺少 providerID → 不標記、告警
func TestAttestMissingProviderID(t *testing.T) {
	node := sharedNode()
	node.ProviderID = ""
	d := Attest(node, sharedInstance(), testConfig())

	if d.Attested {
		t.Fatalf("expected rejection, got %+v", d)
	}
	if len(d.Labels) != 0 || len(d.TaintsToRemove) != 0 {
		t.Errorf("rejected node must not get labels or taint removal, got %+v", d)
	}
	if d.Alert == nil || d.Alert.Type != "invalid-provider-id" {
		t.Errorf("expected invalid-provider-id alert, got %+v", d.Alert)
	}
}

// 4. 不符合：AMI 錯誤 → 告警 ami-mismatch
func TestAttestWrongAMI(t *testing.T) {
	inst := sharedInstance()
	inst.ImageID = "ami-fffffffffffffffff"
	d := Attest(sharedNode(), inst, testConfig())

	if d.Attested {
		t.Fatalf("expected rejection, got %+v", d)
	}
	if d.Alert == nil || d.Alert.Type != "ami-mismatch" {
		t.Errorf("expected ami-mismatch alert, got %+v", d.Alert)
	}
}

// 5. 不符合：手動在 ASG 外用 agent token 加入的 EC2（無 ASG tag）→ 不會被標記、告警
func TestAttestManualEC2NotMarked(t *testing.T) {
	inst := sharedInstance()
	inst.AutoScalingGroup = "" // 非 ASG 成員
	d := Attest(sharedNode(), inst, testConfig())

	if d.Attested {
		t.Fatalf("manual EC2 must not be attested, got %+v", d)
	}
	if len(d.Labels) != 0 {
		t.Errorf("manual EC2 must not be labeled, got %v", d.Labels)
	}
	if d.Alert == nil || d.Alert.Type != "manual-join" {
		t.Errorf("expected manual-join alert, got %+v", d.Alert)
	}
	if d.Alert.Severity != "warning" {
		t.Errorf("manual-join severity = %q, want warning", d.Alert.Severity)
	}
}

// 6. 不符合：Launch Template 版本錯誤 → 告警
func TestAttestWrongLaunchTemplateVersion(t *testing.T) {
	inst := sharedInstance()
	inst.LaunchTemplateVersion = "4"
	d := Attest(sharedNode(), inst, testConfig())

	if d.Attested {
		t.Fatalf("expected rejection, got %+v", d)
	}
	if d.Alert == nil || d.Alert.Type != "launch-template-version-mismatch" {
		t.Errorf("expected launch-template-version-mismatch alert, got %+v", d.Alert)
	}
}

// 7. 不符合：實例不存在（查詢結果為 nil）→ 告警
func TestAttestInstanceNotFound(t *testing.T) {
	d := Attest(sharedNode(), nil, testConfig())
	if d.Attested {
		t.Fatalf("expected rejection, got %+v", d)
	}
	if d.Alert == nil || d.Alert.Type != "instance-not-found" {
		t.Errorf("expected instance-not-found alert, got %+v", d.Alert)
	}
}

// 8. 不符合：實例非 running 狀態 → 告警
func TestAttestInstanceNotRunning(t *testing.T) {
	inst := sharedInstance()
	inst.State = "stopped"
	d := Attest(sharedNode(), inst, testConfig())
	if d.Attested {
		t.Fatalf("expected rejection, got %+v", d)
	}
	if d.Alert == nil || d.Alert.Type != "instance-not-running" {
		t.Errorf("expected instance-not-running alert, got %+v", d.Alert)
	}
}

// 9. 專屬節點（1.27a）：在 node-broker 登錄表中且租戶 tag 一致 → pool=dedicated + tenant 標籤
func TestAttestDedicatedNodeRegistered(t *testing.T) {
	node := NodeInfo{
		Name:       "ip-10-0-9-9.ec2.internal",
		ProviderID: "aws:///ap-northeast-1a/i-dedicated00001",
		Taints: []Taint{
			{Key: StartupTaintPrefix + "unverified", Value: "true", Effect: "NoSchedule"},
			{Key: "platform.hwyuan.uk/tenant", Value: "tenant-acme", Effect: "NoSchedule"},
		},
	}
	inst := &EC2Instance{
		InstanceID:            "i-dedicated00001",
		State:                 "running",
		AvailabilityZone:      "ap-northeast-1a",
		ImageID:               "ami-0123456789abcdef0",
		LaunchTemplateID:      "lt-tenant-specific",
		LaunchTemplateVersion: "1",
		TenantTag:             "tenant-acme",
	}
	d := Attest(node, inst, testConfig())

	if !d.Attested || d.Pool != PoolDedicated {
		t.Fatalf("expected attested dedicated node, got %+v", d)
	}
	if d.Labels[PoolLabelKey] != PoolDedicated || d.Labels[TenantLabelKey] != "tenant-acme" {
		t.Errorf("labels = %v, want pool=dedicated tenant=tenant-acme", d.Labels)
	}
	if len(d.TaintsToRemove) != 1 || d.TaintsToRemove[0] != StartupTaintPrefix+"unverified" {
		t.Errorf("TaintsToRemove = %v", d.TaintsToRemove)
	}
}

// 10. 專屬節點（1.27a）：租戶 tag 與登錄表不符 → 保留 taint 並告警
func TestAttestDedicatedNodeTenantMismatch(t *testing.T) {
	node := NodeInfo{
		Name:       "ip-10-0-9-9.ec2.internal",
		ProviderID: "aws:///ap-northeast-1a/i-dedicated00001",
	}
	inst := &EC2Instance{
		InstanceID:       "i-dedicated00001",
		State:            "running",
		AvailabilityZone: "ap-northeast-1a",
		TenantTag:        "tenant-evil",
	}
	d := Attest(node, inst, testConfig())

	if d.Attested {
		t.Fatalf("expected rejection, got %+v", d)
	}
	if d.Alert == nil || d.Alert.Type != "tenant-mismatch" {
		t.Errorf("expected tenant-mismatch alert, got %+v", d.Alert)
	}
	if len(d.Labels) != 0 {
		t.Errorf("must not label unverified dedicated node, got %v", d.Labels)
	}
}

// 11. 不在登錄表中的「專屬候選」節點（無 ASG）：走 ASG 檢查 → 保留 taint 並告警
func TestAttestUnregisteredDedicatedCandidate(t *testing.T) {
	node := NodeInfo{
		Name:       "ip-10-0-9-8.ec2.internal",
		ProviderID: "aws:///ap-northeast-1a/i-unregistered1",
	}
	inst := &EC2Instance{
		InstanceID:       "i-unregistered1",
		State:            "running",
		AvailabilityZone: "ap-northeast-1a",
		// 不在 cfg.Dedicated 登錄表，也没有 ASG
	}
	d := Attest(node, inst, testConfig())
	if d.Attested {
		t.Fatalf("unregistered node must not be attested, got %+v", d)
	}
	if len(d.Labels) != 0 || len(d.TaintsToRemove) != 0 {
		t.Errorf("unregistered node must keep taints, got %+v", d)
	}
	if d.Alert == nil {
		t.Error("expected alert for unregistered node")
	}
}

// 12. providerID 解析：合法與各種非法格式
func TestParseProviderID(t *testing.T) {
	zone, id, err := ParseProviderID("aws:///ap-northeast-1c/i-0abc")
	if err != nil || zone != "ap-northeast-1c" || id != "i-0abc" {
		t.Errorf("valid parse failed: zone=%q id=%q err=%v", zone, id, err)
	}
	for _, bad := range []string{"", "aws://i-0abc", "gce://xxx", "aws:///zone/", "aws:///i-0abc"} {
		if _, _, err := ParseProviderID(bad); err == nil {
			t.Errorf("expected error for %q", bad)
		}
	}
}
