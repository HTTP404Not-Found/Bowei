# 工作包 KW：3.3 前 100 映像全量 crane 靜態檢查（1.2-A／B／C）

- 執行日期：2026-12-16（CST，量測時點約 17:38–19:00）
- 執行者：WORKPKG-KW sub-agent
- 範圍：`docs/phase3/image-compat-plan.md` §1.2 步驟 A（清單建立）、B（靜態分類）、C（全 100 拉取測試）。**純靜態檢查，不打 cluster、不落地解壓**（只用 `crane manifest`／`crane config`／`crane digest`／`crane validate --fast`）。
- 上游：`docs/WORKPKG-IB.md`（3.3／3.4 實測 6/6 PASS；未解決事項 1＝前 100 全量靜態檢查）、`docs/phase3/image-compat-plan.md`、`docs/WORKPKG-BU.md`。
- 工具：`crane` v0.22.1（go-containerregistry，Linux arm64，本機 aarch64 執行；tarball 來源 GitHub releases）。
- 安全：全程未寫入、未輸出任何金鑰／憑據內容；docker.io 匿名＋本機既有登入身分僅由 crane 自動使用，記錄檔不含 token。未刪除或搬移任何檔案。

## 結論摘要

| 項 | 結果 |
|---|---|
| 1.2-C 全量拉取測試 | **PASS 100/100**：100 個映像的 index manifest＋linux/amd64 config 全部可取得（`kw_results.jsonl` status 全 OK）；0 個最終失敗。過程中記錄的錯誤類型：404 MANIFEST_UNKNOWN×6（無 `latest` tag，改用代表性穩定版本 tag 後全過）、429 rate limit（Docker Hub 匿名配額，退避重試後全過） |
| 1.2-A 清單建立 | **完成、可重現**：母體＝GitHub `docker-library/official-images` library/ 141 個官方映像名稱；排序＝逐 repo 查 Docker Hub `pull_count`（141/141 成功）本地降冪取前 100；第 100 名門檻＝orientdb 16,710,394 次下載 |
| 1.2-B 靜態分類 | **完成**：①基底（debian/ubuntu 71、alpine 7＋初判未覆驗 7、自有發行版 rootfs 8＋靜態二進位 2＋scratch 1、RHEL/UBI 系 4）②架構（multi-arch 99/100；僅 percona 為單平台 amd64；95/100 含 linux/arm64；5 個無 arm64：percona、teamspeak、rocket.chat、archlinux、websphere-liberty）③特權需求：靜態檢查無法判定，轉 3.4 實測（IB 已涵蓋 privileged 案例）④大小：amd64 壓縮尺寸中位數 186.9 MB、總計 26.08 GB、最小 hello-world 0.0024 MB、最大 swift 1,312.0 MB |
| 類別分桶（每桶≥1 抽樣之前提） | 資料庫 20、語言執行時/構建 22、Web/應用 25、工具/基底 13、監控/指標 3、其他 17——每桶皆有成員，抽樣基礎充足（實機部署抽樣 ≥15 已由 AX/BU/IB 累計達成） |
| crane validate 抽樣 | **5/5 PASS**（alpine、nginx、redis、postgres、busybox，`--fast` 模式）；`crane digest` 獨立重算與記錄檔 index digest **3/3 完全一致**（alpine／nginx／redis） |
| 阻塞 | 無（僅 Docker Hub rate limit 造成部分基底覆驗延遲，見未解決事項） |

---

## 1. 方法與工具

### 1.1 前 100 清單（步驟 A）

1. 母體：GitHub `docker-library/official-images` 函式庫 `library/` 目錄 → **141 個官方映像名稱**（`official_names.json`）。Docker Hub library count 欄位顯示 181，差異屬已移除／非 active 項目；以 GitHub 官方清單為準。
2. Docker Hub 清單端點（`/v2/repositories?ordering=-pull_count`）匿名分頁受限（page≥3 回「pagination offset too large for anonymous requests」）且排序異常，**棄用**；改為逐 repo 查 `hub.docker.com/v2/repositories/library/<name>/` 取 `pull_count`（141/141 成功、0 錯誤）。
3. 本地依 pull_count 降冪取前 100（`top100.json`）。Top 10：nginx（137.3 億）、memcached（134.7 億）、postgres（132.9 億）、busybox（131.3 億）、alpine（127.2 億）、redis（119.7 億）、ubuntu（102.6 億）、python（99.3 億）、node（77.4 億）、mysql（53.7 億）。

### 1.2 靜態檢查程序（步驟 C）

每映像執行：
1. `crane manifest docker.io/library/<name>:<tag>` → index media type、index digest、平台清單（含 `unknown/unknown` attestation 平台）。
2. `crane config --platform linux/amd64` → config digest、arch/os、layer 數、壓縮大小、history（供基底判定）。
3. 錯誤分類（依 1.2-C 判準）：404／MANIFEST_UNKNOWN、429／rate limit、401／403、other；重試＋指數退避。
4. 結果逐筆增量寫入 `kw_results.jsonl`（100 筆）。

### 1.3 tag 策略

主用 `latest`；**6 個映像無 `latest` tag**（404 MANIFEST_UNKNOWN），改用代表性穩定版本（以 `crane ls`＋Hub tag API 確認存在）：

| 映像 | 使用 tag | 依據 |
|---|---|---|
| openjdk | `22-jdk` | `crane ls` 列表中最新 stable（21/24/25/17/11-jdk 皆 404 或已退役） |
| elasticsearch | `9.5.7` | Hub tag API 200 |
| kibana | `9.5.7` | Hub tag API 200 |
| logstash | `9.5.7` | Hub tag API 200 |
| oraclelinux | `10` | 目前 major |
| aerospike | `ce-8.2.0.2` | 目前 CE stable |

---

## 2. 結果統計（步驟 B）

### 2.1 架構／平台

- **multi-arch index：99/100**；唯一例外 `percona`（index 僅含 linux/amd64 單平台）。
- 平台數分布：1 平台×1、2×3、3×29、4×10、5×11、6×7、7×5、8×7、9×23、10×3、11×1。
- **含 linux/arm64：95/100**。無 arm64 的 5 個：percona、teamspeak、rocket.chat、archlinux、websphere-liberty → 若排程至 arm64 節點會被 containerd 以 `no match for platform in manifest` 拒絕（IB 3.4 已實測此行為），排程控制需求轉 3.4。
- 所有 100 個映像的 linux/amd64 config 皆 `os=linux, arch=amd64`（本 Lab amd64 節點可排程，符合 1.2-E）。

### 2.2 大小（linux/amd64 壓縮尺寸）

| 指標 | 值 |
|---|---|
| 中位數 | 186.9 MB |
| 總計（100 個 amd64 映像） | 26.08 GB |
| 最小 | hello-world 0.0024 MB |
| 最大 | swift 1,312.0 MB |
| <10 MB | hello-world 0.0024、busybox 2.2、alpine 3.9、bash 6.8、nats 7.6 |
| >500 MB（15 個） | swift 1312.0、sonarqube 1021.8、couchbase 978.8、xwiki 822.6、odoo 815.1、elasticsearch 758.3、flink 698.3、elixir 674.9、erlang 666.8、rust 609.9、websphere-liberty 598.7、gcc 567.9、logstash 532.7、kibana 532.4、nextcloud 520.8 |

分桶中位數／最大（MB）：

| 桶 | 個數 | 中位數 | 最大 |
|---|---|---|---|
| 資料庫 | 20 | 151.4 | 978.8（couchbase） |
| 語言執行時/構建 | 22 | 334.4 | 1312.0（swift） |
| Web/應用 | 25 | 205.7 | 1021.8（sonarqube） |
| 工具/基底 | 13 | 71.9 | 567.9（gcc） |
| 監控/指標 | 3 | 185.6 | 199.3 |
| 其他 | 17 | 69.4 | 815.1（odoo） |

### 2.3 基底分類

判定方法：`crane config` history 指令（apk／apt／dpkg／dnf／yum／microdnf）＋rootfs diff_ids 數量＋Labels。**注意**：`org.opencontainers.image.base.name` annotation 不可靠（多層映像常標 `scratch`，只反映最外層），已改以 history 為準；初批 15 個可疑分類已全數重取 config 覆核。

| 基底 | 個數 | 备注 |
|---|---|---|
| debian/ubuntu | 71 | history 含 apt/dpkg |
| alpine | 7 | docker、traefik、registry、caddy、eclipse-mosquitto、bash＋alpine 本身（history 含 apk，已覆驗） |
| alpine（初判，未覆驗） | 7 | adminer、mongo-express、composer、teamspeak、phpmyadmin、arangodb、znc——history 關鍵詞命中 alpine/apk，但覆驗時撞 Docker Hub 429（各 3 次失敗，依規則停手），保留初判並標記 |
| 自有發行版 rootfs | 8 | amazonlinux、fedora、rockylinux、oraclelinux、archlinux、almalinux、photon、amazoncorretto（單層或雙層 rootfs，無套件管理器 history） |
| 自有發行版 rootfs（靜態二進位） | 2 | busybox、hello-world |
| scratch（單一靜態二進位） | 1 | nats |
| RHEL/UBI 系（UBI minimal／microdnf） | 4 | openjdk（22-jdk）、elasticsearch、kibana、logstash（9.5.7） |

distroless：前 100 名中 0 個（distroless 多為組織路徑映像，不在 library/ 官方清單）。

---

## 3. 全量 100 列證據表

digest 欄為 index digest／amd64 manifest digest 前 12 位 hex（完整值見工作區 `kw_results.jsonl`）；size 為 linux/amd64 壓縮總 bytes÷10⁶。

| # | 映像 | tag | pull_count | multi-arch | 平台數 | size MB | 層數 | 基底 | index digest | amd64 digest |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | nginx | latest | 13,731,030,584 | 是 | 9 | 66.9 | 7 | debian/ubuntu | `de707b1306d4…` | `54404a4fa906…` |
| 2 | memcached | latest | 13,473,371,821 | 是 | 9 | 41.2 | 6 | debian/ubuntu | `bea64a1872e8…` | `e63a71485b4e…` |
| 3 | postgres | latest | 13,290,268,109 | 是 | 9 | 179.1 | 12 | debian/ubuntu | `ffa9a6909478…` | `daf0de86e8e4…` |
| 4 | busybox | latest | 13,130,763,468 | 是 | 10 | 2.2 | 1 | debian/ubuntu | `850f8d5ddea5…` | `60b3536cdae2…` |
| 5 | alpine | latest | 12,720,147,018 | 是 | 9 | 3.9 | 1 | alpine | `deacde40308b…` | `4982316723c1…` |
| 6 | redis | latest | 11,969,713,742 | 是 | 9 | 68.1 | 7 | debian/ubuntu | `e490f9a6ba33…` | `4c66dca3c1a2…` |
| 7 | ubuntu | latest | 10,261,996,872 | 是 | 7 | 42.2 | 2 | debian/ubuntu | `a8417def3fc3…` | `59ece4bf6b7e…` |
| 8 | python | latest | 9,928,361,369 | 是 | 10 | 425.0 | 7 | debian/ubuntu | `d7b6a37ac99f…` | `78fdee7f4025…` |
| 9 | node | latest | 7,740,154,168 | 是 | 5 | 451.7 | 7 | debian/ubuntu | `dbb2466ce931…` | `86c78f34c538…` |
| 10 | mysql | latest | 5,365,009,503 | 是 | 3 | 292.0 | 10 | debian/ubuntu | `b2d806b60b49…` | `62cd5fc0d972…` |
| 11 | mongo | latest | 4,978,706,411 | 是 | 4 | 397.4 | 9 | debian/ubuntu | `798193aa1672…` | `d1abe5d5fdd8…` |
| 12 | httpd | latest | 4,770,085,443 | 是 | 9 | 55.0 | 6 | debian/ubuntu | `9cf7522cf829…` | `2b01acd4a9fd…` |
| 13 | rabbitmq | latest | 3,952,262,540 | 是 | 6 | 134.3 | 10 | debian/ubuntu | `adbc4978c0a9…` | `a09aa27ff427…` |
| 14 | docker | latest | 3,718,469,268 | 是 | 8 | 115.5 | 16 | alpine | `d29f030233d4…` | `d4d8c35cb1c8…` |
| 15 | traefik | latest | 3,638,233,502 | 是 | 7 | 64.6 | 4 | alpine | `941d9c397e4e…` | `dc8d40892232…` |
| 16 | hello-world | latest | 3,412,086,687 | 是 | 11 | 0.0 | 1 | scratch | `8c1bdbe92e92…` | `d1a8d0a4eeb6…` |
| 17 | mariadb | latest | 3,315,674,252 | 是 | 5 | 121.3 | 9 | debian/ubuntu | `396c449ce655…` | `430ac7555f97…` |
| 18 | golang | latest | 2,854,086,177 | 是 | 9 | 323.4 | 7 | debian/ubuntu | `69a66737734b…` | `6fe2543c0b54…` |
| 19 | openjdk | 22-jdk | 2,619,314,568 | 是 | 4 | 289.5 | 3 | RHEL/UBI 系（microdnf） | `b7d44427f462…` | `aa232ec30b86…` |
| 20 | debian | latest | 1,867,335,034 | 是 | 9 | 49.4 | 1 | debian/ubuntu | `3cda3ca472ce…` | `1c2fd3096624…` |
| 21 | registry | latest | 1,809,664,444 | 是 | 8 | 17.2 | 5 | alpine | `41d26afe8fcc…` | `d0fc43ca2118…` |
| 22 | ruby | latest | 1,608,479,017 | 是 | 9 | 435.7 | 7 | debian/ubuntu | `d5115d88dd8b…` | `6bd28cde10af…` |
| 23 | wordpress | latest | 1,523,473,607 | 是 | 9 | 282.5 | 24 | debian/ubuntu | `4970ecc8fd82…` | `b7e75a20416c…` |
| 24 | php | latest | 1,434,821,954 | 是 | 9 | 188.2 | 9 | debian/ubuntu | `9bc69093cdff…` | `262f3083f4cc…` |
| 25 | sonarqube | latest | 1,233,676,683 | 是 | 3 | 1021.8 | 8 | debian/ubuntu | `823d10b1fb7b…` | `35e227845505…` |
| 26 | haproxy | latest | 1,144,840,832 | 是 | 9 | 48.1 | 6 | debian/ubuntu | `963e56e93ee9…` | `ccededf1eac7…` |
| 27 | influxdb | latest | 1,126,363,096 | 是 | 3 | 112.8 | 9 | debian/ubuntu | `93e3e123c925…` | `c7e221886adf…` |
| 28 | nextcloud | latest | 1,054,322,051 | 是 | 9 | 520.8 | 22 | debian/ubuntu | `f5c16074b7dd…` | `8f6f90db7785…` |
| 29 | elasticsearch | 9.5.7 | 996,151,917 | 是 | 3 | 758.3 | 10 | RHEL/UBI 系（UBI minimal） | `6a49bc82dbe1…` | `083abf399333…` |
| 30 | amazonlinux | latest | 995,857,969 | 是 | 3 | 54.6 | 1 | 自有發行版 rootfs | `12e746b09180…` | `9c9a76af4f4c…` |
| 31 | tomcat | latest | 837,290,534 | 是 | 5 | 186.3 | 10 | debian/ubuntu | `15840dc67c13…` | `ab47b9c25227…` |
| 32 | caddy | latest | 806,256,036 | 是 | 9 | 24.8 | 5 | alpine | `ba5419d52b77…` | `fc9cbc100585…` |
| 33 | maven | latest | 802,305,365 | 是 | 5 | 192.8 | 10 | debian/ubuntu | `4bfd2138fffb…` | `cbb3fd3e90e5…` |
| 34 | eclipse-mosquitto | latest | 705,968,372 | 是 | 7 | 13.2 | 3 | alpine | `fa12172a0513…` | `339bc867f81a…` |
| 35 | telegraf | latest | 652,195,625 | 是 | 4 | 185.6 | 6 | debian/ubuntu | `ac787d975a93…` | `d73b9899290b…` |
| 36 | bash | latest | 597,090,136 | 是 | 9 | 6.8 | 3 | alpine | `75f681267bac…` | `d229ae7c3a31…` |
| 37 | eclipse-temurin | latest | 415,593,347 | 是 | 6 | 151.0 | 6 | debian/ubuntu | `a3004be8af9d…` | `9732b1c9dff2…` |
| 38 | adminer | latest | 415,266,370 | 是 | 9 | 51.8 | 16 | alpine（初判，未覆驗） | `e7987164df5b…` | `7f648240b601…` |
| 39 | ghost | latest | 384,439,290 | 是 | 4 | 223.4 | 10 | debian/ubuntu | `a77cc5fe7135…` | `45548a57f6f5…` |
| 40 | kong | latest | 366,905,703 | 是 | 3 | 120.5 | 4 | debian/ubuntu | `f39e2df1b00f…` | `53b30021ac5f…` |
| 41 | zookeeper | latest | 363,581,920 | 是 | 5 | 121.6 | 10 | debian/ubuntu | `67e393f52b7c…` | `b3f7e454caf0…` |
| 42 | solr | latest | 360,150,045 | 是 | 6 | 377.5 | 11 | debian/ubuntu | `ac0c7a3a46c2…` | `cd7653b159a6…` |
| 43 | neo4j | latest | 338,134,514 | 是 | 3 | 400.0 | 5 | debian/ubuntu | `c105b85158dc…` | `1d3f7f7ac5e7…` |
| 44 | gradle | latest | 313,251,416 | 是 | 5 | 364.6 | 11 | debian/ubuntu | `252142bf1c38…` | `23f5fe8a4a61…` |
| 45 | cassandra | latest | 279,927,522 | 是 | 6 | 168.4 | 8 | debian/ubuntu | `2f273c245a92…` | `382facc92234…` |
| 46 | mongo-express | latest | 279,360,961 | 是 | 3 | 58.9 | 8 | alpine（初判，未覆驗） | `1b23d7976f02…` | `16ec1773958d…` |
| 47 | nats | latest | 275,561,285 | 是 | 8 | 7.6 | 2 | scratch（單一靜態二進位） | `b0b920f86439…` | `74b80b793c2a…` |
| 48 | buildpack-deps | latest | 268,366,593 | 是 | 9 | 385.8 | 4 | debian/ubuntu | `53cc146418fe…` | `418d00adcc0e…` |
| 49 | composer | latest | 264,854,162 | 是 | 9 | 78.8 | 14 | alpine（初判，未覆驗） | `872f2298b722…` | `4c28df625de3…` |
| 50 | perl | latest | 257,368,556 | 是 | 8 | 401.9 | 7 | debian/ubuntu | `0b1b2f1ceae4…` | `df6a5c0befeb…` |
| 51 | percona | latest | 244,589,457 | 否（僅 amd64） | 1 | 246.7 | 6 | debian/ubuntu | `8e77cd4bdbed…` | `caab4e854bd7…` |
| 52 | kibana | 9.5.7 | 225,678,285 | 是 | 3 | 532.4 | 14 | RHEL/UBI 系（UBI minimal） | `264a21d2a7ec…` | `319637378659…` |
| 53 | drupal | latest | 212,959,949 | 是 | 8 | 215.6 | 20 | debian/ubuntu | `805521ff7701…` | `9e3b9afcbcd3…` |
| 54 | couchdb | latest | 210,855,147 | 是 | 3 | 114.8 | 5 | debian/ubuntu | `7a230ebf27b5…` | `9200e623878b…` |
| 55 | logstash | 9.5.7 | 203,158,800 | 是 | 3 | 532.7 | 12 | RHEL/UBI 系（UBI minimal） | `60be486d4cf7…` | `7e3a7dfc36f8…` |
| 56 | rust | latest | 200,068,604 | 是 | 8 | 609.9 | 5 | debian/ubuntu | `df62ac7989cb…` | `0571742fdbe2…` |
| 57 | amazoncorretto | latest | 167,668,453 | 是 | 3 | 172.8 | 2 | 自有發行版 rootfs | `e7e1b99bb105…` | `94601b1b3c7f…` |
| 58 | chronograf | latest | 158,423,481 | 是 | 3 | 97.1 | 6 | debian/ubuntu | `4392c52304c4…` | `d6616b0087e9…` |
| 59 | fedora | latest | 142,328,944 | 是 | 5 | 71.9 | 1 | 自有發行版 rootfs | `a7d72ba2745b…` | `53d138f25f67…` |
| 60 | matomo | latest | 141,959,596 | 是 | 9 | 205.7 | 20 | debian/ubuntu | `c910520f0006…` | `6cb93e56232c…` |
| 61 | teamspeak | latest | 138,318,991 | 是 | 2 | 17.5 | 5 | alpine（初判，未覆驗） | `88335936d096…` | `80e99c0d02d8…` |
| 62 | phpmyadmin | latest | 104,341,094 | 是 | 9 | 196.8 | 21 | alpine（初判，未覆驗） | `fdc649bd0f1a…` | `ec508ad6e288…` |
| 63 | flink | latest | 98,772,284 | 是 | 3 | 698.3 | 10 | debian/ubuntu | `d2241f443a23…` | `06883f6efb19…` |
| 64 | couchbase | latest | 91,222,942 | 是 | 3 | 978.8 | 12 | debian/ubuntu | `c653d52fcfff…` | `fb5dab5ed930…` |
| 65 | joomla | latest | 89,576,556 | 是 | 9 | 263.1 | 21 | debian/ubuntu | `94de7bd9aacc…` | `b739c35a774e…` |
| 66 | groovy | latest | 79,623,184 | 是 | 6 | 246.3 | 10 | debian/ubuntu | `3e406a426091…` | `7ae545d852fd…` |
| 67 | rethinkdb | latest | 77,977,223 | 是 | 4 | 47.9 | 5 | debian/ubuntu | `2a19a4d4a735…` | `659bc2922c73…` |
| 68 | rocket.chat | latest | 77,489,533 | 是 | 2 | 436.6 | 9 | debian/ubuntu | `8841d59aec51…` | `f2cf45465657…` |
| 69 | redmine | latest | 76,435,652 | 是 | 9 | 293.2 | 13 | debian/ubuntu | `fe0cf9a87d28…` | `bfb6bab69b6c…` |
| 70 | elixir | latest | 70,102,336 | 是 | 5 | 674.9 | 8 | debian/ubuntu | `d1bb8fde23a5…` | `b7ceef908588…` |
| 71 | erlang | latest | 66,560,454 | 是 | 8 | 666.8 | 7 | debian/ubuntu | `e5e4ee4c610c…` | `0649c06a0784…` |
| 72 | kapacitor | latest | 60,937,641 | 是 | 3 | 199.3 | 6 | debian/ubuntu | `e89a4057b0b8…` | `c8c04c16ef59…` |
| 73 | odoo | latest | 59,320,649 | 是 | 4 | 815.1 | 9 | debian/ubuntu | `6db78f0b6876…` | `fe3c4dbcd6d6…` |
| 74 | jruby | latest | 52,242,452 | 是 | 3 | 162.5 | 10 | debian/ubuntu | `39b891d10742…` | `0273ce15a316…` |
| 75 | mediawiki | latest | 50,827,894 | 是 | 7 | 354.5 | 22 | debian/ubuntu | `88b61b3a523c…` | `2fb8c9ec826b…` |
| 76 | rockylinux | latest | 48,512,678 | 是 | 6 | 71.4 | 1 | 自有發行版 rootfs | `48fbd5632d05…` | `aec7b43ad559…` |
| 77 | oraclelinux | 10 | 47,994,580 | 是 | 3 | 89.0 | 1 | 自有發行版 rootfs | `ef4d37bdc3b0…` | `59cd83d4bad8…` |
| 78 | jetty | latest | 47,265,296 | 是 | 3 | 187.5 | 9 | debian/ubuntu | `06f55fb7ee56…` | `8e68ecc91556…` |
| 79 | clojure | latest | 43,052,288 | 是 | 4 | 237.9 | 9 | debian/ubuntu | `9e5c5e2afc65…` | `f53ad61ba9a5…` |
| 80 | arangodb | latest | 42,890,228 | 是 | 3 | 284.4 | 4 | alpine（初判，未覆驗） | `c9e1107262f2…` | `b3a7b110e127…` |
| 81 | swift | latest | 42,557,936 | 是 | 3 | 1312.0 | 5 | debian/ubuntu | `59c13ac6d790…` | `a7ccecd008cf…` |
| 82 | pypy | latest | 42,010,698 | 是 | 5 | 419.5 | 6 | debian/ubuntu | `1b66459f6cb5…` | `3cb5249cc734…` |
| 83 | archlinux | latest | 38,823,178 | 是 | 2 | 133.7 | 2 | 自有發行版 rootfs | `41533ff3bb03…` | `02487d5634a8…` |
| 84 | ros | latest | 37,264,668 | 是 | 3 | 341.3 | 11 | debian/ubuntu | `2c189bf7c377…` | `d7df6116dc7a…` |
| 85 | xwiki | latest | 35,454,087 | 是 | 3 | 822.6 | 21 | debian/ubuntu | `eada00e8c7cf…` | `155787fee054…` |
| 86 | gcc | latest | 34,427,824 | 是 | 7 | 567.9 | 8 | debian/ubuntu | `5fa3bd5cc486…` | `e39ae7249417…` |
| 87 | hylang | latest | 29,009,476 | 是 | 10 | 59.6 | 5 | debian/ubuntu | `ba02b4adf4a4…` | `52a0cdc93ad0…` |
| 88 | znc | latest | 28,630,892 | 是 | 4 | 186.0 | 6 | alpine（初判，未覆驗） | `472ffdd9e52f…` | `9d605fead6e0…` |
| 89 | tomee | latest | 27,505,984 | 是 | 3 | 180.4 | 10 | debian/ubuntu | `966dc7ec48f1…` | `6b87253f1fc5…` |
| 90 | websphere-liberty | latest | 25,334,997 | 是 | 4 | 598.7 | 14 | debian/ubuntu | `5ceb2d170876…` | `88bb5368f0fd…` |
| 91 | haxe | latest | 25,186,851 | 是 | 5 | 165.5 | 6 | debian/ubuntu | `bba68cba459a…` | `169cd9d2a876…` |
| 92 | sapmachine | latest | 24,984,288 | 是 | 4 | 169.5 | 2 | debian/ubuntu | `f868967a84cd…` | `c4d9ccd54bb1…` |
| 93 | yourls | latest | 24,191,000 | 是 | 9 | 187.7 | 23 | debian/ubuntu | `4cba89592164…` | `2786cfefde42…` |
| 94 | varnish | latest | 23,350,799 | 是 | 3 | 142.2 | 6 | debian/ubuntu | `cc731e4a88c4…` | `1a5519adce05…` |
| 95 | almalinux | latest | 20,841,793 | 是 | 6 | 69.4 | 1 | 自有發行版 rootfs | `ccf217024b3d…` | `c2c2bc66b35d…` |
| 96 | crate | latest | 20,668,048 | 是 | 3 | 266.8 | 9 | debian/ubuntu | `b8078f109e63…` | `7b7dbf945304…` |
| 97 | aerospike | ce-8.2.0.2 | 20,634,095 | 是 | 3 | 100.1 | 5 | debian/ubuntu | `b49af45cbb3e…` | `1b2452c1b43b…` |
| 98 | photon | latest | 19,337,784 | 是 | 3 | 19.6 | 1 | 自有發行版 rootfs | `3d7e9a35fd55…` | `9c69c85e441e…` |
| 99 | julia | latest | 17,653,610 | 是 | 5 | 345.5 | 4 | debian/ubuntu | `05367c0f2a6c…` | `e5899a247884…` |
| 100 | orientdb | latest | 16,710,394 | 是 | 3 | 190.4 | 9 | debian/ubuntu | `3fd370323ee7…` | `361a77a528f8…` |

---

## 4. validate 與 digest 抽查

- `crane validate --fast --remote`：**5/5 PASS**（alpine、nginx、redis、postgres、busybox，2026-12-16 18:57–19:00 CST）。`--fast` 跳過 layer digest 下載，符合「不打 cluster、不落地」範圍。
- `crane digest` 獨立重算 vs `kw_results.jsonl` 記錄：**3/3 一致**——alpine `sha256:deacde40308b…`、nginx `sha256:de707b1306d4…`、redis `sha256:e490f9a6ba33…`。

## 5. 錯誤類型記錄（1.2-C 判準要求）

| 類型 | 事件 | 處理 |
|---|---|---|
| 404 MANIFEST_UNKNOWN | 6 個映像無 `latest` tag（openjdk、elasticsearch、kibana、logstash、oraclelinux、aerospike） | 改用代表性穩定 tag（§1.3）後全過 |
| 429 rate limit | Docker Hub 匿名配額（200/視窗）於 17:51–18:52 多次命中；實測 headers 顯示剩餘配額 192/200 時仍可能因 Burst 命中 | 退避（90–300s）重試；除 7 個基底覆驗外全數通過 |
| 401/403／disk | 0 次 | — |

## 6. 未解決事項

1. **7 個映像基底為初判、未覆驗**（adminer、mongo-express、composer、teamspeak、phpmyadmin、arangodb、znc）：覆驗各失敗 3 次（429）後依「同一步驟失敗 3 次即停手」規則停手。影響輕微（僅基底欄位精度，不影響 1.2-C 通過判準）；後續工作包可於 rate limit 低峰補驗。
2. **validate 僅抽樣 5/100**：全量 `crane validate`（非 --fast）會下載全部 layer digest（約 26 GB 流量），超出本包「靜態、不落地」範圍；如需全量 validate 應另立工作包並評估頻寬。
3. **1.2-B ③特權需求**無法由靜態檢查判定，維持轉 3.4 實測（IB 已涵蓋 privileged／docker.sock／hostNetwork 案例）。
4. R4（自建私有 registry ca_bundle）、R5（ECR crane 端到端）仍屬 1.4 範圍，本包未測（IB 未解決事項 1 之剩餘部分）。
5. 工作區資料檔（`top100.json`、`pullcounts.json`、`kw_results.jsonl`、`kw_stats_final.json` 等）位於 `~/.hermes/profiles/mian/cache/scratch/`，可能被 24h prune；本文件已內嵌全部關鍵數據（100 列表＋統計）作為持久證據。

## 7. 產出檔案

- `docs/WORKPKG-KW.md`（本文件，唯一寫入 repo 的產出）
- 工作區（非 repo）：`kw_results.jsonl`（100 筆完整記錄）、`top100.json`、`pullcounts.json`、`official_names.json`、`kw_stats_final.json`、`kw_base_fix.json`、`kw_base_detail.json`、`kw_check.py`／`kw_fix.py`（可重跑腳本）、`crane` v0.22.1
