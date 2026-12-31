"""决策 ↔ 实际执行结果 join（纯 stdlib，只读 state.db，绝不抛异常给调用方）。

权威口径：
- 执行模型/厂商只取 sessions 表（source='subagent'），不取 event_json results[].model
  （实测 results[].model 抓到了同时段其它会话模型，详见 build/CLOSED_LOOP.md）。
- 匹配优先级：goal_hash 精确（sha1(goal[:200])）→ 时间窗（决策 ts 在 dispatched_at ±90s
  且 task_index 相同，match="time"，属于近似而非精确因果）→ 不匹配（match="none", pending=True）。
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

import hashlib
import json
import os
import sqlite3
import time
from datetime import datetime
from typing import Any

DEFAULT_LIMIT_DELEGATIONS = 500
TIME_FALLBACK_WINDOW_S = 90.0


def goal_hash_of(text: Any) -> str:
    """与 router/provider.py 的 _goal_hash 完全一致：sha1(goal[:200] utf-8)。"""
    return hashlib.sha1(str(text or "")[:200].encode("utf-8")).hexdigest()


def decision_id_of(ts: Any, task_index: Any, goal: Any) -> str:
    """与 router/provider.py 的 _decision_id 完全一致。"""
    material = f"{ts}{task_index}{str(goal or '')[:200]}"
    return hashlib.sha1(material.encode("utf-8")).hexdigest()[:16]


def decision_id_for(record: dict[str, Any]) -> str:
    existing = record.get("decision_id")
    if isinstance(existing, str) and existing:
        return existing
    return decision_id_of(record.get("ts"), record.get("task_index"), record.get("goal"))


def _to_epoch(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        return v / 1000.0 if v > 1e11 else v
    if isinstance(value, str) and value.strip():
        text = value.strip()
        try:
            num = float(text)
            return num / 1000.0 if num > 1e11 else num
        except ValueError:
            pass
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return dt.timestamp()
        except ValueError:
            return None
    return None


def _same_index(a: Any, b: Any) -> bool:
    na = 0 if a is None else a
    nb = 0 if b is None else b
    return na == nb or str(na) == str(nb)


def _task_candidates(tj: Any) -> list[tuple[Any, Any]]:
    """从 task_json 提取 [(task_index, goal)]；兼容 dict（含 goals 列表或 goal）与 list。"""
    out: list[tuple[Any, Any]] = []
    if isinstance(tj, list):
        for pos, item in enumerate(tj):
            if isinstance(item, dict) and item.get("goal") is not None:
                idx = item.get("index")
                out.append((pos if idx is None else idx, item.get("goal")))
    elif isinstance(tj, dict):
        goals = tj.get("goals")
        if isinstance(goals, list) and goals:
            for pos, goal in enumerate(goals):
                if goal is not None:
                    idx = tj.get("index") if (len(goals) == 1 and tj.get("index") is not None) else pos
                    out.append((idx, goal))
        elif tj.get("goal") is not None:
            idx = tj.get("index")
            out.append((0 if idx is None else idx, tj.get("goal")))
    return out


def _pick_picked_model(record: dict[str, Any]) -> Any:
    selected = record.get("selected")
    if isinstance(selected, dict) and selected.get("model"):
        return selected.get("model")
    route = record.get("route")
    if isinstance(route, dict):
        return route.get("model")
    return None


def _find_result(ev: dict[str, Any], tidx: Any) -> dict[str, Any]:
    results = ev.get("results")
    if not isinstance(results, list):
        return {}
    for item in results:
        if isinstance(item, dict) and _same_index(item.get("task_index"), tidx):
            return item
    return {}


def summarize(outcomes: Any) -> dict[str, Any]:
    """聚合 join 结果：完成/超时/中断/崩溃数、按选执行（一致性）命中率与平均执行耗时。"""
    if isinstance(outcomes, dict):
        vals = list(outcomes.values())
    elif isinstance(outcomes, (list, tuple)):
        vals = list(outcomes)
    else:
        vals = []
    vals = [o for o in vals if isinstance(o, dict)]

    def _status(o: dict[str, Any]) -> str:
        return str(o.get("task_status") or o.get("exit_reason") or "").lower()

    matched = [o for o in vals if o.get("match") in ("goal", "time")]
    completed = sum(1 for o in matched if o.get("task_status") == "completed")
    timeout = sum(1 for o in matched if _status(o) in ("timeout", "timed_out"))
    interrupted = sum(1 for o in matched if _status(o) in ("interrupted", "cancelled"))
    crashed = sum(1 for o in matched if _status(o) in ("error", "crashed", "failed", "exception"))
    running = sum(1 for o in matched if not o.get("task_status")
                  and str(o.get("batch_state") or "").lower() in ("running", "dispatched", "pending", "queued"))
    evaluated_list = [o for o in matched if o.get("executed_model")]
    hit = sum(1 for o in evaluated_list if o.get("matches_pick") is True)
    durations = [float(o["duration_seconds"]) for o in matched
                 if isinstance(o.get("duration_seconds"), (int, float))
                 and not isinstance(o.get("duration_seconds"), bool)]
    return {
        "total": len(vals),
        "matched": len(matched),
        "unmatched": len(vals) - len(matched),
        "pending": sum(1 for o in vals if o.get("pending") or o.get("match") not in ("goal", "time")),
        "completed": completed,
        "timeout": timeout,
        "interrupted": interrupted,
        "crashed": crashed,
        "running": running,
        "evaluated": len(evaluated_list),
        "matched_model": hit,
        "consistency_rate": round(hit / len(evaluated_list), 4) if evaluated_list else None,
        "avg_duration_seconds": round(sum(durations) / len(durations), 2) if durations else None,
    }


def _query_session(cur: Any, disp: float, completed: Any, cache: dict[str, list]) -> list:
    key = f"{disp:.3f}"
    if key in cache:
        return cache[key]
    upper_base = completed if isinstance(completed, (int, float)) and not isinstance(completed, bool) else (disp + 86400)
    lower = disp - 60.0  # 实测子会话 started_at 可比 dispatched_at 早数毫秒（约 7ms）
    upper = min(upper_base + 5.0, disp + 86400.0)
    cur.execute(
        "select model,billing_provider,started_at,input_tokens,output_tokens,actual_cost_usd "
        "from sessions where source='subagent' and started_at between ? and ?",
        (lower, upper),
    )
    rows = list(cur.fetchall())
    cache[key] = rows
    return rows


def join_outcomes(decisions: list[dict[str, Any]], home: str | None = None) -> dict[str, dict[str, Any]]:
    home = home or hermes_home()
    """返回 {decision_id: outcome}；未匹配项为 {pending: True, match: 'none'}。

    任何异常（库不存在、锁冲突、schema 不符、权限不足）一律降级返回 {}，绝不抛出。
    """
    try:
        if not isinstance(decisions, list):
            return {}
        db_path = os.path.join(str(home), "state.db")
        if not os.path.isfile(db_path):
            return {}

        norm: list[dict[str, Any]] = []
        for rec in decisions:
            if isinstance(rec, dict):
                norm.append({
                    "id": decision_id_for(rec),
                    "gh": goal_hash_of(rec.get("goal")) if rec.get("goal") is not None else rec.get("goal_hash"),
                    "tidx": rec.get("task_index"),
                    "ts": _to_epoch(rec.get("ts")),
                    "picked": _pick_picked_model(rec),
                })
        results_map: dict[str, dict[str, Any]] = {
            item["id"]: {"pending": True, "match": "none"} for item in norm
        }
        if not norm:
            return {}

        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            conn.execute("PRAGMA busy_timeout=400")
            cur = conn.cursor()
            cur.execute(
                "SELECT delegation_id, state, dispatched_at, completed_at, task_json, event_json "
                "FROM async_delegations ORDER BY dispatched_at DESC LIMIT ?",
                (DEFAULT_LIMIT_DELEGATIONS,),
            )
            rows = cur.fetchall()

            entries: list[dict[str, Any]] = []
            session_cache: dict[str, list] = {}
            for deleg_id, state, disp_raw, completed_raw, task_json, event_json in rows:
                try:
                    tj = json.loads(task_json) if task_json else None
                except (ValueError, TypeError):
                    continue  # task_json 解析失败跳过该行，不报错
                cands = _task_candidates(tj)
                if not cands:
                    continue
                if event_json is None or event_json == "":
                    ev: dict[str, Any] = {}
                else:
                    try:
                        parsed_ev = json.loads(event_json)
                    except (ValueError, TypeError):
                        continue  # event_json 解析失败跳过该行
                    if not isinstance(parsed_ev, dict):
                        continue
                    ev = parsed_ev
                disp = _to_epoch(disp_raw)
                completed = _to_epoch(completed_raw)
                batch_state = state or ev.get("status")
                for tidx, goal in cands:
                    entries.append({
                        "deleg_id": deleg_id, "state": batch_state, "disp": disp,
                        "completed": completed, "ev": ev, "tidx": tidx,
                        "gh": goal_hash_of(goal),
                    })

            for item in norm:
                did = item["id"]
                best = None
                best_kind = "none"
                # 1) goal_hash 精确对齐（同 task_index）
                goal_hits = [e for e in entries if item["gh"] and e["gh"] == item["gh"]
                             and _same_index(e["tidx"], item["tidx"])]
                if goal_hits:
                    best = min(goal_hits, key=lambda e: abs((e["disp"] or 0) - (item["ts"] or 0)))
                    best_kind = "goal"
                elif item["ts"] is not None:
                    # 2) 时间窗 ±90s + task_index 近似回落（不谎称精确）
                    time_hits = [e for e in entries
                                 if e["disp"] is not None and abs(e["disp"] - item["ts"]) <= TIME_FALLBACK_WINDOW_S
                                 and _same_index(e["tidx"], item["tidx"])]
                    if time_hits:
                        best = min(time_hits, key=lambda e: abs(e["disp"] - item["ts"]))
                        best_kind = "time"
                if best is None:
                    continue

                ev = best["ev"]
                tidx = item["tidx"]
                r = _find_result(ev, tidx)
                has_result = bool(r)
                disp = best["disp"]
                session_rows = _query_session(cur, disp, best["completed"], session_cache) if disp is not None else []
                sess = min(session_rows, key=lambda s: abs(float(s[2]) - disp)) if (session_rows and disp is not None) else None
                session_ambiguous = len(session_rows) > 1

                tokens = r.get("tokens") if isinstance(r.get("tokens"), dict) else {}
                in_tok = tokens.get("input", tokens.get("input_tokens"))
                out_tok = tokens.get("output", tokens.get("output_tokens"))
                if in_tok is None and sess is not None:
                    in_tok = sess[3]
                if out_tok is None and sess is not None:
                    out_tok = sess[4]
                cost_usd = r.get("cost_usd") if r.get("cost_usd") is not None else (sess[5] if sess is not None else None)
                checks = r.get("checks") if isinstance(r.get("checks"), dict) else {}
                fc_raw = checks.get("files_changed")
                if not has_result:
                    files_changed = None
                elif isinstance(fc_raw, (list, dict)):
                    files_changed = len(fc_raw)
                elif isinstance(fc_raw, (int, float)) and not isinstance(fc_raw, bool):
                    files_changed = int(fc_raw)
                else:
                    files_changed = 0

                executed_model = sess[0] if sess is not None else None
                executed_provider = sess[1] if sess is not None else None
                reported = r.get("model") if has_result else None
                conflict = bool(executed_model and reported and executed_model != reported)
                matches_pick = bool(executed_model is not None and item["picked"] is not None
                                    and executed_model == item["picked"])
                results_map[did] = {
                    "delegation_id": best["deleg_id"],
                    "batch_state": best["state"],
                    "task_status": r.get("status") if has_result else None,
                    "exit_reason": r.get("exit_reason") if has_result else None,
                    "duration_seconds": r.get("duration_seconds") if has_result else None,
                    "api_calls": r.get("api_calls") if has_result else None,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "cost_usd": cost_usd,
                    "cost_cny": (round(float(cost_usd) * 7.2, 4) if isinstance(cost_usd, (int, float)) else None),
                    "cost_status": r.get("cost_status") if has_result else None,
                    "files_changed": files_changed,
                    "executed_model": executed_model,
                    "executed_provider": executed_provider,
                    "model_field_reported": reported,
                    "model_field_conflict": conflict,
                    "matches_pick": matches_pick,
                    "match": best_kind,
                    "pending": (not has_result) or str(r.get("status") or "").lower() in ("running", "in_progress"),
                    "session_ambiguous": session_ambiguous,
                    "tokens_source": ("result" if (tokens.get("input", tokens.get("input_tokens")) is not None
                                                  and tokens.get("output", tokens.get("output_tokens")) is not None)
                                      else ("sessions_fallback" if sess is not None else None)),
                }
        finally:
            conn.close()
        return results_map
    except Exception:
        # 只读降级：库不存在/被锁/schema 变更等都不许把异常抛给 API，也不许误报已 join 结果。
        return {}
