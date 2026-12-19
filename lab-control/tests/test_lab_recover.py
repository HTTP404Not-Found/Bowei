import json, os, stat, subprocess, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "hermes", "lab_recover.sh")

FAKE_AWS = r'''#!/usr/bin/env python3
import sys, os, json
d = os.environ["FAKE_DIR"]; a = " ".join(sys.argv[1:])
st = json.load(open(d + "/ec2.json"))
open(d + "/aws.calls", "a").write(a + "\n")
if "describe-instances" in a:
    n = int(open(d + "/deny").read()) if os.path.exists(d + "/deny") else 0
    if n > 0:
        open(d + "/deny", "w").write(str(n - 1)); sys.stderr.write("UnauthorizedOperation\n"); sys.exit(255)
    if "Values=hwyuan-control" in a:
        print(" ".join(i for i, v in st.items() if v["name"] == "hwyuan-control" and v["state"] == "running"))
    else:
        want = a.split("instance-state-name,Values=")[1].split()[0].split(",")
        print("\t".join(i for i, v in st.items() if v["state"] in want))
elif "start-instances" in a:
    for i in a.split("--instance-ids")[1].split(): st[i]["state"] = "running"
    json.dump(st, open(d + "/ec2.json", "w"))
elif "describe-instance-information" in a:
    print("Online")
'''


def mk(path, body):
    open(path, "w").write(body); os.chmod(path, 0o755)


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        d = self.d
        json.dump({"i-1": {"name": "hwyuan-control", "state": "stopped"}, "i-2": {"name": "hwyuan-worker-1", "state": "stopped"}},
                  open(d + "/ec2.json", "w"))
        mk(d + "/aws", FAKE_AWS)
        mk(d + "/acad", '#!/bin/sh\necho start >> "$FAKE_DIR/acad.calls"\n')
        mk(d + "/sync", '#!/bin/sh\necho sync >> "$FAKE_DIR/sync.calls"\n')
        mk(d + "/tunnel", '#!/bin/sh\ncase "$1" in status) [ -e "$FAKE_DIR/tun" ];; restart) touch "$FAKE_DIR/tun";; esac\n')
        mk(d + "/kubectl", '#!/bin/sh\n[ -e "$FAKE_DIR/tun" ] && printf "n1 Ready x\\nn2 Ready x\\n" || exit 1\n')
        self.env = dict(os.environ, FAKE_DIR=d, LAB_AWS=d + "/aws", LAB_AWSACADEMY=d + "/acad", LAB_SYNC=d + "/sync",
                        LAB_TUNNEL=d + "/tunnel", LAB_KUBECTL=d + "/kubectl", LAB_PAUSE_FLAG=d + "/pause",
                        LAB_RECOVER_STATE=d + "/state.json", LAB_RECOVER_LOG=d + "/log", LAB_POLL="0.1",
                        LAB_RUN_LOCK=d + "/lock", LAB_T_RUNNING="3", LAB_T_SSM="3", LAB_T_KUBE="3")

    def run_(self, *args):
        return subprocess.run(["bash", SCRIPT, *args], env=self.env, capture_output=True, text=True, timeout=60)

    def calls(self, n):
        p = f"{self.d}/{n}"
        return open(p).read().splitlines() if os.path.exists(p) else []

    def test_full_recovery_then_noop(self):
        r = self.run_(); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        st = json.load(open(self.d + "/state.json")); self.assertTrue(st["ok"]); self.assertIn("R3-ec2-start", st["steps"])
        self.assertTrue(all(v["state"] == "running" for v in json.load(open(self.d + "/ec2.json")).values()))
        n = len(self.calls("aws.calls"))
        r = self.run_("--if-needed"); self.assertEqual(r.returncode, 0)
        self.assertIn("略過", open(self.d + "/log").read())
        self.assertFalse(any("start-instances" in c for c in self.calls("aws.calls")[n:]))

    def test_pause_does_nothing(self):
        open(self.d + "/pause", "w").write("1")
        r = self.run_(); self.assertEqual(r.returncode, 0)
        self.assertEqual(self.calls("aws.calls"), []); self.assertEqual(self.calls("acad.calls"), [])

    def test_retry_after_deny_refreshes_again(self):
        open(self.d + "/deny", "w").write("1")   # 第一次 describe 被拒
        r = self.run_(); self.assertEqual(r.returncode, 0, r.stdout)
        self.assertGreaterEqual(len(self.calls("acad.calls")), 2)

    def test_failure_is_recorded(self):
        os.remove(self.d + "/tunnel"); mk(self.d + "/tunnel", "#!/bin/sh\nexit 1\n")
        r = self.run_(); self.assertEqual(r.returncode, 1)
        st = json.load(open(self.d + "/state.json")); self.assertFalse(st["ok"]); self.assertEqual(st["failed_step"], "R5-tunnel")


if __name__ == "__main__":
    unittest.main()
