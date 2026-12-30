# 能力榜与数据口径

## 维度来源

| 维度 | 来源 | 量纲 | 说明 |
|---|---|---|---|
| `aa_briefcase` `automation_bench` `gdp_pdf` `frontier_code` `terminal_bench` `tb_science` `frontier_physics` `omniscience` `hle_diamond` | Artificial Analysis Intelligence Index v5.1.1 的 9 项原始评测 | 0-100 | 不聚合；逐项保留原始分 |
| `webdev` | LMArena WebDev | Elo | 人类盲投，前端/界面偏好 |
| `design` | DesignArena Website | Elo | 网站设计人类盲投；无分留空 |
| `cn` | SuperCLUE 中文通用总分（DataLearner 收录） | 0-100 | 权重放低：仅作次要参考，分类器提示里一般任务给 low |

## 归一

`capability_norm.percentile_scores` 把每个维度在**当前候选池**里换算成 0-100 百分位（并列取平均名次）：路由提示、UI 表格都用百分位；悬停可见原始分与池内名次。缺失维度不参与，不按 0 分处理。

## 刷新

- 插件内 `capability_refresh.py` 抓取上述来源并重建 `capability/matrix_public.json` + 上游缓存 `aa_dimensions.json`。
- 手动：成本中心「模型配置」页点「更新榜单」（`POST /api/plugins/quota-router/capability/refresh`，约 20-30 秒）。
- 自动：按 `capability_refresh_days` 设置周期刷新。
- 抓取失败时保留旧值并在响应 `errors` 中报告，不会把维度擦成 null。

## 已知局限

- 新模型上线早于榜单收录：例如 k3.2-flash 在 SuperCLUE 与 DesignArena 暂无分；缺分维度在路由判断时忽略。
- 本项目只搬运公开榜单数据用于个人/团队选型参考；各榜单的版权与使用条款归发布方所有。
