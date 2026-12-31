"""换家（fallback）触发事件账本：追加写 JSONL，绝不反噬分类路径。

为什么在这里记：Hermes 核心 `agent/fallback_notice.py` 的 `record_fallback_trigger()`
只把 `(reason, text)` 放进 `agent._fallback_trigger` 内存属性，被 `fallback_trigger_text()`
读取后立刻置 None（用完即清），从不落盘。进程重启或内存属性被消费后，换家原因不可追溯。
因此持久化账本只能由我们自己的 provider `classify_api_error` 钩子在分类那一刻写入。

安全与自我保护：
- 所有公开函数内部 try/except，写失败只打 debug 日志并返回 False，绝不抛出。
- 只用 O_APPEND 单次 write 写一整行（行字节数远小于 PIPE_BUF，避免并发交错）。
- 文件超过 MAX_BYTES（默认 5MiB）时轮转为 `<原名>.1`（只保留一代旧文件）。
- note 只存人话摘要，不存原始响应体；统一过 sanitize_note 脱敏并截断到 ≤200 字。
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

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

log = logging.getLogger("quota_router.switch_events")

CST = timezone(timedelta(hours=8))
DEFAULT_EVENTS_PATH = Path(os.path.join(state_dir(), "state", "switch-events.jsonl"))
ENV_EVENTS_PATH = "QUOTA_ROUTER_SWITCH_EVENTS_PATH"
MAX_BYTES = 5 * 1024 * 1024  # 5MB 自我保护阈值（测试可 monkeypatch 调小）
NOTE_MAX_CHARS = 200
# 与额度/限流/欠费相关的 FailoverReason 值（与核心 FailoverReason 枚举的 value 对齐）
QUOTA_RELATED_REASONS = frozenset({"rate_limit", "upstream_rate_limit", "billing"})

_RE_BEARER = re.compile(r"(?i)\bbearer\s+[^\s,;\"']+")
_RE_SK_KEY = re.compile(r"(?i)(?<![a-z0-9])sk-[a-z0-9_-]{2,}")
_RE_KV_KEY = re.compile(r"(?i)\b(api[_-]?key|token|access[_-]?token|refresh[_-]?token)\s*[=:]\s*[^\s,;\"']+")
_RE_LONG_TOKEN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9_-]{32,}(?![A-Za-z0-9])")


def events_path() -> Path:
    return Path(os.environ.get(ENV_EVENTS_PATH, str(DEFAULT_EVENTS_PATH)))


def is_quota_related(reason: Any) -> bool:
    value = getattr(reason, "value", reason)
    return isinstance(value, str) and value in QUOTA_RELATED_REASONS


def sanitize_note(text: Any, limit: int = NOTE_MAX_CHARS) -> str:
    """脱敏 + 单行化 + 截断到 ≤limit 字。先尝试核心脱敏器，再叠加本模块正则兜底（离线环境无核心模块时仍生效）。"""
    raw = str(text or "")
    try:
        from agent.redact import redact_sensitive_text  # type: ignore
        raw = redact_sensitive_text(raw, force=True)
    except Exception:
        pass
    raw = _RE_BEARER.sub("Bearer [redacted]", raw)
    raw = _RE_SK_KEY.sub("[redacted]", raw)
    raw = _RE_KV_KEY.sub(lambda m: f"{m.group(1)}=[redacted]", raw)
    raw = _RE_LONG_TOKEN.sub("[redacted]", raw)
    clean = " ".join(raw.split())
    if len(clean) > limit:
        clean = clean[: max(1, limit - 1)].rstrip() + "…"
    return clean


def _reason_value(reason: Any) -> str | None:
    value = getattr(reason, "value", reason)
    return str(value)[:64] if value is not None and str(value) else None


def record_switch_event(
    *,
    provider: Any,
    reason: Any,
    model: Any = None,
    http_status: Any = None,
    quota_related: bool | None = None,
    will_fallback: Any = None,
    note: Any = None,
) -> bool:
    """追加一行换家/额度失败事件。任何异常（权限、磁盘满、序列化等）都吞掉并返回 False。"""
    try:
        rel = is_quota_related(reason) if quota_related is None else bool(quota_related)
        try:
            status_int = int(http_status) if http_status is not None and not isinstance(http_status, bool) else None
        except (TypeError, ValueError):
            status_int = None
        rec = {
            "ts": datetime.now(CST).isoformat(timespec="seconds"),
            "provider": str(provider or "unknown")[:64],
            "model": str(model)[:120] if model is not None and str(model) else None,
            "reason": _reason_value(reason),
            "http_status": status_int,
            "quota_related": rel,
            "will_fallback": bool(will_fallback) if will_fallback is not None else False,
            "note": sanitize_note(note, NOTE_MAX_CHARS),
        }
        payload = (json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        path = events_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        # 自我保护：超限先轮转为 .1（保留一代）。轮转异常不影响本次写入尝试。
        try:
            if path.exists() and path.stat().st_size > MAX_BYTES:
                os.replace(path, Path(str(path) + ".1"))
        except OSError as exc:
            log.debug("quota-router switch-events rotate skipped exc=%s", type(exc).__name__)
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            # 单次 write 整行（含换行），配合 O_APPEND 防多进程并发交错
            os.write(fd, payload)
        finally:
            os.close(fd)
        return True
    except Exception as exc:
        log.debug("quota-router switch-events write failed exc=%s", type(exc).__name__)
        return False
