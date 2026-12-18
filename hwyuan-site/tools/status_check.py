#!/usr/bin/env python3
"""status_check.py — 陽春狀態頁健康檢查（WORKPKG-LA，任務 2.25）。

讀取 docs/FINAL-URLS.md 所列端點（5 個網域端點＋6 節點 ×4 NodePort＋2 個
LB DNS 直連，共 31 項；WORKPKG-MP 註記由 23 項擴為 27 項，WORKPKG-PF1 因
節點增至 6 台再擴為 31 項），逐一探測 HTTP 狀態碼與延遲，產生：
  1. 終端表格（stdout）
  2. JSON 結果檔（--json-out）
  3. 獨立 HTML 狀態報告頁（--html-out，內嵌樣式、不依賴 site.css）

設計原則：
  - 只用 Python 標準庫，無外部依賴、無任何金鑰。
  - 「預期狀態碼」來自 docs/FINAL-URLS.md 的量測結論（例如 console /api/ 的 308、
    admin 的 302、NLB 直連的 404 均為如設計行為）；實際代碼符合預期即判 🟢。
  - expect_down 端點（WORKPKG-BZ4 後外部 NodePort 已封鎖）不可達時標
    「⚪ 如設計（不對外）」，不計入健康數（WORKPKG-PF1 誠實化）。
  - 與 FINAL-URLS.md 量測方式一致：curl 等價的 connect/max timeout；此處以
    urllib 實現（--connect-timeout 5、--max-time 15），TLS 驗證預設關閉
    （對應 FINAL-URLS 的 curl -sk；Lab 環境憑證可能變動）。
  - 唯讀探測：不寫入 repo 既有檔案、不動叢集、不做任何對外變更動作。

用法：
  python3 status_check.py                          # 只印表格
  python3 status_check.py --json-out out.json      # 另存 JSON
  python3 status_check.py --html-out report.html   # 另存 HTML 報告
  python3 status_check.py --workers 8              # 調整並行數（預設 8）
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import html
import json
import os
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

CONNECT_TIMEOUT = 5
MAX_TIME = 15

# ---------------------------------------------------------------------------
# 31 個端點（來源：docs/FINAL-URLS.md §2–§4 與 WORKPKG-MP 註記；節點公網 IP
# 2026-12-18 更新（WORKPKG-PF1：加入 hwyuan-worker-kvm-2，共 6 節點；其餘 5 筆
# 與 WORKPKG-BB1／CM2 权威值一致）。公網 IP 權威值為 `aws ec2 describe-instances`
# 的 Name tag → PublicIpAddress 對應；本工具預設會動態查詢 AWS（resolve_nodes），
# 查不到（無 CLI／無憑證／逾時／結果不全）才退回下方硬編碼 _NODES_FALLBACK，
# 避免 Lab 重啟重新指派 IP 後狀態頁全紅。
# expected：如設計之 HTTP 狀態碼（tuple；None 表示只要求「可連線且未例外」）。
# group：端點分組，對應 FINAL-URLS.md 章節。
# ---------------------------------------------------------------------------

# 硬編碼備援（2026-12-18 WORKPKG-PF1 更新：加入 worker-kvm-2（35.90.107.92，
# m8i.large，2026-12-17 加入叢集）；其餘 5 筆經 `aws ec2 describe-instances`
# 核對仍為权威值（WORKPKG-CM2）；僅在動態查詢失敗時使用）：
_NODES_FALLBACK = [
    ("control", "44.255.78.177"),
    ("worker-1", "34.210.13.1"),
    ("worker-2", "35.165.176.222"),
    ("worker-3", "184.36.72.83"),
    ("worker-kvm", "44.243.71.111"),
    ("worker-kvm-2", "35.90.107.92"),
]

AWS_REGION = os.environ.get("STATUS_AWS_REGION", "us-west-2")
AWS_QUERY_TIMEOUT = int(os.environ.get("STATUS_AWS_TIMEOUT", "10"))


def resolve_nodes() -> tuple[list[tuple[str, str]], str]:
    """解析節點公網 IP，回傳（節點清單，來源描述）。

    優先序：
      1. 動態查詢：`aws ec2 describe-instances`（Name tag → PublicIpAddress，
         只取 _NODES_FALLBACK 已列名且結果完整的映射）。適合本機有 AWS CLI＋
         憑證的環境（AWS_PROFILE 等由 CLI 自行讀取）。
      2. 硬編碼備援：動態查詢失敗（CLI 不存在、憑證缺失、逾時、映射不全）時
         使用 _NODES_FALLBACK——CronJob Pod 內無 AWS CLI，一律走此路徑，
         因此備援值仍須在 Lab 重啟後手動更新（或改由外部注入）。
    """
    try:
        proc = subprocess.run(
            ["aws", "ec2", "describe-instances", "--region", AWS_REGION,
             "--query",
             "Reservations[].Instances[].[Tags[?Key==`Name`].Value|[0],"
             "PublicIpAddress]",
             "--output", "json"],
            capture_output=True, text=True, timeout=AWS_QUERY_TIMEOUT)
        if proc.returncode == 0:
            rows = json.loads(proc.stdout or "[]")
            # Name tag 形如 hwyuan-control／hwyuan-worker-1；對照 _NODES_FALLBACK
            # 的短名，去掉 hwyuan- 前綴後匹配。
            mapping = {name.removeprefix("hwyuan-"): pub
                       for name, pub in rows if name and pub}
            nodes = [(n, mapping[n]) for n, _ in _NODES_FALLBACK if n in mapping]
            if len(nodes) == len(_NODES_FALLBACK):
                return nodes, f"aws describe-instances（{AWS_REGION}）"
    except Exception:
        pass  # 任何失敗（FileNotFoundError／憑證／逾時／JSON 解析）都走備援
    return list(_NODES_FALLBACK), "硬編碼備援 _NODES_FALLBACK"


_NODES, _NODES_SOURCE = resolve_nodes()
_NODEPORTS = [
    (30080, "demo/nginx"),
    (30081, "demo/whoami"),
    (30082, "site-demo/hwyuan-site"),
    (30090, "hwyuan-portal/frontend"),
]

ENDPOINTS: list[dict] = [
    # §2 HTTPS／HTTP 端點（#1–#5）
    {"id": 1,  "name": "console",            "url": "https://console.hwyuan.uk/",
     "group": "網域端點", "expected": (200,), "note": "ALB 入口網站"},
    {"id": 2,  "name": "console /api/",       "url": "https://console.hwyuan.uk/api/",
     "group": "網域端點", "expected": (308,), "note": "308 導向 /api（無尾斜線），如設計"},
    {"id": 3,  "name": "admin",               "url": "https://admin.hwyuan.uk/",
     "group": "網域端點", "expected": (302,), "note": "導向 Cognito OAuth，如設計"},
    {"id": 4,  "name": "whoami.apps (HTTPS)", "url": "https://whoami.apps.hwyuan.uk/",
     "group": "網域端點", "expected": (200,), "note": "NLB 應用路由"},
    {"id": 5,  "name": "whoami.apps (HTTP)",  "url": "http://whoami.apps.hwyuan.uk/",
     "group": "網域端點", "expected": (301,), "note": "HTTP→HTTPS 轉址，如設計"},
    # §3 NodePort（6 節點 ×4 連接埠＝24 組，WORKPKG-MP 起；公網 IP 見 _NODES）
    # §4 負載平衡器 DNS 直連（#22–#23）
    {"id": 22, "name": "ALB DNS 直連",
     "url": "https://hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com/",
     "group": "LB 直連", "expected": (403,),
     "note": "ALB 預設 rule（priority 100）為 fixed-response 403：無匹配 Host 的直連 "
             "被阻擋，如設計（WORKPKG-BB1 2026-12-17 核實，見 lab/ALB-AUTH-TEST2.md）；"
             "經 console.hwyuan.uk 網域名存取為 200（見 #1）"},
    {"id": 23, "name": "NLB DNS 直連",
     "url": "https://hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com/",
     "group": "LB 直連", "expected": (404,),
     "note": "404 為無 SNI/Host 匹配之預設回應，如設計（經網域名存取為 200）"},
]

for _node_name, _ip in _NODES:
    for _port, _svc in _NODEPORTS:
        ENDPOINTS.append({
            "id": None,  # NodePort 組不編 FINAL-URLS 之 # 號，以 ip:port 標識
            "name": f"NodePort {_port} ({_svc})",
            "url": f"http://{_ip}:{_port}/",
            "group": f"NodePort／{_node_name}",
            "expected": (200,),
            # WORKPKG-BZ4（2026-12-17 19:35）已 revoke 節點 SG 之 0.0.0.0/0→30080/30081/
            # 30082/30090 inbound（安全收緊，詳見 docs/WORKPKG-BZ4.md 與 lab/DEPLOY_STATE.md）：
            # 外部探測「不可達」為如設計（不對外），不得計為 Outage、亦不得計入
            # 健康數（WORKPKG-CL1 調整；WORKPKG-PF1 誠實化：改標 ⚪ 如設計（不對外））。
            "expect_down": True,
            "note": f"{_ip}（BZ4 後 SG 已封鎖外部 NodePort，不可達為如設計、不對外）",
        })

STATE_OK = "🟢 健康"
STATE_EXPECTED = "🟢 如設計"
STATE_BY_DESIGN = "⚪ 如設計（不對外）"  # WORKPKG-PF1：expect_down 不可達，不計入健康
STATE_DEGRADED = "🟡 反應但非預期"
STATE_DOWN = "🔴 不可達"


def probe(ep: dict) -> dict:
    """探測單一 URL，回傳結果 dict。不跟隨轉址（取第一跳狀態碼）。"""
    result = {**{k: ep[k] for k in ("id", "name", "url", "group", "note")},
              "expected": list(ep["expected"]),
              "status_code": None, "time_ms": None, "error": None, "state": STATE_DOWN}
    req = urllib.request.Request(ep["url"], method="GET",
                                 headers={"User-Agent": "hwyuan-status-check/1.0 (WORKPKG-LA)"})
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # 對應 FINAL-URLS 之 curl -sk
    t0 = time.monotonic()
    try:
        # 不跟隨 redirect：用 self-signed、無 redirect 的 opener
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        opener = urllib.request.build_opener(NoRedirect,
                                             urllib.request.HTTPSHandler(context=ctx))
        with opener.open(req, timeout=MAX_TIME) as resp:
            result["status_code"] = resp.status
    except urllib.error.HTTPError as e:  # 4xx/5xx 也是「可達」
        result["status_code"] = e.code
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
    result["time_ms"] = round((time.monotonic() - t0) * 1000)
    code = result["status_code"]
    if code is None:
        # expect_down（WORKPKG-BZ4 安全收緊後外部 NodePort 被封鎖）：不可達為
        # 如設計（不對外）——WORKPKG-PF1 起獨立標記，不再混入 🟢 如設計
        if ep.get("expect_down"):
            result["state"] = STATE_BY_DESIGN
        # 否則維持 STATE_DOWN
    elif code in ep["expected"]:
        result["state"] = STATE_EXPECTED if code != 200 else STATE_OK
    else:
        result["state"] = STATE_DEGRADED
    return result


def check_all(workers: int) -> list[dict]:
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(probe, ENDPOINTS))


def summarize(results: list[dict]) -> dict:
    n = len(results)
    down = sum(1 for r in results if r["state"] == STATE_DOWN)
    degraded = sum(1 for r in results if r["state"] == STATE_DEGRADED)
    by_design = sum(1 for r in results if r["state"] == STATE_BY_DESIGN)
    expected = sum(1 for r in results if r["state"] == STATE_EXPECTED)
    ok = n - down - degraded - by_design - expected
    if down > 0:
        overall = "🔴 Outage（有端點不可達）"
    elif degraded > 0:
        overall = "🟡 Degraded（可達但狀態非預期）"
    else:
        overall = "🟢 Operational（對外端點全數健康或如設計）"
    return {"total": n, "ok": ok, "expected": expected, "by_design": by_design,
            "degraded": degraded, "down": down, "overall": overall}


def render_text(results: list[dict], summary: dict, ts: str) -> str:
    lines = [f"hwyuan Cloud 端點健康檢查 — {ts}",
             f"總結：{summary['overall']}（{summary['total']} 端點：健康 {summary['ok']}、"
             f"如設計 {summary['expected']}、不對外 {summary['by_design']}、"
             f"非預期 {summary['degraded']}、不可達 {summary['down']}）", ""]
    hdr = f"{'#':>3}  {'狀態':<10} {'代碼':>4} {'ms':>6}  {'端點':<34} {'URL'}"
    lines.append(hdr)
    lines.append("-" * len(hdr))
    for r in results:
        idx = r["id"] if r["id"] is not None else "-"
        code = r["status_code"] if r["status_code"] is not None else "ERR"
        ms = r["time_ms"] if r["time_ms"] is not None else "-"
        state = r["state"].split(" ")[0]
        lines.append(f"{idx:>3}  {state:<10} {code:>4} {str(ms):>6}  {r['name']:<34} {r['url']}")
        if r["error"]:
            lines.append(f"{'':>3}  錯誤：{r['error']}")
    return "\n".join(lines)


_STATE_CLASS = {
    STATE_OK: "st-ok", STATE_EXPECTED: "st-ok",
    STATE_BY_DESIGN: "st-bydesign",
    STATE_DEGRADED: "st-degraded", STATE_DOWN: "st-down",
}

# MW 輪（2026-12-16）：報告頁改走外部 CSS＋class，不再輸出 <style> 區塊與
# inline style 屬性——site/ 全目錄受 CSP（style-src 'self'）與 deploy.yml check
# job 的 grep（<style、[[:space:]]style=）約束，舊版會造成 html-validate 失敗。
REPORT_CSS = "/assets/status-report.css"


def render_html(results: list[dict], summary: dict, ts: str,
                footer_note: str | None = None) -> str:
    """渲染獨立 HTML 報告頁。

    footer_note（WORKPKG-SC 新增，可選的）：提供時取代頁尾第一句預設的
    「本報告為靜態快照（非即時監控）。」，供 CronJob 每 5 分鐘自動更新的
    報告頁標明動態來源；不提供時行為與舊版完全相同。
    """
    rows = []
    for r in results:
        cls = _STATE_CLASS[r["state"]]
        code = r["status_code"] if r["status_code"] is not None else "ERR"
        err = html.escape(r["error"]) if r["error"] else ""
        rows.append(
            f"<tr><td>{r['id'] if r['id'] is not None else '—'}</td>"
            f"<td>{html.escape(r['group'])}</td>"
            f"<td>{html.escape(r['name'])}</td>"
            f"<td><code>{html.escape(r['url'])}</code></td>"
            f"<td class=\"{cls}\">{html.escape(r['state'])}</td>"
            f"<td>{code}</td><td>{r['time_ms'] if r['time_ms'] is not None else '—'} ms</td>"
            f"<td>{html.escape(r['note'])}{('<br><small class=\"err\">'+err+'</small>') if err else ''}</td></tr>")
    footer_lead = footer_note if footer_note else "本報告為靜態快照（非即時監控）。"
    doc = f"""<!DOCTYPE html>
<html lang="zh-Hant-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>端點健康報告｜hwyuan Cloud（WORKPKG-LA）</title>
<meta name="robots" content="noindex">
<link rel="stylesheet" href="{REPORT_CSS}">
</head>
<body>
<h1>端點健康報告（陽春狀態頁）</h1>
<p class="meta">量測時間：{ts}｜來源端點清單：docs/FINAL-URLS.md（{len(results)} 個）｜產生工具：hwyuan-site/tools/status_check.py（WORKPKG-LA，任務 2.25）</p>
<p class="overall">總結：{html.escape(summary['overall'])} （健康 {summary['ok']}／如設計 {summary['expected']}／不對外 {summary['by_design']}／非預期 {summary['degraded']}／不可達 {summary['down']}，共 {summary['total']}）</p>
<table>
<thead><tr><th>#</th><th>分組</th><th>端點</th><th>URL</th><th>狀態</th><th>HTTP</th><th>延遲</th><th>備註</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody>
</table>
<footer>{footer_lead}量測方式：urllib GET、不跟隨轉址、connect timeout 5s／max 15s、TLS 驗證關閉（對應 FINAL-URLS.md 之 curl -sk）。NodePort 公網 IP 預設由 <code>resolve_nodes()</code> 動態查詢 AWS（查不到才用硬編碼備援）；Lab 重啟後如仍有變動，請更新本工具之 _NODES_FALLBACK 清單。</footer>
</body>
</html>
"""
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="FINAL-URLS 端點健康檢查（WORKPKG-LA）")
    ap.add_argument("--json-out", help="JSON 結果檔路徑")
    ap.add_argument("--html-out", help="HTML 報告頁路徑")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args(argv)

    ts = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S %Z")
    results = check_all(args.workers)
    summary = summarize(results)

    print(render_text(results, summary, ts))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"timestamp": ts, "summary": summary, "results": results},
                      f, ensure_ascii=False, indent=2)
        print(f"\nJSON 已寫入：{args.json_out}")
    if args.html_out:
        with open(args.html_out, "w", encoding="utf-8") as f:
            f.write(render_html(results, summary, ts))
        print(f"HTML 已寫入：{args.html_out}")

    # exit code：全健康/如設計=0；有 non-expected 但可達=1；有不可達=2
    # （WORKPKG-PF1：如設計（不對外）不影響 exit code）
    if summary["down"] > 0:
        return 2
    if summary["degraded"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())