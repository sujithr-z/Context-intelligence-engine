"""
run_all.py
Launches all four HCIE MCP servers as subprocesses, each on its own port,
and stops them together on Ctrl+C.

    patient_context_server.py   -> http://127.0.0.1:8001/mcp
    hospital_server.py          -> http://127.0.0.1:8002/mcp
    emergency_contact_server.py -> http://127.0.0.1:8003/mcp
    maps_server.py               -> http://127.0.0.1:8004/mcp

Usage:
    python3 run_all.py
"""

import signal
import subprocess
import sys
import time
from pathlib import Path

SERVERS_DIR = Path(__file__).parent / "servers"

SERVERS = [
    "patient_context_server.py",
    "hospital_server.py",
    "emergency_contact_server.py",
    "maps_server.py",
]


def main():
    procs = []
    try:
        for script in SERVERS:
            path = SERVERS_DIR / script
            print(f"Starting {script} ...")
            procs.append(subprocess.Popen([sys.executable, str(path)]))
            time.sleep(0.5)  # stagger startup so log lines don't interleave badly

        print("\nAll servers started. Press Ctrl+C to stop.\n")
        while True:
            time.sleep(1)
            for p, script in zip(procs, SERVERS):
                if p.poll() is not None:
                    print(f"WARNING: {script} exited with code {p.returncode}")
    except KeyboardInterrupt:
        print("\nStopping all servers...")
    finally:
        for p in procs:
            if p.poll() is None:
                p.send_signal(signal.SIGINT)
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
