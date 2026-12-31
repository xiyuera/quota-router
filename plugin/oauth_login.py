#!/usr/bin/env python3
"""百炼 Console OAuth 授权码（PKCE S256）登录流 —— 供成本中心插件 API 调用。

原则：
- 只在用户浏览器完成阿里云官方授权并提供回调 URL 后换票，绝不后台自动跑登录。
- token 响应必须含非空 access_token 与 refresh_token，否则拒绝写入，绝不把 refreshToken 写成空串。
- 原子回写复用 bailian_quota 的 flock 与 _atomic_write_json（0600 + 原属主 uid/gid），并清掉过期 STS 缓存强制重铸。
"""
from __future__ import annotations
try:
    from qr_paths import hermes_home, state_dir
except Exception:  # 插件加载时目录可能不在 sys.path 上
    import importlib.util as _ilu
    import os as _os
    _d = _os.path.dirname(_os.path.abspath(__file__))
    _cands = [_os.path.join(_d, 'qr_paths.py'), _os.path.join(_os.path.dirname(_d), 'qr_paths.py'),
              _os.path.join(_os.path.dirname(_os.path.dirname(_d)), 'qr_paths.py')]
    _qp = next((p for p in _cands if _os.path.isfile(p)), _cands[0])
    _spec = _ilu.spec_from_file_location('_qr_paths', _qp)
    _m = _ilu.module_from_spec(_spec); _spec.loader.exec_module(_m)
    hermes_home, state_dir = _m.hermes_home, _m.state_dir

import base64
import hashlib
import json
import os
import pathlib
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_CONFIG_DIR = os.environ.get("QUOTA_ROUTER_BAILIAN_CONFIG_DIR") or os.path.join(hermes_home(), "credentials", "bailian")
DEFAULT_REDIRECT_URI = "http://127.0.0.1:12345/oauth/callback"
DEFAULT_SCOPE = "openid /internal/bailian/cli"
DEFAULT_AUTH_URL = "https://signin.aliyun.com/oauth2/v1/auth"
DEFAULT_OAUTH_BASE = "https://oauth.aliyun.com"
DEFAULT_CLIENT_ID = "4001958595402383681"
PENDING_PATH = pathlib.Path(os.environ.get("QR_OAUTH_PENDING_PATH", "/tmp/quota-router-oauth-pending.json"))
PENDING_TTL = 600  # 10 分钟有效


class OAuthFlowError(Exception):
    pass


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _read_pending(path: pathlib.Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_pending(path: pathlib.Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    fd = os.open(str(tmp), os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(str(tmp), 0o600)
    os.replace(str(tmp), str(path))


def _load_module_helper():
    import sys
    from pathlib import Path
    for cand in (state_dir(), str(Path(__file__).resolve().parent.parent / "scripts")):
        if cand and cand not in sys.path:
            sys.path.insert(0, cand)
    import bailian_quota  # noqa: E402
    return bailian_quota


def start_authorization(config_dir: str = DEFAULT_CONFIG_DIR, pending_path: pathlib.Path | None = None) -> dict:
    bq = _load_module_helper()
    client = bq.BailianQuotaClient(config_dir)
    profile_cfg = client.profile_cfg or {}
    ao = profile_cfg.get("aliyun_oauth") or {}
    auth_endpoint = ao.get("authorization_url") or DEFAULT_AUTH_URL
    oauth_base = (ao.get("oauth_base_url") or client.oauth_base or DEFAULT_OAUTH_BASE).rstrip("/")

    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    state = secrets.token_urlsafe(32)
    redirect_uri = DEFAULT_REDIRECT_URI
    query = {
        "response_type": "code",
        "client_id": client.client_id,
        "scope": DEFAULT_SCOPE,
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    url = auth_endpoint + ("&" if "?" in auth_endpoint else "?") + urllib.parse.urlencode(query)
    path = pending_path or PENDING_PATH
    pend = _read_pending(path)
    now = time.time()
    # 清理过期项，保留有效项（支持用户多次点「打开授权页」）
    pend = {k: v for k, v in pend.items() if isinstance(v, dict) and now - v.get("created", 0) < PENDING_TTL}
    pend[state] = {"verifier": verifier, "created": now, "redirect_uri": redirect_uri, "oauth_base": oauth_base, "config_dir": str(config_dir)}
    _write_pending(path, pend)
    return {"ok": True, "authorization_url": url, "state": state, "expires_in": PENDING_TTL}


def extract_code_and_state(callback_text: str) -> tuple[str, str | None]:
    s = (callback_text or "").strip()
    if not s:
        raise OAuthFlowError("回调链接不能为空")
    if "://" in s:
        parsed = urllib.parse.urlparse(s)
        qs = urllib.parse.parse_qs(parsed.query)
        code = (qs.get("code") or [""])[0].strip()
        state = (qs.get("state") or [""])[0].strip() or None
        if not code:
            raise OAuthFlowError("链接里没找到 code 参数，请确认复制的是浏览器跳转后的完整地址栏网址")
        return code, state
    # 兼容只粘贴 code=xxx&state=yyy 串或纯 code
    if "=" in s and "code=" in s:
        qs = urllib.parse.parse_qs(s)
        code = (qs.get("code") or [""])[0].strip()
        state = (qs.get("state") or [""])[0].strip() or None
        if code:
            return code, state
    if any(c in s for c in " \n\r"):
        raise OAuthFlowError("无法识别这段内容，请粘贴完整回调网址")
    return s, None


def default_token_post(url: str, body: bytes, timeout: float = 25.0) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            raise OAuthFlowError(f"换票接口返回非 JSON（HTTP {e.code}）")


def complete_authorization(callback_text: str, config_dir: str | None = None,
                           pending_path: pathlib.Path | None = None, token_post=None) -> dict:
    code, state = extract_code_and_state(callback_text)
    path = pending_path or PENDING_PATH
    pend = _read_pending(path)
    now = time.time()
    if state:
        item = pend.get(state)
        if not item or now - item.get("created", 0) > PENDING_TTL:
            raise OAuthFlowError("授权会话已过期或不匹配，请重新点击「重新授权」获取新链接")
        cfg_dir = config_dir or item.get("config_dir") or DEFAULT_CONFIG_DIR
        oauth_base = (item.get("oauth_base") or DEFAULT_OAUTH_BASE).rstrip("/")
        verifier = item["verifier"]
        redirect_uri = item["redirect_uri"]
        # 先消费 state 防重放
        pend.pop(state, None)
        _write_pending(path, pend)
    else:
        # 用户只粘了纯 code：匹配最近一条未过期请求
        cands = [(k, v) for k, v in pend.items() if isinstance(v, dict) and now - v.get("created", 0) < PENDING_TTL]
        if not cands:
            raise OAuthFlowError("没有可对应的授权会话，请先点击「重新授权」打开授权页")
        cands.sort(key=lambda kv: kv[1].get("created", 0), reverse=True)
        st_key, item = cands[0]
        cfg_dir = config_dir or item.get("config_dir") or DEFAULT_CONFIG_DIR
        oauth_base = (item.get("oauth_base") or DEFAULT_OAUTH_BASE).rstrip("/")
        verifier = item["verifier"]
        redirect_uri = item["redirect_uri"]
        pend.pop(st_key, None)
        _write_pending(path, pend)

    bq = _load_module_helper()
    client = bq.BailianQuotaClient(cfg_dir)
    body = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "client_id": client.client_id,
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": verifier,
    }).encode("utf-8")
    post = token_post or default_token_post
    status, obj = post(f"{oauth_base}/v1/token", body, 25.0)
    if status != 200 or not obj.get("access_token"):
        err = obj.get("error", "")
        desc = obj.get("error_description", "")
        raise OAuthFlowError(f"授权码换票失败（HTTP {status}{' ' + err if err else ''}{'：' + desc if desc else ''}），请重试")

    rt = obj.get("refresh_token") or ""
    if not rt:
        # 关键防线：绝不把空 refreshToken 写进生产 session 文件！
        raise OAuthFlowError("授权服务器本次未返回 refresh_token，未写入配置以保护现有会话。请重试（或确认浏览器授权账号一致）")

    # flock 内原子更新 session 文件
    client._lock_dir()
    try:
        doc = client._read_session()
        s = dict(doc.get("session") or {})
        s["accessToken"] = obj["access_token"]
        s["refreshToken"] = rt
        s["accessTokenExpiresAt"] = int(time.time() * 1000) + int(float(obj.get("expires_in", 3600))) * 1000
        s["refreshPending"] = False
        # 清掉基于旧 token 铸造的 STS / console token，强制下次查询铸新 token
        s.pop("sts", None)
        s.pop("consoleTokens", None)
        doc["session"] = s
        client._save_session(doc)
    finally:
        client._unlock_dir()

    # 写回后立即用新 token 真实查一次额度自检（若 STS 缓存配置在 config.json，client 每次实例化读新值）
    check = bq.get_quota(config_dir=str(cfg_dir), allow_bl_fallback=False)
    return {
        "ok": True,
        "quota_check": check,
        "expires_at_ms": doc["session"]["accessTokenExpiresAt"],
    }
