# 架构

quota-router 是 Hermes Agent 的插件包，包含四个面：成本中心页面（dashboard / desktop）、主会话路由、能力榜刷新、额度采集脚本。所有面共享 `state.json` 与同一份能力矩阵。

```mermaid
flowchart LR
  subgraph Hermes[网关进程 / Hermes 宿主]
    Hook[turn hook / llm_request middleware]
    API[/api/plugins/quota-router/*]
  end
  subgraph Plugin[plugin/]
    MSR[main_session_router.py<br/>路由决策]
    CAT[model_catalog.py<br/>候选模型与百分位]
    CAP[capability_refresh.py<br/>能力榜刷新]
    CORE[quota_router_cost_core.py<br/>聚合/定价]
    PROV[provider/*<br/>枚举/凭据/价格]
    UI[frontend/src/ui.js<br/>→ dashboard/dist, desktop/plugin.js]
  end
  subgraph Scripts[scripts/]
    QS[quota_state.py]
    BQ[bailian_quota.py]
  end
  QS --> STATE[(state.json)]
  BQ --> STATE
  MSR --> STATE
  MSR -.decision-model.-> DM[(百炼 System One)]
  API --> CORE
  API --> CAT
  API --> CAP
  CORE --> STATE
  CAT --> MATRIX[(capability/矩阵)]
  CAP --> MATRIX
  UI --> API
  Hook --> MSR
```

## 主会话路由（`plugin/main_session_router.py`）

1. `turn.before_start` / `session.compacted` 触发一次评估：读取 `state.json`（额度）→ `filter_supply` 做硬供给筛选（黑名单、耗尽厂商、plan 优先）。
2. `build_payload` 把候选模型的能力分换算成候选池内百分位，连同档位、计费类别、当前参考价、维度释义一起交给 decision-model。
3. decision-model 返回 `route_choice` / `difficulty` / `need_pro`。
4. 护栏（代码层）：
   - `need_pro` 高（默认 ≥ 0.8）但选了 flash → 强制升到 Pro 档；
   - `need_pro` 低（默认 < 0.5）且选 flash → 改选 Flash 档内"最便宜且能力不低于同档最强 60%"的模型；
   - 黑名单常驻兜底：请求模型在黑名单里时当轮替换。
5. 生效方式：同 provider 返回 `ReplaceRequest` 当轮改模型；跨 provider 写下一轮覆盖（失败时当轮同 provider 兜底）。

## 能力矩阵与归一

- 原始分在 `capability/matrix_public.json`（每模型每维度含 score/scale/source/date/confidence）。
- `plugin/capability_norm.py` 提供 `percentile_scores()`：在候选池内按维计算 0-100 百分位；路由提示与 UI 展示都用百分位，避免 0-100 与 Elo 混比。
- 缺失维度不参与计算，JSON 里不出现 null 维度。

## 成本中心 UI

- `plugin/frontend/src/ui.js` 是唯一前端源码；`frontend/build.mjs` 产出 web（IIFE + `fetchJSON`）与 desktop（ESM + `ctx.rest`）两份产物。
- 两个宿主的 API 调用统一走 `api(path, opts)`（由 build 注入）；`Drawer` 是通用右侧抽屉容器（Esc / 遮罩关闭）。
