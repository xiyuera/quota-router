# 配置

## 环境变量

不设置时按"Hermes 网关默认布局"推导（优先 `QUOTA_ROUTER_HOME` / `HERMES_HOME`，否则 `/opt/data` 存在则用它，否则 `~/.hermes`）。

| 变量 | 作用 | 默认 |
|---|---|---|
| `QUOTA_ROUTER_HOME` | 插件数据根目录（home） | `$HERMES_HOME` 或 `/opt/data` 或 `~/.hermes` |
| `QUOTA_ROUTER_STATE_DIR` | state 目录（`state.json`、决策日志、能力矩阵） | `/opt/share/ops/quota-router` 若存在，否则 `<home>/quota-router` |
| `QUOTA_ROUTER_MAIN_ROUTER_CONFIG` | 主路由/模型选型配置文件 | `<home>/quota-router-main-router.json` |
| `QUOTA_ROUTER_CAPABILITY_DIR` | 能力榜数据目录 | `<state_dir>/capability` |
| `QUOTA_ROUTER_BAILIAN_CONFIG_DIR` | 百炼授权配置目录 | `<home>/credentials/bailian` |
| `QUOTA_ROUTER_COLLECT_SCRIPT` | OAuth 成功后后台重跑的额度采集脚本 | `<home>/scripts/quota-state-collect.py` |
| `ALIBABA_TOKEN_PLAN_CN_API_KEY` | decision-model（百炼 System One）调用 key | — |

## 主路由配置文件

样例见 `config-example/quota-router-main-router.json`（作者的示例值，请改成自己的 provider / 模型 / 价格）：

| 字段 | 说明 |
|---|---|
| `enabled` | 总开关 |
| `candidates` | 候选模型：`{provider, model, tier: flash\|pro, price: {in, out, cache}}` |
| `plan_first` | 有订阅额度的厂商优先，全部耗尽才放开按量 |
| `blacklist` | 永不选用的模型名 |
| `need_pro_threshold` | 高于该值强制升 Pro 档 |
| `cheap_flash_need_pro_threshold` | 低于该值时走"最便宜 Flash"护栏（默认 0.5） |
| `prefer_current_provider` | 优先在当前 provider 内换档，减少跨厂缓存重冷 |
| `respect_manual_switch` | 用户手动切换后是否尊重 |
| `timeout_seconds` | decision-model 调用超时 |
| `base_url` / `model` / `api_key_env` | decision-model 端点、模型名、API key 环境变量名 |

## 插件设置（`plugin/plugin.yaml` 的 `config_schema`）

`accent_color`、`capability_refresh_days`、`low_water_pct`、`default_page`、`show_capability`、`show_spend`、`show_decisions`，在成本中心「设置」页可视化修改。
