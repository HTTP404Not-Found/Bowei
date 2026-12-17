// Command node-attestor 是任務 0.28／1.27a 的常驻程式（部署層）。
//
// 以 static pod 跑在控制節點（見 manifests/node-attestor.yaml）：
//
//  1. 列出所有 Node，取 providerID／labels／taints；
//  2. 經 ec2:DescribeInstances 查詢 providerID 指向的實例；
//  3. 經 s3:GetObject 讀 node-broker 專屬節點登錄表（任務 1.27a）；
//  4. 呼叫 attestor.AttestOrchestrator 決策；
//  5. 通過 → patch Node（設定 node-restriction.kubernetes.io/pool、
//     tenant 標籤，移除 CA startup taint）；
//  6. 不通過 → 保留 taint、不標記，經 sns:Publish 送告警
//     （DoD 0.28：ASG 外手動加入的 EC2 不會被標記、SNS 收到告警）。
//
// Kubernetes API 用 in-cluster ServiceAccount token（ServiceAccount
// node-attestor 綁定只能讀寫 Node 的 ClusterRole）；本機除錯時可用
// --api-server／--token-file／--ca-file 覆寫（例如接 kubectl proxy）。
//
// AWS 憑據：控制節點的 LabInstanceProfile（ec2:DescribeInstances、
// sns:Publish、s3:GetObject）；本機除錯時用 AWS_PROFILE。
package main

import (
	"bytes"
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"net/http"
	"os"
	"strings"
	"time"

	"github.com/aws/aws-sdk-go-v2/aws"
	awsconfig "github.com/aws/aws-sdk-go-v2/config"
	"github.com/aws/aws-sdk-go-v2/service/ec2"
	"github.com/aws/aws-sdk-go-v2/service/s3"
	"github.com/aws/aws-sdk-go-v2/service/sns"
	"gopkg.in/yaml.v3"

	"github.com/hwyuan/hwyuan-operators/node-attestor"
)

// ----------------------------------------------------------------------
// 設定檔（secret node-attestor-config 掛載於 /etc/node-attestor/config.yaml）
// ----------------------------------------------------------------------

type fileConfig struct {
	ControlASG            string   `yaml:"controlASG"`
	SharedASGs            []string `yaml:"sharedASGs"`
	LaunchTemplateID      string   `yaml:"launchTemplateID"`
	LaunchTemplateVersion string   `yaml:"launchTemplateVersion"`
	AMIID                 string   `yaml:"amiID"`
	// DedicatedRegistry 形如 s3://<bucket>/<key>（任務 1.27a 登錄表）。
	DedicatedRegistry string `yaml:"dedicatedRegistry"`
}

// ----------------------------------------------------------------------
// Kubernetes 最小 REST client（只用 Node 讀寫，不引入 client-go）
// ----------------------------------------------------------------------

type patchOp struct {
	Op    string `json:"op"`
	Path  string `json:"path"`
	Value any    `json:"value,omitempty"`
}

type K8sClient struct {
	baseURL string
	token   string
	http    *http.Client
}

type nodeListItem struct {
	Metadata struct {
		Name   string            `json:"name"`
		Labels map[string]string `json:"labels"`
	} `json:"metadata"`
	Spec struct {
		ProviderID string `json:"providerID"`
		Taints     []struct {
			Key    string `json:"key"`
			Value  string `json:"value"`
			Effect string `json:"effect"`
		} `json:"taints"`
	} `json:"spec"`
}

type nodeList struct {
	Items []nodeListItem `json:"items"`
}

func (k *K8sClient) do(ctx context.Context, method, path string, body []byte, contentType string) ([]byte, error) {
	var rdr *bytes.Reader
	if body != nil {
		rdr = bytes.NewReader(body)
	} else {
		rdr = bytes.NewReader(nil)
	}
	req, err := http.NewRequestWithContext(ctx, method, k.baseURL+path, rdr)
	if err != nil {
		return nil, err
	}
	if k.token != "" {
		req.Header.Set("Authorization", "Bearer "+k.token)
	}
	if contentType != "" {
		req.Header.Set("Content-Type", contentType)
	}
	resp, err := k.http.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	buf := new(bytes.Buffer)
	if _, err := buf.ReadFrom(resp.Body); err != nil {
		return nil, err
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, fmt.Errorf("%s %s → HTTP %d: %s", method, path, resp.StatusCode, buf.String())
	}
	return buf.Bytes(), nil
}

func (k *K8sClient) ListNodes(ctx context.Context) ([]attestor.NodeInfo, error) {
	raw, err := k.do(ctx, http.MethodGet, "/api/v1/nodes", nil, "")
	if err != nil {
		return nil, err
	}
	var list nodeList
	if err := json.Unmarshal(raw, &list); err != nil {
		return nil, err
	}
	out := make([]attestor.NodeInfo, 0, len(list.Items))
	for _, it := range list.Items {
		n := attestor.NodeInfo{
			Name:       it.Metadata.Name,
			ProviderID: it.Spec.ProviderID,
			Labels:     it.Metadata.Labels,
		}
		for _, t := range it.Spec.Taints {
			n.Taints = append(n.Taints, attestor.Taint{Key: t.Key, Value: t.Value, Effect: t.Effect})
		}
		out = append(out, n)
	}
	return out, nil
}

// PatchNode 以 JSON Patch 套用標籤（add）與 startup taint 移除（remove）。
func (k *K8sClient) PatchNode(ctx context.Context, name string, ops []patchOp) error {
	if len(ops) == 0 {
		return nil
	}
	body, err := json.Marshal(ops)
	if err != nil {
		return err
	}
	_, err = k.do(ctx, http.MethodPatch, "/api/v1/nodes/"+name, body, "application/json-patch+json")
	return err
}

// jsonPointerEscape 轉義 JSON Pointer 的 `~` 與 `/`（標籤鍵含 `/`）。
func jsonPointerEscape(s string) string {
	s = strings.ReplaceAll(s, "~", "~0")
	return strings.ReplaceAll(s, "/", "~1")
}

// ----------------------------------------------------------------------
// AWS 實作（注入 attestor 的三個介面）
// ----------------------------------------------------------------------

type AwsEC2 struct{ c *ec2.Client }

func (a *AwsEC2) DescribeInstances(instanceIDs []string) ([]attestor.EC2Instance, error) {
	out, err := a.c.DescribeInstances(context.Background(), &ec2.DescribeInstancesInput{
		InstanceIds: instanceIDs,
	})
	if err != nil {
		// 實例不存在是正常決策輸入（→ instance-not-found 告警），不是程式錯誤。
		if strings.Contains(err.Error(), "InvalidInstanceID.NotFound") {
			return nil, nil
		}
		return nil, err
	}
	var result []attestor.EC2Instance
	for _, res := range out.Reservations {
		for _, inst := range res.Instances {
			e := attestor.EC2Instance{
				InstanceID:       aws.ToString(inst.InstanceId),
				State:            string(inst.State.Name),
				AvailabilityZone: aws.ToString(inst.Placement.AvailabilityZone),
				ImageID:          aws.ToString(inst.ImageId),
			}
			for _, tag := range inst.Tags {
				switch aws.ToString(tag.Key) {
				case "aws:autoscaling:groupName":
					e.AutoScalingGroup = aws.ToString(tag.Value)
				case "tenant":
					e.TenantTag = aws.ToString(tag.Value)
				case "aws:ec2launchtemplate:id":
					e.LaunchTemplateID = aws.ToString(tag.Value)
				case "aws:ec2launchtemplate:version":
					e.LaunchTemplateVersion = aws.ToString(tag.Value)
				}
			}
			result = append(result, e)
		}
	}
	return result, nil
}

type AwsSNS struct {
	c     *sns.Client
	topic string
}

func (a *AwsSNS) Publish(alert attestor.Alert) error {
	msg, err := json.Marshal(alert)
	if err != nil {
		return err
	}
	_, err = a.c.Publish(context.Background(), &sns.PublishInput{
		TopicArn: aws.String(a.topic),
		Subject:  aws.String(fmt.Sprintf("node-attestor %s %s", alert.Type, alert.Node)),
		Message:  aws.String(string(msg)),
	})
	return err
}

// AwsS3Registry 讀 s3://<bucket>/<key> 的 {"registrations":[{instance_id,tenant}]}。
type AwsS3Registry struct {
	c      *s3.Client
	bucket string
	key    string
}

func (a *AwsS3Registry) Dedicated() (map[string]attestor.Registration, error) {
	out := map[string]attestor.Registration{}
	raw, err := a.c.GetObject(context.Background(), &s3.GetObjectInput{
		Bucket: aws.String(a.bucket),
		Key:    aws.String(a.key),
	})
	if err != nil {
		// 物件不存在 → 空登錄表（fail-closed：比對不到 → 節點不被標記）。
		if strings.Contains(err.Error(), "NoSuchKey") {
			return out, nil
		}
		return nil, err
	}
	defer raw.Body.Close()
	var doc struct {
		Registrations []struct {
			InstanceID string `json:"instance_id"`
			Tenant     string `json:"tenant"`
		} `json:"registrations"`
	}
	if err := json.NewDecoder(raw.Body).Decode(&doc); err != nil {
		return nil, fmt.Errorf("登錄表 JSON 解析失敗：%w", err)
	}
	for _, r := range doc.Registrations {
		out[r.InstanceID] = attestor.Registration{InstanceID: r.InstanceID, Tenant: r.Tenant}
	}
	return out, nil
}

// ----------------------------------------------------------------------
// main
// ----------------------------------------------------------------------

func main() {
	configPath := flag.String("config", "/etc/node-attestor/config.yaml", "設定檔路徑")
	snsTopic := flag.String("sns-topic", "", "SNS 告警 topic ARN")
	interval := flag.Duration("interval", 30*time.Second, "輪詢间隔")
	once := flag.Bool("once", false, "只跑一輪後結束（除錯用）")
	// 本機除錯覆寫（in-cluster 時留空）。
	apiServer := flag.String("api-server", "", "覆寫 API server（預設用 KUBERNETES_SERVICE_HOST/PORT）")
	tokenFile := flag.String("token-file", "", "覆寫 SA token 路徑")
	caFile := flag.String("ca-file", "", "覆寫 CA 路徑")
	flag.Parse()

	if *snsTopic == "" {
		log.Fatal("--sns-topic 必填")
	}

	rawCfg, err := os.ReadFile(*configPath)
	if err != nil {
		log.Fatalf("讀設定檔失敗：%v", err)
	}
	var fc fileConfig
	if err := yaml.Unmarshal(rawCfg, &fc); err != nil {
		log.Fatalf("解析設定檔失敗：%v", err)
	}

	// --- Kubernetes client ---
	base := *apiServer
	if base == "" {
		host := os.Getenv("KUBERNETES_SERVICE_HOST")
		port := os.Getenv("KUBERNETES_SERVICE_PORT")
		if host == "" || port == "" {
			log.Fatal("非 in-cluster 且未給 --api-server")
		}
		base = fmt.Sprintf("https://%s:%s", host, port)
	}
	tokenPath := *tokenFile
	if tokenPath == "" {
		tokenPath = "/var/run/secrets/kubernetes.io/serviceaccount/token"
	}
	token, _ := os.ReadFile(tokenPath) // 不存在 → 匿名（例如 kubectl proxy）
	caPath := *caFile
	if caPath == "" {
		caPath = "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"
	}
	tls := transport(base)
	if _, err := os.Stat(caPath); err == nil {
		if pool, perr := loadCAPool(caPath); perr == nil {
			tls = transportWithCA(base, pool)
		}
	}
	k8s := &K8sClient{baseURL: strings.TrimRight(base, "/"), token: strings.TrimSpace(string(token)), http: tls}

	// --- AWS clients ---
	ctx := context.Background()
	awsCfg, err := awsconfig.LoadDefaultConfig(ctx)
	if err != nil {
		log.Fatalf("載入 AWS 設定失敗：%v", err)
	}
	orch := &attestor.AttestOrchestrator{
		EC2:  &AwsEC2{c: ec2.NewFromConfig(awsCfg)},
		SNS:  &AwsSNS{c: sns.NewFromConfig(awsCfg), topic: *snsTopic},
		Regs: nil,
		Config: attestor.Config{
			ControlASG:            fc.ControlASG,
			SharedASGs:            fc.SharedASGs,
			LaunchTemplateID:      fc.LaunchTemplateID,
			LaunchTemplateVersion: fc.LaunchTemplateVersion,
			AMIID:                 fc.AMIID,
		},
	}
	if fc.DedicatedRegistry != "" {
		bucket, key, perr := parseS3URI(fc.DedicatedRegistry)
		if perr != nil {
			log.Fatalf("dedicatedRegistry 格式錯誤：%v", perr)
		}
		orch.Regs = &AwsS3Registry{c: s3.NewFromConfig(awsCfg), bucket: bucket, key: key}
		log.Printf("登錄表：%s/%s", bucket, key)
	}

	// --- 主迴圈 ---
	for {
		runOnce(ctx, k8s, orch)
		if *once {
			return
		}
		time.Sleep(*interval)
	}
}

func runOnce(ctx context.Context, k8s *K8sClient, orch *attestor.AttestOrchestrator) {
	nodes, err := k8s.ListNodes(ctx)
	if err != nil {
		log.Printf("列取 Node 失敗：%v", err)
		return
	}
	attested, rejected := 0, 0
	for _, n := range nodes {
		d := orch.Process(n)
		if d.Attested {
			attested++
			ops := buildPatchOps(n, d)
			if len(ops) == 0 {
				log.Printf("節點 %s 已標記（pool=%s），跳過 patch", n.Name, d.Pool)
				continue
			}
			if perr := k8s.PatchNode(ctx, n.Name, ops); perr != nil {
				log.Printf("節點 %s patch 失敗：%v", n.Name, perr)
				continue
			}
			log.Printf("節點 %s 通過驗證（pool=%s）：已套用 %d 個 patch op（%s）",
				n.Name, d.Pool, len(ops), d.Reason)
			continue
		}
		rejected++
		alertType, severity := "", ""
		if d.Alert != nil {
			alertType, severity = d.Alert.Type, d.Alert.Severity
		}
		log.Printf("節點 %s 拒絕驗證（%s/%s）：%s", n.Name, severity, alertType, d.Reason)
	}
	log.Printf("本輪完成：%d 節點，通過 %d，拒絕 %d（告警已送 %s）",
		len(nodes), attested, rejected, orch.SNS.(*AwsSNS).topic)
}

// buildPatchOps 產生「補標籤＋移除 startup taint」的 JSON Patch。
// 標籤已存在且值相同、且沒有 startup taint 時回傳空（冪等）。
func buildPatchOps(n attestor.NodeInfo, d attestor.Decision) []patchOp {
	var ops []patchOp
	for k, v := range d.Labels {
		if cur, ok := n.Labels[k]; ok && cur == v {
			continue
		}
		ops = append(ops, patchOp{Op: "add", Path: "/metadata/labels/" + jsonPointerEscape(k), Value: v})
	}
	// taint 移除：由大索引開始，避免 remove 後索引位移。
	var idxs []int
	for i, t := range n.Taints {
		if strings.HasPrefix(t.Key, attestor.StartupTaintPrefix) {
			idxs = append(idxs, i)
		}
	}
	for i := len(idxs) - 1; i >= 0; i-- {
		ops = append(ops, patchOp{Op: "remove", Path: fmt.Sprintf("/spec/taints/%d", idxs[i])})
	}
	return ops
}

func parseS3URI(uri string) (bucket, key string, err error) {
	rest := strings.TrimPrefix(uri, "s3://")
	if rest == uri || rest == "" {
		return "", "", fmt.Errorf("预期 s3://<bucket>/<key>，得到 %q", uri)
	}
	parts := strings.SplitN(rest, "/", 2)
	if len(parts) != 2 || parts[0] == "" || parts[1] == "" {
		return "", "", fmt.Errorf("预期 s3://<bucket>/<key>，得到 %q", uri)
	}
	return parts[0], parts[1], nil
}

func transport(base string) *http.Client {
	if strings.HasPrefix(base, "http://") {
		return &http.Client{Timeout: 30 * time.Second}
	}
	return &http.Client{Timeout: 30 * time.Second}
}

func transportWithCA(base string, pool *x509.CertPool) *http.Client {
	return &http.Client{Timeout: 30 * time.Second, Transport: &http.Transport{
		TLSClientConfig: &tls.Config{RootCAs: pool},
	}}
}

func loadCAPool(path string) (*x509.CertPool, error) {
	pem, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	pool := x509.NewCertPool()
	if !pool.AppendCertsFromPEM(pem) {
		return nil, fmt.Errorf("CA 憑證解析失敗：%s", path)
	}
	return pool, nil
}
