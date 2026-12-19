import json, os, subprocess, sys, tempfile, time, unittest, urllib.request, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
API = os.path.join(HERE, "..", "hermes", "lab_api.py")
PORT = 18787
TOKEN = "t0ken-for-test"
ORIGIN = "https://cloud.hwyuan.uk"


def req(method, path, token=TOKEN, origin=None, port=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port or PORT}{path}", method=method, data=b"" if method == "POST" else None)
    if token: r.add_header("Authorization", "Bearer " + token)
    if origin: r.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(r, timeout=10) as x: return x.status, json.loads(x.read() or b"{}"), x.headers
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), e.headers


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.ec2 = os.path.join(cls.d, "ec2.txt")
        cls.rlog = os.path.join(cls.d, "recover.log")
        env = dict(os.environ, PATH=os.path.join(HERE, "fakebin") + ":" + os.environ["PATH"], FAKE_EC2=cls.ec2,
                   FAKE_RECOVER_LOG=cls.rlog, LAB_API_TOKEN=TOKEN, LAB_PORT=str(PORT),
                   LAB_START_CMD=os.path.join(HERE, "fakebin", "fake_recover.sh"),
                   LAB_PAUSE_FLAG=os.path.join(cls.d, "pause"), LAB_LOCK_FILE=os.path.join(cls.d, "lock"),
                   LAB_REQUIRE_TOKEN="1", LAB_RECOVER_STATE=os.path.join(cls.d, "none"), LAB_CACHE_TTL="0", LAB_START_COOLDOWN="2")
        cls.p = subprocess.Popen([sys.executable, "-I", API], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try: req("GET", "/health", token=None); break
            except Exception: time.sleep(0.1)

    @classmethod
    def tearDownClass(cls): cls.p.terminate()

    def setUp(self):
        open(self.ec2, "w").write("i-1,hwyuan-control,stopped\ni-2,hwyuan-worker-1,stopped\n")
        for f in ("pause",): 
            try: os.remove(os.path.join(self.d, f))
            except FileNotFoundError: pass
        time.sleep(2.1)  # 讓冷卻過期

    def test_auth(self):
        self.assertEqual(req("POST", "/start", token=None)[0], 401)
        self.assertEqual(req("POST", "/start", token="wrong")[0], 401)
        self.assertEqual(req("POST", "/pause", token=None)[0], 401)
        self.assertEqual(req("POST", "/resume", token="wrong")[0], 401)

    def test_public_status_is_trimmed(self):
        c, b, _ = req("GET", "/status", token=None)
        self.assertEqual(c, 200); self.assertTrue(b["public"])
        self.assertEqual(b["budget"]["spent"], 31.25); self.assertEqual(b["remaining_seconds"], 5400)
        self.assertEqual(b["instances"], [{"state": "stopped"}, {"state": "stopped"}])
        self.assertNotIn("recover", b); self.assertNotIn("ec2_error", b)
        self.assertNotIn("hwyuan", json.dumps(b))   # 沒有 EC2 名稱
        self.assertNotIn("public", req("GET", "/status")[1])  # 有 token 看到完整版

    def test_auth_endpoint_checks_token(self):
        self.assertEqual(req("GET", "/auth", token="wrong")[0], 401)
        self.assertEqual(req("GET", "/auth")[0], 200)

    def test_status(self):
        c, b, _ = req("GET", "/status")
        self.assertEqual(c, 200)
        self.assertEqual(b["lab_state"], "running"); self.assertEqual(b["remaining_seconds"], 5400)
        self.assertEqual(b["budget"]["spent"], 31.25); self.assertEqual(b["budget"]["remaining"], 18.75)
        self.assertEqual(len(b["instances"]), 2)

    def test_cors(self):
        _, _, h = req("GET", "/status", origin=ORIGIN); self.assertEqual(h["Access-Control-Allow-Origin"], ORIGIN)
        _, _, h = req("GET", "/status", origin="https://evil.example"); self.assertIsNone(h.get("Access-Control-Allow-Origin"))

    def test_start_runs_once_and_cooldown(self):
        c, _, _ = req("POST", "/start"); self.assertEqual(c, 202)
        c, b, _ = req("POST", "/start"); self.assertIn(c, (409, 429))
        time.sleep(1.5)
        self.assertEqual(open(self.rlog).read().count("started"), 1)

    def test_pause_stops_and_blocks_start(self):
        open(self.ec2, "w").write("i-1,hwyuan-control,running\ni-2,hwyuan-worker-1,running\n")
        c, b, _ = req("POST", "/pause"); self.assertEqual((c, b["stopped"]), (200, 2))
        self.assertEqual(open(self.ec2).read().count("stopped"), 2)
        self.assertTrue(req("GET", "/status")[1]["paused"])
        self.assertEqual(req("POST", "/start")[0], 409)
        self.assertEqual(req("POST", "/resume")[0], 200)
        self.assertFalse(req("GET", "/status")[1]["paused"])


class Cap(unittest.TestCase):
    """額度上限：預設 limit−reserve(5)；LAB_BUDGET_CAP 可覆寫。已用 48.52 / 50。"""
    def serve(self, port, **extra):
        d = tempfile.mkdtemp(); open(d + "/ec2.txt", "w").write("i-1,hwyuan-control,stopped\n")
        env = dict(os.environ, PATH=os.path.join(HERE, "fakebin") + ":" + os.environ["PATH"], FAKE_EC2=d + "/ec2.txt",
                   FAKE_SPENT="48.52", LAB_API_TOKEN=TOKEN, LAB_PORT=str(port), LAB_START_CMD=os.path.join(HERE, "fakebin", "fake_recover.sh"),
                   FAKE_RECOVER_LOG=d + "/r.log", LAB_PAUSE_FLAG=d + "/pause", LAB_LOCK_FILE=d + "/lock", LAB_CACHE_TTL="0")
        env.setdefault("LAB_REQUIRE_TOKEN", "1"); env.update(extra)
        p = subprocess.Popen([sys.executable, "-I", API], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.terminate)
        for _ in range(50):
            try: req("GET", "/health", token=None, port=port); break
            except Exception: time.sleep(0.1)

    def test_default_cap_blocks(self):
        self.serve(18791)
        c, b, _ = req("GET", "/status", port=18791); self.assertEqual((c, b["cap"], b["lab_state"]), (200, 45.0, "running"))  # exit 1 仍解析
        c, b, _ = req("POST", "/start", port=18791); self.assertEqual(c, 403); self.assertIn("45.00", b["error"])

    def test_public_status_can_be_disabled(self):
        self.serve(18793, LAB_PUBLIC_STATUS="0")
        self.assertEqual(req("GET", "/status", token=None, port=18793)[0], 401)
        self.assertEqual(req("GET", "/status", port=18793)[0], 200)

    def test_no_token_mode(self):
        self.serve(18794, LAB_REQUIRE_TOKEN="0", LAB_BUDGET_CAP="49.5")  # 也是預設值
        self.assertEqual(req("GET", "/auth", token=None, port=18794)[0], 200)
        self.assertEqual(req("POST", "/start", token=None, port=18794)[0], 202)   # 不用密碼就能啟動
        self.assertEqual(req("POST", "/pause", token=None, port=18794)[0], 200)
        self.assertNotIn("recover", req("GET", "/status", token=None, port=18794)[1])  # 狀態仍是精簡版

    def test_default_is_no_password(self):
        d = tempfile.mkdtemp(); open(d + "/ec2.txt", "w").write("i-1,hwyuan-control,stopped\n")
        env = {k: v for k, v in os.environ.items() if not k.startswith("LAB_")}
        env.update(PATH=os.path.join(HERE, "fakebin") + ":" + os.environ["PATH"], FAKE_EC2=d + "/ec2.txt", LAB_PORT="18795",
                   LAB_START_CMD=os.path.join(HERE, "fakebin", "fake_recover.sh"), FAKE_RECOVER_LOG=d + "/r.log",
                   LAB_PAUSE_FLAG=d + "/pause", LAB_LOCK_FILE=d + "/lock", LAB_CACHE_TTL="0", FAKE_SPENT="10")
        p = subprocess.Popen([sys.executable, "-I", API], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.terminate)
        for _ in range(50):
            try: req("GET", "/health", token=None, port=18795); break
            except Exception: time.sleep(0.1)
        self.assertEqual(req("POST", "/start", token=None, port=18795)[0], 202)   # 沒設任何變數：不用密碼

    def test_env_cap_allows(self):
        self.serve(18792, LAB_BUDGET_CAP="49.5")
        self.assertEqual(req("POST", "/start", port=18792)[0], 202)


if __name__ == "__main__":
    unittest.main()
