#!/usr/bin/env python3
"""W5 3.7 壓力測試：python asyncio + aiohttp（k6 替代品，UA12 四次 k6 失敗後改道）。

設計：
- VU ramp：10 → 50（每 6s +4，共 60s）→ sustain 150s（50 VU）→ 降壓（撤至 10 VU）30s
- 每 worker 節流 0.15s/req → 50 VU ≈ 330 rps 上限
- 取樣緒每 10s 記錄 HPA replicas、whoami CPU、node CPU 到 monitor.log
"""
import asyncio, aiohttp, time, json, subprocess, os, threading
from datetime import datetime, timezone

TARGET = os.environ.get("TARGET", "http://34.222.254.229:30081/")
KUBECONFIG = "/home/ubuntu/hwyuan/lab/kubeconfig.yaml"
OUT = os.environ.get("OUT", "/home/ubuntu/.hermes/profiles/mian/cache/scratch/w5-stress")
RAMP_S = int(os.environ.get("RAMP_S", 60))
SUSTAIN_S = int(os.environ.get("SUSTAIN_S", 150))
COOL_S = int(os.environ.get("COOL_S", 30))
VU_MIN = int(os.environ.get("VU_MIN", 10))
VU_MAX = int(os.environ.get("VU_MAX", 100))
PACE = float(os.environ.get("PACE", 0.1))
REQ_TIMEOUT = aiohttp.ClientTimeout(total=10, connect=5)

results, errors = [], []
stop = False
lock = threading.Lock()

def kube(args):
    env = dict(os.environ, KUBECONFIG=KUBECONFIG)
    try:
        r = subprocess.run(["kubectl"] + args, capture_output=True, text=True, timeout=20, env=env)
        return r.stdout.strip()
    except Exception as e:
        return f"ERR {e}"

def sampler():
    log = open(os.path.join(OUT, "monitor.log"), "a")
    t0 = time.time()
    while not stop:
        ts = datetime.now(timezone.utc).strftime("%H:%M:%SZ")
        cur = kube(["get", "hpa", "whoami-hpa-test", "-n", "demo", "-o", "jsonpath={.status.currentReplicas}|{.status.desiredReplicas}|{.status.conditions[?(@.type=='ScalingActive')].reason}"])
        top = kube(["top", "pods", "-n", "demo", "--no-headers"])
        nodes = kube(["top", "nodes", "--no-headers"])
        log.write(f"=== {ts} (+{int(time.time()-t0)}s) HPA cur|desired|reason={cur}\n")
        for line in top.splitlines():
            if line.startswith("whoami-"):
                log.write(f"  {line}\n")
        log.write(f"  nodes: {nodes.replace(chr(10), ' | ')}\n")
        log.flush()
        time.sleep(10)
    log.close()

async def worker(wid, phase_start):
    async with aiohttp.ClientSession(timeout=REQ_TIMEOUT) as sess:
        while not stop:
            t_req = time.time()
            try:
                async with sess.get(TARGET) as r:
                    await r.read()
                    with lock:
                        results.append((t_req, r.status, time.time() - t_req))
            except Exception as e:
                with lock:
                    errors.append((t_req, type(e).__name__, str(e)[:120]))
            await asyncio.sleep(PACE)

async def main():
    global stop
    os.makedirs(OUT, exist_ok=True)
    threading.Thread(target=sampler, daemon=True).start()
    phase_start = time.time()
    print(f"[{datetime.now(timezone.utc).isoformat()}] START target={TARGET}", flush=True)
    tasks = []
    # ramp phase: spawn VUs gradually to hit VU_MAX at ramp_end
    for i in range(VU_MIN):
        tasks.append(asyncio.create_task(worker(i, phase_start)))
    added = VU_MIN
    ramp_end = phase_start + RAMP_S
    interval = RAMP_S / max(1, VU_MAX - VU_MIN)
    next_spawn = phase_start + interval
    while time.time() < ramp_end and not stop:
        await asyncio.sleep(0.5)
        now = time.time()
        if now >= next_spawn and added < VU_MAX:
            tasks.append(asyncio.create_task(worker(added, phase_start)))
            added += 1
            next_spawn += interval
            if added % 10 == 0 or added == VU_MAX:
                print(f"  VU -> {added} @ +{int(now-phase_start)}s", flush=True)
    # sustain
    await asyncio.sleep(SUSTAIN_S)
    print(f"[+{int(time.time()-phase_start)}s] SUSTAIN end, cooling to {VU_MIN} VU", flush=True)
    # cool: cancel the excess tasks
    stop_cool = asyncio.Event()
    for t in tasks[VU_MIN:]:
        t.cancel()
    tasks = tasks[:VU_MIN]
    await asyncio.sleep(COOL_S)
    stop = True
    await asyncio.gather(*tasks, return_exceptions=True)
    end = time.time()
    dur = end - phase_start
    n, ne = len(results), len(errors)
    lat = sorted(r[2] for r in results)
    def pct(p):
        return round(lat[min(len(lat)-1, int(len(lat)*p))]*1000, 1) if lat else None
    sustain_start = phase_start + RAMP_S
    s_n = len([r for r in results if r[0] >= sustain_start])
    s_lat = sorted(r[2] for r in results if r[0] >= sustain_start)
    def spct(p):
        return round(s_lat[min(len(s_lat)-1, int(len(s_lat)*p))]*1000, 1) if s_lat else None
    summary = {
        "target": TARGET, "tool": "python asyncio+aiohttp (k6 replacement)",
        "start_utc": datetime.fromtimestamp(phase_start, timezone.utc).isoformat(),
        "end_utc": datetime.fromtimestamp(end, timezone.utc).isoformat(),
        "duration_s": round(dur, 1),
        "vu_profile": f"ramp {VU_MIN}->{VU_MAX} in {RAMP_S}s, sustain {SUSTAIN_S}s @ {VU_MAX}, cool {COOL_S}s @ {VU_MIN}",
        "total_requests": n, "errors": ne,
        "error_rate_pct": round(100.0*ne/max(1, n+ne), 3),
        "rps_avg": round(n/dur, 1),
        "rps_sustain": round(s_n/SUSTAIN_S, 1),
        "latency_ms_all": {"p50": pct(0.50), "p95": pct(0.95), "p99": pct(0.99), "max": pct(1.0)},
        "latency_ms_sustain": {"p50": spct(0.50), "p95": spct(0.95), "p99": spct(0.99)},
        "status_counts": {},
        "error_samples": errors[:5],
    }
    for r in results:
        summary["status_counts"][str(r[1])] = summary["status_counts"].get(str(r[1]), 0) + 1
    with open(os.path.join(OUT, "result.json"), "w") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)

if __name__ == "__main__":
    asyncio.run(main())
