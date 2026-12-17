// Package attestor 的 AWS client 介面層（工作包 AE）。
//
// 決策邏輯（Attest）保持純函式；所有對外部系統的依賴
// （EC2 DescribeInstances、SNS Publish、node-broker 登錄表）都收斂到本檔的
// 三個介面，真實實作（aws-sdk-go-v2 或 CLI）與 fake 測試實作都可注入。
//
// 本輪只交付介面定義＋fake＋測試，**不呼叫真實 AWS API**（真實 client 的
// SDK 綁定屬部署層，見 STATUS.md「未做」節）。
package attestor

import "fmt"

// EC2Describer 是 ec2:DescribeInstances 的最小介面
// （static pod 以 rke2-server 角色的 ec2:DescribeInstances 權限呼叫，DoD 0.28）。
type EC2Describer interface {
	DescribeInstances(instanceIDs []string) ([]EC2Instance, error)
}

// SNSAlerter 是告警送出介面（DoD 0.28：任一驗證不符 → SNS 收到告警）。
type SNSAlerter interface {
	Publish(alert Alert) error
}

// RegistrationStore 是 node-broker 專屬節點登錄表的讀取介面（DoD 1.27a：
// node-broker 啟動前登錄 instanceID→租戶；attestor 比對後標記）。
// 真實部署時由共享儲存（S3／API）實作；此處只定義介面。
type RegistrationStore interface {
	Dedicated() (map[string]Registration, error)
}

// AttestOrchestrator 把「查 EC2 → 取登錄表 → 決策 → 告警」串成可測流程。
// 三個依賴全部注入；任何一個回傳錯誤即以 Decision.Reason 呈現、不 panic。
type AttestOrchestrator struct {
	EC2    EC2Describer
	SNS    SNSAlerter
	Regs   RegistrationStore
	Config Config // 平台預期（ASG／LT／AMI）；Dedicated 由 Regs 動態補入
}

// Process 對單一 Node 執行完整驗證：
//  1. 解析 providerID 取得 instanceID；
//  2. 經 EC2Describer 查詢實例（查無 → instance-not-found 告警）；
//  3. 經 RegistrationStore 取得專屬節點登錄表，填入 Config.Dedicated；
//  4. 呼叫 Attest 決策；未通過且有 Alert 時經 SNSAlerter 送出。
func (o *AttestOrchestrator) Process(node NodeInfo) Decision {
	zone, instanceID, err := ParseProviderID(node.ProviderID)
	if err != nil {
		return o.fail(node, rejectDecision(node, "critical", "invalid-provider-id", "%s", err))
	}

	instances, err := o.EC2.DescribeInstances([]string{instanceID})
	if err != nil {
		return o.fail(node, rejectDecision(node, "critical", "describe-failed",
			"ec2:DescribeInstances 查詢 %s 失敗：%s", instanceID, err))
	}
	var inst *EC2Instance
	for i := range instances {
		if instances[i].InstanceID == instanceID {
			inst = &instances[i]
			break
		}
	}

	cfg := o.Config
	if o.Regs != nil {
		dedicated, err := o.Regs.Dedicated()
		if err != nil {
			return o.fail(node, rejectDecision(node, "critical", "registry-unavailable",
				"node-broker 登錄表讀取失敗：%s", err))
		}
		cfg.Dedicated = dedicated
	}

	d := Attest(node, inst, cfg)
	if !d.Attested {
		return o.fail(node, d)
	}
	_ = zone // zone 一致性由 Attest 內比對（providerID vs 實例 AZ）
	return d
}

// fail 將不通過決策的 Alert 送經 SNSAlerter；送出失敗不改變決策，
// 只在 Reason 留下軌跡（告警軌跡可供營運端重試）。
func (o *AttestOrchestrator) fail(node NodeInfo, d Decision) Decision {
	if d.Alert != nil && o.SNS != nil {
		if perr := o.SNS.Publish(*d.Alert); perr != nil {
			d.Reason = fmt.Sprintf("%s（SNS 告警送出失敗：%s）", d.Reason, perr)
		}
	}
	return d
}

// rejectDecision 組出不通過決策（與 Attest 的 reject 同形）。
func rejectDecision(node NodeInfo, severity, alertType, format string, args ...any) Decision {
	msg := fmt.Sprintf(format, args...)
	return Decision{
		Attested: false,
		Reason:   msg,
		Alert: &Alert{
			Severity: severity,
			Type:     alertType,
			Node:     node.Name,
			Message:  msg,
		},
	}
}

// ----------------------------------------------------------------------
// Fakes（測試注入用；不連 AWS）
// ----------------------------------------------------------------------

// FakeEC2Describer 記錄查詢呼叫並回傳預設實例表。
type FakeEC2Describer struct {
	Instances []EC2Instance
	Err       error
	Calls     [][]string // 每次 DescribeInstances 的 instanceIDs
}

func (f *FakeEC2Describer) DescribeInstances(instanceIDs []string) ([]EC2Instance, error) {
	f.Calls = append(f.Calls, instanceIDs)
	if f.Err != nil {
		return nil, f.Err
	}
	var out []EC2Instance
	for _, id := range instanceIDs {
		for _, inst := range f.Instances {
			if inst.InstanceID == id {
				out = append(out, inst)
			}
		}
	}
	return out, nil
}

// FakeSNSAlerter 記錄送出的告警。
type FakeSNSAlerter struct {
	Published []Alert
	Err       error
}

func (f *FakeSNSAlerter) Publish(alert Alert) error {
	f.Published = append(f.Published, alert)
	return f.Err
}

// FakeRegistrationStore 回傳預設登錄表（模擬 node-broker 的 registry.py）。
type FakeRegistrationStore struct {
	DedicatedMap map[string]Registration
	Err          error
	Calls        int
}

func (f *FakeRegistrationStore) Dedicated() (map[string]Registration, error) {
	f.Calls++
	if f.Err != nil {
		return nil, f.Err
	}
	return f.DedicatedMap, nil
}
