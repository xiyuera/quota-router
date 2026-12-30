# quota-router · 成本中心

![banner](docs/assets/banner.png)

[![CI](https://github.com/xiyuera/quota-router/actions/workflows/ci.yml/badge.svg)](https://github.com/xiyuera/quota-router/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Hermes >= 1.1.2](https://img.shields.io/badge/hermes-%3E%3D1.1.2-8b5cf6)

Hermes Agent 的原生插件：把多家模型厂商的订阅额度、用量支出、路由决策审计放进一个面板，并按配额 / 能力 / 价格做主会话模型路由。

不做 LLM 代理：不转发、不缓存请求；模型选择以 Hermes 的 hook / middleware 生效。

> 非官方项目，与 Nous Research（Hermes）及各模型厂商无隶属关系。

## 亮点

- **一个成本中心看全部**：订阅额度、剩余/重置时间、真实支出，按 provider 一览；每张卡片可点开右侧抽屉看明细
- **决策审计**：每次路由决策的候选、能力百分位、最终选择与换家原因；可人工标注合理 / 不合理
- **模型配置**：勾选参与路由的模型；每个模型展示能力榜**候选池内百分位**（悬停看原始分与名次）
- **榜单自动更新**：Artificial Analysis 9 项 + LMArena WebDev + DesignArena + SuperCLUE（低权重）
- **路由护栏**：plan 优先、额度耗尽自动放开按量、黑名单兜底、同档更便宜、跨厂失败当轮回退
- **百炼 OAuth**：插件内完成官方授权，无需命令行

## 快速开始

1. 把 `plugin/` 目录放进 Hermes 的插件目录（如 `~/.hermes/plugins/quota-router/`），在 Hermes 中启用。
2. 复制 `config-example/quota-router-main-router.json` 到自己的路径，改成自己的 provider / 模型 / 价格；用 `QUOTA_ROUTER_MAIN_ROUTER_CONFIG` 指向它。
3. 需要时配置环境变量（`QUOTA_ROUTER_HOME`、`QUOTA_ROUTER_STATE_DIR`、`ALIBABA_TOKEN_PLAN_CN_API_KEY` 等）。
4. 打开成本中心页面：总览 / 用量 / 决策审计 / 模型配置 / 设置。

环境要求：Hermes Agent ≥ 1.1.2、Python 3.11+；构建前端需要 Node 18+（仓库自带产物）。

## 文档

| 文档 | 内容 |
|---|---|
| [配置](docs/configuration.md) | 环境变量、主路由配置字段、插件设置项 |
| [能力榜与数据口径](docs/capability-boards.md) | 维度来源、百分位归一、刷新与已知局限 |
| [架构](docs/architecture.md) | 模块图、路由流程、生效方式 |
| [开发与测试](docs/development.md) | 前端构建、测试、CI、目录约定 |
| [贡献指南](CONTRIBUTING.md) | 如何提交 issue / PR、本地验证命令 |
| [MIT License](LICENSE) | 许可 |

## 仓库结构

```
plugin/            插件源码（dashboard API、主会话路由、能力榜刷新、前端源码与产物）
capability/        能力矩阵数据快照
config-example/    配置样例（作者的示例值，请替换为自己的）
scripts/           额度采集脚本（standalone）
tests/             离线单测（主路由 / OAuth 换票流）
docs/              文档与图片
```

## 安全

- 仓库不存放任何 API Key、OAuth token、AccessKey 或会话文件；`.gitignore` 排除 `.env`、`*.token`、`config.json`、`state.json`。
- 百炼 OAuth 只在用户于插件页面完成官方授权并提供回调 URL 后换票；响应缺 `refresh_token` 时拒绝写入。
- 请勿在 issue / PR 里粘贴真实凭据。

## 许可

[MIT](LICENSE)
