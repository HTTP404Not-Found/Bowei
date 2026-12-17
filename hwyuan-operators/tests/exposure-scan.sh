#!/usr/bin/env bash
# =============================================================================
# exposure-scan.sh — 任務 3.1a「外部暴露掃描」（Lab 簡化版）
#
# 目的：從 AWS 外部（本機）掃描 4 個節點 public IP 的開放埠，
#       比對「預期（SG sg-0a0ded879f15b2787 規則）」與「實際」，
#       確認控制面埠（22、6443、9345、8443）從外部連不到。
#
# 依據：
#   - tasks.md 3.1a DoD：NLB/ALB/EIP 外部掃描，只看得到 80/443、console 與
#     admin 443、已分配租戶埠；6443、9345、控制節點 8443 外部連不到。
#   - Lab 現況（2026-12-16 實查 SG sg-0a0ded879f15b2787）：
#     * 0.0.0.0/0：tcp 80、443、30080、30081、30090
#     * 140.245.120.154/32（本掃描機出口 IP）：tcp 6443、9345
#     * 22、8443：任何來源皆未開放
#   - 80/443 在 3 台 worker 上由 rke2-traefik hostPort 監聽（實查 pod spec：
#     hostPort 80→8000、443→8443），無路由時回 404；控制節點無 Running 的
#     traefik pod（被 Evicted），故控制節點 80/443 為 CLOSED_REFUSED。
#
# ⚠️ 掃描觀點限制：本腳本從「本機」掃描，而本機 IP 正在 SG 6443/9345 的
#   允許清單內 → 控制節點這兩埠顯示 OPEN 是**符合設計**的，不代表外部暴露。
#   要驗證「真正外部連不到 6443/9345」，需從不在允許清單的 IP 掃描
#   （例：手機熱點、其他雲主機）。腳本會自動偵測出口 IP：若在 SG 允許清單
#   （硬編碼 140.245.120.154），6443/9345 標 INFO 而非 FAIL。
#
# 判定方式：
#   - nc -z -w <timeout> 連線成功           → OPEN
#   - 失敗且耗時 < timeout-1 秒（收到 RST） → CLOSED_REFUSED（連得到、無聆聽）
#   - 失敗且耗時 >= timeout-1 秒（無回應）  → FILTERED_OR_TIMEOUT（被擋或無路由）
#
# 安全判定（外部不可達才算 PASS）：22、8443；6443/9345 僅當掃描源不在
# SG 允許清單時才判定。
# 服務判定（NodePort 應 OPEN）：30080、30081、30090
# 資訊性：80、443（SG 對外開放，traefik hostPort 監聽）
#
# 用法：./exposure-scan.sh [timeout秒，預設5]
# 備註：本腳本只做 TCP 連線檢查，非滲透測試（3.2 不在範圍）。
# =============================================================================
set -u

TIMEOUT="${1:-5}"
NC_TIMEOUT=$((TIMEOUT - 1)); [ "$NC_TIMEOUT" -lt 1 ] && NC_TIMEOUT=1

# SG 6443/9345 允許的來源（2026-12-16 實查）；若掃描機出口 IP 在此清單內，
# 這兩埠的 OPEN 屬預期，不記 FAIL。
SG_ALLOWED_SOURCES=("140.245.120.154")

MY_IP=$(curl -s -m 5 https://checkip.amazonaws.com 2>/dev/null | tr -d '[:space:]' || true)
IN_SG_ALLOWLIST="no"
for src in "${SG_ALLOWED_SOURCES[@]}"; do
  [ "$MY_IP" = "$src" ] && IN_SG_ALLOWLIST="yes"
done
echo "掃描機出口 IP：${MY_IP:-（偵測失敗）}；在 SG 6443/9345 允許清單內：$IN_SG_ALLOWLIST"
echo ""

NODES=(
  # 2026-12-17 14:2x 更新（工作包 BG6）：節點再次 stop/start（public IP 全數變更，
  # 上一輪 16.147.49.51／54.184.57.55／34.212.27.127／44.243.159.68 作廢）。
  # 實查 aws ec2 describe-instances（us-west-2，running）；補第 5 台 worker-kvm。
  # ⚠️ Lab session 每次重啟都會改 public IP——重跑前務必以 EC2 實查為準。
  "54.190.12.23|hwyuan-control"
  "54.191.103.83|hwyuan-worker-1"
  "54.69.142.54|hwyuan-worker-2"
  "44.255.2.47|hwyuan-worker-3"
  "44.247.107.141|hwyuan-worker-kvm"
)

# port|期望|說明（期望值：NOT_OPEN / OPEN / INFO / SG_ONLY）
PORTS=(
  "22|NOT_OPEN|SSH：SG 未對外開放，外部必須連不到"
  "6443|SG_ONLY|Kubernetes API：SG 僅對本機 IP 開放；掃描源在清單內時 OPEN 屬預期"
  "9345|SG_ONLY|RKE2 supervisor：同上"
  "8443|NOT_OPEN|控制節點備用埠：SG 未開放，外部必須連不到"
  "80|INFO|HTTP：SG 對外開放；worker 由 rke2-traefik hostPort 監聽（404）"
  "443|INFO|HTTPS：同上（hostPort 443→traefik 8443）"
  "30080|OPEN|demo nginx NodePort：應全部節點可達"
  "30081|OPEN|demo whoami NodePort：應全部節點可達"
  "30090|OPEN|portal frontend NodePort：應全部節點可達"
)

printf "%-16s %-20s %-6s %-22s %-8s %-10s %s\n" "IP" "節點" "埠" "實際" "耗時(s)" "期望" "判定"
printf '%s\n' "--------------------------------------------------------------------------------------------------------------"

FAIL=0; WARN=0; CHECKS=0; INFO=0

for entry in "${NODES[@]}"; do
  ip="${entry%%|*}"; name="${entry##*|}"
  for pentry in "${PORTS[@]}"; do
    IFS='|' read -r port expect desc <<< "$pentry"
    start=$(date +%s.%N)
    if timeout "$TIMEOUT" nc -z -w "$NC_TIMEOUT" "$ip" "$port" >/dev/null 2>&1; then
      actual="OPEN"
      end=$(date +%s.%N)
    else
      end=$(date +%s.%N)
      dt=$(echo "$end $start" | awk '{printf "%.1f", $1-$2}')
      # 耗時接近 timeout → 被過濾；快速失敗 → 連線被拒
      if awk "BEGIN{exit !($dt >= $TIMEOUT - 1)}"; then
        actual="FILTERED_OR_TIMEOUT"
      else
        actual="CLOSED_REFUSED"
      fi
    fi
    elapsed=$(echo "$end $start" | awk '{printf "%.2f", $1-$2}')

    verdict="OK"
    case "$expect" in
      NOT_OPEN)
        CHECKS=$((CHECKS+1))
        if [ "$actual" = "OPEN" ]; then verdict="FAIL(外部可達!)"; FAIL=$((FAIL+1)); fi ;;
      SG_ONLY)
        if [ "$actual" = "OPEN" ]; then
          if [ "$IN_SG_ALLOWLIST" = "yes" ]; then
            verdict="INFO(掃描源在SG清單)"
          else
            CHECKS=$((CHECKS+1)); verdict="FAIL(外部可達!)"; FAIL=$((FAIL+1))
          fi
        else
          verdict="OK"
        fi ;;
      OPEN)
        CHECKS=$((CHECKS+1))
        if [ "$actual" != "OPEN" ]; then verdict="WARN(服務不可達)"; WARN=$((WARN+1)); fi ;;
      INFO)
        INFO=$((INFO+1)); verdict="INFO" ;;
    esac

    printf "%-16s %-20s %-6s %-22s %-8s %-10s %s\n" "$ip" "$name" "$port" "$actual" "$elapsed" "$expect" "$verdict"
  done
done

echo "--------------------------------------------------------------------------------------------------------------"
echo "安全關鍵埠檢查（22/8443 必不可達；6443/9345 掃描源不在 SG 清單時必不可達）：$CHECKS 項計入判定，FAIL=$FAIL，WARN=$WARN，INFO=$INFO"
if [ "$FAIL" -gt 0 ]; then
  echo "結果：FAIL — 有安全關鍵埠從外部可達，需立即收緊 SG（3.1a DoD 未達）"
  exit 1
fi
if [ "$IN_SG_ALLOWLIST" != "yes" ]; then
  echo "注意：掃描源不在 SG 6443/9345 允許清單 → 已一併判定，結果如上。"
fi
echo "結果：PASS（以本次掃描觀點；DoD 之 console/admin/NLB/S3 項目因 1.5、1.6、1.65 未做而不適用；"
echo "      6443/9345 之「真正外部不可達」需由清單外 IP 重新掃描確認）"
