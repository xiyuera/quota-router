"""Bailian OAuth refresh adapter reusing the existing, tested quota client.

This module performs network I/O only when refresh_credential is explicitly
called. Importing the plugin and all other hooks remain network-free.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

from . import config

_MODULE_NAME = "_quota_router_existing_bailian_quota"


def _load_bailian_module() -> ModuleType:
    path = config.bailian_quota_module()
    spec = importlib.util.spec_from_file_location(_MODULE_NAME, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load the existing Bailian OAuth client")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def refresh_bailian_credential(entry: Any) -> dict[str, Any]:
    """Refresh OAuth, exchange STS and mint/cache a console token.

    The existing client owns file locking and atomic refresh-token rotation.
    Any failed step raises RuntimeError; no synthetic token or success is returned.
    `entry` is intentionally neither logged nor serialized.
    """
    del entry
    module = _load_bailian_module()
    client = module.BailianQuotaClient(config_dir=config.bailian_config_dir())
    session, note = client._refresh_oauth()
    if not session or not session.get("accessToken"):
        raise RuntimeError(f"Bailian OAuth refresh failed: {note or 'no access token returned'}")
    sts, exchange_note = client._exchange_sts(session["accessToken"])
    if not sts:
        raise RuntimeError(f"Bailian STS exchange failed: {exchange_note or 'no STS returned'}")
    console_token, mint_note = client._mint_console_from_sts(sts)
    if not console_token:
        raise RuntimeError(f"Bailian console-token mint failed: {mint_note or 'no token returned'}")
    client._store_console_token(console_token)
    result = {
        "access_token": session["accessToken"],
        "expires_at_ms": int(session["accessTokenExpiresAt"]),
    }
    if session.get("refreshToken"):
        result["refresh_token"] = session["refreshToken"]
    return result
