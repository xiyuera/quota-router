"""Static configuration and official price snapshots; no runtime network access."""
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

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_STATE_PATH = Path(os.path.join(state_dir(), "state.json"))
STATE_PATH_ENV = "QUOTA_ROUTER_STATE_PATH"
BAILIAN_CONFIG_DIR_ENV = "QUOTA_ROUTER_BAILIAN_CONFIG_DIR"
DEFAULT_BAILIAN_CONFIG_DIR = os.path.join(hermes_home(), "credentials", "bailian")
BAILIAN_QUOTA_MODULE_ENV = "QUOTA_ROUTER_BAILIAN_QUOTA_MODULE"
DEFAULT_BAILIAN_QUOTA_MODULE = Path(os.path.join(state_dir(), "bailian_quota.py"))

# TODO: replace this provisional constant with a sourced, dated FX snapshot.
# Until then all CNY-denominated estimates use exactly 1 USD = 7.2 CNY.
CNY_PER_USD = 7.2
PRICING_VERSION = "quota-router-v1-2026-12-28"
DEEPSEEK_PRICE_SOURCE = "https://api-docs.deepseek.com/quick_start/pricing"
BAILIAN_PRICE_SOURCE = "https://help.aliyun.com/zh/model-studio/model-pricing"

# TODO: Kimi and MiniMax official cache-hit prices and peak/off-peak rules have
# not been verified. Their subscription-included calls are marked included;
# exhausted/unknown subscription state falls through to Hermes (None).


def state_path() -> Path:
    return Path(os.environ.get(STATE_PATH_ENV, str(DEFAULT_STATE_PATH)))


def bailian_config_dir() -> str:
    return os.environ.get(BAILIAN_CONFIG_DIR_ENV, DEFAULT_BAILIAN_CONFIG_DIR)


def bailian_quota_module() -> Path:
    return Path(os.environ.get(BAILIAN_QUOTA_MODULE_ENV, str(DEFAULT_BAILIAN_QUOTA_MODULE)))


@dataclass(frozen=True)
class CNYPrice:
    """CNY per one million tokens; None means that component is unpriced."""

    input: float | None
    output: float | None
    cache_read: float | None
    cache_write: float | None = None


# DeepSeek peak: Asia/Shanghai workdays 09:00-12:00 and 14:00-18:00.
# All other times use the off-peak column.
DEEPSEEK_PEAK_PRICES = {
    "deepseek-flash": CNYPrice(2.0, 8.0, 0.04),
    "deepseek-v4.1-flash-1214": CNYPrice(2.0, 8.0, 0.04),
    "deepseek-v4-pro": CNYPrice(9.0, 27.0, 0.30),
}
DEEPSEEK_OFF_PEAK_PRICES = {
    "deepseek-flash": CNYPrice(1.0, 4.0, 0.02),
    "deepseek-v4.1-flash-1214": CNYPrice(1.0, 4.0, 0.02),
    "deepseek-v4-pro": CNYPrice(4.5, 13.5, 0.15),
}
BAILIAN_PRICES = {
    "qwen4-35b-a3b": CNYPrice(0.4, 2.4, 0.02),
    # qwen4-max 缓存命中价：百炼通用规则「命中按标准输入单价的 10% 计费」
    # （https://help.aliyun.com/zh/model-studio/model-pricing 的缓存说明）→ 10 × 10% = 1.0
    "qwen4-max": CNYPrice(10.0, 30.0, 1.0),
    "qwen3.8-flash": CNYPrice(0.8, 2.7, 0.1),
}
BAILIAN_CACHE_RULE_SOURCE = ("https://help.aliyun.com/zh/model-studio/model-pricing"
                             "#缓存命中的输入Token按标准输入单价的10%计费")

PROVIDER_STATE_KEYS = {
    "kimi-coding": "kimi",
    "minimax-cn": "minimax",
    "alibaba-token-plan-cn": "bailian",
    "deepseek": "deepseek",
}
