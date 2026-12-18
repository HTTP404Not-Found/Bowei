#!/usr/bin/env python3
"""status_check.py — 陽春狀態頁健康檢查（WORKPKG-LA，任務 2.25）。

讀取 docs/FINAL-URLS.md 所列對外端點（5 個網域端點＋2 個 LB DNS 直連，
共 7 項；WORKPKG-QE1 移除 24 個 NodePort 探測——WORKPKG-BZ4 後節點 SG
已不開放 0.0.0.0/0 inbound、demo namespace 亦已刪除（WORKPKG-QA1），
外部 NodePort 探測全數 timeout、已無意義），逐一探測 HTTP 狀態碼與延遲，產生：
  1. 終端表格（stdout）
  2. JSON 結果檔（--json-out）
  3. 獨立 HTML 狀態報告頁（--html-out，內嵌樣式、不依賴 site.css）

設計原則：
  - 只用 Python 標準庫，無外部依賴、無任何金鑰。
  - 「預期狀態碼」來自 docs/FINAL-URLS.md 的量測結論（例如 console /api/ 的 308、
    admin 的 302、NLB 直連的 404 均為如設計行為）；實際代碼符合預期即判 🟢。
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
import ssl
import sys
import time
import urllib.error
import urllib.request

CONNECT_TIMEOUT = 5
MAX_TIME = 15

# ---------------------------------------------------------------------------
# 7 個對外端點（來源：docs/FINAL-URLS.md §2 與 §4；WORKPKG-QE1 移除原 §3 之
# 24 個 NodePort 探測：WORKPKG-BZ4 後節點 SG 不開放 0.0.0.0/0、demo namespace
# 已刪除（WORKPKG-QA1）、Lab 重啟後節點 IP 又會變動，該等探測全數 timeout、
# 已無意義，故一併移除 _NODEPORTS／_NODES_FALLBACK／resolve_nodes()）。
# expected：如設計之 HTTP 狀態碼（tuple）。
# group：端點分組，對應 FINAL-URLS.md 章節。
# ---------------------------------------------------------------------------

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

STATE_OK = "🟢 健康"
STATE_EXPECTED = "🟢 如設計"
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
        pass  # 不可達：維持初始 STATE_DOWN（WORKPKG-QE1：expect_down 機制已隨 NodePort 探測移除）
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
    expected = sum(1 for r in results if r["state"] == STATE_EXPECTED)
    ok = n - down - degraded - expected
    if down > 0:
        overall = "🔴 Outage（有端點不可達）"
    elif degraded > 0:
        overall = "🟡 Degraded（可達但狀態非預期）"
    else:
        overall = "🟢 Operational（對外端點全數健康或如設計）"
    return {"total": n, "ok": ok, "expected": expected,
            "degraded": degraded, "down": down, "overall": overall}


def render_text(results: list[dict], summary: dict, ts: str) -> str:
    lines = [f"hwyuan Cloud 端點健康檢查 — {ts}",
             f"總結：{summary['overall']}（{summary['total']} 個對外端點：健康 {summary['ok']}、"
             f"如設計 {summary['expected']}、"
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
<p class="overall">總結：{html.escape(summary['overall'])} （健康 {summary['ok']}／如設計 {summary['expected']}／非預期 {summary['degraded']}／不可達 {summary['down']}，共 {summary['total']} 個對外端點）</p>
<table>
<thead><tr><th>#</th><th>分組</th><th>端點</th><th>URL</th><th>狀態</th><th>HTTP</th><th>延遲</th><th>備註</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody>
</table>
<footer>{footer_lead}量測方式：urllib GET、不跟隨轉址、connect timeout 5s／max 15s、TLS 驗證關閉（對應 FINAL-URLS.md 之 curl -sk）。WORKPKG-QE1：已移除 24 個 NodePort 探測（節點 SG 不對外、demo namespace 已刪、Lab 重啟 IP 會變動），僅保留 7 個對外端點。</footer>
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
    if summary["down"] > 0:
        return 2
    if summary["degraded"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())