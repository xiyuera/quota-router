"""模型选型：把「Hermes 已接入的 provider + 可选模型」做成可配置清单。

数据来源：
- 目录/档位/官方刊例价：本文件 CATALOG（¥/M，in/out/cache）
- 已选：/opt/data/quota-router-main-router.json 的 candidates（主路由与 delegation 共用）
- 能力：capability_refresh.load_dimensions()（AA 9 项 + LMArena WebDev）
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

import importlib.util
import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

ROUTER_CFG = Path(os.environ.get("QUOTA_ROUTER_MAIN_ROUTER_CONFIG") or os.path.join(hermes_home(), "quota-router-main-router.json"))

PROVIDER_LABELS = {
    "kimi-coding": "Kimi Code",
    "minimax-cn": "MiniMax",
    "alibaba-token-plan-cn": "百炼 Token Plan",
    "deepseek": "DeepSeek",
}

# 只列 Hermes 当前已接入、且有官方价格依据的模型；已淘汰的（qwen3.8-flash / MiniMax-M3.1-Flash）不在目录里。
CATALOG: dict[str, list[dict[str, Any]]] = {
    "kimi-coding": [
        {"model": "k3.2-flash", "display": "Kimi K3.2 Flash", "tier": "flash", "price": {"in": 2.2, "out": 8.6, "cache": 0.2}},
        {"model": "k3.1-pro", "display": "Kimi K3.1 Pro", "tier": "pro", "price": {"in": 14.4, "out": 72.0, "cache": 1.44}},
    ],
    "minimax-cn": [
        {"model": "MiniMax-M4", "display": "MiniMax M4", "tier": "pro", "price": {"in": 5.76, "out": 22.32, "cache": 0.36}},
    ],
    "alibaba-token-plan-cn": [
        {"model": "qwen4-35b-a3b", "display": "Qwen4 35B A3B", "tier": "flash", "price": {"in": 0.4, "out": 2.4, "cache": 0.02}},
        {"model": "qwen4-max", "display": "Qwen4 Max", "tier": "pro", "price": {"in": 10.0, "out": 30.0, "cache": 1.0}},
        {"model": "deepseek-v4.1-flash-1214", "display": "DeepSeek V4.1 Flash（百炼）", "tier": "flash", "price": {"in": 1.0, "out": 4.0, "cache": 0.02}},
        {"model": "deepseek-v4-pro", "display": "DeepSeek V4 Pro（百炼）", "tier": "pro", "price": {"in": 4.5, "out": 13.5, "cache": 0.15}},
    ],
    "deepseek": [
        {"model": "deepseek-flash", "display": "DeepSeek V4.1 Flash（官方）", "tier": "flash", "price": {"in": 1.0, "out": 4.0, "cache": 0.02}},
        {"model": "deepseek-v4-pro", "display": "DeepSeek V4 Pro（官方）", "tier": "pro", "price": {"in": 4.5, "out": 13.5, "cache": 0.15}},
    ],
}

# catalog 模型名 -> capability matrix 模型键
CAP_KEY = {
    "k3.2-flash": "kimi-k3.2-flash",
    "k3.1-pro": "kimi-k3.1-pro",
    "MiniMax-M4": "minimax-m4",
    "qwen4-35b-a3b": "qwen4-35b-a3b",
    "qwen4-max": "qwen4-max",
    "deepseek-v4.1-flash-1214": "deepseek-v4.1-flash-1214",
    "deepseek-v4-pro": "deepseek-v4-pro",
    "deepseek-flash": "deepseek-v4.1-flash-1214",
}


def _load_dimensions() -> dict[str, Any]:
    try:
        p = Path(__file__).resolve().parent / "capability_refresh.py"
        spec = importlib.util.spec_from_file_location("_qr_model_catalog_cap_refresh", p)
        if spec is None or spec.loader is None:
            return {}
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.load_dimensions() or {}
    except Exception:  # noqa: BLE001
        return {}


def _read_cfg() -> dict[str, Any]:
    try:
        return json.loads(ROUTER_CFG.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _write_cfg(cfg: dict[str, Any]) -> None:
    ROUTER_CFG.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(ROUTER_CFG, ROUTER_CFG.with_suffix(".json.bak-" + time.strftime("%Y%m%d-%H%M%S")))
    except Exception:  # noqa: BLE001
        pass
    fd, tmp = tempfile.mkstemp(dir=str(ROUTER_CFG.parent), prefix=".tmp_router_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
        f.write("\n")
    try:
        os.chmod(tmp, 0o644)
        if ROUTER_CFG.exists():
            st0 = ROUTER_CFG.stat()
            os.chown(tmp, st0.st_uid, st0.st_gid)
    except Exception:  # noqa: BLE001
        pass
    os.replace(tmp, ROUTER_CFG)


def _rank_maps(doc: dict[str, Any]) -> dict[str, dict[str, int]]:
    models = [m for m in (doc.get("models") or []) if isinstance(m, dict)]
    out: dict[str, dict[str, int]] = {}

    def _ranks(getter) -> dict[str, int]:
        vals = [(str(m.get("key")), getter(m)) for m in models]
        vals = [(k, float(v)) for k, v in vals if isinstance(v, (int, float))]
        vals.sort(key=lambda kv: -kv[1])
        return {k: i for i, (k, _v) in enumerate(vals, 1)}

    for d in doc.get("dimensions") or []:
        k = d.get("key")
        if k:
            out[k] = _ranks(lambda m, k=k: (m.get("scores") or {}).get(k))
    out["index"] = _ranks(lambda m: m.get("index"))
    return out


def selection_state() -> dict[str, Any]:
    cfg = _read_cfg()
    enabled = {f"{c.get('provider')}::{c.get('model')}" for c in (cfg.get("candidates") or [])
               if c.get("provider") and c.get("model")}
    doc = _load_dimensions()
    ranks = _rank_maps(doc)
    by_key = {str(m.get("key")): m for m in (doc.get("models") or []) if isinstance(m, dict)}
    dims = doc.get("dimensions") or []
    try:
        from capability_norm import percentile_scores
    except Exception:  # noqa: BLE001
        import importlib.util as _ilu
        _spec = _ilu.spec_from_file_location(
            "capability_norm", str(Path(__file__).with_name("capability_norm.py")))
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        percentile_scores = _mod.percentile_scores
    raw_by_key = {k: {d["key"]: (m.get("scores") or {}).get(d["key"]) for d in dims} for k, m in by_key.items()}
    pct_by_key = percentile_scores(raw_by_key)
    providers = []
    for prov, items in CATALOG.items():
        rows = []
        for it in items:
            key = CAP_KEY.get(it["model"], it["model"])
            mm = by_key.get(key) or by_key.get(it["model"]) or {}
            scores = mm.get("scores") or {}
            rows.append({
                "provider": prov,
                "model": it["model"],
                "display": it.get("display") or it["model"],
                "tier": it.get("tier"),
                "price": it.get("price"),
                "enabled": f"{prov}::{it['model']}" in enabled,
                "scores": {d["key"]: scores.get(d["key"]) for d in dims} if dims else scores,
                "dim_ranks": {d["key"]: (ranks.get(d["key"]) or {}).get(key) for d in dims},
                "pct": {d["key"]: (pct_by_key.get(key) or {}).get(d["key"]) for d in dims},
                "index": mm.get("index"),
                "index_rank": (ranks.get("index") or {}).get(key),
            })
        providers.append({"provider": prov, "label": PROVIDER_LABELS.get(prov, prov), "models": rows})
    return {
        "ok": True,
        "providers": providers,
        "dimensions": dims,
        "enabled_count": sum(1 for p in providers for m in p["models"] if m["enabled"]),
        "generated_at": doc.get("generated_at"),
        "source": doc.get("source"),
    }


def apply_selection(selected: list[str]) -> dict[str, Any]:
    """selected: ["provider::model", ...]；写回主路由 config 的 candidates（原子写 + 备份）。"""
    wanted = [str(s) for s in (selected or [])]
    cfg = _read_cfg()
    existing = {(c.get("provider"), c.get("model")): c for c in (cfg.get("candidates") or []) if isinstance(c, dict)}
    new_cands: list[dict[str, Any]] = []
    seen: set[str] = set()
    for prov, items in CATALOG.items():
        for it in items:
            key = f"{prov}::{it['model']}"
            if key not in wanted or key in seen:
                continue
            seen.add(key)
            base = dict(existing.get((prov, it["model"])) or {})
            base["provider"] = prov
            base["model"] = it["model"]
            base.setdefault("tier", it.get("tier"))
            base.setdefault("price", it.get("price"))
            new_cands.append(base)
    cfg["candidates"] = new_cands
    _write_cfg(cfg)
    out = selection_state()
    out["saved"] = [f"{c['provider']}::{c['model']}" for c in new_cands]
    return out
