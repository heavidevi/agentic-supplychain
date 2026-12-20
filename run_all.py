"""Start everything: python run_all.py   (Ctrl+C stops all). Owner: Dev4."""
import os
import signal
import subprocess
import sys
import time

import httpx

from shared.config import HOST, PORTS

APPS = {
    "interloop_mcp": "mcp_servers.interloop.main:app",
    "nishat_mcp": "mcp_servers.nishat.main:app",
    "supplier": "services.supplier.main:app",
    "logistics": "services.logistics.main:app",
    "market": "services.market.main:app",
    "human_seller": "services.real.human_seller:app",
    "buyer": "services.buyer.main:app",
    "gateway": "services.gateway.main:app",
}


def main():
    procs = []
    env = {**os.environ, "PYTHONPATH": os.path.dirname(os.path.abspath(__file__))}
    for name, target in APPS.items():
        p = subprocess.Popen([sys.executable, "-m", "uvicorn", target, "--host", HOST, "--port", str(PORTS[name]),
                              "--log-level", "warning"], env=env)
        procs.append(p)
        print(f"  started {name:14s} -> http://{HOST}:{PORTS[name]}")

    def stop(*_):
        for p in procs:
            p.terminate()
        sys.exit(0)

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    for _ in range(40):
        try:
            if httpx.get(f"http://{HOST}:{PORTS['gateway']}/api/status", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.5)
    print(f"\n  Dashboard: http://{HOST}:{PORTS['gateway']}   (press Run Scenario)\n")
    for p in procs:
        p.wait()


if __name__ == "__main__":
    main()
