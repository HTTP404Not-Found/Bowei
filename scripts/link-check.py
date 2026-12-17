#!/usr/bin/env python3
"""Scan docs/ and hwyuan-*/ for Markdown relative links and check targets exist.

Usage: python3 scripts/link-check.py
Output: prints broken-link list to stdout and writes docs/LINK-CHECK.md
"""
import re
import os
import sys
from urllib.parse import unquote

ROOT = "/home/ubuntu/hwyuan"
SCAN_DIRS = [os.path.join(ROOT, "docs")] + sorted(
    d for d in os.listdir(ROOT)
    if d.startswith("hwyuan-") and os.path.isdir(os.path.join(ROOT, d))
)
OUT_PATH = os.path.join(ROOT, "docs", "LINK-CHECK.md")

# Markdown links: [text](target) — include images ![...] as well
LINK_RE = re.compile(r"!?\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
# Inline-code file references: `foo.md`, `dir/file.yaml` etc.
BACKTICK_RE = re.compile(r"`([^`\n]+)`")
REF_EXT_RE = re.compile(r"\.(md|yaml|yml|json|py|sh|tf|csv|txt|toml|j2|tmpl|png|jpg|pdf)$", re.I)

def collect_md_files():
    files = []
    for d in SCAN_DIRS:
        if not os.path.isdir(d):
            continue
        for dirpath, dirnames, filenames in os.walk(d):
            dirnames[:] = [x for x in dirnames if x not in (".git", "node_modules", ".venv", ".pytest_cache", ".terraform", ".cache")]
            for fn in filenames:
                if fn.endswith(".md"):
                    full = os.path.join(dirpath, fn)
                    if os.path.abspath(full) == os.path.abspath(OUT_PATH):
                        continue  # never scan our own report
                    files.append(full)
    return files

def is_external(target):
    return re.match(r"^(https?|mailto|ftp|tel|data):", target) or target.startswith("//")

def check_link(md_file, target):
    """Return resolved absolute path or None if unresolvable."""
    if is_external(target):
        return None
    t = target.split("#")[0].strip()
    if not t:
        return None  # pure anchor
    t = unquote(t)
    if t.startswith("/"):
        # site-root-relative; treat as relative to ROOT (best effort)
        candidate = os.path.normpath(os.path.join(ROOT, t.lstrip("/")))
    else:
        candidate = os.path.normpath(os.path.join(os.path.dirname(md_file), t))
    return candidate

SKIP_REF_PATTERNS = ("/tmp/", "{", "}", "http", "<", ">", "*", " ", "$")
WIN_PATH_RE = re.compile(r"^[a-zA-Z]:[/\\]")
# Env-var assignment inside backticks, e.g. `KUBECONFIG=/path/to/file` — not a repo ref
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

def build_file_index():
    """Index all files under ROOT (excluding noise dirs) for suffix matching."""
    index = set()
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [x for x in dirnames if x not in (".git", "node_modules", ".venv", ".pytest_cache", "__pycache__", ".terraform", ".cache")]
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            index.add(os.path.relpath(full, ROOT))
    return index

FILE_INDEX = None

# Ignore list: known historical/example/planned references that are not repo links.
# One ref per line; `#` comments. A ref is ignored if it equals an entry or ends with /<entry>.
IGNORE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "link-check-ignore.txt")

def load_ignore_list():
    entries = []
    if os.path.exists(IGNORE_PATH):
        with open(IGNORE_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if line:
                    entries.append(line)
    return entries

IGNORE_LIST = None

def resolve_ref(md_file, ref):
    """Resolve an inline-code file reference.
    1) skip obvious non-file refs (absolute paths, templates, URLs)
    2) try relative to md dir, docs root, ROOT
    3) suffix-match against full file index (e.g. `pyproject.toml` inside a repo)
    Returns (resolved_relpath_or_None, found:bool). None means not checkable."""
    ref = ref.strip()
    ref = ref[2:] if ref.startswith("./") else ref
    if not ref or any(p in ref for p in SKIP_REF_PATTERNS):
        return None, False
    if ENV_ASSIGN_RE.match(ref):
        return None, False  # `VAR=value` shell assignment, not a file ref
    if re.match(r"^.+:\d+", ref):
        return None, False  # `file.ext:12` line-anchored citation, not a bare path
    if ref.startswith("~"):
        # home-relative path: environment-specific artifact, not a repo ref — skip
        return None, False
    if WIN_PATH_RE.match(ref):
        return None, False  # Windows path on another machine
    if ref.startswith(".") and "/" not in ref:
        return None, False  # bare extension like `.yaml`, not a file
    if not REF_EXT_RE.search(ref):
        return None, False
    global FILE_INDEX, IGNORE_LIST
    if IGNORE_LIST is None:
        IGNORE_LIST = load_ignore_list()
    for entry in IGNORE_LIST:
        if ref == entry or ref.endswith("/" + entry):
            return None, False  # known historical/example/planned ref — not a repo link
    if FILE_INDEX is None:
        FILE_INDEX = build_file_index()
    base_docs = os.path.join(ROOT, "docs")
    candidates = [
        os.path.normpath(os.path.join(os.path.dirname(md_file), ref)),
        os.path.normpath(os.path.join(base_docs, ref)),
        os.path.normpath(os.path.join(ROOT, ref)),
        os.path.normpath(os.path.join(os.path.dirname(ROOT), ref)),
    ]
    for c in candidates:
        if os.path.exists(c):
            return os.path.relpath(c, ROOT), True
    # suffix match in index: any indexed file whose path ends with /ref or equals ref
    matches = [p for p in FILE_INDEX if p == ref or p.endswith("/" + ref)]
    if matches:
        return matches[0], True
    return candidates[0], False

def main():
    md_files = collect_md_files()
    broken = []   # (file, line_no, target, resolved, kind)
    total_links = 0
    total_refs = 0
    skipped_external = 0

    for md in md_files:
        try:
            with open(md, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        except Exception as e:
            broken.append((md, 0, f"<unreadable: {e}>", "", "link"))
            continue
        # strip fenced code blocks to avoid false positives
        in_fence = False
        rel_file = os.path.relpath(md, ROOT)
        for i, line in enumerate(lines, 1):
            stripped = line.lstrip()
            if stripped.startswith("```") or stripped.startswith("~~~"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            # strip inline-code spans before markdown-link matching:
            # docs often quote link syntax like `[text](path)` inside backticks
            line_nocode = re.sub(r"`[^`]*`", "", line)
            for m in LINK_RE.finditer(line_nocode):
                target = m.group(2)
                if target.startswith("mailto:") or is_external(target):
                    skipped_external += 1
                    continue
                total_links += 1
                resolved = check_link(md, target)
                if resolved is None:
                    continue
                if not os.path.exists(resolved):
                    broken.append((rel_file, i, target, os.path.relpath(resolved, ROOT), "link"))
            for m in BACKTICK_RE.finditer(line):
                ref = m.group(1)
                if ref.strip().startswith("/"):
                    continue  # absolute system path, not a repo reference
                resolved, found = resolve_ref(md, ref)
                if resolved is None:
                    continue
                total_refs += 1
                if not found:
                    broken.append((rel_file, i, ref, resolved, "ref"))

    # Report
    from datetime import datetime
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = []
    lines.append("# Link Check Report")
    lines.append("")
    lines.append(f"- 產生時間: {now}")
    lines.append(f"- 掃描範圍: `docs/` 與 `hwyuan-*/` 之下所有 `*.md`（排除 `.venv`、`.pytest_cache`、`node_modules`、`.git`）")
    lines.append(f"- Markdown 檔數: {len(md_files)}")
    lines.append(f"- Markdown 連結 `[text](path)` 數（已檢查）: {total_links}")
    lines.append(f"- 行內程式碼檔案引用 `` `path` `` 數（已檢查）: {total_refs}")
    lines.append(f"- 外部連結數（略過）: {skipped_external}")
    lines.append(f"- 無效引用數: {len(broken)}")
    lines.append("")
    if broken:
        lines.append("## 無效引用明細")
        lines.append("")
        lines.append("| 檔案 | 行號 | 類型 | 引用 | 解析後路徑（相對於 hwyuan/） |")
        lines.append("|---|---|---|---|---|")
        for rel_file, ln, target, resolved, kind in broken:
            kind_label = "連結" if kind == "link" else "引用"
            lines.append(f"| {rel_file} | {ln} | {kind_label} | `{target}` | `{resolved}` |")
    else:
        lines.append("## 結果")
        lines.append("")
        lines.append("全部相對連結與檔案引用有效，無失效項目。")
    lines.append("")

    report = "\n".join(lines)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(report)

    # stdout: broken list
    print(f"Scanned {len(md_files)} md files | {total_links} md-links, "
          f"{total_refs} code-refs checked | {skipped_external} external skipped | "
          f"{len(broken)} broken.")
    for rel_file, ln, target, resolved, kind in broken:
        print(f"BROKEN[{kind}] {rel_file}:{ln} -> {target} (resolved: {resolved})")
    print(f"Report written to {OUT_PATH}")
    return 0

if __name__ == "__main__":
    sys.exit(main())