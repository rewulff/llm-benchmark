"""Inference engines the runners can talk to, and how to reach them.

omlx    - production server, 127.0.0.1:1235, has an admin API (/admin/api/*).
splash  - Inco AI Splash, test install for the Splash vs omlx A/B (plans/splash-vs-omlx-ab.md),
          127.0.0.1:8010, OpenAI-compatible /v1 only, no admin API.

The API key is read from the environment variable first, then from the key file. It is never
returned in a form meant for logs: callers put it only into the Authorization header.
"""
import os
from pathlib import Path

ENGINES = {
    "omlx": {"base_url": "http://127.0.0.1:1235", "key_env": "OMLX_API_KEY",
             "key_file": "~/.config/omlx/api-key", "admin_api": True},
    "splash": {"base_url": "http://127.0.0.1:8010", "key_env": "SPLASH_API_KEY",
               "key_file": "~/.config/splash-api-key", "admin_api": False},
}


def endpoint(engine, base_url=None):
    """Public description of an engine endpoint (no secret): name, base_url, admin_api."""
    if engine not in ENGINES:
        raise ValueError(f"unknown engine {engine!r}; known: {sorted(ENGINES)}")
    e = ENGINES[engine]
    return {"engine": engine, "base_url": (base_url or e["base_url"]).rstrip("/"),
            "admin_api": e["admin_api"]}


def api_key(engine):
    """Key for engine: env var, else key file. Raises if neither exists."""
    e = ENGINES[engine]
    key = os.environ.get(e["key_env"])
    if key:
        return key
    path = Path(e["key_file"]).expanduser()
    if not path.is_file():
        raise RuntimeError(f"no API key for {engine}: set {e['key_env']} or create {e['key_file']}")
    return path.read_text().strip()
