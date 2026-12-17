# WORKPKG-LW.md — 任務 1.57 compose-converter 補〈介面定義 17〉剩餘欄位（2026-12-16）

工作包 LW：matrix 1.57 列缺口「〈介面定義 17〉部分欄位（links、os:windows、ulimits 等）未涵蓋」。
links／os:windows／ulimits／pid·ipc 已由工作包 AQ 完成（`converter_aq_test.go`）；
**本輪（LW）補「等」的其餘欄位**，全部變更限 `hwyuan-operators/compose-converter/`＋本文件，未刪除或搬移任何檔案。

## 本輪新增欄位與對應規則（依據 `plan/docs/architecture.md` 介面定義 17，行 ~1078–1112）

| compose 欄位 | 層級 | 轉換結果 | 報告狀態 | 測試 |
|---|---|---|---|---|
| `scale` | service | `replicas`（`deploy.replicas` 存在時以其優先，scale 不再另記） | 已對應 | `TestScaleMapped`、`TestDeployReplicasTakesPriorityOverScale` |
| `cpus`、`mem_limit` | service | `resources.limits.cpu`／`resources.limits.memory`（legacy v1；`deploy.resources` 同名鍵優先） | 已調整 | `TestLegacyResourcesMapped`、`TestLegacyResourcesDeployWins` |
| `mem_reservation` | service | `resources.requests.memory` | 已調整 | 同上 |
| `jobs.<名稱>.triggers.manual` | top-level | 獨立 values：`mode: job`＋image／command／entrypoint／env（入口網站「執行」） | 已對應 | `TestJobsManualAndCron` |
| `jobs.<名稱>.triggers.schedule[].cron` | top-level | 獨立 values：`mode: cronjob`＋`schedule: "<cron>"`；多個排程僅用第一個（generic-app 排程為單值，其餘記提醒） | 已對應＋提醒 | 同上 |
| `pre_start`（`per_replica: true`） | service | `initContainers`（依宣告順序；`per_replica` 鍵移除；省略 image 繼承父服務 image） | 已對應［待實測］ | `TestPreStartInitContainersAndPreSync`、`TestPreStartStepInheritsImage` |
| `pre_start`（`per_replica: false`／未宣告） | service | `preSyncJob.steps`（部署前執行一次的 Job，Argo CD PreSync；Docker 官方預設值為 false） | 已對應［待實測］ | 同上 |
| `post_start`、`pre_stop` | service | `lifecycle.postStart`／`lifecycle.preStop` | 已對應［待實測］ | `TestLifecycleHooks` |
| `pull_policy`、`provider`、`isolation`、`oom_score_adj`、`mac_address`、`blkio_config` | service | 忽略（提醒類） | 提醒 | `TestReminderLWFieldsNoted` |
| top-level `include`（遠端來源） | top-level | 阻擋（本機引用由正規化階段處理，轉換輸入不應出現） | 阻擋 | `TestRemoteIncludeBlocked` |
| `extends`（遠端來源） | service | 阻擋，該服務不產生 values | 阻擋 | `TestRemoteExtendsBlocked` |
| `extends`（本機） | service | 由正規化階段處理，僅記錄 | 已對應 | `TestLocalExtendsMapped` |

向後相容：`TestLWBackwardCompatible` 確認既有 fixture（fullFixture）不因新欄位邏輯改變輸出（仍 2 個 values、無新鍵）。

## 程式變更清單

**修改**：
- `converter.go`（1,029 → 1,251 行，+222）：
  - `ComposeConfig`：新增 `Jobs map[string]JobSpec`、`Include json.RawMessage`
  - 新型別 `JobSpec`／`JobTriggers`／`JobSchedule`（cron／timezone／concurrency／missed_fires）
  - `ServiceConfig`：新增 LW 補填 `Scale`、`Cpus`／`MemLimit`／`MemReservation`（沿用既有 `flexString`，可接受字串或數字——相容 `compat/postgres.json` 的 `"cpus": 0.5`）、`PreStart`／`PostStart`／`PreStop`／`Extends`（json.RawMessage）；提醒類新增 `PullPolicy`／`Provider`／`Isolation`／`OomScoreAdj`／`MacAddress`／`BlkioConfig`
  - `Convert()`：scale／legacy 資源／jobs／pre_start／lifecycle／extends／include 轉換與報告；提醒類 noted map 擴充
  - 新 helper：`preStartSteps()`（per_replica 分流＋image 繼承）、`parseJobTriggers()`、`containsRemoteSource()`／`scanRemote()`（oci://、https://、git:: 偵測）

**新增**：
- `converter_lw_test.go`（374 行，13 測試；沿用既有 `mustParse`／`findEntry`，不改既有測試檔）

**未動**：`converter_test.go`、`converter_aq_test.go`、`compat_test.go`、`fixture_test.go`、`testdata/`、chart 端（generic-app）。

## 測試

```
export PATH=$PATH:/usr/local/go/bin
go vet ./...   → 通過
go test ./...  → ok（40 PASS／0 FAIL；基準 27 ＋ 本輪新增 13）
go test -run TestConvertFromFixtureFile → mapped=12 adjusted=7 noted=2 blocked=0（既有 fixture 報告數字不變）
gofmt -l .     → 僅 converter_aq_test.go（既有檔、非本輪改動，未觸碰）
```

## 未解決 / 不確定

1. `initContainers`、`preSyncJob`、`lifecycle`、`jobs`→`mode`／`schedule` 為 converter 端輸出鍵名；generic-app chart 端（`hwyuan-charts`）是否已消費這些鍵**未確認**（範圍外）。介面定義 17 對 `pre_start`／`post_start`／`pre_stop` 原即標記［待實測］。
2. `jobs.triggers.schedule` 多於一個 cron 時僅取第一個（generic-app 排程為單值），其餘記提醒——是否應拆成多個 CronJob 待 chart 端確認。
3. `timezone`／`concurrency`／`missed_fires` 已解析進 `JobSchedule` struct，但 values 僅輸出 `schedule`（cron 字串）；其餘按 Docker 預設（UTC／forbid／one）由平台側處理的假設**未與 chart 端核對**。
4. `compat/postgres.json` 等既有 fixture 是否含新欄位（scale／jobs／pre_start 等）未逐一確認（grep 輸出被裁剪）；已知 postgres.json 含 `"cpus": 0.5`（數字），`flexString` 已兼容。compat 測試 10/10 非 Blocked 仍通過。
5. 既有 `converter_aq_test.go` 未過 gofmt（本輪前即如此），為守「不動既有檔」未觸碰。