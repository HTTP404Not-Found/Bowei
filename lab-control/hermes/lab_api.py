#!/usr/bin/env python3
"""Hermes 上的 Lab 控制 API（只用標準函式庫）。

GET  /health            不需驗證，回 {"ok":true}
GET  /status            需要 token：Lab 狀態、剩餘時間、餘額、EC2 狀態、暫停旗標、復原進度
POST /start             需要 token：啟動 Lab + 全部 hwyuan-* EC2（呼叫 LAB_START_CMD，flock 防重複）
POST /pause             需要 token：設暫停旗標（自動開機停手）並關閉 running 的 hwyuan-* EC2
POST /resume            需要 token：移除暫停旗標（不會自動開機，要再按啟動）

設定全用環境變數，見 README.md。憑證與 token 不寫進程式碼。
"""
import fcntl, hmac, json, os, re, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

E = os.environ.get
CFG = lambda: dict(
    token=E("LAB_API_TOKEN", ""),
    origins=[o for o in E("LAB_ALLOWED_ORIGINS", "https://cloud.hwyuan.uk,http://hwyuan-site-ky-175827184138.s3-website-us-west-2.amazonaws.com").split(",") if o],
    status_cmd=E("LAB_STATUS_CMD", "awsacademy status --json"),
    start_cmd=E("LAB_START_CMD", "/home/ubuntu/.local/bin/lab_recover.sh"),
    aws=E("LAB_AWS_BIN", "aws"),
    name_filter=E("LAB_NAME_FILTER", "hwyuan-*"),
    pause_flag=E("LAB_PAUSE_FLAG", "/tmp/lab_pause"),
    lock=E("LAB_LOCK_FILE", "/tmp/lab_recover.lock"),
    recover_state=E("LAB_RECOVER_STATE", os.path.expanduser("~/.local/state/awsacademy/recover.state")),
    budget_file=E("LAB_BUDGET_FILE", ""),  # 備援：{"spent":30.1,"limit":50,"asof":"..."}
    cap_env=E("LAB_BUDGET_CAP", ""),          # 絕對上限（美元）；留空＝用 limit − reserve
    reserve=float(E("LAB_BUDGET_RESERVE", "5")),  # 沒設 cap 時，保留多少美元不動
    cooldown=int(E("LAB_START_COOLDOWN", "600")),
    cache_ttl=int(E("LAB_CACHE_TTL", "30")),
    require_token=E("LAB_REQUIRE_TOKEN", "0") == "1",  # 預設 0＝啟動／暫停／恢復不需要密碼（任何知道網址的人都能按，見 README）；1＝需要 Bearer token
    public_status=E("LAB_PUBLIC_STATUS", "1") == "1",  # 1＝未登入也能看 /status 的精簡版（狀態、剩餘時間、額度、EC2 台數）
)

_cache = {"t": 0, "v": None}
_last_start = [0.0]
_mu = threading.Lock()


def run(cmd, timeout=25):
    argv = cmd if isinstance(cmd, list) else cmd.split()
    p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def _num(v):
    try:
        return float(str(v).replace("$", "").replace(",", ""))
    except Exception:
        return None


def find_budget(obj):
    """從 status JSON 找餘額。欄位名稱未經證實，所以做寬鬆比對；找不到回 None。"""
    spent = limit = remaining = None
    def walk(o):
        nonlocal spent, limit, remaining
        if isinstance(o, dict):
            for k, v in o.items():
                kl = k.lower()
                if isinstance(v, (dict, list)):
                    walk(v); continue
                n = _num(v)
                if n is None:
                    continue
                if re.search(r"(spent|used|usage|cost)", kl) and "remain" not in kl: spent = spent if spent is not None else n
                elif re.search(r"(limit|total|max|budget)", kl) and "remain" not in kl: limit = limit if limit is not None else n
                elif re.search(r"remain|left|balance", kl) and "second" not in kl and "time" not in kl: remaining = remaining if remaining is not None else n
        elif isinstance(o, list):
            for i in o: walk(i)
    walk(obj)
    if spent is None and limit is not None and remaining is not None: spent = round(limit - remaining, 2)
    if limit is None and spent is not None and remaining is not None: limit = round(spent + remaining, 2)
    if spent is None: return None
    return {"spent": spent, "limit": limit, "remaining": None if limit is None else round(limit - spent, 2)}


def read_json(path):
    try:
        with open(path) as f: return json.load(f)
    except Exception:
        return None


def ec2_list(c):
    rc, out, err = run([c["aws"], "ec2", "describe-instances", "--filters", f"Name=tag:Name,Values={c['name_filter']}",
                        "--query", "Reservations[].Instances[].[InstanceId,Tags[?Key==`Name`]|[0].Value,State.Name]",
                        "--output", "json"])
    if rc != 0: return None, (err.strip().splitlines() or ["aws 指令失敗"])[-1][:200]
    return [{"id": i, "name": n, "state": s} for i, n, s in json.loads(out)], None


def recovering(c):
    try:
        fd = os.open(c["lock"], os.O_CREAT | os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); fcntl.flock(fd, fcntl.LOCK_UN); return False
        except OSError:
            return True
        finally:
            os.close(fd)
    except Exception:
        return False


def gather(c, force=False):
    with _mu:
        if not force and _cache["v"] and time.time() - _cache["t"] < c["cache_ttl"]:
            return _cache["v"]
    out = {"asof": int(time.time()), "paused": os.path.exists(c["pause_flag"]), "recovering": recovering(c),
           "recover": read_json(c["recover_state"]), "cap": None}
    try:
        # awsacademy 在 AWS token 過期時仍會輸出完整 JSON 但 exit 1，所以只要 stdout 是 JSON 就採用
        rc, so, se = run(c["status_cmd"])
        st = json.loads(so)
        if not isinstance(st, dict): st = None
    except Exception:
        st = None
    if st is None:
        out.update(lab_state="unknown", remaining_seconds=None, budget=None, error="無法取得 awsacademy status")
    else:
        lab = st.get("lab", {}) if isinstance(st.get("lab"), dict) else {}
        out["lab_state"] = lab.get("state", "unknown")
        out["remaining_seconds"] = lab.get("remaining_seconds")
        out["budget"] = find_budget(st) or (find_budget(read_json(c["budget_file"])) if c["budget_file"] else None)
    b = out.get("budget")
    out["cap"] = effective_cap(c, b)
    inst, err = ec2_list(c)
    out["instances"] = inst
    if err: out["ec2_error"] = err
    with _mu:
        _cache.update(t=time.time(), v=out)
    return out


def public_view(st):
    """未登入看得到的精簡版：不含 EC2 id／名稱、錯誤細節、復原紀錄。"""
    inst = st.get("instances")
    return {"public": True, "asof": st["asof"], "paused": st["paused"], "recovering": st["recovering"],
            "lab_state": st.get("lab_state"), "remaining_seconds": st.get("remaining_seconds"),
            "budget": st.get("budget"), "cap": st.get("cap"),
            "instances": None if inst is None else [{"state": i["state"]} for i in inst]}


def effective_cap(c, budget):
    """額度上限：LAB_BUDGET_CAP 優先；否則 limit − LAB_BUDGET_RESERVE；兩者都不可得回 None（不擋）。"""
    if c["cap_env"]:
        try: return float(c["cap_env"])
        except ValueError: pass
    if budget and budget.get("limit"): return round(budget["limit"] - c["reserve"], 2)
    return None


def do_start(c):
    st = gather(c, force=True)
    if st["paused"]: return 409, {"error": "目前是暫停狀態，請先按「恢復」"}
    b = st.get("budget")
    cap = st.get("cap")
    if b and cap is not None and b["spent"] >= cap: return 403, {"error": f"已用 ${b['spent']:.2f}，達到上限 ${cap:.2f}，拒絕開機"}
    if recovering(c): return 409, {"error": "復原程序執行中"}
    wait = c["cooldown"] - (time.time() - _last_start[0])
    if wait > 0: return 429, {"error": f"冷卻中，請 {int(wait)} 秒後再試"}
    _last_start[0] = time.time()
    subprocess.Popen(["flock", "-n", c["lock"]] + c["start_cmd"].split(), stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    with _mu: _cache["t"] = 0
    return 202, {"ok": True, "message": "已開始啟動"}


def do_pause(c):
    open(c["pause_flag"], "w").write(str(int(time.time())))
    inst, err = ec2_list(c)
    if inst is None: return 502, {"error": "已設暫停旗標，但查詢 EC2 失敗：" + err}
    ids = [i["id"] for i in inst if i["state"] in ("running", "pending")]
    if ids:
        rc, _, se = run([c["aws"], "ec2", "stop-instances", "--instance-ids"] + ids)
        if rc != 0: return 502, {"error": "已設暫停旗標，但關機失敗：" + (se.strip().splitlines() or [""])[-1][:200]}
    with _mu: _cache["t"] = 0
    return 200, {"ok": True, "stopped": len(ids)}


def do_resume(c):
    try: os.remove(c["pause_flag"])
    except FileNotFoundError: pass
    with _mu: _cache["t"] = 0
    return 200, {"ok": True}


class H(BaseHTTPRequestHandler):
    server_version = "labapi"
    def log_message(self, f, *a):
        print(time.strftime("%FT%TZ", time.gmtime()), self.client_address[0], f % a, flush=True)

    def _send(self, code, body):
        c = CFG(); o = self.headers.get("Origin", "")
        d = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if o in c["origins"]:
            self.send_header("Access-Control-Allow-Origin", o); self.send_header("Vary", "Origin")
        self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)

    def do_OPTIONS(self):
        c = CFG(); o = self.headers.get("Origin", "")
        self.send_response(204)
        if o in c["origins"]:
            self.send_header("Access-Control-Allow-Origin", o); self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS"); self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0"); self.end_headers()

    def _authed(self, c):
        t = c["token"]
        got = self.headers.get("Authorization", "")
        return bool(t) and got.startswith("Bearer ") and hmac.compare_digest(got[7:].encode(), t.encode())

    def _auth(self, c):
        ok = self._authed(c) or not c["require_token"]
        if not ok:
            time.sleep(0.5); self._send(401, {"error": "未授權"})
        return ok

    def _route(self, method):
        c = CFG(); p = self.path.split("?")[0]
        if method == "GET" and p == "/health": return self._send(200, {"ok": True})
        if method == "GET" and p == "/status" and c["public_status"] and not self._authed(c):
            try: return self._send(200, public_view(gather(c)))
            except Exception as e: return self._send(500, {"error": type(e).__name__})
        if method == "GET" and p == "/auth":      # 驗證密碼用；不需密碼模式永遠 200
            if not self._auth(c): return
            return self._send(200, {"ok": True, "token_required": c["require_token"]})
        if not self._auth(c): return
        try:
            if method == "GET" and p == "/status": return self._send(200, gather(c) if self._authed(c) else public_view(gather(c)))
            if method == "POST" and p == "/start": return self._send(*do_start(c))
            if method == "POST" and p == "/pause": return self._send(*do_pause(c))
            if method == "POST" and p == "/resume": return self._send(*do_resume(c))
        except Exception as e:
            return self._send(500, {"error": type(e).__name__})
        self._send(404, {"error": "找不到"})

    def do_GET(self): self._route("GET")
    def do_POST(self): self._route("POST")


def main():
    if CFG()["require_token"] and not CFG()["token"]:
        raise SystemExit("LAB_REQUIRE_TOKEN=1 但 LAB_API_TOKEN 未設定")
    ThreadingHTTPServer((E("LAB_BIND", "127.0.0.1"), int(E("LAB_PORT", "8787"))), H).serve_forever()


if __name__ == "__main__":
    main()
