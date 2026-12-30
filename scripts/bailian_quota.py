#!/usr/bin/env python3
"""百炼 Token Plan 剩余额度查询（纯 Python 标准库 + HTTP，不依赖 bl CLI）。

主链路（按优先级）：
  1. 会话文件 session.consoleTokens 里已有的 console token → 控制台 RPC 查额度（1 次 HTTP）。
  2. 缓存的 session.sts（未过期）→ ACS3-HMAC-SHA256 签名调用 GenerateCLIAccessToken
     铸新 console token（并回写会话缓存）→ 控制台 RPC。
  3. OAuth refresh_token → POST https://oauth.aliyun.com/v1/token 刷新 access_token，
     轮转后的新 refresh_token 原子回写会话文件（保留原 uid/gid/0600）→ 用新 access_token
     POST https://oauth.aliyun.com/v1/exchange 换 STS → GenerateCLIAccessToken → 控制台 RPC。
  4. （可选兜底）allow_bl_fallback=True 时才调用 bl usage token-plan（复制私有临时目录避开属主校验）。

返回：{"used_month_ratio", "reset_time", "ok", "note", ...附加诊断字段}
运行位置：需在能访问 BAILIAN_CONFIG_DIR（默认 /opt/data/credentials/bailian）的容器/主机上运行，
例如：kubectl -n hermes exec deploy/hermes-gateway -- python3 /opt/share/ops/quota-router/bailian_quota.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import hmac
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

def _default_home() -> str:
    for key in ("QUOTA_ROUTER_HOME", "HERMES_HOME"):
        v = os.environ.get(key)
        if v:
            return os.path.expanduser(v)
    return "/opt/data" if os.path.isdir("/opt/data") else os.path.expanduser("~/.hermes")


DEFAULT_CONFIG_DIR = os.environ.get("QUOTA_ROUTER_BAILIAN_CONFIG_DIR") or os.path.join(
    _default_home(), "credentials", "bailian")
CLIENT_ID_DEFAULT = "4001958595402383681"
OAUTH_BASE_DEFAULT = "https://oauth.aliyun.com"
CONSOLE_HOST_DEFAULT = "bailian-cs.console.aliyun.com"
CONSOLE_GATEWAY_DEFAULT = "https://bailian-cs.console.aliyun.com"
MODELSTUDIO_HOST_DEFAULT = "modelstudio.cn-beijing.aliyuncs.com"
REGION_DEFAULT = "cn-beijing"
CONSOLE_SITE_DEFAULT = "domestic"

USAGE_API = "zeldaHttp.apikeyMgr./tokenplan/personal/api/v2/usage"
CONSOLE_SITE_RPC = "BAILIAN_ALIYUN"
CORNERSTONE = {
    "protocol": "V2",
    "console": "ONE_CONSOLE",
    "productCode": "p_efm",
    "switchUserType": 3,
    "consoleSite": CONSOLE_SITE_RPC,
}
CST = dt.timezone(dt.timedelta(hours=8))


def _http(method: str, url: str, headers: dict, body: bytes | None, timeout: int = 15):
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def _load_json(p: pathlib.Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _atomic_write_json(p: pathlib.Path, doc) -> None:
    """原子写 JSON，保留原文件属主与 0600 权限（避免 root 写回后 uid 10000 的 bl 读不了）。"""
    st = p.stat()
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    try:
        fd = os.open(str(tmp), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(str(tmp), 0o600)
        try:
            os.chown(str(tmp), st.st_uid, st.st_gid)
        except PermissionError:
            pass
        os.replace(str(tmp), str(p))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _ms_iso(ms) -> str | None:
    if ms is None:
        return None
    try:
        return dt.datetime.fromtimestamp(int(ms) / 1000, CST).isoformat(timespec="seconds")
    except Exception:
        return None


def _console_key(region: str, site: str, gateway: str) -> str:
    return json.dumps([region, site, None, gateway], separators=(",", ":"))


class BailianQuotaClient:
    def __init__(self, config_dir: str = DEFAULT_CONFIG_DIR, timeout: int = 15):
        self.config_dir = pathlib.Path(config_dir)
        self.timeout = timeout
        self.cfg = _load_json(self.config_dir / "config.json")
        active = self.cfg.get("active_config", "token-plan")
        self.profile_cfg = self.cfg.get(active, self.cfg.get("token-plan", {}))
        ao = self.profile_cfg.get("aliyun_oauth", {})
        self.client_id = ao.get("client_id", CLIENT_ID_DEFAULT)
        self.oauth_base = ao.get("oauth_base_url", OAUTH_BASE_DEFAULT).rstrip("/")
        self.region = self.profile_cfg.get("console_region", ao.get("console_region", REGION_DEFAULT))
        self.site = self.profile_cfg.get("console_site", CONSOLE_SITE_DEFAULT)
        self.gateway = ao.get("console_gateway", CONSOLE_GATEWAY_DEFAULT).rstrip("/")
        self.console_host = urllib.parse.urlparse(self.gateway).netloc or CONSOLE_HOST_DEFAULT
        self.modelstudio_host = ao.get("modelstudio_host", MODELSTUDIO_HOST_DEFAULT)
        self.session_ref = ao.get("session_ref")
        self._dir_fd = None

    # ---- session file helpers ----
    def _session_path(self) -> pathlib.Path:
        odir = self.config_dir / "oauth"
        if self.session_ref:
            cand = odir / f"{self.session_ref}.json"
            if cand.exists():
                return cand
        files = sorted(odir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            raise FileNotFoundError(f"未找到 OAuth 会话文件: {odir}")
        return files[0]

    def _lock_dir(self):
        if self._dir_fd is None:
            self._dir_fd = os.open(str(self._session_path().parent), os.O_RDONLY)
            fcntl.flock(self._dir_fd, fcntl.LOCK_EX)

    def _unlock_dir(self):
        if self._dir_fd is not None:
            fcntl.flock(self._dir_fd, fcntl.LOCK_UN)
            os.close(self._dir_fd)
            self._dir_fd = None

    def _read_session(self):
        return _load_json(self._session_path())

    def _save_session(self, doc: dict) -> None:
        _atomic_write_json(self._session_path(), doc)

    # ---- step 1: cached console token + console RPC ----
    def _rpc_usage(self, console_token: str):
        params = json.dumps(
            {"Api": USAGE_API, "V": "1.0", "Data": {**{}, "cornerstoneParam": CORNERSTONE}},
            separators=(",", ":"),
        )
        body = urllib.parse.urlencode({"params": params, "region": self.region}).encode()
        url = (
            f"{self.gateway}/cli/api.json?action=BroadScopeAspnGateway"
            f"&product=sfm_bailian&api={urllib.parse.quote(USAGE_API, safe='')}"
        )
        status, text = _http("POST", url, {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": "Bearer " + console_token,
        }, body, timeout=self.timeout)
        try:
            obj = json.loads(text)
        except ValueError:
            return status, None, f"非 JSON 响应(HTTP {status}, {len(text)}B)"
        # 结构: data.DataV2.data.{data, success, code}; 同时兼容扁平 data.data
        outer_d = obj.get("data") or {}
        datav2 = outer_d.get("DataV2") or {}
        inner = datav2.get("data") or outer_d
        if inner.get("success") is False and "data" not in inner and "per1MonthPercentage" not in inner:
            code = str(inner.get("code") or inner.get("errorCode") or outer_d.get("errorCode") or "")
            msg = str(inner.get("msg") or outer_d.get("errorMsg") or "")[:120]
            return status, None, f"console RPC 失败 code={code} msg={msg} HTTP={status}"
        payload = inner.get("data") if isinstance(inner.get("data"), dict) else inner
        if isinstance(payload, dict) and "per1MonthPercentage" in payload:
            return status, payload, ""
        code = str(inner.get("code") or outer_d.get("errorCode") or obj.get("code") or "")
        msg = str(inner.get("msg") or inner.get("errorMsg") or outer_d.get("errorMsg") or "")[:120]
        return status, None, f"响应缺 per1MonthPercentage (code={code} msg={msg} HTTP={status})"

    def _cached_console_tokens(self, doc: dict) -> list[str]:
        s = doc.get("session", {})
        cts = s.get("consoleTokens") or {}
        prefer = _console_key(self.region, self.site, self.gateway)
        out = []
        if isinstance(cts.get(prefer), dict) and cts[prefer].get("token"):
            out.append(cts[prefer]["token"])
        for k, v in cts.items():
            if k != prefer and isinstance(v, dict) and v.get("token"):
                out.append(v["token"])
        return out

    def _store_console_token(self, token: str, expires_ms: int | None = None) -> None:
        try:
            doc = self._read_session()
            s = doc.setdefault("session", {})
            cts = s.setdefault("consoleTokens", {})
            ent = {"token": token}
            if expires_ms:
                ent["expiresAt"] = expires_ms
            cts[_console_key(self.region, self.site, self.gateway)] = ent
            self._save_session(doc)
        except Exception:
            pass  # 回写缓存失败不影响本次查询结果

    # ---- step 2/3: mint console token from STS via ACS3 ----
    def _mint_console_from_sts(self, sts: dict) -> tuple[str | None, str]:
        body = b""
        host = self.modelstudio_host
        path = "/modelstudio/cli/generateAccessToken"
        now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        headers = {
            "host": host,
            "content-type": "application/x-www-form-urlencoded",
            "x-acs-action": "GenerateCLIAccessToken",
            "x-acs-version": "2026-02-10",
            "x-acs-date": now,
            "x-acs-signature-nonce": str(uuid.uuid4()),
            "x-acs-content-sha256": hashlib.sha256(body).hexdigest(),
            "x-acs-security-token": sts["securityToken"],
        }
        signed_names = ";".join(sorted(headers))
        canon_headers = "".join(f"{k}:{headers[k]}\n" for k in sorted(headers))
        canon_req = (
            f"POST\n{path}\n\n{canon_headers}\n{signed_names}\n"
            + hashlib.sha256(body).hexdigest()
        )
        string_to_sign = "ACS3-HMAC-SHA256\n" + hashlib.sha256(canon_req.encode()).hexdigest()
        sig = hmac.new(sts["accessKeySecret"].encode(), string_to_sign.encode(), hashlib.sha256).hexdigest()
        auth = (f"ACS3-HMAC-SHA256 Credential={sts['accessKeyId']},"
                f"SignedHeaders={signed_names},Signature={sig}")
        send_headers = {k: v for k, v in headers.items() if k != "host"}
        send_headers["Authorization"] = auth
        status, text = _http("POST", f"https://{host}{path}", send_headers, body, timeout=self.timeout)
        try:
            obj = json.loads(text)
        except ValueError:
            return None, f"GenerateCLIAccessToken 非 JSON HTTP {status}"
        tok = obj.get("cliAccessToken") or (obj.get("data") or {}).get("cliAccessToken")
        if status == 200 and isinstance(tok, str) and tok:
            return tok, ""
        msg = obj.get("Message") or obj.get("message") or obj.get("Code") or text[:120]
        return None, f"GenerateCLIAccessToken HTTP {status}: {msg}"

    def _sts_valid(self, sts: dict | None) -> bool:
        return bool(
            isinstance(sts, dict)
            and sts.get("accessKeyId") and sts.get("accessKeySecret") and sts.get("securityToken")
            and float(sts.get("expiresAt") or 0) > time.time() * 1000 + 30_000
        )

    # ---- step 3: OAuth refresh + exchange ----
    def _refresh_oauth(self) -> tuple[dict | None, str]:
        """刷新 OAuth token；成功即把新 refresh_token 原子回写。返回 (session, note)。"""
        self._lock_dir()
        try:
            doc = self._read_session()  # 锁内重读，尽量降低并发覆写窗口
            s = doc.get("session", {})
            rt = s.get("refreshToken")
            if not rt:
                return None, "会话缺少 refreshToken"
            body = urllib.parse.urlencode({
                "grant_type": "refresh_token",
                "client_id": self.client_id,
                "refresh_token": rt,
            }).encode()
            status, text = _http("POST", f"{self.oauth_base}/v1/token", {
                "Content-Type": "application/x-www-form-urlencoded",
            }, body, timeout=self.timeout)
            try:
                obj = json.loads(text)
            except ValueError:
                return None, f"OAuth 刷新返回非 JSON HTTP {status}"
            if status != 200 or not obj.get("access_token"):
                err = obj.get("error", "")
                desc = obj.get("error_description", "")[:120]
                return None, f"OAuth 刷新失败 HTTP {status} error={err} desc={desc}"
            now_ms = int(time.time() * 1000)
            s["accessToken"] = obj["access_token"]
            if obj.get("refresh_token"):
                s["refreshToken"] = obj["refresh_token"]  # 回写轮转后的新 refresh_token
            s["accessTokenExpiresAt"] = now_ms + int(float(obj.get("expires_in", 3600))) * 1000
            self._save_session(doc)
            return s, "OAuth 刷新成功并已回写新 refresh_token"
        finally:
            self._unlock_dir()

    def _exchange_sts(self, access_token: str) -> tuple[dict | None, str]:
        status, text = _http("POST", f"{self.oauth_base}/v1/exchange", {
            "Authorization": "Bearer " + access_token,
            "Content-Type": "application/json",
        }, None, timeout=self.timeout)
        try:
            obj = json.loads(text)
        except ValueError:
            return None, f"/v1/exchange 非 JSON HTTP {status}"
        ak = obj.get("accessKeyId") or obj.get("AccessKeyId")
        sk = obj.get("accessKeySecret") or obj.get("AccessKeySecret")
        st = obj.get("securityToken") or obj.get("SecurityToken")
        exp_raw = obj.get("expiration") or obj.get("Expiration")
        exp_ms = 0
        if isinstance(exp_raw, (int, float)):
            exp_ms = int(exp_raw if exp_raw > 1e11 else exp_raw * 1000)
        elif isinstance(exp_raw, str):
            try:
                exp_ms = int(dt.datetime.fromisoformat(exp_raw.replace("Z", "+00:00")).timestamp() * 1000)
            except ValueError:
                pass
        if status == 200 and ak and sk and st:
            sts = {"accessKeyId": ak, "accessKeySecret": sk, "securityToken": st,
                   "expiresAt": exp_ms or (int(time.time() * 1000) + 3500_000)}
            # 同步缓存 STS 到会话（便于下次直接走缓存 STS 路径）
            try:
                doc = self._read_session()
                doc["session"]["sts"] = sts
                self._save_session(doc)
            except Exception:
                pass
            return sts, ""
        desc = str(obj.get("error_description") or obj.get("error") or "")[:120]
        return None, f"/v1/exchange 失败 HTTP {status} {desc}"

    # ---- optional last-resort bl fallback ----
    def _bl_fallback(self):
        tmpdir = pathlib.Path(tempfile.mkdtemp(prefix="bl-quota-"))
        try:
            if (self.config_dir / "oauth").exists():
                shutil.copytree(self.config_dir / "oauth", tmpdir / "oauth")
            shutil.copy2(self.config_dir / "config.json", tmpdir / "config.json")
            os.chmod(tmpdir, 0o700)
            for p in tmpdir.rglob("*"):
                if p.is_file():
                    os.chmod(p, 0o600)
            env = dict(os.environ, BAILIAN_CONFIG_DIR=str(tmpdir),
                       PATH=os.path.join(_default_home(), ".local", "bin") + ":" + os.environ.get("PATH", ""))
            p = subprocess.run(["bl", "usage", "token-plan", "--output", "json"],
                               capture_output=True, text=True, timeout=45, env=env)
            obj = json.loads(p.stdout) if p.stdout.strip().startswith("{") else None
            if obj and "per1MonthPercentage" in obj:
                return obj, 200
        except Exception:
            pass
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        return None, None

    # ---- public entry ----
    def query(self, allow_bl_fallback: bool = False) -> dict:
        notes = []
        try:
            doc = self._read_session()
        except Exception as e:
            return {"ok": False, "used_month_ratio": None, "reset_time": None,
                    "note": f"读取会话失败: {e}"}

        def success(payload: dict, http_status: int, source: str):
            ratio = float(payload["per1MonthPercentage"])
            return {
                "ok": True,
                "used_month_ratio": ratio,
                "reset_time": _ms_iso(payload.get("per1MonthResetTime")),
                "note": f"成功 via {source} (HTTP {http_status})",
                "http_status": http_status,
                "source": source,
                "reset_time_ms": payload.get("per1MonthResetTime"),
                "used_credits": payload.get("per1MonthUsedCredits"),
                "total_credits": payload.get("per1MonthTotalCredits"),
            }

        # 1. 已有 console token 直接用
        for tok in self._cached_console_tokens(doc):
            try:
                st, payload, err = self._rpc_usage(tok)
            except Exception as e:
                notes.append(f"缓存 console token 请求异常: {str(e)[:80]}")
                continue
            if payload is not None:
                return success(payload, st, "cached_console_token")
            notes.append(f"缓存 console token 失效: {err}")

        # 2. 缓存 STS（未过期）铸 console token
        s = doc.get("session", {})
        if self._sts_valid(s.get("sts")):
            try:
                tok, merr = self._mint_console_from_sts(s["sts"])
            except Exception as e:
                tok, merr = None, f"铸 token 异常: {str(e)[:80]}"
            if tok:
                self._store_console_token(tok)
                try:
                    st, payload, rerr = self._rpc_usage(tok)
                    if payload is not None:
                        return success(payload, st, "sts_minted_console_token")
                    notes.append(f"新铸 console token 查询失败: {rerr}")
                except Exception as e:
                    notes.append(f"新铸 token RPC 异常: {str(e)[:80]}")
            else:
                notes.append(f"缓存 STS 铸 token 失败: {merr}")

        # 3. OAuth access_token（过期则先刷新并回写 refresh_token）→ exchange STS → 铸 console token
        s = doc.get("session", {})
        now_ms = int(time.time() * 1000)
        access_token = s.get("accessToken")
        if not access_token or float(s.get("accessTokenExpiresAt") or 0) <= now_ms + 60_000:
            new_s, rnote = self._refresh_oauth()
            notes.append(rnote)
            if new_s:
                s = new_s
                access_token = s.get("accessToken")
        if access_token:
            try:
                sts, enote = self._exchange_sts(access_token)
                if sts:
                    tok, merr = self._mint_console_from_sts(sts)
                    if tok:
                        self._store_console_token(tok)
                        st, payload, rerr = self._rpc_usage(tok)
                        if payload is not None:
                            return success(payload, st, "oauth_exchange_sts_console_token")
                        notes.append(f"exchange 后 RPC 失败: {rerr}")
                    else:
                        notes.append(merr)
                else:
                    notes.append(enote)
            except Exception as e:
                notes.append(f"exchange 链路异常: {str(e)[:80]}")

        # 4. 可选 bl 兜底
        if allow_bl_fallback:
            payload, st = self._bl_fallback()
            if payload is not None:
                return success(payload, st or 200, "bl_cli_fallback")
            notes.append("bl CLI 兜底也失败")

        return {"ok": False, "used_month_ratio": None, "reset_time": None,
                "note": "；".join(notes)[:400] or "所有 HTTP 路径失败"}


def get_quota(config_dir: str = DEFAULT_CONFIG_DIR, allow_bl_fallback: bool = False, timeout: int = 15) -> dict:
    return BailianQuotaClient(config_dir=config_dir, timeout=timeout).query(allow_bl_fallback=allow_bl_fallback)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="百炼 Token Plan 额度查询（纯 HTTP）")
    ap.add_argument("--config-dir", default=DEFAULT_CONFIG_DIR)
    ap.add_argument("--allow-bl-fallback", action="store_true")
    ap.add_argument("--timeout", type=int, default=15)
    args = ap.parse_args()
    print(json.dumps(get_quota(args.config_dir, args.allow_bl_fallback, args.timeout), ensure_ascii=False, indent=2))
