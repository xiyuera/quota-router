# quota-router · 成本中心

Hermes Agent 的原生插件：把多家模型厂商的订阅额度、用量与支出、路由决策审计放进一个面板，并按配额/能力/价格做主会话模型路由。

不是 LLM 代理：不转发、不缓存请求；模型选择结论以 Hermes 的 hook / middleware 形式生效。

> 非官方项目，与 Nous Research（Hermes）及各模型厂商无隶属或背书关系。

## 功能

- **成本中心面板**（Web dashboard 与 Desktop 同一个前端源码）：
  - 总览：各 provider 的订阅额度、剩余/重置时间、真实支出
  - 用量与花费：按时间范围聚合
  - 决策审计：每次路由决策的候选、能力分、最终选择；可下钻到右侧抽屉并人工标注合理 / 不合理
  - 模型配置：勾选参与路由的模型；展示每个模型的能力百分位（悬停可见原始分与池内名次）
  - 设置：强调色、刷新周期、各区块开关
- **模型能力榜自动更新**：插件内抓取 Artificial Analysis 9 项评测、LMArena WebDev、DesignArena（设计）、SuperCLUE（中文，权重低），按候选池内百分位展示
- **主会话路由**（`main_session_router.py`）：每轮由 decision-model 从当前可用候选里选模型；订阅计划优先、额度耗尽自动放开按量、黑名单兜底、同档更便宜护栏、跨厂切换失败当轮回退同厂
- **百炼（阿里云）插件内 OAuth 授权**：浏览器完成官方授权，回调 URL 粘贴回插件即可换票；空 refresh_token 拒绝写入

## 环境要求

- Hermes Agent >= 1.1.2（插件运行在 Hermes 网关内，依赖宿主 `hermes_sdk` / dashboard 插件 SDK）
- Python 3.11+；Node 18+（仅构建前端时需要，仓库已带构建产物）

## 安装

1. 把 `plugin/` 目录放到 Hermes 的插件目录（例如 `~/.hermes/plugins/quota-router/`，或 Hermes gateway 配置的插件目录下一级 `quota-router`），再用 Hermes 的插件管理启用。
2. 复制 `config-example/quota-router-main-router.json` 到自己的路径，改其中的 provider、模型与价格为你自己的（仓库里是作者的示例配置，不是内置绑定）。
3. 配置运行路径（不设则用默认值，默认值按本人的网关目录 `/opt/data`、`/opt/share/ops/quota-router` 写）：

| 环境变量 | 作用 | 默认 |
|---|---|---|
| `QUOTA_ROUTER_MAIN_ROUTER_CONFIG` | 主路由/模型选型配置文件 | `/opt/data/quota-router-main-router.json` |
| `QUOTA_ROUTER_CAPABILITY_DIR` | 能力榜数据目录（`aa_dimensions.json`、`matrix_public.json`） | `/opt/share/ops/quota-router/capability` |
| `QUOTA_ROUTER_HOME` | 状态/账本根目录 | `/opt/data` |
| `QUOTA_ROUTER_BAILIAN_CONFIG_DIR` | 百炼授权配置目录 | `/opt/data/credentials/bailian` |
| `QUOTA_ROUTER_COLLECT_SCRIPT` | OAuth 完成后后台重跑的额度采集脚本 | `/opt/data/scripts/quota-state-collect.py` |
| `ALIBABA_TOKEN_PLAN_CN_API_KEY` | decision-model 调用 key（用于路由判断） | — |

## 配置

- `plugin/plugin.yaml` 的 `config_schema` 提供面板设置（强调色、能力榜刷新周期、低水位线、默认页、各区块显示开关）。
- 主路由配置样例见 `config-example/quota-router-main-router.json`，关键字段：
  - `candidates`：`[{provider, model, tier: flash|pro, price: {in, out, cache}}]`
  - `plan_first`：有订阅额度的厂商优先；额度耗尽才放开按量
  - `blacklist`：永不选用的模型
  - `need_pro_threshold`：decision-model 给出 `need_pro` 高时强制升 Pro 档
  - `prefer_current_provider`：优先在当前厂商内切换档位，避免跨厂缓存重冷

## 数据来源与口径

- 能力榜：Artificial Analysis Intelligence Index v5.1.1 的 9 项原始分（0-100）、LMArena WebDev（Elo，人类盲投）、DesignArena（设计 Elo，有分才填）、SuperCLUE 中文总分（数据来自 DataLearner 收录）
- 路由判断时所有维度先换算为**当前候选池内百分位**（0-100），避免不同量纲混比；缺失维度按缺数据跳过
- 订阅额度数据由 `scripts/quota_state.py` / `scripts/bailian_quota.py` 采集，落 `state.json`；面板只读，不主动外发

## 开发

```sh
# 构建两端前端产物（src 为唯一源码）
node plugin/frontend/build.mjs
node --check plugin/dashboard/dist/index.js && node --check plugin/desktop/plugin.js

# 离线测试（OAuth 换票流不需要网络/凭据）
python3 tests/test_oauth_login.py

# 主路由测试（需要 Hermes 宿主环境提供 hermes_sdk；无 API key 时自动跳过实调用例）
python3 tests/test_main_router.py
```

## 安全声明

- 仓库不存放任何 API Key、OAuth token、AccessKey 或会话文件；`.gitignore` 已排除 `.env`、`*.token`、`config.json`、`state.json`。
- 百炼 OAuth 只在用户于插件页面完成官方授权并提供回调 URL 后换票；响应缺 `refresh_token` 时拒绝写入。

## 许可

MIT，见 [LICENSE](LICENSE)。
