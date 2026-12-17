#!/usr/bin/env python3
"""把 diagrams/*.mmd 轉成 site/assets/diagrams/*.svg。

網站的 CSP 是 style-src 'self'，SVG 裡的 <style> 與 style 屬性在某些瀏覽器會被擋。
所以這裡在 Chrome 裡用 Mermaid 渲染後，把算出來的樣式寫成 SVG 屬性
（fill、stroke、font-size…），再刪掉 <style> 與 style 屬性，輸出不靠 CSS 的 SVG。

用法：
  npm install --prefix tools            # 安裝 tools/package.json 裡固定版本的 mermaid
  pip install playwright && playwright install chromium
  python3 tools/render_diagrams.py [--chrome /path/to/chrome]
"""
import argparse
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "diagrams"
OUT = ROOT / "site" / "assets" / "diagrams"
MERMAID = ROOT / "tools" / "node_modules" / "mermaid" / "dist" / "mermaid.min.js"

FONT = '"PingFang TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif'

# 顏色跟網站一致（site.css 的 --ink、--muted、--rule、--mist）
CONFIG = {
    "startOnLoad": False,
    "securityLevel": "strict",
    "theme": "base",
    "htmlLabels": False,
    "markdownAutoWrap": False,
    "fontFamily": FONT,
    "themeVariables": {
        "fontFamily": FONT,
        "fontSize": "15px",
        "background": "#FFFFFF",
        "primaryColor": "#FFFFFF",
        "primaryTextColor": "#15212C",
        "primaryBorderColor": "#15212C",
        "secondaryColor": "#F2F5F7",
        "tertiaryColor": "#F2F5F7",
        "lineColor": "#5A6A77",
        "textColor": "#15212C",
        "clusterBkg": "#F2F5F7",
        "clusterBorder": "#D6DEE4",
        "edgeLabelBackground": "#FFFFFF",
        "noteBkgColor": "#F2F5F7",
        "noteBorderColor": "#D6DEE4",
        "noteTextColor": "#15212C",
        "actorBkg": "#FFFFFF",
        "actorBorder": "#15212C",
        "actorTextColor": "#15212C",
        "actorLineColor": "#D6DEE4",
        "signalColor": "#15212C",
        "signalTextColor": "#15212C",
        "labelBoxBkgColor": "#F2F5F7",
        "labelBoxBorderColor": "#D6DEE4",
        "labelTextColor": "#15212C",
        "loopTextColor": "#15212C",
        "activationBkgColor": "#F2F5F7",
        "activationBorderColor": "#5A6A77",
        "sequenceNumberColor": "#FFFFFF",
        "stateBkg": "#FFFFFF",
        "stateLabelColor": "#15212C",
        "compositeBackground": "#F2F5F7",
        "altBackground": "#F2F5F7",
        "transitionColor": "#5A6A77",
        "transitionLabelColor": "#15212C",
    },
    "flowchart": {"htmlLabels": False, "useMaxWidth": False, "curve": "basis",
                  "nodeSpacing": 36, "rankSpacing": 48, "padding": 12,
                  "wrappingWidth": 600},
    "sequence": {"useMaxWidth": False, "mirrorActors": False, "showSequenceNumbers": True,
                 "wrap": False, "width": 130, "actorMargin": 40, "messageMargin": 34,
                 "noteMargin": 10, "boxMargin": 8},
    "state": {"useMaxWidth": False},
}

MIN_SCALE = 0.7

# 需要寫成屬性的樣式。都是 SVG 的 presentation attribute。
PROPS = ["fill", "fill-opacity", "stroke", "stroke-width", "stroke-opacity", "stroke-dasharray",
         "stroke-linecap", "stroke-linejoin", "opacity", "font-family", "font-size", "font-weight",
         "font-style", "text-anchor", "dominant-baseline", "alignment-baseline", "display", "visibility"]

BAKE = r"""
async ({id, code, config, props}) => {
  mermaid.initialize(config);
  const {svg} = await mermaid.render(id, code);
  const host = document.getElementById('host');
  host.innerHTML = svg;
  const root = host.querySelector('svg');
  const els = [root, ...root.querySelectorAll('*')];
  const target = els.map(el => {
    const cs = getComputedStyle(el);
    return props.map(p => cs.getPropertyValue(p));
  });
  root.querySelectorAll('style').forEach(s => s.remove());
  els.forEach(el => el.removeAttribute('style'));
  els.forEach((el, i) => {
    if (!el.isConnected) return;
    const cs = getComputedStyle(el);
    props.forEach((p, j) => {
      const want = target[i][j];
      if (want === '') return;
      if (el === root || cs.getPropertyValue(p) !== want) el.setAttribute(p, want);
    });
  });
  let mismatch = 0;
  els.forEach((el, i) => {
    if (!el.isConnected) return;
    const cs = getComputedStyle(el);
    props.forEach((p, j) => { if (target[i][j] !== '' && cs.getPropertyValue(p) !== target[i][j]) mismatch++; });
  });
  const vb = root.viewBox.baseVal;
  root.setAttribute('width', Math.ceil(vb.width));
  root.setAttribute('height', Math.ceil(vb.height));
  root.removeAttribute('role');
  root.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  return {
    svg: new XMLSerializer().serializeToString(root),
    mismatch,
    foreignObject: root.querySelectorAll('foreignObject').length,
    styleLeft: root.querySelectorAll('style,[style]').length,
    width: Math.ceil(vb.width),
    height: Math.ceil(vb.height),
  };
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", help="Chrome 執行檔路徑；不填就用 Playwright 內建的 Chromium")
    ap.add_argument("--mermaid", default=str(MERMAID), help="mermaid.min.js 路徑")
    args = ap.parse_args()

    files = sorted(SRC.glob("*.mmd"))
    if not files:
        sys.exit("diagrams/ 裡沒有 .mmd 檔")
    OUT.mkdir(parents=True, exist_ok=True)

    report = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chrome) if args.chrome else p.chromium.launch()
        page = browser.new_page()
        page.set_content(f'<!doctype html><html><body style="margin:0;font-family:{FONT}"><div id="host"></div></body></html>')
        page.add_script_tag(path=args.mermaid)
        failed = False
        for f in files:
            code = "\n".join(l for l in f.read_text(encoding="utf-8").splitlines() if not l.startswith("%%"))
            r = page.evaluate(BAKE, {"id": "d-" + f.stem, "code": code, "config": CONFIG, "props": PROPS})
            (OUT / f"{f.stem}.svg").write_text(r["svg"], encoding="utf-8")
            report[f.stem] = {k: r[k] for k in ("width", "height", "mismatch", "foreignObject", "styleLeft")}
            if r["mismatch"] or r["foreignObject"] or r["styleLeft"]:
                failed = True
        browser.close()

    # 每張圖的顯示寬度：放得下就照原尺寸；放不下時最少縮到 70%，其餘左右捲動，避免字太小。
    # aspect-ratio 讓圖還沒載入前就先佔好高度，頁面不會跳動
    rules = ["/* 由 tools/render_diagrams.py 產生，請勿手改 */"]
    for stem, r in sorted(report.items()):
        w = r["width"]
        rules.append(f"#dg-{stem} .dg__img {{ width: min({w}px, max(100%, {round(w * MIN_SCALE)}px)); "
                     f"aspect-ratio: {w} / {r['height']}; }}")
    (OUT / "diagrams.css").write_text("\n".join(rules) + "\n", encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=1))
    if failed:
        sys.exit("有圖仍依賴 CSS 或 foreignObject，請檢查上面的報告")


if __name__ == "__main__":
    main()
