"""Unload a model in omlx and wait until it is gone. Usage: unload.py MODEL. Unloading is only queued by omlx; whoever asks too early gets a 409 (2026-12-31: 26 failed answers)."""
import sys
import time

from om import api

api(f"/v1/models/{sys.argv[1]}/unload", {})
for _ in range(60):
    if sys.argv[1] not in [m["id"] for m in api("/v1/models/status")["models"] if m.get("loaded")]:
        sys.exit(print("unloaded", sys.argv[1]))
    time.sleep(0.5)
sys.exit(f"{sys.argv[1]} is still loaded after 30 s")
