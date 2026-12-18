#!/usr/bin/env python3
"""status_cron.py — hwyuan Cloud 動態狀態頁的 CronJob 入口（WORKPKG-SC）。

每 5 分鐘（ns site-demo 的 CronJob hwyuan-status-check）執行一次：
叫用 status_check.check_all() 探測端點（清單見 status_check.ENDPOINTS，
WORKPKG-PF1 起為 31 項），渲染三份產物，經 in-cluster
Kubernetes API（strategic-merge patch，ServiceAccount token）寫入
ConfigMap hwyuan-site 的三個按鍵，由既有 nginx 直接服務（服務器端渲染、
無 JavaScript、無外部資源）：

  1. status.html        —— 網站設計語言（site.css）的動態狀態頁：
                           總覽燈＋分組端點清單（.services），含時間戳。
  2. status-report.html —— 端點健康報告（status_check.render_html，
                           外掛 /assets/status-report.css），頁尾註明自動更新。
  3. status-report.json —— 機器可讀結果（含 timestamp／summary／results）。

設計原則（與 status_check.py 一致）：
  - 只用 Python 3 標準庫，無外部依賴、無金鑰（用 Pod 的 SA token 與 CA）。
  - 唯讀探測＋只寫 ConfigMap hwyuan-site 的上述三鍵；不動叢集其他資源。
  - 即使探測結果不健康也照常寫入（狀態頁的職責是呈現真相）；
    exit code 0 只代表「寫入成功」，健康與否看頁面內容與 stdout 摘要。

用法：
  python3 status_cron.py                      # 探測＋寫 ConfigMap（叢集內 CronJob 用）
  python3 status_cron.py --render-only DIR    # 本機演練：三份產物寫到 DIR，不碰 API
  python3 status_cron.py --workers 8          # 調整並行數（預設 8，同 status_check）
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import os
import re
import ssl
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import status_check  # noqa: E402  （同目錄 ConfigMap 掛載）
from status_check import check_all, summarize  # noqa: E402

TZ = datetime.timezone(datetime.timedelta(hours=8))
INTERVAL_MIN = 5

# --- in-cluster Kubernetes API（CronJob 內建 SA token）-----------------------
API_SERVER = os.environ.get("STATUS_API_SERVER", "https://kubernetes.default.svc")
CM_NAMESPACE = os.environ.get("STATUS_CM_NAMESPACE", "site-demo")
CM_NAME = os.environ.get("STATUS_CM_NAME", "hwyuan-site")
TOKEN_FILE = "/var/run/secrets/kubernetes.io/serviceaccount/token"
CA_FILE = "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"

LIVE_FOOTER_NOTE = (
    f"本報告由 CronJob hwyuan-status-check 每 {INTERVAL_MIN} 分鐘自動更新"
    "（WORKPKG-SC，服務器端渲染、無 JavaScript）。"
)

# --- 網站頁骨架（與 site/status.html 同設計：header／footer 原樣沿用）---------
_PAGE_HEAD = """<!DOCTYPE html>
<html lang="zh-Hant-TW">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>服務狀態｜hwyuan Cloud</title>
  <meta name="robots" content="noindex">
  <link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="/assets/site.css">
</head>
<body>
  <a class="skip" href="#main">跳到主要內容</a>

  <header class="top">
    <div class="wrap top__inner">
      <a class="brand" href="/" aria-label="hwyuan Cloud 首頁">
        <img src="/assets/favicon.svg" alt="" width="28" height="28">
        <span>hwyuan Cloud</span>
      </a>
      <nav class="top__nav" aria-label="頁面導覽">
        <a href="/#how">運作方式</a>
        <a href="/#features">能做什麼</a>
        <a href="/#security">安全</a>
        <a href="/#faq">常見問題</a>
        <a href="/architecture.html">架構圖</a>
      </nav>
      <div class="top__actions">
        <a class="link-quiet" href="https://console.hwyuan.uk/">登入</a>
        <a class="btn btn--small" href="https://console.hwyuan.uk/">開始部署</a>
      </div>
    </div>
  </header>

  <main id="main">
"""

_PAGE_TAIL = """  </main>

  <footer class="foot">
    <div class="wrap foot__inner">
      <p>© 2026 hwyuan.uk</p>
      <nav class="foot__links" aria-label="頁尾連結">
        <a href="/architecture.html">架構圖</a>
        <a href="https://console.hwyuan.uk/">入口網站</a>
      </nav>
    </div>
  </footer>
</body>
</html>
"""

_NODEPORT_RE = re.compile(r"^(NodePort \d+) \((.+)\)$")


def _dot_class(state: str) -> str:
    if state == status_check.STATE_DOWN:
        return "dot dot--down"
    if state == status_check.STATE_DEGRADED:
        return "dot dot--warn"
    if state == status_check.STATE_BY_DESIGN:
        return "dot dot--muted"  # WORKPKG-PF1：如設計（不對外）＝中性灰
    return "dot"


def _overall_dot(summary: dict) -> str:
    if summary["down"] > 0:
        return "dot dot--down"
    if summary["degraded"] > 0:
        return "dot dot--warn"
    return "dot"


def render_site_page(results: list[dict], summary: dict, ts: str) -> str:
    """網站設計語言的動態狀態頁（只用 site.css 既有 class＋狀態燈變體）。"""
    # 分組（保持 status_check.ENDPOINTS 的順序）
    groups: dict[str, list[dict]] = {}
    for r in results:
        groups.setdefault(r["group"], []).append(r)

    sections = []
    for gi, (gname, items) in enumerate(groups.items()):
        lis = []
        for r in items:
            name, url_disp = r["name"], r["url"]
            extra = []
            m = _NODEPORT_RE.match(name)
            if m:  # NodePort：名稱只留埠號，服務名併入 URL 行（避免窄欄爆行）
                name = m.group(1)
                url_disp = f"{url_disp}（{m.group(2)}）"
            elif r["note"] and r["note"] not in url_disp:
                extra.append(r["note"])
            if r["error"]:
                extra.append(f"錯誤：{r['error']}")
            code = r["status_code"] if r["status_code"] is not None else "ERR"
            ms = f"{r['time_ms']} ms" if r["time_ms"] is not None else "—"
            state_line = html.escape(f"{r['state']}｜HTTP {code}｜{ms}")
            if extra:
                state_line += "｜" + html.escape("｜".join(extra))
            lis.append(
                "          <li>\n"
                f"            <span class=\"services__name\">{html.escape(name)}</span>\n"
                f"            <span class=\"services__url\">{html.escape(url_disp)}</span>\n"
                f"            <span class=\"services__state\">"
                f"<span class=\"{_dot_class(r['state'])}\" aria-hidden=\"true\"></span>"
                f"{state_line}</span>\n"
                "          </li>")
        sections.append(
            f"    <section class=\"plain\" aria-labelledby=\"grp-{gi}\">\n"
            "      <div class=\"wrap\">\n"
            f"        <h2 id=\"grp-{gi}\">{html.escape(gname)}</h2>\n"
            "        <ul class=\"services\">\n"
            + "\n".join(lis) + "\n"
            "        </ul>\n"
            "      </div>\n"
            "    </section>")

    lead = (
        f"本頁為<strong>動態狀態頁</strong>：叢集內的 CronJob <code>hwyuan-status-check</code> "
        f"每 {INTERVAL_MIN} 分鐘執行 <code>tools/status_check.py</code>，探測 "
        f"{summary['total']} 個端點（清單來源：<code>docs/FINAL-URLS.md</code>），"
        "結果由服務器端渲染後直接寫入本頁，無 JavaScript、無外部資源。")
    note = (
        f"<span class=\"{_overall_dot(summary)}\" aria-hidden=\"true\"></span>"
        f"{html.escape(summary['overall'])}｜最近檢查：{html.escape(ts)}｜"
        f"健康 {summary['ok']}／如設計 {summary['expected']}／不對外 {summary['by_design']}"
        f"／非預期 {summary['degraded']}／不可達 {summary['down']}"
        f"（共 {summary['total']}）｜"
        f"機器可讀：<a href=\"/status-report.json\">/status-report.json</a>｜"
        f"報告頁：<a href=\"/status-report.html\">/status-report.html</a>")
    closing = (
        f"    <section class=\"plain\" aria-labelledby=\"about-title\">\n"
        "      <div class=\"wrap\">\n"
        "        <h2 id=\"about-title\">關於本頁</h2>\n"
        "        <p class=\"pagehead__note\">量測方式：urllib GET、不跟隨轉址、connect timeout 5s／"
        "max 15s、TLS 驗證關閉（對應 <code>docs/FINAL-URLS.md</code> 之 <code>curl -sk</code>）。"
        "NodePort 公網 IP 預設由 <code>resolve_nodes()</code> 動態查詢 AWS"
        "（查不到才用 <code>_NODES_FALLBACK</code> 硬編碼備援）；Lab 重啟後如仍有變動，"
        "請更新 <code>tools/status_check.py</code> 之備援清單。"
        "本頁由 CronJob 自動更新（WORKPKG-SC）；repo 內 <code>site/status.html</code> 為靜態設計基準。</p>\n"
        "      </div>\n"
        "    </section>")

    return (
        _PAGE_HEAD
        + "    <section class=\"pagehead\" aria-labelledby=\"page-title\">\n"
        "      <div class=\"wrap\">\n"
        "        <h1 id=\"page-title\">服務狀態</h1>\n"
        f"        <p class=\"pagehead__lead\">{lead}</p>\n"
        f"        <p class=\"pagehead__note\">{note}</p>\n"
        "      </div>\n"
        "    </section>\n"
        + "\n".join(sections) + "\n"
        + closing + "\n"
        + _PAGE_TAIL)


def patch_configmap(data: dict[str, str]) -> None:
    """strategic-merge patch：只覆寫 data 內指定的按鍵，其餘不動。"""
    with open(TOKEN_FILE, encoding="utf-8") as f:
        token = f.read().strip()
    body = json.dumps({"data": data}).encode("utf-8")
    req = urllib.request.Request(
        f"{API_SERVER}/api/v1/namespaces/{CM_NAMESPACE}/configmaps/{CM_NAME}",
        data=body, method="PATCH",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/strategic-merge-patch+json",
            "User-Agent": "hwyuan-status-cron/1.0 (WORKPKG-SC)",
        })
    ctx = ssl.create_default_context(cafile=CA_FILE)
    with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
        resp.read()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="動態狀態頁 CronJob（WORKPKG-SC）")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--render-only", metavar="DIR",
                    help="只渲染三份產物到 DIR（本機演練），不寫 ConfigMap")
    args = ap.parse_args(argv)

    ts = datetime.datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S %Z")
    results = check_all(args.workers)
    summary = summarize(results)
    print(status_check.render_text(results, summary, ts))

    site_html = render_site_page(results, summary, ts)
    report_html = status_check.render_html(results, summary, ts,
                                           footer_note=LIVE_FOOTER_NOTE)
    json_text = json.dumps({
        "timestamp": ts,
        "source": "cronjob:hwyuan-status-check",
        "interval_seconds": INTERVAL_MIN * 60,
        "endpoint_count": len(results),
        "summary": summary,
        "results": results,
    }, ensure_ascii=False, indent=2)

    if args.render_only:
        os.makedirs(args.render_only, exist_ok=True)
        for fname, content in (("status.html", site_html),
                               ("status-report.html", report_html),
                               ("status-report.json", json_text)):
            path = os.path.join(args.render_only, fname)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"已寫入：{path}（{len(content)} bytes）")
        return 0

    try:
        patch_configmap({
            "status.html": site_html,
            "status-report.html": report_html,
            "status-report.json": json_text,
        })
    except Exception as e:  # noqa: BLE001 — Job 重試一次即可，其餘交給告警
        print(f"ConfigMap 寫入失敗：{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print(f"\nConfigMap {CM_NAMESPACE}/{CM_NAME} 已更新"
          f"（status.html／status-report.html／status-report.json，{ts}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())