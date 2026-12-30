"""默认路径解析：优先环境变量，其次 Hermes 网关环境，最后回落到 ~/.hermes。

- QUOTA_ROUTER_HOME / HERMES_HOME 覆盖 home 目录
- QUOTA_ROUTER_STATE_DIR 覆盖 state 目录（默认 <home>/quota-router；若 /opt/share/ops/quota-router 存在且未设环境变量则沿用）
"""
from __future__ import annotations

import os


def hermes_home() -> str:
    for key in ("QUOTA_ROUTER_HOME", "HERMES_HOME"):
        v = os.environ.get(key)
        if v:
            return os.path.expanduser(v)
    return "/opt/data" if os.path.isdir("/opt/data") else os.path.expanduser("~/.hermes")


def state_dir() -> str:
    v = os.environ.get("QUOTA_ROUTER_STATE_DIR")
    if v:
        return os.path.expanduser(v)
    legacy = "/opt/share/ops/quota-router"
    if os.path.isdir(legacy):
        return legacy
    return os.path.join(hermes_home(), "quota-router")
