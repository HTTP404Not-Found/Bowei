// aws_client 介面層測試（工作包 AE）：全部使用 fake，不連 AWS／K8s。
package attestor

import (
	"errors"
	"strings"
	"testing"
)

func dedicatedNode() NodeInfo {
	return NodeInfo{
		Name:       "ip-10-0-2-20.ec2.internal",
		ProviderID: "aws:///ap-northeast-1a/i-dedicated00001",
		Taints: []Taint{
			{Key: StartupTaintPrefix + "unverified", Value: "true", Effect: "NoSchedule"},
		},
	}
}

func dedicatedInstance() EC2Instance {
	return EC2Instance{
		InstanceID:            "i-dedicated00001",
		State:                 "running",
		AvailabilityZone:      "ap-northeast-1a",
		ImageID:               "ami-0123456789abcdef0",
		LaunchTemplateID:      "lt-0123456789abcdef0",
		LaunchTemplateVersion: "3",
		TenantTag:             "tenant-acme",
	}
}

func orchestrator(ec2 *FakeEC2Describer, sns *FakeSNSAlerter, regs *FakeRegistrationStore) *AttestOrchestrator {
	return &AttestOrchestrator{EC2: ec2, SNS: sns, Regs: regs, Config: testConfig()}
}

// 1. 專屬節點完整流程：EC2 查詢＋登錄表比對 → attested + pool=dedicated
func TestOrchestratorDedicatedNodeOK(t *testing.T) {
	ec2 := &FakeEC2Describer{Instances: []EC2Instance{dedicatedInstance()}}
	sns := &FakeSNSAlerter{}
	regs := &FakeRegistrationStore{DedicatedMap: map[string]Registration{
		"i-dedicated00001": {InstanceID: "i-dedicated00001", Tenant: "tenant-acme"},
	}}
	d := orchestrator(ec2, sns, regs).Process(dedicatedNode())

	if !d.Attested {
		t.Fatalf("expected attested, got reason=%s", d.Reason)
	}
	if d.Pool != PoolDedicated {
		t.Errorf("pool = %q, want %q", d.Pool, PoolDedicated)
	}
	if got := d.Labels[TenantLabelKey]; got != "tenant-acme" {
		t.Errorf("tenant label = %q, want tenant-acme", got)
	}
	if len(sns.Published) != 0 {
		t.Errorf("expected no SNS alert, got %v", sns.Published)
	}
	// EC2 查詢以 providerID 的 instanceID 進行
	if len(ec2.Calls) != 1 || ec2.Calls[0][0] != "i-dedicated00001" {
		t.Errorf("DescribeInstances calls = %v", ec2.Calls)
	}
	if regs.Calls != 1 {
		t.Errorf("registry reads = %d, want 1", regs.Calls)
	}
}

// 2. 租戶 tag 與登錄表不符 → 拒絕＋SNS 告警（DoD 1.27a）
func TestOrchestratorTenantMismatchAlerts(t *testing.T) {
	inst := dedicatedInstance()
	inst.TenantTag = "tenant-evil"
	ec2 := &FakeEC2Describer{Instances: []EC2Instance{inst}}
	sns := &FakeSNSAlerter{}
	regs := &FakeRegistrationStore{DedicatedMap: map[string]Registration{
		"i-dedicated00001": {InstanceID: "i-dedicated00001", Tenant: "tenant-acme"},
	}}
	d := orchestrator(ec2, sns, regs).Process(dedicatedNode())

	if d.Attested {
		t.Fatal("expected rejection on tenant mismatch")
	}
	if d.Alert == nil || d.Alert.Type != "tenant-mismatch" {
		t.Fatalf("alert = %+v, want tenant-mismatch", d.Alert)
	}
	if len(sns.Published) != 1 || sns.Published[0].Type != "tenant-mismatch" {
		t.Errorf("SNS published = %v, want one tenant-mismatch", sns.Published)
	}
}

// 3. 不在登錄表且非 ASG 成員（手動加入）→ manual-join 告警（DoD 0.28）
func TestOrchestratorManualJoinAlerts(t *testing.T) {
	inst := dedicatedInstance()
	inst.TenantTag = "" // 無租戶 tag、無 ASG
	ec2 := &FakeEC2Describer{Instances: []EC2Instance{inst}}
	sns := &FakeSNSAlerter{}
	regs := &FakeRegistrationStore{DedicatedMap: map[string]Registration{}}
	d := orchestrator(ec2, sns, regs).Process(dedicatedNode())

	if d.Attested {
		t.Fatal("expected rejection for manual join")
	}
	if d.Alert == nil || d.Alert.Type != "manual-join" {
		t.Fatalf("alert = %+v, want manual-join", d.Alert)
	}
	if len(sns.Published) != 1 {
		t.Errorf("SNS published = %v, want 1 alert", sns.Published)
	}
}

// 4. providerID 無效 → 不查 EC2、直接拒絕
func TestOrchestratorInvalidProviderID(t *testing.T) {
	ec2 := &FakeEC2Describer{}
	sns := &FakeSNSAlerter{}
	node := dedicatedNode()
	node.ProviderID = "gce:///something"
	d := orchestrator(ec2, sns, &FakeRegistrationStore{}).Process(node)

	if d.Attested || d.Alert == nil || d.Alert.Type != "invalid-provider-id" {
		t.Fatalf("decision = %+v, want invalid-provider-id rejection", d)
	}
	if len(ec2.Calls) != 0 {
		t.Errorf("EC2 should not be queried, calls = %v", ec2.Calls)
	}
}

// 5. EC2 查詢失敗 → describe-failed 拒絕＋告警，不 panic
func TestOrchestratorDescribeFailure(t *testing.T) {
	ec2 := &FakeEC2Describer{Err: errors.New("ThrottlingException: Rate exceeded")}
	sns := &FakeSNSAlerter{}
	d := orchestrator(ec2, sns, &FakeRegistrationStore{}).Process(dedicatedNode())

	if d.Attested {
		t.Fatal("expected rejection")
	}
	if d.Alert == nil || d.Alert.Type != "describe-failed" {
		t.Fatalf("alert = %+v, want describe-failed", d.Alert)
	}
	if len(sns.Published) != 1 {
		t.Errorf("SNS published = %v, want 1", sns.Published)
	}
}

// 6. 登錄表讀取失敗 → registry-unavailable 拒絕（fail-closed）
func TestOrchestratorRegistryFailure(t *testing.T) {
	ec2 := &FakeEC2Describer{Instances: []EC2Instance{dedicatedInstance()}}
	sns := &FakeSNSAlerter{}
	regs := &FakeRegistrationStore{Err: errors.New("S3 403")}
	d := orchestrator(ec2, sns, regs).Process(dedicatedNode())

	if d.Attested {
		t.Fatal("expected fail-closed rejection")
	}
	if d.Alert == nil || d.Alert.Type != "registry-unavailable" {
		t.Fatalf("alert = %+v, want registry-unavailable", d.Alert)
	}
}

// 7. SNS 送出失敗不改變決策，但 Reason 留下軌跡
func TestOrchestratorSNSPublishFailure(t *testing.T) {
	inst := dedicatedInstance()
	inst.State = "stopped" // 非 running → 拒絕並告警
	ec2 := &FakeEC2Describer{Instances: []EC2Instance{inst}}
	sns := &FakeSNSAlerter{Err: errors.New("sns:Publish throttled")}
	d := orchestrator(ec2, sns, &FakeRegistrationStore{}).Process(dedicatedNode())

	if d.Attested {
		t.Fatal("expected rejection (instance stopped)")
	}
	if len(sns.Published) != 1 {
		t.Errorf("SNS attempted publishes = %d, want 1", len(sns.Published))
	}
	if !strings.Contains(d.Reason, "SNS 告警送出失敗") {
		t.Errorf("reason should mention publish failure: %q", d.Reason)
	}
}

// 8. 共享節點：經 orchestrator 全鏈路（Config 無 Dedicated 命中）→ pool=shared
func TestOrchestratorSharedNodeOK(t *testing.T) {
	ec2 := &FakeEC2Describer{Instances: []EC2Instance{*sharedInstance()}}
	sns := &FakeSNSAlerter{}
	regs := &FakeRegistrationStore{DedicatedMap: map[string]Registration{}}
	d := orchestrator(ec2, sns, regs).Process(sharedNode())

	if !d.Attested || d.Pool != PoolShared {
		t.Fatalf("decision = %+v, want attested shared", d)
	}
	if len(sns.Published) != 0 {
		t.Errorf("expected no alert, got %v", sns.Published)
	}
}
