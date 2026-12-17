# VERIFY.md — 實際測試輸出

執行環境：Linux（Oracle），Go 1.27.1 linux/arm64（/usr/local/go/bin/go）。
執行指令：

```bash
cd /home/ubuntu/hwyuan/hwyuan-operators
export PATH=$PATH:/usr/local/go/bin
gofmt -l .          # 2026-12-16 WORKPKG-GM 重跑僅列 compose-converter/converter_aq_test.go（檔尾缺換行，非格式缺陷；該檔不在本包範圍，未動）
go build ./...      # 成功
go vet ./...        # 成功（無警告）
go test -count=1 -v ./...
```

結果摘要：**47 個頂層測試全數通過**（node-attestor 20 個、compose-converter 27 個；
含子測試共 67 個 RUN 全 PASS）。2026-12-16 更新（WORKPKG-GM）：Go 段數字由舊版
「33 個頂層測試（12＋21）、53 RUN」更正為本次實測值（`go test -v ./...` 計數：
`^--- PASS` 47、`^=== RUN` 67），下節完整輸出亦換成本次重跑結果。先前 2026-12-16
另一次更新（compose-converter 新增任務 1.64 相容性測試 4 個，compat_test.go
17→21，並修復 `deploy.resources` 數值型欄位 unmarshal 缺陷 flexString）。

## go test -count=1 -v ./... 完整輸出

```
=== RUN   TestCompatF3_NoFixtureBlocked
=== RUN   TestCompatF3_NoFixtureBlocked/gitea
=== RUN   TestCompatF3_NoFixtureBlocked/grafana-prometheus
=== RUN   TestCompatF3_NoFixtureBlocked/minio
=== RUN   TestCompatF3_NoFixtureBlocked/mongo
=== RUN   TestCompatF3_NoFixtureBlocked/nextcloud
=== RUN   TestCompatF3_NoFixtureBlocked/nginx
=== RUN   TestCompatF3_NoFixtureBlocked/postgres
=== RUN   TestCompatF3_NoFixtureBlocked/redis
=== RUN   TestCompatF3_NoFixtureBlocked/traefik
=== RUN   TestCompatF3_NoFixtureBlocked/wordpress-mysql
--- PASS: TestCompatF3_NoFixtureBlocked (0.00s)
    --- PASS: TestCompatF3_NoFixtureBlocked/gitea (0.00s)
    --- PASS: TestCompatF3_NoFixtureBlocked/grafana-prometheus (0.00s)
    --- PASS: TestCompatF3_NoFixtureBlocked/minio (0.00s)
    --- PASS: TestCompatF3_NoFixtureBlocked/mongo (0.00s)
    --- PASS: TestCompatF3_NoFixtureBlocked/nextcloud (0.00s)
    --- PASS: TestCompatF3_NoFixtureBlocked/nginx (0.00s)
    --- PASS: TestCompatF3_NoFixtureBlocked/postgres (0.00s)
    --- PASS: TestCompatF3_NoFixtureBlocked/redis (0.00s)
    --- PASS: TestCompatF3_NoFixtureBlocked/traefik (0.00s)
    --- PASS: TestCompatF3_NoFixtureBlocked/wordpress-mysql (0.00s)
=== RUN   TestCompatF4_ClassificationMatchesPlan
=== RUN   TestCompatF4_ClassificationMatchesPlan/nginx
=== RUN   TestCompatF4_ClassificationMatchesPlan/wordpress-mysql
=== RUN   TestCompatF4_ClassificationMatchesPlan/redis
=== RUN   TestCompatF4_ClassificationMatchesPlan/nextcloud
=== RUN   TestCompatF4_ClassificationMatchesPlan/gitea
=== RUN   TestCompatF4_ClassificationMatchesPlan/postgres
=== RUN   TestCompatF4_ClassificationMatchesPlan/mongo
=== RUN   TestCompatF4_ClassificationMatchesPlan/minio
=== RUN   TestCompatF4_ClassificationMatchesPlan/traefik
=== RUN   TestCompatF4_ClassificationMatchesPlan/grafana-prometheus
--- PASS: TestCompatF4_ClassificationMatchesPlan (0.00s)
    --- PASS: TestCompatF4_ClassificationMatchesPlan/nginx (0.00s)
    --- PASS: TestCompatF4_ClassificationMatchesPlan/wordpress-mysql (0.00s)
    --- PASS: TestCompatF4_ClassificationMatchesPlan/redis (0.00s)
    --- PASS: TestCompatF4_ClassificationMatchesPlan/nextcloud (0.00s)
    --- PASS: TestCompatF4_ClassificationMatchesPlan/gitea (0.00s)
    --- PASS: TestCompatF4_ClassificationMatchesPlan/postgres (0.00s)
    --- PASS: TestCompatF4_ClassificationMatchesPlan/mongo (0.00s)
    --- PASS: TestCompatF4_ClassificationMatchesPlan/minio (0.00s)
    --- PASS: TestCompatF4_ClassificationMatchesPlan/traefik (0.00s)
    --- PASS: TestCompatF4_ClassificationMatchesPlan/grafana-prometheus (0.00s)
=== RUN   TestCompatF5_MissingVars
--- PASS: TestCompatF5_MissingVars (0.00s)
=== RUN   TestCompatEndToEndValuesShape
--- PASS: TestCompatEndToEndValuesShape (0.00s)
=== RUN   TestLinksMapped
--- PASS: TestLinksMapped (0.00s)
=== RUN   TestUlimitsMapped
--- PASS: TestUlimitsMapped (0.00s)
=== RUN   TestOsWindowsMapped
--- PASS: TestOsWindowsMapped (0.00s)
=== RUN   TestOsWindowsPrivilegedBlocked
--- PASS: TestOsWindowsPrivilegedBlocked (0.00s)
=== RUN   TestPidIpcHostAdjusted
--- PASS: TestPidIpcHostAdjusted (0.00s)
=== RUN   TestNewFieldsBackwardCompatible
--- PASS: TestNewFieldsBackwardCompatible (0.00s)
=== RUN   TestPortsInference
--- PASS: TestPortsInference (0.00s)
=== RUN   TestXHwyuanOverride
--- PASS: TestXHwyuanOverride (0.00s)
=== RUN   TestMissingVariables
--- PASS: TestMissingVariables (0.00s)
=== RUN   TestBuildBlocked
--- PASS: TestBuildBlocked (0.00s)
=== RUN   TestNamedAndAnonymousVolumes
--- PASS: TestNamedAndAnonymousVolumes (0.00s)
=== RUN   TestDependsOn
--- PASS: TestDependsOn (0.00s)
=== RUN   TestCompletedSuccessfullyBecomesJob
--- PASS: TestCompletedSuccessfullyBecomesJob (0.00s)
=== RUN   TestBlockedConstructs
--- PASS: TestBlockedConstructs (0.00s)
=== RUN   TestHostMounts
--- PASS: TestHostMounts (0.00s)
=== RUN   TestRelativeBindMount
--- PASS: TestRelativeBindMount (0.00s)
=== RUN   TestGpuReassignment
--- PASS: TestGpuReassignment (0.00s)
=== RUN   TestNotedFields
--- PASS: TestNotedFields (0.00s)
=== RUN   TestBasicFieldMapping
--- PASS: TestBasicFieldMapping (0.00s)
=== RUN   TestNetworkModeServiceSidecar
--- PASS: TestNetworkModeServiceSidecar (0.00s)
=== RUN   TestDockerRunOptions
--- PASS: TestDockerRunOptions (0.00s)
=== RUN   TestStackName
--- PASS: TestStackName (0.00s)
=== RUN   TestConvertFromFixtureFile
    fixture_test.go:35: report counts: mapped=12 adjusted=7 noted=2 blocked=0
    fixture_test.go:37: missing variables: [DB_HOST]
--- PASS: TestConvertFromFixtureFile (0.00s)
PASS
ok  	github.com/hwyuan/hwyuan-operators/compose-converter	0.017s
=== RUN   TestAttestSharedNodeOK
--- PASS: TestAttestSharedNodeOK (0.00s)
=== RUN   TestAttestControlNodeOK
--- PASS: TestAttestControlNodeOK (0.00s)
=== RUN   TestAttestMissingProviderID
--- PASS: TestAttestMissingProviderID (0.00s)
=== RUN   TestAttestWrongAMI
--- PASS: TestAttestWrongAMI (0.00s)
=== RUN   TestAttestManualEC2NotMarked
--- PASS: TestAttestManualEC2NotMarked (0.00s)
=== RUN   TestAttestWrongLaunchTemplateVersion
--- PASS: TestAttestWrongLaunchTemplateVersion (0.00s)
=== RUN   TestAttestInstanceNotFound
--- PASS: TestAttestInstanceNotFound (0.00s)
=== RUN   TestAttestInstanceNotRunning
--- PASS: TestAttestInstanceNotRunning (0.00s)
=== RUN   TestAttestDedicatedNodeRegistered
--- PASS: TestAttestDedicatedNodeRegistered (0.00s)
=== RUN   TestAttestDedicatedNodeTenantMismatch
--- PASS: TestAttestDedicatedNodeTenantMismatch (0.00s)
=== RUN   TestAttestUnregisteredDedicatedCandidate
--- PASS: TestAttestUnregisteredDedicatedCandidate (0.00s)
=== RUN   TestParseProviderID
--- PASS: TestParseProviderID (0.00s)
=== RUN   TestOrchestratorDedicatedNodeOK
--- PASS: TestOrchestratorDedicatedNodeOK (0.00s)
=== RUN   TestOrchestratorTenantMismatchAlerts
--- PASS: TestOrchestratorTenantMismatchAlerts (0.00s)
=== RUN   TestOrchestratorManualJoinAlerts
--- PASS: TestOrchestratorManualJoinAlerts (0.00s)
=== RUN   TestOrchestratorInvalidProviderID
--- PASS: TestOrchestratorInvalidProviderID (0.00s)
=== RUN   TestOrchestratorDescribeFailure
--- PASS: TestOrchestratorDescribeFailure (0.00s)
=== RUN   TestOrchestratorRegistryFailure
--- PASS: TestOrchestratorRegistryFailure (0.00s)
=== RUN   TestOrchestratorSNSPublishFailure
--- PASS: TestOrchestratorSNSPublishFailure (0.00s)
=== RUN   TestOrchestratorSharedNodeOK
--- PASS: TestOrchestratorSharedNodeOK (0.00s)
PASS
ok  	github.com/hwyuan/hwyuan-operators/node-attestor	0.011s
```
