"""End-to-end test: python scripts/smoke_test.py   (run before every merge to main)."""
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
G = "http://127.0.0.1:8000"
env = {**os.environ, "STEP_DELAY": "0", "PYTHONPATH": str(ROOT)}
p = subprocess.Popen([sys.executable, "run_all.py"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL)
try:
    for _ in range(40):
        try:
            if all(httpx.get(G + "/api/status", timeout=2).json().values()):
                break
        except Exception:
            pass
        time.sleep(0.5)
    else:
        sys.exit("FAIL: services did not come up")
    httpx.post(G + "/api/run")
    result = None
    for _ in range(60):
        ev = httpx.get(G + "/api/events").json()["events"]
        result = next((e for e in ev if e["kind"] in ("result", "error")), None)
        if result:
            break
        time.sleep(0.3)
    assert result, "no result event"
    assert result["kind"] == "result" and result["data"]["status"] == "success", result
    audit = httpx.get(G + "/api/audit").json()
    assert audit["leaked"] is False, "SECRET LEAKED"
    print("PASS:", result["text"], "| tracking", result["data"]["tracking_id"], "| leak-check ok")
finally:
    p.terminate()
