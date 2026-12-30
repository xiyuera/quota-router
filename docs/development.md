# 开发与测试

## 前端构建

```sh
node plugin/frontend/build.mjs
```

- 唯一源码：`plugin/frontend/src/ui.js`（`h()` 调用，无外部依赖）
- 产物：`plugin/dashboard/dist/index.js`（web IIFE + `window.__HERMES_PLUGIN_SDK__.fetchJSON`）与 `plugin/desktop/plugin.js`（ESM + `ctx.rest`）
- 修改 UI 后必须重新构建并同时提交两份产物；CI 会跑 build 并检查无 diff。
- 旧产物会以 `*.bak-<timestamp>` 备份（已 gitignore）。

## 测试

```sh
python3 -m compileall -q plugin scripts tests
python3 tests/test_oauth_login.py     # 离线：OAuth PKCE / 换票 / 原子写 / 0600
python3 tests/test_main_router.py     # 路由：不依赖 Hermes 宿主也能跑大部分用例
```

- `test_main_router.py`：无 `hermes_sdk` 时跳过 SDK 声明校验；无 `ALIBABA_TOKEN_PLAN_CN_API_KEY` 时跳过真实 decision-model 调用。
- 在 Hermes 网关容器里运行会执行完整 26 项；独立环境执行 22 项。

## CI

`.github/workflows/ci.yml`：Python 3.12 上跑 `compileall` + 两个测试；Node 20 上跑前端构建漂移检查 + `node --check`。

## 目录约定

- `plugin/plugin.yaml`、`plugin/dashboard/manifest.json`：Hermes 插件与 dashboard 入口声明
- `plugin/provider/`：provider 枚举、凭据读取、价格快照、状态
- `plugin/dashboard/plugin_api.py`：`/api/plugins/quota-router/*` 路由（overview / spend / decisions / capability / models / settings）
- `capability/`：能力矩阵数据快照
- `config-example/`：配置样例
- `scripts/`：额度采集脚本（standalone）
