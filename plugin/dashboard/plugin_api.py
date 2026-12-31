"""Dashboard/Desktop backend mounted at /api/plugins/quota-router."""
# cost CNY unified; POST /refresh runs the collector; console_url card-level only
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

import importlib.util
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Query
from fastapi.responses import JSONResponse


def _load_core():
    path = Path(__file__).resolve().parent.parent / "quota_router_cost_core.py"
    spec = importlib.util.spec_from_file_location("_quota_router_cost_center_core", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载成本中心共享核心")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_outcomes_module():
    path = Path(__file__).resolve().parent.parent / "decision_outcomes.py"
    spec = importlib.util.spec_from_file_location("_quota_router_decision_outcomes", path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


core = _load_core()
try:
    outcomes_mod = _load_outcomes_module()
except Exception:  # noqa: BLE001 - join 模块不可用时降级为 pending，不影响决策列表
    outcomes_mod = None

CST = timezone(timedelta(hours=8), name="Asia/Shanghai")
DEFAULT_DECISIONS_PATH = Path(os.path.join(state_dir(), "state", "route-decisions.jsonl"))
DEFAULT_FEEDBACK_PATH = Path(os.path.join(state_dir(), "state", "route-feedback.jsonl"))
MAX_DECISIONS = 500
NOTE_MAX_CHARS = 300
VERDICTS = frozenset({"reasonable", "unreasonable"})
OUTCOME_NOTE = "执行模型取自 sessions；results[].model 在 2026-12-29 两次实测中与真实执行模型不一致，冲突时标 model_field_conflict"
OUTCOME_JOIN_NOTE = "joined=已对齐到委派记录的条数（含运行中），pending=未对齐到委派结果的条数；goal_hash 精确优先，±90s 时间窗为近似匹配"
DECISION_NOTES = (
    "换家事件由本插件的 provider 钩子记录；未启用该插件的环境不会产生记录。",
    "本列表只记录经过能力路由的委派任务；主对话与走静态路由的调用不会出现在这里。",
)

# 脱敏：键名黑名单 + 值形态正则。注意 total_tokens/input_tokens 等用量字段必须保留，
# 所以黑名单只匹配真正的凭据键，不匹配裸 "token"。
_SENSITIVE_KEY_PARTS = ("api" + "_key", "apikey", "secret", "password", "authorization",
                        "credential", "access" + "_token", "refresh" + "_token", "private" + "_key")
_RE_BEARER = re.compile(r"(?i)\bbearer\s+[^\s,;\"']+")
_RE_SK_KEY = re.compile(r"(?i)(?<![a-z0-9])sk-[a-z0-9_-]{2,}")
_RE_KV_KEY = re.compile(r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token)\s*[=:]\s*[^\s,;\"']+")
_RE_LONG_TOKEN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9_-]{32,}(?![A-Za-z0-9])")
_REDACTED = "[已脱敏]"


def decisions_path() -> Path:
    return Path(os.environ.get("QUOTA_ROUTER_DECISIONS_PATH", str(DEFAULT_DECISIONS_PATH)))


def feedback_path() -> Path:
    return Path(os.environ.get("QUOTA_ROUTER_FEEDBACK_PATH", str(DEFAULT_FEEDBACK_PATH)))


def _sanitize_text(text: str) -> str:
    text = _RE_BEARER.sub(_REDACTED, text)
    text = _RE_SK_KEY.sub(_REDACTED, text)
    text = _RE_KV_KEY.sub(_REDACTED, text)
    text = _RE_LONG_TOKEN.sub(_REDACTED, text)
    return text


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if any(part in lowered for part in _SENSITIVE_KEY_PARTS):
                continue
            result[key] = _sanitize(item)
        return result
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    if isinstance(value, str):
        return _sanitize_text(value)
    return value


def _fnv1a(data: bytes) -> int:
    """FNV-1a 32 位；与前端 decisionId 的 Math.imul 版本逐字节一致。"""
    hash_value = 0x811C9DC5
    for byte in data:
        hash_value ^= byte
        hash_value = (hash_value * 0x01000193) & 0xFFFFFFFF
    return hash_value


def _decision_id(record: dict[str, Any]) -> str:
    existing = record.get("id")
    if isinstance(existing, str) and existing:
        return existing[:128]
    material = f"{record.get('ts') or ''}\x00{record.get('goal') or ''}".encode("utf-8")
    return f"d-{_fnv1a(material):08x}"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    """坏行/半截行跳过；文件不存在返回空列表；绝不抛出。"""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, UnicodeError):
        return []
    items: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(obj, dict):
            items.append(obj)
    return items


def _read_feedback() -> dict[str, dict[str, Any]]:
    """同一 id 多条标注时，最后写入的一条生效。"""
    marks: dict[str, dict[str, Any]] = {}
    for row in _read_jsonl(feedback_path()):
        row_id = row.get("id")
        verdict = row.get("verdict")
        if not isinstance(row_id, str) or not row_id or verdict not in VERDICTS:
            continue
        note = row.get("note")
        marks[row_id[:128]] = {
            "verdict": verdict,
            "note": _sanitize_text(str(note))[:NOTE_MAX_CHARS] if isinstance(note, str) and note else "",
            "ts": row.get("ts"),
        }
    return marks


def _outcomes_home(home: Any = None) -> str:
    if home:
        return str(home)
    return hermes_home()


def _join_for_records(records: list[dict[str, Any]], home: Any = None) -> dict[str, dict[str, Any]]:
    if outcomes_mod is None:
        return {}
    try:
        return outcomes_mod.join_outcomes(records, home=_outcomes_home(home))
    except Exception:  # noqa: BLE001 - 双重保险：join 异常绝不拖垮 /decisions
        return {}


def decisions_payload(limit: int = 100, home: Any = None) -> dict[str, Any]:
    """GET /decisions 的处理函数：只读本地 JSONL + 只读 join 结果，时间倒序，限量，统一脱敏。"""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        limit = 100
    limit = min(limit, MAX_DECISIONS)
    records = _read_jsonl(decisions_path())
    records.reverse()  # 同秒时间戳时后写入的行优先
    records.sort(key=lambda row: str(row.get("ts") or ""), reverse=True)
    sliced = records[:limit]
    joined_map = _join_for_records(sliced, home=home)
    decisions = []
    joined_count = 0
    for record in sliced:
        item = _sanitize(record)
        item["id"] = _decision_id(record)
        did = outcomes_mod.decision_id_for(record) if outcomes_mod is not None else (
            record.get("decision_id") or item["id"])
        item["decision_id"] = did
        outcome = joined_map.get(did)
        if isinstance(outcome, dict) and outcome.get("match") in ("goal", "time"):
            item["outcome"] = _sanitize(outcome)
            joined_count += 1
        else:
            item["outcome"] = {"pending": True, "match": "none"}
        decisions.append(item)
    switch_events = [_sanitize(event) for event in core.read_switch_events(limit=200)]
    return {
        "ok": True,
        "decisions": decisions,
        "switch_events": switch_events,
        "feedback": _read_feedback(),
        "meta": {
            "notes": list(DECISION_NOTES),
            "decision_count": len(decisions),
            "switch_event_count": len(switch_events),
            "switch_association": "前端按决策后 10 分钟时间窗 + 厂商命中关联，非精确因果",
            "classifier_note": "判定器模型以实际留痕字段为准",
            "joined": joined_count,
            "pending": len(decisions) - joined_count,
            "outcome_note": OUTCOME_NOTE,
            "outcome_join_note": OUTCOME_JOIN_NOTE,
        },
    }


def handle_decisions(limit: int = 100, home: Any = None) -> tuple[int, dict[str, Any]]:
    """路由薄包装：任何异常都降级为空数据 + 错误说明，不抛栈给前端。"""
    try:
        return 200, decisions_payload(limit=limit, home=home)
    except Exception as exc:  # noqa: BLE001
        return 200, {"ok": False, "decisions": [], "switch_events": [], "feedback": {},
                     "meta": {"notes": list(DECISION_NOTES)},
                     "errors": [f"decisions 读取失败：{type(exc).__name__}"]}


def outcome_health_summary(home: Any = None) -> dict[str, Any]:
    """给 /health 的闭环聚合：读最近 200 条决策做 join 后 summarize；失败降级为带 error 的对象。"""
    try:
        records = _read_jsonl(decisions_path())[-200:]
        outcomes = _join_for_records(records, home=home)
        summary = outcomes_mod.summarize(outcomes) if outcomes_mod is not None else {}
        return summary
    except Exception as exc:  # noqa: BLE001
        return {"error": type(exc).__name__}


def handle_feedback(payload: Any) -> tuple[int, dict[str, Any]]:
    """POST /feedback 的处理函数：校验 → 脱敏截断 → O_APPEND 追加写。

    返回 (http_status, body)。校验失败 400；写入失败 500；都不抛栈。
    """
    if not isinstance(payload, dict):
        return 400, {"ok": False, "error": "请求体必须是 JSON 对象"}
    row_id = payload.get("id")
    if not isinstance(row_id, str) or not row_id.strip() or len(row_id) > 128:
        return 400, {"ok": False, "error": "id 缺失或非法"}
    verdict = payload.get("verdict")
    if verdict not in VERDICTS:
        return 400, {"ok": False, "error": "verdict 只能是 reasonable 或 unreasonable"}
    note = payload.get("note")
    if note is not None and not isinstance(note, str):
        return 400, {"ok": False, "error": "note 必须是字符串"}
    clean_note = _sanitize_text(" ".join((note or "").split()))[:NOTE_MAX_CHARS]
    record = {
        "ts": datetime.now(CST).isoformat(timespec="seconds"),
        "id": row_id.strip()[:128],
        "verdict": verdict,
        "note": clean_note,
    }
    try:
        line = (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        path = feedback_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    except (OSError, ValueError, TypeError) as exc:
        return 500, {"ok": False, "error": f"标注写入失败：{type(exc).__name__}"}
    return 200, {"ok": True, "feedback": {record["id"]: {
        "verdict": verdict, "note": clean_note, "ts": record["ts"]}}}


def _load_oauth_login():
    path = Path(__file__).resolve().parent.parent / "oauth_login.py"
    spec = importlib.util.spec_from_file_location("_quota_router_oauth_login", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod



def _load_capability_refresh():
    path = Path(__file__).resolve().parent.parent / "capability_refresh.py"
    spec = importlib.util.spec_from_file_location("_quota_router_capability_refresh", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod

def _load_model_catalog():
    path = Path(__file__).resolve().parent.parent / "model_catalog.py"
    spec = importlib.util.spec_from_file_location("_quota_router_model_catalog", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def handle_oauth_start() -> tuple[int, dict]:
    try:
        return 200, _load_oauth_login().start_authorization()
    except Exception as exc:  # noqa: BLE001
        return 500, {"ok": False, "message": f"生成授权链接失败：{type(exc).__name__}: {exc}"}


def handle_oauth_complete(payload: dict) -> tuple[int, dict]:
    text = (payload or {}).get("callback_url") or ""
    try:
        res = _load_oauth_login().complete_authorization(text)
    except Exception as exc:  # noqa: BLE001
        return 400, {"ok": False, "message": str(exc)[:300]}

    qc = res.get("quota_check") or {}
    # 后台异步重跑一次四家额度采集，刷新 state.json 快照
    def _refresh_bg():
        try:
            import subprocess
            script = os.environ.get("QUOTA_ROUTER_COLLECT_SCRIPT") or os.path.join(hermes_home(), "scripts", "quota-state-collect.py")
            if not os.path.isfile(script):
                return
            subprocess.run(["python3", script],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
        except Exception:
            pass
    import threading
    threading.Thread(target=_refresh_bg, daemon=True).start()
    return 200, {"ok": bool(qc.get("ok", True)), "message": "授权成功" if qc.get("ok") else f"授权已写入，但额度自检暂未通过：{str(qc.get('error'))[:120]}"}


class Backend:
    def build_router(self, dashboard) -> APIRouter:
        router = APIRouter()

        def location():
            services = dashboard.services
            return services.profile, services.profile_home

        @router.get("/overview")
        def get_overview() -> dict:
            try:
                profile, home = location()
                return core.overview(home=home, profile=profile)
            except Exception as exc:
                return {"ok": False, "providers": [], "errors": [f"overview 读取失败：{type(exc).__name__}: {exc}"]}

        @router.get("/spend")
        def get_spend(days: int = Query(7, ge=1, le=3650)) -> dict:
            try:
                profile, home = location()
                return core.spend(days=days, home=home, profile=profile)
            except Exception as exc:
                return {"ok": False, "daily": [], "by_profile": [], "by_provider": [], "by_model": [],
                        "errors": [f"spend 读取失败：{type(exc).__name__}: {exc}"]}

        @router.get("/health")
        def get_health() -> dict:
            try:
                profile, home = location()
                body = core.health(home=home, profile=profile)
                try:
                    body["decision_outcomes"] = outcome_health_summary(home=home)
                except Exception:  # noqa: BLE001
                    pass
                return body
            except Exception as exc:
                return {"ok": False, "status": "degraded", "collector": {"fresh": False},
                        "errors": [f"health 读取失败：{type(exc).__name__}: {exc}"]}

        @router.get("/decisions")
        def get_decisions(limit: int = Query(100, ge=1, le=MAX_DECISIONS)):
            try:
                _profile, home = location()
            except Exception:  # noqa: BLE001
                home = None
            status, body = handle_decisions(limit=limit, home=home)
            return JSONResponse(status_code=status, content=body)

        @router.post("/feedback")
        def post_feedback(payload: dict = Body(...)):
            status, body = handle_feedback(payload)
            return JSONResponse(status_code=status, content=body)

        @router.post("/bailian-oauth/start")
        def post_bailian_oauth_start() -> dict:
            status, body = handle_oauth_start()
            return JSONResponse(status_code=status, content=body)

        @router.post("/bailian-oauth/complete")
        def post_bailian_oauth_complete(payload: dict = Body(...)):
            status, body = handle_oauth_complete(payload)
            return JSONResponse(status_code=status, content=body)

        @router.get("/settings")
        def get_settings() -> dict:
            try:
                return {"ok": True, "settings": core.plugin_settings()}
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "settings": {}, "errors": [f"settings 读取失败：{type(exc).__name__}: {exc}"]}

        @router.get("/capability")
        def get_capability() -> dict:
            try:
                doc = _load_capability_refresh().load_dimensions()
            except Exception as exc:  # noqa: BLE001
                doc = {"ok": False, "categories": [], "models": [],
                       "errors": [f"capability 读取失败：{type(exc).__name__}: {exc}"]}
            try:
                doc = dict(doc)
                doc["selection"] = _load_model_catalog().selection_state()
            except Exception as exc:  # noqa: BLE001
                doc["selection_error"] = f"{type(exc).__name__}: {exc}"
            return doc

        @router.post("/models/selection")
        def post_models_selection(payload: dict = Body(...)) -> dict:
            try:
                selected = payload.get("selected") if isinstance(payload, dict) else None
                if not isinstance(selected, list):
                    return {"ok": False, "error": "selected 必须是 [\"provider::model\"] 列表"}
                return _load_model_catalog().apply_selection(selected)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": f"保存选择失败：{type(exc).__name__}: {exc}"}

        @router.post("/capability/refresh")
        def post_capability_refresh() -> dict:
            try:
                return _load_capability_refresh().refresh(force=True)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "errors": [f"capability 刷新失败：{type(exc).__name__}: {exc}"]}

        @router.post("/refresh")
        def post_refresh() -> dict:
            """立即跑一次额度采集脚本并回读（top 栏「刷新」按钮调用）。"""
            script = os.environ.get("QUOTA_ROUTER_COLLECT_SCRIPT") or os.path.join(
                hermes_home(), "scripts", "quota-state-collect.py")
            if not os.path.isfile(script):
                return {"ok": False, "error": "未找到额度采集脚本：" + script}
            try:
                import subprocess
                import sys as _sys
                cp = subprocess.run([_sys.executable or "python3", script],
                                    capture_output=True, text=True, timeout=90)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": f"采集失败：{type(exc).__name__}: {exc}"}
            out = ((cp.stdout or "") + (cp.stderr or "")).strip()
            return {"ok": cp.returncode == 0, "returncode": cp.returncode, "tail": out[-400:]}

        return router


dashboard_backend = Backend()
