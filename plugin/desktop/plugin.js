import React from "react";
import { ROUTES_AREA, SIDEBAR_NAV_AREA } from "@hermes/plugin-sdk";

const h = React.createElement;
let __apiCtx = null;
const api = (p, o) => __apiCtx.rest(p, o);


  // 第三轮视觉重做：
  // - 主视觉只跟主题强调色走：--theme-midground（桌面宿主 midground=强调种子，见 themes/context.tsx）
  //   → --color-ring（桌面=dt-ring=c.ring 强调种子；web=midground 主题主色）→ --midground-base 兜底。
  //   不引用任何 --ui 系列宿主私有变量，不把 --color-primary（正文墨色语义）或 --color-accent（10% 混合面）当强调色。
  // - --color-success 全文件只在 .qr-dot--ok 状态点出现一次；标题/进度条/大数字绝不染绿。
  // - 页面自身不设背景/字体/外边距（宿主注入）；圆角由 --radius 派生；数字统一 tabular-nums。
  const CSS = `
.qr-cost-center {
  --qr-accent: var(--color-primary, var(--theme-primary, var(--midground, var(--midground-base, currentColor))));
  --qr-accent-ink: color-mix(in srgb, var(--qr-accent) 78%, var(--foreground, currentColor));
  --qr-accent-tint: color-mix(in srgb, var(--qr-accent) 11%, transparent);
  --qr-accent-line: color-mix(in srgb, var(--qr-accent) 28%, transparent);
  --qr-ink: inherit;
  --qr-muted: var(--color-muted-foreground, var(--midground));
  --qr-surface: var(--color-card, transparent);
  --qr-line: var(--color-border, color-mix(in srgb, currentColor 14%, transparent));
  --qr-radius: var(--radius, 8px);
  --qr-badge-radius: calc(var(--radius, 8px) * 0.5);
  --qr-ok: var(--color-success, var(--qr-accent));
  --qr-warn: var(--color-warning, currentColor);
  --qr-danger: var(--color-destructive, currentColor);
  --qr-track: color-mix(in srgb, var(--qr-muted) 34%, transparent);
  --qr-fill-spent: color-mix(in srgb, var(--qr-muted) 55%, transparent);
  --qr-hairline-top: inset 0 1px 0 color-mix(in srgb, currentColor 4%, transparent);
  --qr-scrim: color-mix(in srgb, #000 52%, transparent);
  --qr-drawer-bg: color-mix(in srgb, var(--color-background, var(--background, #0d1117)) 88%, var(--color-foreground, var(--foreground, #e6edf3)) 12%);
  --qr-dur-fast: 120ms;
  --qr-dur-base: 200ms;
  --qr-dur-exit: 160ms;
  --qr-dur-bar: 240ms;
  --qr-ease-out: cubic-bezier(0.22, 1, 0.36, 1);
  --qr-ease-exit: cubic-bezier(0.4, 0, 1, 1);
  box-sizing: border-box;
  color: inherit;
  display: grid;
  gap: 1.5rem;
  width: 100%;
  min-width: 0;
  text-align: left;
  font-variant-numeric: tabular-nums;
  line-height: 1.5;
  padding: 1.25rem clamp(1rem, 3vw, 2.25rem) 2.5rem;
}
.qr-cost-center *, .qr-cost-center *::before, .qr-cost-center *::after { box-sizing: border-box; }
.qr-cost-center > * { min-width: 0; }
.qr-cost-center h1, .qr-cost-center h2, .qr-cost-center h3, .qr-cost-center p { margin: 0; }
.qr-cost-center h1 { font-size: 24px; font-weight: 700; line-height: 1.25; letter-spacing: -0.02em; text-wrap: balance; }
.qr-cost-center h2 { font-size: 16px; font-weight: 650; line-height: 1.35; text-wrap: balance; }
.qr-cost-center h3 { font-size: 16px; font-weight: 650; line-height: 1.35; text-wrap: balance; }
.qr-cost-center button, .qr-cost-center select, .qr-cost-center input { font: inherit; }
.qr-cost-center button, .qr-cost-center select {
  height: 32px;
  min-height: 32px;
  border: 1px solid var(--qr-line);
  border-radius: var(--qr-badge-radius);
  background: var(--qr-surface);
  color: inherit;
  touch-action: manipulation;
}
.qr-cost-center button { cursor: pointer; padding:0.25rem 0.75rem; transition: border-color 120ms ease-out, background-color 120ms ease-out; }
.qr-cost-center button:disabled { cursor: wait; opacity: 0.5; }
.qr-cost-center select { appearance: none; -webkit-appearance: none; padding:0.25rem 1.75rem 0.25rem 0.5rem; cursor: pointer; }
.qr-select { position: relative; display: inline-flex; align-items: center; }
.qr-select::after {
  content: "";
  position: absolute;
  right: 11px;
  top: calc(50% - 4px);
  width: 6px;
  height: 6px;
  border-right: 1.5px solid var(--qr-muted);
  border-bottom: 1.5px solid var(--qr-muted);
  transform: rotate(45deg);
  pointer-events: none;
}
.qr-cost-center button:focus-visible, .qr-cost-center select:focus-visible, .qr-cost-center input:focus-visible, .qr-cost-center [tabindex]:focus-visible {
  outline: 2px solid var(--qr-accent);
  outline-offset: 2px;
}
.qr-cost-center .qr-btn--sm { height: 28px; min-height: 28px; padding:0.25rem 0.5rem; font-size: 12px; font-weight: 600; }
.qr-cost-center .qr-btn--xs { height: 22px; min-height: 22px; width: 22px; padding:0; font-size: 12px; font-weight: 700; line-height: 1; border-radius: var(--qr-badge-radius); color: var(--qr-muted); }
.qr-cost-center .qr-btn--text { height: auto; min-height: 24px; padding:0.25rem 0; border: 0; background: transparent; color: var(--qr-accent-ink); font-size: 12px; font-weight: 600; }
.qr-cost-center .qr-btn--text:hover:not(:disabled) { text-decoration: underline; }

/* 页头：标题 + 强调色标 + 更新时间与控制 */
.qr-header { display: flex; align-items: flex-end; justify-content: space-between; flex-wrap: wrap; gap:0.75rem 1.5rem; }
.qr-header__copy { display: grid; gap:0.5rem; min-width: min(100%, 240px); }
.qr-title-row { display: flex; align-items: center; gap:0.5rem; }
.qr-title-accent { flex: none; width: 4px; height: 24px; border-radius: var(--qr-badge-radius); background: var(--qr-accent); }
.qr-subtitle, .qr-muted { color: var(--qr-muted); }
.qr-subtitle { font-size: 13px; }
.qr-header__meta { display: flex; align-items: center; flex-wrap: wrap; gap:0.5rem; font-size: 12px; color: var(--qr-muted); }
.qr-header__sep::before { content: "·"; margin-right: 8px; color: var(--qr-muted); }
.qr-controls { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap:0.5rem; }
.qr-range { display: flex; align-items: center; gap:0.5rem; color: var(--qr-muted); font-size: 13px; }

/* 状态胶囊：统一 22px 高、统一圆角与内边距；语义色只在小胶囊与状态点出现 */
.qr-badge {
  display: inline-flex;
  align-items: center;
  gap:0.5rem;
  height: 22px;
  width: fit-content;
  max-width: 100%;
  padding:0 0.5rem;
  border-radius: var(--qr-badge-radius);
  color: inherit;
  background: color-mix(in srgb, currentColor 8%, transparent);
  font-size: 12px;
  font-weight: 600;
  line-height: 22px;
  white-space: nowrap;
}
.qr-dot { flex: none; width: 6px; height: 6px; border-radius: var(--qr-badge-radius); background: currentColor; }
.qr-dot--ok { background: var(--color-success); }
.qr-badge--success { color: inherit; background: color-mix(in srgb, var(--midground) 8%, transparent); }
.qr-badge--warning { color: var(--qr-warn); background: color-mix(in srgb, var(--qr-warn) 13%, transparent); }
.qr-badge--danger { color: var(--qr-danger); background: color-mix(in srgb, var(--qr-danger) 13%, transparent); }
.qr-badge--accent { color: var(--qr-accent-ink); background: var(--qr-accent-tint); }
.qr-badge--neutral { color: var(--qr-muted); background: color-mix(in srgb, currentColor 9%, transparent); }
.qr-tag { display: inline-flex; align-items: center; height: 22px; padding:0 0.5rem; border-radius: var(--qr-badge-radius); background: color-mix(in srgb, var(--qr-muted) 12%, transparent); color: var(--qr-muted); font-size: 12px; font-weight: 600; line-height: 22px; white-space: nowrap; }
.qr-tag--peak { color: var(--qr-warn); background: color-mix(in srgb, var(--qr-warn) 13%, transparent); }
.qr-tariff-row { display: flex; align-items: center; flex-wrap: wrap; gap: 0.5rem; font-size: 12px; color: var(--qr-muted); }
.qr-pricing { margin-top: 0.75rem; display: grid; gap: 0.25rem; min-width: 0; }
.qr-pricing .qr-credits__row { height: auto; min-height: 1.25rem; }
.qr-peak-split { display: grid; gap: 0.25rem; padding: 0.5rem 1rem; border-radius: var(--qr-badge-radius); background: color-mix(in srgb, var(--qr-muted) 8%, transparent); font-size: 12px; line-height: 1.6; min-width: 0; }
.qr-peak-split__saving { color: var(--qr-muted); }

/* 建议条：一行轻量 alert，长解释全部收进 tooltip */
.qr-recommendation {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap:0.25rem 0.5rem;
  min-height: 42px;
  padding:0.5rem 1rem;
  border: 1px solid var(--qr-line);
  border-left: 3px solid var(--qr-accent);
  border-radius: var(--qr-badge-radius);
  background: var(--qr-surface);
  font-size: 13px;
}
.qr-reco__label { color: var(--qr-muted); font-size: 12px; font-weight: 600; }
.qr-reco__name { color: var(--qr-accent-ink); font-size: 15px; font-weight: 700; }
.qr-reco__sep { color: var(--qr-muted); }
.qr-reco__next { color: inherit; font-weight: 650; }
.qr-reco__note { color: var(--qr-muted); font-size: 12px; }
.qr-reco__spacer { flex: 1 1 auto; }

.qr-notice { display: flex; align-items: flex-start; gap:0.5rem; padding:0.75rem 0.75rem; border-radius: var(--qr-badge-radius); color: inherit; background: color-mix(in srgb, var(--qr-muted) 9%, transparent); font-size: 12px; }
.qr-notice--warning { background: color-mix(in srgb, var(--qr-warn) 11%, transparent); }
.qr-notice--danger { background: color-mix(in srgb, var(--qr-danger) 11%, transparent); }
.qr-notice__symbol { flex: 0 0 auto; font-weight: 700; }
.qr-notice .qr-muted { font-size: 12px; }

.qr-section { display: grid; gap: 1rem; min-width: 0; }
.qr-section__head { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap:0.25rem 0.75rem; }
.qr-section__title { display: inline-flex; align-items: center; gap:0.5rem; }
.qr-section__hint { color: var(--qr-muted); font-size: 12px; }

/* 四家额度卡：A 厂商+状态 → B 核心数字+副数据 → C 单条进度+两端标注 → D 查看明细 */
.qr-provider-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 270px), 1fr)); gap: 1rem; align-items: stretch; }
.qr-provider-card { display: flex; flex-direction: column; min-width: 0; padding: 1rem 1.125rem; border: 1px solid var(--qr-line); border-radius: var(--qr-radius); background: var(--qr-surface); box-shadow: inset 0 1px 0 color-mix(in srgb, currentColor 4%, transparent); }
.qr-provider-card[data-preferred="true"] { box-shadow: inset 0 2px 0 var(--qr-accent); }
.qr-provider-card__head { display: flex; align-items: center; justify-content: space-between; gap:0.5rem; min-height: 24px; }
.qr-provider-card__title { display: flex; align-items: baseline; gap:0.5rem; min-width: 0; }
.qr-provider-card__title h3 { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.qr-provider-kind { flex: none; color: var(--qr-muted); font-size: 12px; }

.qr-provider-main { margin-top: 16px; display: flex; align-items: flex-end; justify-content: space-between; gap:0.5rem 0.75rem; }
.qr-provider-main__label { color: var(--qr-muted); font-size: 12px; }
.qr-provider-main__value { display: block; margin-top: 2px; font-size: 36px; font-weight: 700; line-height: 1.1; letter-spacing: -0.025em; color: inherit; font-variant-numeric: tabular-nums; }
.qr-provider-main__value[data-tier="high"] { color: var(--qr-warn); }
.qr-provider-main__value[data-tier="full"] { color: var(--qr-danger); }
.qr-provider-main__sub { display: grid; justify-items: end; gap:0.25rem; text-align: right; }
.qr-provider-main__remaining { font-size: 18px; font-weight: 700; line-height: 1.2; letter-spacing: -0.01em; color: inherit; font-variant-numeric: tabular-nums; }
.qr-provider-main__remaining[data-tier="full"] { color: var(--qr-danger); }
.qr-provider-main__remaining[data-tier="high"] { color: var(--qr-warn); }
.qr-provider-main__subnote { font-size: 12px; color: var(--qr-muted); }

.qr-windows { margin-top: 16px; display: grid; gap:0.5rem; }
.qr-window { display: grid; gap:0.5rem; min-width: 0; }
.qr-window__top { display: flex; align-items: baseline; justify-content: space-between; gap:0.5rem; font-size: 12px; }
.qr-window__name { color: var(--qr-muted); font-weight: 600; }
.qr-window__name strong { color: inherit; font-weight: 650; }
.qr-window__used { font-weight: 650; white-space: nowrap; color: inherit; }
.qr-window__used[data-tier="high"] { color: var(--qr-warn); }
.qr-window__used[data-tier="full"] { color: var(--qr-danger); }
.qr-track { height: 8px; overflow: hidden; border-radius: var(--qr-badge-radius); background: color-mix(in srgb, var(--qr-muted) 22%, transparent); }
.qr-track > span { display: block; height: 100%; min-width: 0; border-radius: inherit; background: var(--qr-accent); }
.qr-track[data-usage="high"] > span { background: var(--qr-warn); }
.qr-track[data-usage="full"] > span { background: var(--qr-danger); }
.qr-track--sm { height: 4px; flex: 0 1 96px; }

.qr-reset-row { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: nowrap; gap:0.5rem; min-height: 20px; font-size: 12px; color: var(--qr-muted); }
.qr-reset-row span:first-child { flex: none; }
.qr-reset-row span:last-child { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: inherit; font-weight: 600; text-align: right; }

/* 积分摘要（每卡固定在 C 段下方，结构一致；长说明只在明细里） */
.qr-credits { margin-top: 1rem; display: grid; gap: 0.5rem; }
.qr-credits__row { display: flex; align-items: center; justify-content: space-between; flex-wrap: nowrap; gap:0.5rem; height: 22px; min-width: 0; font-size: 12px; color: var(--qr-muted); }
.qr-credits__row > span:first-child { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.qr-credits__value { flex: none; color: inherit; font-size: 12px; font-weight: 650; white-space: nowrap; font-variant-numeric: tabular-nums; }
.qr-credits__note { color: var(--qr-muted); font-size: 12px; line-height: 1.55; }
.qr-credits__link { flex: none; color: inherit; font-size: 12px; font-weight: 600; text-decoration: underline; text-decoration-color: var(--qr-muted); text-underline-offset: 3px; white-space: nowrap; }
.qr-credits__link:hover { text-decoration: underline; }
.qr-credits__sub { display: inline-flex; align-items: center; gap:0.5rem; flex-wrap: wrap; }

/* D 段：明细触发器紧随 C/积分段，四卡同位；展开面板位于触发器下方，不推高触发器 */
.qr-card-foot { margin-top: 1rem; display: grid; gap: 0.75rem; }
.qr-card-foot--fixed { margin-top: auto; }
.qr-detail-trigger { display: flex; align-items: center; justify-content: space-between; width: 100%; padding:0.25rem 0.5rem !important; background: transparent !important; color: var(--qr-muted) !important; font-size: 12px; font-weight: 600; }
.qr-detail-trigger:hover { color: inherit !important; border-color: var(--qr-muted) !important; }
.qr-card-actions { display: flex; align-items: center; gap: 8px; }
.qr-card-actions .qr-detail-trigger { flex: 1 1 auto; }
.qr-console-link { flex: 0 0 auto; padding: 0.25rem 0.5rem; border: 1px solid var(--qr-line); border-radius: 6px; color: var(--qr-muted); font-size: 12px; font-weight: 600; text-decoration: none; white-space: nowrap; }
.qr-console-link:hover { color: inherit; border-color: var(--qr-muted); }
.qr-detail-trigger[aria-expanded="true"] { color: inherit !important; border-color: var(--qr-muted) !important; background: color-mix(in srgb, var(--qr-muted) 10%, transparent) !important; }
.qr-chevron { display: inline-block; font-size: 12px; line-height: 1; transition: transform 120ms ease-out; }
.qr-detail-trigger[aria-expanded="true"] .qr-chevron { transform: rotate(180deg); }
.qr-detail-panel { display: grid; gap: 0.75rem; padding: 0.75rem 1rem; border-radius: var(--qr-badge-radius); background: color-mix(in srgb, var(--qr-muted) 6%, transparent); }
.qr-detail-list { display: grid; }
.qr-detail-row { display: flex; flex-wrap: nowrap; align-items: baseline; justify-content: space-between; gap: 0.75rem; min-height: 2rem; padding: 0.25rem 0; font-size: 12px; }
.qr-detail-row:last-child { border-bottom: 0; }
.qr-detail-row > span:first-child { flex: none; white-space: nowrap; color: var(--qr-muted); }
.qr-detail-row > span:last-child { min-width: 0; font-weight: 650; text-align: right; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.qr-detail-block { display: grid; gap:0.5rem; }

/* 三层花费概览 */
.qr-summary-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap:1rem; }
.qr-summary-grid > .qr-notice { grid-column: 1 / -1; }
.qr-metric { display: flex; flex-direction: column; gap: 0.75rem; min-width: 0; padding: 1rem 1.125rem; border: 1px solid var(--qr-line); border-radius: var(--qr-radius); background: var(--qr-surface); }
.qr-metric__head { display: flex; align-items: center; justify-content: space-between; gap:0.5rem; }
.qr-metric__head h3 { font-size: 14px; font-weight: 650; }
.qr-metric__main { display: grid; gap:0.25rem; }
.qr-metric__label { color: var(--qr-muted); font-size: 12px; }
.qr-metric__value { font-size: 28px; font-weight: 700; line-height: 1.2; letter-spacing: -0.02em; font-variant-numeric: tabular-nums; }
.qr-metric__compare { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: 0.25rem 0.75rem; font-size: 12px; }
.qr-metric__compare-value { font-weight: 650; text-align: right; overflow-wrap: anywhere; }

/* 用量明细：真实表格 + 选中态走主题强调色 */
.qr-breakdown { min-width: 0; display: grid; gap:0.75rem; }
.qr-tabs { display: flex; flex-wrap: wrap; gap:0.25rem; width: fit-content; max-width: 100%; padding:0.25rem; border: 1px solid var(--qr-line); border-radius: var(--qr-badge-radius); background: var(--qr-surface); }
.qr-cost-center .qr-tabs button { height: 28px; min-height: 28px; padding:0.25rem 0.75rem; border: 1px solid transparent; border-radius: var(--qr-badge-radius); background: transparent; color: var(--qr-muted); font-size: 12px; font-weight: 600; }
.qr-cost-center .qr-tabs button[aria-selected="true"] { background: var(--qr-accent-tint); color: var(--qr-accent-ink); border-color: var(--qr-accent-line); font-weight: 700; }
.qr-table-wrap { max-width: 100%; overflow-x: auto; border: 1px solid var(--qr-line); border-radius: var(--qr-radius); background: var(--qr-surface); }
.qr-table { width: 100%; min-width: 640px; border-collapse: collapse; font-size: 13px; }
.qr-table th:first-child { width: 22%; }
.qr-table th, .qr-table td { height: 44px; padding: 0.75rem 1rem; border-bottom: 1px solid var(--qr-line); text-align: left; vertical-align: middle; }
.qr-table th { height: 40px; padding: 0.75rem 1rem; color: var(--qr-muted); font-size: 12px; font-weight: 600; white-space: nowrap; background: color-mix(in srgb, var(--qr-muted) 5%, transparent); }
.qr-table tbody tr:last-child td { border-bottom: 0; }
.qr-table tbody tr:hover td { background: color-mix(in srgb, var(--qr-accent) 5%, transparent); }
.qr-table .qr-number { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.qr-table-note { color: var(--qr-muted); font-size: 12px; }
.qr-empty { display: grid; justify-items: start; gap:0.25rem; padding:0.75rem 0; color: var(--qr-muted); font-size: 13px; }
.qr-empty strong { color: inherit; font-size: 14px; }

/* 调用链与决策审计：表头 + 对齐网格行 + 选中行左侧强调条 */
.qr-decision-table { border: 1px solid var(--qr-line); border-radius: var(--qr-radius); background: var(--qr-surface); overflow: hidden; }
.qr-decision-head { display: grid; grid-template-columns: 96px minmax(160px, 1fr) 132px 176px 124px 64px 136px; gap: 0.75rem; align-items: center; padding: 0.75rem 1rem; font-size: 12px; font-weight: 600; color: var(--qr-muted); background: color-mix(in srgb, var(--qr-muted) 5%, transparent); border-bottom: 1px solid var(--qr-line); }
.qr-decision-head span:last-child { text-align: right; }
.qr-decision-list { display: grid; min-width: 0; }
.qr-decision-item { min-width: 0; }
.qr-decision-item:not(:last-child) { border-bottom: 1px solid color-mix(in srgb, var(--qr-line) 65%, transparent); }
.qr-cost-center .qr-decision-row { display: grid; grid-template-columns: 96px minmax(160px, 1fr) 132px 176px 124px 64px 136px; gap: 0.75rem; align-items: center; width: 100%; min-width: 0; max-width: 100%; height: auto; min-height: 56px; padding: 0.75rem 1rem; border: 0; border-radius: 0; background: transparent; color: inherit; text-align: left; font-size: 13px; }
.qr-cost-center .qr-decision-row[aria-expanded="true"] { background: var(--qr-accent-tint); box-shadow: inset 3px 0 0 var(--qr-accent); }
.qr-decision-row__time { color: var(--qr-muted); font-size: 12px; white-space: nowrap; font-variant-numeric: tabular-nums; }
.qr-decision-row__goal { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.qr-decision-row__model { display: flex; align-items: baseline; gap:0.5rem; min-width: 0; }
.qr-decision-row__model strong { font-weight: 650; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.qr-decision-row__model span { flex: none; color: var(--qr-muted); font-size: 12px; }
.qr-decision-row__dim { display: flex; flex-wrap: wrap; gap:0.25rem; min-width: 0; }
.qr-decision-row__elapsed { color: var(--qr-muted); font-size: 12px; white-space: nowrap; text-align: right; font-variant-numeric: tabular-nums; }
.qr-decision-row__marks { display: flex; align-items: center; flex-wrap: nowrap; gap:0.25rem; justify-content: flex-end; white-space: nowrap; }

.qr-drilldown { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1.25rem 1.5rem; min-width: 0; max-width: 100%; margin: 0.25rem 0 0.5rem; padding: 1rem 1.125rem; border: 1px solid var(--qr-line); border-radius: var(--qr-badge-radius); background: color-mix(in srgb, var(--qr-muted) 7%, transparent); }
.qr-drilldown__section { display: grid; align-content: start; gap:0.5rem; min-width: 0; }
.qr-drilldown__section--wide { grid-column: 1 / -1; }
.qr-drilldown__title { font-size: 13px; font-weight: 700; color: inherit; }
.qr-drilldown__note { color: var(--qr-muted); font-size: 12px; line-height: 1.55; }
.qr-dim-row { display: grid; grid-template-columns: 68px 34px minmax(0, 1fr) 64px; gap:0.5rem; align-items: center; font-size: 12px; min-height: 24px; }
.qr-dim-row__num { color: var(--qr-muted); font-size: 12px; white-space: nowrap; text-align: right; font-variant-numeric: tabular-nums; }
.qr-dim-row__prob { display: flex; align-items: center; gap:0.5rem; min-width: 0; }
.qr-dim-row__prob span:last-child { color: var(--qr-muted); font-size: 12px; white-space: nowrap; }
.qr-candidate { display: grid; gap: 0.25rem; padding: 0.5rem 0; font-size: 12px; }
.qr-candidate + .qr-candidate { margin-top: 0.25rem; padding-top: 0.5rem; }
.qr-candidate__head { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap:0.25rem 0.75rem; }
.qr-candidate__name { display: inline-flex; align-items: center; flex-wrap: wrap; gap:0.5rem; min-width: 0; font-weight: 650; overflow-wrap: anywhere; }
.qr-candidate__name span { color: var(--qr-muted); font-size: 12px; font-weight: 400; }
.qr-candidate__cost { white-space: nowrap; font-size: 12px; color: var(--qr-muted); }
.qr-candidate__why { color: var(--qr-muted); font-size: 12px; }
.qr-kv { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: 0.25rem 0.75rem; min-height: 1.75rem; padding: 0.25rem 0; font-size: 12px; }
.qr-kv > span:first-child { color: var(--qr-muted); }
.qr-kv > span:last-child { font-weight: 600; overflow-wrap: anywhere; text-align: right; }
.qr-feedback { display: grid; gap:0.5rem; }
.qr-feedback__actions { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap:0.5rem; }
.qr-feedback__choices { display: inline-flex; align-items: center; gap:0.5rem; }
.qr-cost-center .qr-feedback__actions button[aria-pressed="true"] { border-color: var(--qr-muted); background: color-mix(in srgb, var(--qr-muted) 18%, transparent); color: inherit; font-weight: 700; }
.qr-note-input { width: 100%; height: 32px; min-height: 32px; padding:0.25rem 0.5rem; border: 1px solid var(--qr-line); border-radius: var(--qr-badge-radius); background: var(--qr-surface); color: inherit; font-size: 12px; }
.qr-feedback__status { font-size: 12px; color: var(--qr-muted); }
.qr-feedback__status[data-tone="danger"] { color: var(--qr-danger); }
.qr-feedback__status[data-tone="success"] { color: var(--qr-muted); }
.qr-raw { grid-column: 1 / -1; }
.qr-raw summary { cursor: pointer; min-height: 24px; font-size: 12px; color: var(--qr-muted); }
.qr-raw pre { margin: 6px 0 0; padding:0.5rem; border: 1px solid var(--qr-line); border-radius: var(--qr-badge-radius); background: var(--qr-surface); font-family: var(--theme-font-mono, ui-monospace, monospace); font-size: 12px; line-height: 1.5; overflow-x: auto; white-space: pre; }
.qr-footnote { display: grid; gap:0.25rem; color: var(--qr-muted); font-size: 12px; }
.qr-decision-row__outcome { display: flex; flex-direction: column; align-items: flex-start; gap: 0.25rem; min-width: 0; max-width: 100%; font-size: 12px; }
.qr-consistency--ok { color: inherit; font-weight: 600; font-size: 12px; }
.qr-consistency--warn { color: var(--qr-warn); font-weight: 600; font-size: 12px; overflow-wrap: anywhere; }
.qr-conflict-note { color: var(--qr-muted); font-size: 12px; line-height: 1.3; text-decoration: underline; text-decoration-style: dotted; text-underline-offset: 0.2rem; cursor: help; }
.qr-outcome-summary { display: flex; align-items: baseline; flex-wrap: wrap; gap: 0.5rem 1.25rem; padding: 0.25rem 0 0.5rem; font-size: 12px; min-width: 0; }
.qr-outcome-summary__item { font-variant-numeric: tabular-nums; }
.qr-outcome-summary__item strong { font-weight: 700; }
.qr-outcome-summary__note { flex-basis: 100%; color: var(--qr-muted); font-size: 12px; }
.qr-drilldown__warning { color: var(--qr-warn); font-size: 12px; overflow-wrap: anywhere; }
.qr-sr-only { position: absolute; width: 1px; height: 1px; padding:0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }

@media (hover: hover) and (pointer: fine) {
  .qr-cost-center button:hover:not(:disabled), .qr-cost-center select:hover { border-color: var(--qr-accent-line); }
  .qr-cost-center .qr-btn--text:hover:not(:disabled) { border-color: transparent; }
  .qr-decision-row:hover { background: color-mix(in srgb, var(--qr-accent) 6%, transparent); }
}
@media (max-width: 1100px) {
  .qr-decision-head { display: none; }
  .qr-cost-center .qr-decision-row { display: flex; flex-wrap: wrap; gap:0.25rem 0.75rem; }
  .qr-decision-row__goal { flex: 1 1 100%; order: -1; }
  .qr-decision-row__elapsed { text-align: left; }
  .qr-decision-row__outcome { flex-direction: row; align-items: center; flex-wrap: wrap; }
  .qr-decision-row__marks { margin-left: auto; }
}
@media (max-width: 900px) {
  .qr-summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .qr-summary-grid > .qr-metric:nth-child(3) { grid-column: 1 / -1; }
  .qr-drilldown { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 560px) {
  .qr-summary-grid { grid-template-columns: minmax(0, 1fr); }
  .qr-summary-grid > .qr-metric:nth-child(3) { grid-column: auto; }
  .qr-dim-row { grid-template-columns: 56px 30px minmax(0, 1fr); gap:0.5rem; }
}
@media (max-width: 520px) {
  .qr-controls { width: 100%; justify-content: flex-start; }
  .qr-range { flex: 1 1 170px; }
  .qr-range .qr-select { flex: 1; min-width: 0; }
  .qr-range select { width: 100%; min-width: 0; }
}
@media (prefers-reduced-motion: reduce) {
  .qr-cost-center *, .qr-cost-center *::before, .qr-cost-center *::after {
    animation: none;
    transform: none;
    transition-property: opacity, color, background-color, border-color;
    transition-duration: 150ms;
  }
}


/* ===== 主导航 / 卡片抽屉 / 设置页 ===== */
.qr-subtitle { margin: 14px 0 8px; font-size: 13px; font-weight: 600; letter-spacing: .02em; }
  .qr-model-group { margin-bottom: 10px; }
  .qr-model-group__title { font-size: 12px; color: var(--qr-muted); margin-bottom: 6px; }
  .qr-model-list { display: flex; flex-wrap: wrap; gap: 8px; }
  .qr-model-toggle { display: inline-flex; align-items: center; gap: 8px; padding: 6px 10px; border-radius: 8px; border: 1px solid var(--qr-line); background: transparent; color: inherit; cursor: pointer; font: inherit; }
  .qr-model-toggle[data-enabled="true"] { border-color: var(--qr-accent); background: var(--qr-accent-tint); }
  .qr-model-toggle__box { width: 14px; height: 14px; border-radius: 3px; border: 1px solid var(--qr-line); display: inline-flex; align-items: center; justify-content: center; font-size: 11px; line-height: 1; }
  .qr-model-toggle[data-enabled="true"] .qr-model-toggle__box { background: var(--qr-accent); border-color: var(--qr-accent); color: var(--color-background, #0b0f14); }
  .qr-model-toggle__price { color: var(--qr-muted); font-size: 12px; }
  
.qr-primary-nav { position: sticky; top: 0; z-index: 20; display: flex; gap: 0.25rem; padding: 0.25rem; overflow-x: auto; background: var(--qr-surface, Canvas); border: 1px solid var(--qr-line); border-radius: var(--qr-radius); scrollbar-width: none; }
.qr-primary-nav::-webkit-scrollbar { display: none; }
.qr-primary-nav__tab { height: 28px; min-height: 28px; padding: 0 0.75rem; border: 1px solid transparent; border-radius: var(--qr-badge-radius); background: transparent; color: var(--qr-muted); font-size: 12px; font-weight: 600; white-space: nowrap; cursor: pointer; }
.qr-primary-nav__tab:hover { color: inherit; background: color-mix(in srgb, currentColor 6%, transparent); }
.qr-primary-nav__tab[aria-selected="true"] { color: var(--qr-accent-ink); background: var(--qr-accent-tint); border-color: var(--qr-accent-line); font-weight: 700; }
.qr-drawer-overlay { position: fixed; inset: 0; z-index: 9990; display: flex; justify-content: flex-end; background: var(--qr-scrim); backdrop-filter: blur(2px); }
.qr-drawer { width: min(560px, 100vw); height: 100%; display: flex; flex-direction: column; background: var(--qr-drawer-bg); color: inherit; border-left: 1px solid var(--qr-line); box-shadow: -24px 0 64px color-mix(in srgb, #000 42%, transparent); }
.qr-drawer__head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding: 16px 20px; border-bottom: 1px solid var(--qr-line); background: color-mix(in srgb, currentColor 3%, transparent); }
.qr-drawer__titles { display: grid; gap: 2px; min-width: 0; }
.qr-drawer__title { font-size: 16px; font-weight: 650; line-height: 1.35; }
.qr-drawer__subtitle { font-size: 12px; color: var(--qr-muted); line-height: 1.45; overflow-wrap: anywhere; }
.qr-drawer__close { flex: 0 0 auto; width: 30px; height: 30px; display: inline-flex; align-items: center; justify-content: center; border: 1px solid transparent; border-radius: 8px; background: transparent; color: var(--qr-muted); font-size: 20px; line-height: 1; cursor: pointer; }
.qr-drawer__close:hover { color: inherit; border-color: var(--qr-line); background: color-mix(in srgb, currentColor 8%, transparent); }
.qr-drawer__body { flex: 1 1 auto; min-height: 0; overflow: auto; display: grid; gap: 14px; align-content: start; padding: 16px 20px 24px; }
.qr-drawer__foot { padding: 12px 20px; border-top: 1px solid var(--qr-line); display: flex; gap: 8px; justify-content: flex-end; }
.qr-overview-link { margin: 0; }
@media (max-width: 780px) {
  .qr-drawer-overlay { align-items: flex-end; }
  .qr-drawer { width: 100%; height: min(88vh, 760px); border-left: 0; border-top: 1px solid var(--qr-line); border-radius: 16px 16px 0 0; }
}

/* 百炼重新授权弹窗：复用 --qr-* 主题变量，自动跟随深浅色 */
.qr-reauth-overlay { position: fixed; inset: 0; z-index: 9999; display: flex; align-items: center; justify-content: center; padding: 16px; background: color-mix(in srgb, #000 52%, transparent); }
.qr-reauth-modal { width: 100%; max-width: 440px; display: grid; gap: 0.75rem; padding: 1rem 1.125rem 1.125rem; border-radius: var(--qr-radius, 10px); border: 1px solid var(--qr-line, var(--color-border, color-mix(in srgb, currentColor 18%, transparent))); background: var(--qr-surface, var(--color-card, Canvas)); color: inherit; font-size: 13px; line-height: 1.6; box-shadow: 0 18px 48px color-mix(in srgb, #000 45%, transparent); }
.qr-reauth-modal__head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.qr-reauth-modal__title { font-weight: 650; font-size: 14px; }
.qr-reauth-modal__close { border: 0; background: transparent; color: var(--qr-muted, inherit); font-size: 18px; line-height: 1; cursor: pointer; padding: 2px 6px; border-radius: 6px; }
.qr-reauth-modal__close:hover { color: inherit; background: color-mix(in srgb, currentColor 10%, transparent); }
.qr-reauth-desc { margin: 0; color: var(--qr-muted, inherit); font-size: 12.5px; }
.qr-reauth-link { color: var(--qr-accent, var(--color-ring, currentColor)); font-size: 12px; text-decoration: underline; text-underline-offset: 2px; width: fit-content; }
.qr-reauth-textarea { width: 100%; min-height: 64px; padding: 8px 10px; resize: vertical; border-radius: calc(var(--qr-radius, 10px) * 0.6); border: 1px solid var(--qr-line, var(--color-border, color-mix(in srgb, currentColor 18%, transparent))); background: color-mix(in srgb, currentColor 4%, transparent); color: inherit; font: inherit; font-size: 12px; }
.qr-reauth-textarea::placeholder { color: var(--qr-muted, currentColor); opacity: 0.65; }
.qr-reauth-err { color: var(--qr-danger, currentColor); font-size: 12px; }
.qr-reauth-actions { display: flex; align-items: center; justify-content: flex-end; gap: 8px; flex-wrap: wrap; }
.qr-reauth-actions__spacer { margin-right: auto; }
.qr-reauth-btn { display: inline-flex; align-items: center; justify-content: center; height: 28px; padding: 0 10px; border-radius: calc(var(--qr-radius, 8px) * 0.5); cursor: pointer; border: 1px solid var(--qr-line, var(--color-border, color-mix(in srgb, currentColor 18%, transparent))); background: transparent; color: inherit; font-size: 12px; font-weight: 600; }
.qr-reauth-btn:hover { background: color-mix(in srgb, currentColor 8%, transparent); }
.qr-reauth-btn--primary { border-color: var(--qr-accent-line, var(--qr-accent, var(--color-ring, currentColor))); background: var(--qr-accent-tint, color-mix(in srgb, var(--qr-accent, var(--color-ring, currentColor)) 14%, transparent)); }
.qr-reauth-btn--primary:hover { background: color-mix(in srgb, var(--qr-accent, var(--color-ring, currentColor)) 22%, transparent); }
.qr-reauth-btn:disabled { opacity: 0.45; cursor: default; }
`;

  const PROVIDER_NAMES = {
    kimi: "Kimi",
    minimax: "MiniMax",
    bailian: "百炼",
    deepseek: "DeepSeek",
    other: "其他 / 未归类",
  };
  const PROVIDER_SHORT = {
    "alibaba-token-plan-cn": "百炼",
    "kimi-coding": "Kimi",
    "minimax-cn": "MiniMax",
    deepseek: "DeepSeek",
  };
  const DIM_LABELS = {
    aa_briefcase: "知识工作", automation_bench: "自动化", gdp_pdf: "长文档",
    frontier_code: "仓库代码", terminal_bench: "终端", tb_science: "科研终端",
    frontier_physics: "物理科研", omniscience: "知识准确", hle_diamond: "高难推理",
    webdev: "WebDev",
    // 历史记录兼容标签（旧 4 类 / 旧 7 维）
    design: "设计", frontend: "前端",
    knowledge_work: "知识工作", coding: "编程", science: "科学", general: "通用",
    long_agentic: "长链任务", reasoning: "推理", browser: "浏览器",
    data_analysis: "数据分析", research: "研究",
  };
  const DIM_ORDER = ["aa_briefcase", "automation_bench", "gdp_pdf", "frontier_code", "terminal_bench", "tb_science", "frontier_physics", "omniscience", "hle_diamond", "webdev"];
  function dimOrderFor(dims) {
    const keys = Object.keys(dims || {});
    const known = DIM_ORDER.filter((d) => keys.indexOf(d) !== -1);
    return known.length ? known : keys;
  }
  const LEVEL_LABELS = { low: "低", medium: "中", high: "高" };
  const DECISION_NOTES = [
    "换家事件由本插件的 provider 钩子记录；未启用该插件的环境不会产生记录。",
    "本列表只记录经过能力路由的委派任务；主对话与走静态路由的调用不会出现在这里。",
  ];
  const SWITCH_WINDOW_MS = 10 * 60 * 1000;
  const integerFormatter = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 0 });

  function formatInteger(value) {
    return typeof value === "number" && Number.isFinite(value) ? integerFormatter.format(value) : "—";
  }

  function formatPercent(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "—";
    const clamped = Math.max(0, Math.min(100, value));
    if (clamped <= 0) return "0%";
    if (clamped >= 100) return "100%";
    if (clamped < 0.005) return "<0.01%";
    if (clamped >= 99.995) return "≈100%";
    return `${new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(clamped)}%`;
  }

  function formatMoney(value, currency) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "未知";
    return new Intl.NumberFormat("zh-CN", {
      style: "currency",
      currency,
      currencyDisplay: "code",
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value);
  }

  function formatDateTime(value) {
    if (!value) return "时间未知";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "时间未知";
    return new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    }).format(date);
  }

  function formatResetTime(value) {
    if (!value) return "时间未知";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "时间未知";
    return new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      month: "numeric",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    }).format(date);
  }

  function formatClock(value) {
    if (!value) return "时间未知";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "时间未知";
    return new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(date);
  }

  function formatElapsed(ms) {
    if (typeof ms !== "number" || !Number.isFinite(ms)) return "耗时未知";
    return ms < 1000 ? `${Math.round(ms * 10) / 10} ms` : `${(ms / 1000).toFixed(2)} s`;
  }

  function providerShort(value) {
    return PROVIDER_SHORT[value] || value || "厂商未知";
  }

  function decisionId(record) {
    if (record && typeof record.id === "string" && record.id) return record.id;
    const text = `${(record && record.ts) || ""}\u0000${(record && record.goal) || ""}`;
    const bytes = unescape(encodeURIComponent(text));
    let hash = 0x811c9dc5;
    for (let i = 0; i < bytes.length; i++) {
      hash ^= bytes.charCodeAt(i);
      hash = Math.imul(hash, 0x01000193) >>> 0;
    }
    return `d-${hash.toString(16).padStart(8, "0")}`;
  }

  function Badge({ tone = "neutral", symbol, dot, children, title }) {
    return h("span", { className: `qr-badge qr-badge--${tone}`, title: title || undefined },
      dot ? h("span", { className: `qr-dot ${dot === "ok" ? "qr-dot--ok" : ""}`, "aria-hidden": "true" }) : null,
      symbol ? h("span", { "aria-hidden": "true" }, symbol) : null, children);
  }

  function Notice({ tone = "neutral", title, children }) {
    return h("div", { className: `qr-notice qr-notice--${tone}`, role: tone === "danger" ? "alert" : "status" },
      h("span", { className: "qr-notice__symbol", "aria-hidden": "true" }, tone === "danger" ? "×" : tone === "warning" ? "!" : "i"),
      h("div", null, title && h("strong", null, title), title ? h("div", { className: "qr-muted" }, children) : children));
  }

  function EmptyState({ title, children }) {
    return h("div", { className: "qr-empty" }, h("strong", null, title), h("div", null, children));
  }

  function staleInfo(overview, health) {
    const collector = health && health.collector ? health.collector : {};
    const stale = Boolean((overview && overview.stale) || collector.stale);
    const asOf = (overview && overview.as_of) || collector.as_of;
    return { stale, asOf };
  }

  function fallbackCopy(text, done) {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try { document.execCommand("copy"); done(); } catch (err) { /* 复制失败不阻塞界面 */ }
    document.body.removeChild(area);
  }

  function pickNextCandidate(selection) {
    const ranking = Array.isArray(selection.ranking) ? selection.ranking : [];
    const pool = ranking.length > 1 ? ranking.slice(1) :
      selection.next_candidate ? [selection.next_candidate] : [];
    const withRoom = pool.find((item) => item && typeof item.remaining_percent === "number" &&
      item.remaining_percent > 0 && !item.predicted_exhausted);
    return withRoom || pool[0] || null;
  }

  // 顶部建议条：一行轻量 alert，长口径与判定说明只放在 title tooltip。
  function Recommendation({ selection }) {
    const [copied, setCopied] = React.useState(false);
    const preferred = selection && selection.preferred;
    const tooltip = "先用已付费、余量更多的订阅，按量付费居后。「疑似用满/到顶」只是额度比例到顶的信号，仍可能正常调用；「已耗尽」指厂商已以 HTTP 429 等明确额度响应拒绝请求。";
    if (!preferred) {
      return h("section", { className: "qr-recommendation", "aria-label": "用量建议", title: tooltip },
        h("span", { className: "qr-reco__label" }, "建议"),
        h("span", { className: "qr-muted" }, "暂时无法给出首选：至少需要一家的可用额度快照。"));
    }
    const next = pickNextCandidate(selection);
    const nextExhausted = Boolean(next && (next.predicted_exhausted ||
      (typeof next.remaining_percent === "number" && next.remaining_percent <= 0)));
    const nextNote = !next ? "" : next.remaining_percent == null ? "按量付费，随用随付" :
      nextExhausted ? "额度到顶，仍可调用" : "仍有余量，可作后备";
    function copyName() {
      const done = () => { setCopied(true); setTimeout(() => setCopied(false), 1600); };
      if (typeof navigator !== "undefined" && navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(preferred.name).then(done).catch(() => fallbackCopy(preferred.name, done));
      } else {
        fallbackCopy(preferred.name, done);
      }
    }
    return h("section", { className: "qr-recommendation", "aria-label": "用量建议", title: tooltip },
      h("span", { className: "qr-reco__label" }, "建议优先用"),
      h("strong", { className: "qr-reco__name" }, preferred.name),
      next && h(React.Fragment, null,
        h("span", { className: "qr-reco__sep", "aria-hidden": "true" }, "·"),
        h("span", { className: "qr-reco__note" }, nextExhausted ? "备用候选" : "下一候选"),
        h("span", { className: "qr-reco__next" }, next.name),
        nextNote && h("span", { className: "qr-reco__note" }, nextNote)),
      h("span", { className: "qr-reco__spacer" }),
      h("button", { type: "button", className: "qr-btn--sm", onClick: copyName, "aria-label": `复制${preferred.name}` },
        copied ? "已复制 ✓" : "复制"),
      h("button", { type: "button", className: "qr-btn--xs", "aria-label": "判定说明", title: tooltip }, "?"));
  }

  // 三档健康状态：ok（健康）/ high（警戒）/ full（耗尽）。卡片大数字、进度条、胶囊同档联动。
  function usageTier(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "normal";
    if (value >= 99.5) return "full";
    if (value >= 85) return "high";
    return "normal";
  }

  function quotaStatus(card, usedPercent) {
    if (card.error || card.status === "error") {
      const hasValue = card.remaining_percent != null || (card.balance && card.balance.amount_cny != null);
      return { tier: "error", badgeTone: "danger", symbol: "×", dot: null, label: hasValue ? "快照不完整" : "采集失败",
        detail: hasValue ? "部分数据未能读取，已显示可读内容。" : "请检查该厂商的采集任务后重试。" };
    }
    if (card.kind === "payg") {
      const tier = usageTier(usedPercent);
      if (card.balance && card.balance.usable === true && tier === "normal") {
        return { tier: "normal", badgeTone: "success", symbol: null, dot: "ok", label: "余额可用", detail: "按实际用量产生现金支出。" };
      }
      if (tier !== "normal") {
        return { tier, badgeTone: tier === "full" ? "danger" : "warning", symbol: "!", dot: null,
          label: tier === "full" ? "日限额到顶" : "接近日限额", detail: "按今日现金支出 / 今日限额计算。" };
      }
      return { tier: "high", badgeTone: "warning", symbol: "!", dot: null, label: "余额状态需确认", detail: "请检查账户余额与可用状态。" };
    }
    const tier = usageTier(usedPercent);
    if (tier === "full" || card.plan_exhausted === true) {
      const usedPct = typeof usedPercent === "number" ? usedPercent : 100;
      const isFull = usedPct >= 99.5 || card.plan_exhausted === true;
      return isFull
        ? { tier: "full", badgeTone: "danger", symbol: "!", dot: null, label: "疑似用满", detail: "额度比例已到上限，仍可能正常调用。" }
        : { tier: "high", badgeTone: "warning", symbol: "!", dot: null, label: "接近上限", detail: "余量较少，仍可调用。" };
    }
    if (card.near_limit === true || tier === "high") {
      return { tier: "high", badgeTone: "warning", symbol: "!", dot: null, label: "接近上限", detail: "余量较少，仍可调用。" };
    }
    return { tier: "normal", badgeTone: "success", symbol: null, dot: "ok", label: "订阅可用", detail: "以厂商实际响应为准。" };
  }

  function UsageTrack({ value, label, small }) {
    const safeValue = typeof value === "number" && Number.isFinite(value) ? Math.max(0, Math.min(100, value)) : 0;
    const rounded = Math.round(safeValue * 100) / 100;
    return h("div", { className: small ? "qr-track qr-track--sm" : "qr-track", "data-usage": usageTier(safeValue), role: "progressbar", "aria-label": label,
      "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": rounded },
      h("span", { style: { width: `${safeValue}%`, ...(safeValue > 0 && safeValue < 1.5 ? { minWidth: "0.125rem" } : {}) }, "aria-hidden": "true" }));
  }

  function DetailRows({ rows }) {
    return h("div", { className: "qr-detail-list" }, rows.map(([label, value], index) =>
      h("div", { key: `${label}-${index}`, className: "qr-detail-row" }, h("span", null, label), h("span", null, value))));
  }

  // 积分/加量包：三种口径由后端 display_kind 分死；文案与数字一律用后端 *_text，前端不算账。
  // 卡片内只放一行紧凑摘要；长口径说明（credits.note）与明细字段放进统一的「查看明细」面板。
  function CreditsSummary({ card }) {
    const credits = card.credits;
    if (!credits) return null;
    if (credits.display_kind === "money") {
      return h("div", { className: "qr-credits", "data-kind": "money", title: credits.label || "plan 之外的加量包（钱）" },
        h("div", { className: "qr-credits__row" },
          h("span", null, "加量包余额"),
          h("strong", { className: "qr-credits__value" }, `${credits.left_text || "未知"} / ${credits.total_text || "未知"}`)),
        h("div", { className: "qr-credits__row" },
          h("span", null, "现金口径 · CNY"),
          h("span", null, "明细见下方")));
    }
    if (credits.display_kind === "same_pool") {
      return h("div", { className: "qr-credits", "data-kind": "same_pool", title: credits.label || "Token Plan credits（与月度额度同池）" },
        h("div", { className: "qr-credits__row" },
          h("span", null, "套餐 credits"),
          h("strong", { className: "qr-credits__value" }, `${credits.left_text || "未知"} / ${credits.total_text || "未知"}`)),
        h("div", { className: "qr-credits__row" },
          h("span", null, "与月度额度同池，不是额外积分"),
          credits.basis === "derived_from_ratio" ? h(Badge, { tone: "warning", symbol: "≈" }, "折算") : h("span", { className: "qr-muted" }, "同源占比")));
    }
    return h("div", { className: "qr-credits", "data-kind": credits.display_kind || "unavailable" },
      h("div", { className: "qr-credits__row" },
        h("span", { title: credits.label || "套餐积分" }, credits.label || "套餐积分"),
        h("strong", { className: "qr-credits__value" }, credits.left_text || "未知")),
      h("div", { className: "qr-credits__row" },
        h("span", null, "接口不暴露，控制台可见"),
        credits.console_url ? h("a", { className: "qr-credits__link", href: credits.console_url, target: "_blank", rel: "noreferrer" }, "打开控制台 ↗") : null));
  }

  function CreditsDetails({ credits }) {
    if (!credits) return null;
    const blocks = [];
    if (credits.display_kind === "money") {
      const auto = credits.auto_refill_enabled;
      blocks.push(h("div", { key: "money", className: "qr-detail-block" },
        h(DetailRows, { rows: [
          ["赠送金余额", formatMoney(credits.grant_left, "CNY")],
          ["单次充值上限", formatMoney(credits.topup_limit, "CNY")],
          ["月度扣费限额", formatMoney(credits.monthly_charge_limit, "CNY")],
          ["本月已扣", formatMoney(credits.monthly_used, "CNY")],
          ["自动充值", auto === true ? "开" : auto === false ? "关" : "未知"],
        ] })));
    }
    if (credits.note) blocks.push(h("p", { key: "note", className: "qr-credits__note" }, credits.note));
    return h(React.Fragment, null, blocks);
  }

  function PricingBlock({ card }) {
    const pricing = card && card.pricing;
    if (!pricing) return null;
    const showBadge = pricing.tariff_kind === "time_of_use" || pricing.window === "peak" || pricing.window === "off";
    const isPeak = pricing.window === "peak";
    const effText = pricing.effective_basis === "insufficient_sample" ? "样本不足，未估算" : (pricing.effective_price_text || "未知");
    return h("div", { className: "qr-pricing", "data-window": pricing.window || "none", "data-basis": pricing.effective_basis || "none" },
      showBadge && h("div", { className: "qr-tariff-row" },
        h("span", { className: isPeak ? "qr-tag qr-tag--peak" : "qr-tag" },
          isPeak ? "峰时（原价）" : pricing.window === "off" ? "谷时（半价）" : "时段未知"),
        pricing.next_switch_note && h("span", { className: "qr-pricing__next" }, pricing.next_switch_note)),
      Array.isArray(pricing.model_prices) && pricing.model_prices.length > 1
        ? pricing.model_prices.map((mp) => h("div", { key: mp.model, className: "qr-credits__row", title: mp.detail_text || "" },
            h("span", null, "标价 · " + mp.model),
            h("span", { className: "qr-credits__value" }, mp.text || "未知")))
        : h("div", { className: "qr-credits__row", title: pricing.list_price_detail_text || "" },
            h("span", null, "标价（" + (pricing.list_model || pricing.model || "输入/输出") + "）"),
            h("span", { className: "qr-credits__value" }, pricing.list_price_text || "未知")),
      h("div", { className: "qr-credits__row", title: pricing.savings_note || "" },
        h("span", null, "有效单价（" + (pricing.model || "输入") + "）"),
        h("span", { className: "qr-credits__value" }, effText)));
  }


  function BailianReauthButton({ onDone }) {
  const [show, setShow] = React.useState(false);
  return h(React.Fragment, null,
    h("button", { type: "button", onClick: () => setShow(true), className: "qr-btn--sm", style: { cursor: "pointer" } }, "重新授权百炼登录态"),
    show && h(BailianReauthModal, { onClose: () => setShow(false), onDone }));
  }

  function BailianReauthModal({ onClose, onDone }) {
  const [stage, setStage] = React.useState("intro");
  const [authUrl, setAuthUrl] = React.useState("");
  const [callbackUrl, setCallbackUrl] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  function req(path, body) {
    return api(path, { method: "POST", body: body || {} });
  }
  function openAuthPage() {
    setBusy(true); setError("");
    req("/bailian-oauth/start").then((data) => {
      setAuthUrl(data.authorization_url);
      setStage("paste");
      window.open(data.authorization_url, "_blank", "noopener,noreferrer");
    }).catch((e) => setError(e.message || String(e))).finally(() => setBusy(false));
  }
  function pasteClipboard() {
    if (navigator.clipboard && navigator.clipboard.readText) {
      navigator.clipboard.readText().then((t) => { if (t) setCallbackUrl(t.trim()); }).catch(() => {});
    }
  }
  function finish() {
    setBusy(true); setError("");
    req("/bailian-oauth/complete", { callback_url: callbackUrl }).then(() => {
      setStage("done");
      setTimeout(() => { onClose(); onDone && onDone(); }, 1200);
    }).catch((e) => setError(e.message || String(e))).finally(() => setBusy(false));
  }
  return h("div", { className: "qr-reauth-overlay", onClick: (e) => { if (e.target === e.currentTarget) onClose(); } },
    h("div", { role: "dialog", "aria-modal": "true", className: "qr-reauth-modal" },
      h("div", { className: "qr-reauth-modal__head" },
        h("span", { className: "qr-reauth-modal__title" }, "重新授权百炼 Token Plan"),
        h("button", { type: "button", className: "qr-reauth-modal__close", "aria-label": "关闭", onClick: onClose }, "×")),
      stage === "done"
        ? h("p", { className: "qr-reauth-desc" }, "授权成功，正在刷新额度数据…")
        : h(React.Fragment, null,
          h("p", { className: "qr-reauth-desc" },
            stage === "intro"
              ? "在浏览器登录阿里云并确认授权，回到本页粘贴地址栏链接即可自动恢复，无需操作终端。"
              : "在新页面登录同意后，浏览器会跳转到 127.0.0.1 地址（页面打不开属于正常现象），把地址栏完整网址粘贴到下方。"),
          stage !== "intro" && h(React.Fragment, null,
            h("a", { className: "qr-reauth-link", href: authUrl, target: "_blank", rel: "noopener noreferrer" }, "授权页面未弹出？点这里打开 ↗"),
            h("textarea", { className: "qr-reauth-textarea", value: callbackUrl, onChange: (e) => setCallbackUrl(e.target.value), placeholder: "粘贴完整回调网址（含 code= 和 state=）", rows: 3 })),
          error && h("div", { className: "qr-reauth-err" }, error),
          h("div", { className: "qr-reauth-actions" },
            stage === "intro"
              ? h(React.Fragment, null,
                  h("button", { type: "button", className: "qr-reauth-btn", onClick: onClose }, "取消"),
                  h("button", { type: "button", className: "qr-reauth-btn qr-reauth-btn--primary", disabled: busy, onClick: openAuthPage }, busy ? "正在生成链接…" : "打开授权页"))
              : h(React.Fragment, null,
                  h("button", { type: "button", className: "qr-reauth-btn qr-reauth-actions__spacer", onClick: pasteClipboard }, "读取剪贴板"),
                  h("button", { type: "button", className: "qr-reauth-btn", onClick: onClose }, "取消"),
                  h("button", { type: "button", className: "qr-reauth-btn qr-reauth-btn--primary", disabled: busy || !callbackUrl.trim(), onClick: finish }, busy ? "正在完成授权…" : "完成授权"))))));
  }


  function Drawer({ open, title, subtitle, onClose, children, footer }) {
    React.useEffect(() => {
      if (!open) return undefined;
      function onKey(e) { if (e.key === "Escape" && onClose) onClose(); }
      document.addEventListener("keydown", onKey);
      return () => document.removeEventListener("keydown", onKey);
    }, [open, onClose]);
    if (!open) return null;
    return h("div", { className: "qr-drawer-overlay", onClick: (e) => { if (e.target === e.currentTarget && onClose) onClose(); } },
      h("aside", { className: "qr-drawer", role: "dialog", "aria-modal": "true", "aria-label": title || "详情" },
        h("header", { className: "qr-drawer__head" },
          h("div", { className: "qr-drawer__titles" },
            h("h3", { className: "qr-drawer__title" }, title || ""),
            subtitle ? h("p", { className: "qr-drawer__subtitle" }, subtitle) : null),
          h("button", { type: "button", className: "qr-drawer__close", "aria-label": "关闭", onClick: onClose }, "\u00d7")),
        h("div", { className: "qr-drawer__body" }, children),
        footer ? h("footer", { className: "qr-drawer__foot" }, footer) : null));
  }

  function ProviderCard({ card, isPreferred, onRetry }) {
    const [open, setOpen] = React.useState({ open: false });
    React.useEffect(() => {
      if (!open.open) return undefined;
      function onKey(e) { if (e.key === "Escape") setOpen({ open: false }); }
      document.addEventListener("keydown", onKey);
      return () => document.removeEventListener("keydown", onKey);
    }, [open.open]);
    const isSubscription = card.kind === "subscription";
    const isBailianCard = card.key === "bailian" || /百炼|bailian/i.test(card.name || "");
    const windows = isSubscription && Array.isArray(card.windows) ? card.windows : [];
    // 最受限窗口 = used_percent 最大的那个；大数字、进度条、状态徽章三者全部与它同源，口径都是「已用」。
    const limiting = windows.reduce((acc, w) => {
      const u = Number(w && w.used_percent);
      if (!Number.isFinite(u)) return acc;
      if (acc === null || u > Number(acc.used_percent)) return w;
      return acc;
    }, null);

    const balance = card.balance || {};
    const limit = Number(card.day_limit_cny);
    const cash = Number(card.cash_today_cny);
    const paygUsedPct = (Number.isFinite(limit) && limit > 0 && Number.isFinite(cash)) ? (cash / limit) * 100 : null;
    const primaryUsed = isSubscription
      ? (limiting && typeof limiting.used_percent === "number" ? limiting.used_percent :
          (typeof card.used_percent === "number" ? card.used_percent : null))
      : paygUsedPct;
    const primaryLabel = isSubscription
      ? `${(limiting && limiting.label) || "最受限窗口"}已用`
      : "今日限额已用";
    const status = quotaStatus(card, primaryUsed);
    const isError = Boolean(card.error || card.status === "error");
    const tierForDisplay = status.tier === "error" ? "error" : status.tier;

    // A 段：厂商名 + 类型修饰词 + 状态胶囊（全部卡片同一位置）
    const head = h("div", { key: "head", className: "qr-provider-card__head" },
      h("div", { className: "qr-provider-card__title" },
        h("h3", null, card.name || "未命名厂商"),
        h("span", { className: "qr-provider-kind" }, isSubscription ? "订阅" : "按量付费")),
      h(Badge, { tone: status.badgeTone, symbol: status.symbol, dot: status.dot, title: status.detail }, status.label));

    // B 段：大数字 = 已用 %（与进度条同口径），右侧副数据 = 剩余% 或 余额
    const remainingValue = typeof primaryUsed === "number" && Number.isFinite(primaryUsed) ? 100 - primaryUsed : null;
    const main = h("div", { key: "main", className: "qr-provider-main" },
      h("div", null,
        h("span", { className: "qr-provider-main__label" }, primaryLabel),
        h("strong", { className: "qr-provider-main__value", "data-tier": tierForDisplay },
          typeof primaryUsed === "number" ? formatPercent(primaryUsed) : "未知")),
      isSubscription
        ? h("div", { className: "qr-provider-main__sub" },
            h("span", { className: "qr-provider-main__subnote" }, "同窗口剩余"),
            h("span", { className: "qr-provider-main__remaining", "data-tier": tierForDisplay }, remainingValue !== null ? formatPercent(remainingValue) : "未知"))
        : h("div", { className: "qr-provider-main__sub" },
            h("span", { className: "qr-provider-main__subnote" }, "账户余额"),
            h("span", { className: "qr-provider-main__remaining" }, formatMoney(balance.amount_cny, "CNY"))));

    // C 段：一条主进度条（已用口径）+ 两端标注（已用% / 重置时间）+ 次级窗口一行速览
    const windowsBlock = h("div", { key: "windows", className: "qr-windows" },
      typeof primaryUsed === "number" && Number.isFinite(primaryUsed)
        ? h("div", { className: "qr-window" },
            h(UsageTrack, { value: primaryUsed, label: `${primaryLabel} ${formatPercent(primaryUsed)}` }),
            h("div", { className: "qr-reset-row" },
              h("span", null, "进度条为已用占比"),
              h("span", null, isSubscription && limiting ? `重置 ${formatResetTime(limiting.reset_at)}` : (card.day ? `限额周期 ${card.day}` : "今日"))))
        : h("div", { className: "qr-reset-row" }, h("span", null, "说明"), h("span", null, isSubscription ? "该订阅暂未返回可展示的额度窗口。" : "未设今日限额")),
      isSubscription && h("div", { className: "qr-reset-row" },
        h("span", null, windows.length > 1 ? "其他窗口" : "窗口数量"),
        h("span", null, windows.length > 1 ? windows.filter((w) => w !== limiting).map((w) =>
          `${w.label} 已用 ${formatPercent(w.used_percent)}`).join(" · ") : "单一月度窗口")),
      !isSubscription && h("div", { className: "qr-reset-row" },
        h("span", null, "计费方式"), h("span", null, "现金实付，不占订阅额度")));

    const creditsNode = isSubscription
      ? (card.credits ? h(CreditsSummary, { key: "credits", card }) : h("div", { key: "credits", className: "qr-credits" }))
      : h("div", { key: "credits", className: "qr-credits", "data-kind": "payg" },
          h("div", { className: "qr-credits__row" },
            h("span", null, "今日现金支出"),
            h("strong", { className: "qr-credits__value" }, formatMoney(card.cash_today_cny, "CNY"))),
          Number.isFinite(limit) && limit > 0 && h("div", { className: "qr-credits__row" },
            h("span", null, "今日限额"), h("span", { className: "qr-credits__value" }, formatMoney(limit, "CNY"))));

    // D 段：统一「查看明细」折叠器（明细行 + 次级窗口进度 + 后端原始口径说明）
    const detailRows = [];
    if (isSubscription) {
      windows.forEach((w) => {
        detailRows.push([`${w.label || "窗口"} 已用 / 重置`,
          `${formatPercent(w.used_percent)} · ${formatResetTime(w.reset_at)}`]);
      });
    } else {
      detailRows.push(["今日现金支出", formatMoney(card.cash_today_cny, "CNY")]);
      if (Number.isFinite(limit) && limit > 0) detailRows.push(["今日限额", formatMoney(limit, "CNY")]);
    }
    const panel = h(React.Fragment, null,
      card.credits && card.credits.label && h("p", { className: "qr-credits__note" }, `口径：${card.credits.label}`),
      detailRows.length > 0 && h(DetailRows, { rows: detailRows }),
      h(CreditsDetails, { credits: card.credits }));
    const drawer = h(Drawer, { open: open.open, title: `${card.name || "未命名厂商"} · 明细`, onClose: () => setOpen({ open: false }) }, panel);

    const foot = h("div", { key: "foot", className: "qr-card-foot" },
      isError && h(Notice, { tone: "danger" }, (isBailianCard && /登录态|登录|token|NotLogined|过期|权限/i.test(card.error || "")) ? "百炼套餐查询所需的网页登录态已失效（模型 API Key 不受影响）。点击下方按钮在页面内重新授权即可恢复。" : status.detail),
      isBailianCard && isError ? h("div", { style: { marginTop: 6, marginBottom: 4 } },
        h(BailianReauthButton, { onDone: onRetry })) : null,
      h("div", { className: "qr-card-actions" },
        card.console_url && h("a", { className: "qr-console-link", href: card.console_url, target: "_blank", rel: "noreferrer" }, "打开控制台 ↗"),
        h("button", {
          type: "button", className: "qr-detail-trigger", "aria-expanded": open.open,
          onClick: () => setOpen((value) => ({ open: !value.open })),
        }, open.open ? "收起明细" : "查看明细")));

    return h(React.Fragment, null,
      h("article", { className: "qr-provider-card", "data-tone": status.badgeTone, "data-tier": tierForDisplay, "data-preferred": isPreferred ? "true" : "false" },
        head, main, windowsBlock, creditsNode, foot),
      drawer);
  }

  function LayerCard({ title, badge, badgeTone, mainLabel, mainValue, compareLabel, compareValue, meta }) {
    return h("article", { className: "qr-metric" },
      h("div", { className: "qr-metric__head" }, h("h3", null, title),
        h(Badge, { tone: badgeTone || "neutral", symbol: null }, badge)),
      h("div", { className: "qr-metric__main" },
        h("span", { className: "qr-metric__label" }, mainLabel),
        h("strong", { className: "qr-metric__value" }, mainValue)),
      h("div", { className: "qr-metric__compare" },
        h("span", { className: "qr-metric__label" }, compareLabel),
        h("span", { className: "qr-metric__compare-value" }, compareValue)),
      h("p", { className: "qr-metric__meta qr-muted" }, meta));
  }

  function SpendSummary({ spend }) {
    const subscription = spend.subscription_usage || {};
    const ledger = spend.hermes_ledger || {};
    const cash = spend.cash_expenditure || {};
    const totals = spend.totals || {};
    return h("div", { className: "qr-summary-grid" },
      h(LayerCard, { title: "订阅内用量", badge: "估算", badgeTone: "neutral",
        mainLabel: "列表价等值", mainValue: formatMoney(subscription.estimated_savings_usd, "USD"),
        compareLabel: "用量规模", compareValue: `${formatInteger(subscription.calls)} 次请求 · ${formatInteger(subscription.total_tokens)} tokens`,
        meta: "订阅内用量按列表价估算，不是订阅账单。" }),
      h(LayerCard, { title: "账本对照（估值 vs 实际）", badge: "不相加", badgeTone: "neutral",
        mainLabel: "估值", mainValue: formatMoney(ledger.estimated_cost_usd, "USD"),
        compareLabel: "实际", compareValue: formatMoney(ledger.actual_cost_usd, "USD"),
        meta: "估值与实际分列，不与人民币现金相加。" }),
      h(LayerCard, { title: "真实现金支出", badge: "实际", badgeTone: "neutral",
        mainLabel: "今日余额差值", mainValue: formatMoney(cash.observed_today_cny, "CNY"),
        compareLabel: "口径", compareValue: `DeepSeek · ${cash.observed_day || "日期未知"}`,
        meta: "仅当前采集日的余额差值，不能分摊到会话。" }),
      totals.unknown_calls > 0 && h(Notice, { key: "unknown", tone: "neutral", title: `${formatInteger(totals.unknown_calls)} 次请求尚未定价` },
        "这部分用量没有计入估值，也没有按 0 成本处理。"));
  }

  const metricColumns = [
    { key: "calls", label: "请求（次）", numeric: true, format: formatInteger },
    { key: "total_tokens", label: "Tokens", numeric: true, format: formatInteger },
    { key: "estimated_cost_usd", label: "估值（USD）", numeric: true, format: (value) => formatMoney(value, "USD") },
    { key: "actual_cost_usd", label: "实际（USD）", numeric: true, format: (value) => formatMoney(value, "USD") },
  ];
  function providerName(value) {
    return PROVIDER_NAMES[value] || value || "—";
  }
  function UsageTable({ rows, columns, caption, note }) {
    if (!rows.length) return h(EmptyState, { title: "这个时间段还没有用量记录" }, "可以扩大回看范围，或稍后再刷新。");
    const header = h("thead", null, h("tr", null, columns.map((column) =>
      h("th", { key: column.key, scope: "col", className: column.numeric ? "qr-number" : "" }, column.label))));
    const body = h("tbody", null, rows.map((row, rowIndex) =>
      h("tr", { key: row.id || `${row.day || row.provider || row.profile || row.model || "row"}-${rowIndex}` },
        columns.map((column) => h("td", {
          key: column.key,
          className: column.numeric ? "qr-number" : "",
          translate: column.key === "model" || column.key === "profile" ? "no" : "yes",
        }, column.format ? column.format(row[column.key]) : String(row[column.key] ?? "—"))))));
    const table = h("div", { className: "qr-table-wrap", tabIndex: 0, role: "region", "aria-label": `${caption}，可横向滚动` },
      h("table", { className: "qr-table" }, h("caption", { className: "qr-sr-only" }, caption), header, body));
    return h(React.Fragment, null, table, note && h("p", { className: "qr-table-note" }, note));
  }

  function UsageBreakdown({ spend }) {
    const [active, setActive] = React.useState("daily");
    const views = [
      { id: "daily", label: "按日期", caption: "按会话归属日的用量", rows: (spend.daily || []).slice(-31),
        columns: [{ key: "day", label: "归属日" }, ...metricColumns], note: "按会话开始日归档，不是逐调用自然日流水；最多显示最近 31 个归属日。" },
      { id: "provider", label: "按厂商", caption: "按厂商的用量", rows: spend.by_provider || [],
        columns: [{ key: "provider", label: "厂商", format: providerName }, ...metricColumns] },
      { id: "model", label: "按模型", caption: "按模型的用量", rows: (spend.by_model || []).slice(0, 30),
        columns: [{ key: "provider", label: "厂商", format: providerName }, { key: "model", label: "模型" }, ...metricColumns], note: "模型较多时显示前 30 条。" },
      { id: "profile", label: "按身份", caption: "按身份的用量", rows: spend.by_profile || [],
        columns: [{ key: "profile", label: "身份" }, ...metricColumns] },
    ];
    const current = views.find((view) => view.id === active) || views[0];
    function onKeyDown(event) {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const index = views.findIndex((view) => view.id === active);
      const nextIndex = event.key === "Home" ? 0 : event.key === "End" ? views.length - 1 :
        event.key === "ArrowRight" ? (index + 1) % views.length : (index - 1 + views.length) % views.length;
      setActive(views[nextIndex].id);
      const button = document.getElementById(`qr-tab-${views[nextIndex].id}`);
      if (button) button.focus();
    }
    return h("div", { className: "qr-breakdown" },
      h("div", { className: "qr-tabs", role: "tablist", "aria-label": "用量明细维度", onKeyDown },
        views.map((view) => h("button", { key: view.id, id: `qr-tab-${view.id}`, type: "button", role: "tab",
          "aria-selected": active === view.id, "aria-controls": `qr-panel-${view.id}`, tabIndex: active === view.id ? 0 : -1,
          onClick: () => setActive(view.id) }, view.label))),
      h("div", { id: `qr-panel-${current.id}`, role: "tabpanel", "aria-labelledby": `qr-tab-${current.id}` },
        h(UsageTable, current)));
  }

  function PeakSplitNote({ spend }) {
    const split = spend && spend.deepseek_peak_split;
    if (!split) return null;
    const summary = split.summary_text || null;
    const suggestion = split.suggestion_text || null;
    if (!summary && !suggestion) return null;
    return h("div", { className: "qr-peak-split", "data-peak-calls": (split.peak && split.peak.calls_text) || "" },
      summary && h("div", null,
        h("strong", null, "DeepSeek 峰谷拆分："),
        summary),
      suggestion && h("div", { className: "qr-peak-split__saving" },
        suggestion,
        "（仅时段挪移建议，不改变路由派单）"));
  }

  function SpendSection({ spend, error }) {
    return h("section", { className: "qr-section", "aria-labelledby": "qr-spend-title" },
      h("div", { className: "qr-section__head" },
        h("h2", { id: "qr-spend-title" }, `近 ${spend.days || "—"} 天用量与花费`),
        h("span", { className: "qr-section__hint" }, "订阅估值、账本对照与真实现金三层不混算")),
      error && h(Notice, { tone: "warning", title: "刷新失败，仍显示上次结果" }, "可以稍后重试，当前数字不是本次更新结果。"),
      (spend.errors || []).length > 0 && h(Notice, { tone: "danger", title: "部分用量暂时不可用" },
        "只读账本未能完整返回数据；已保留可展示的内容。"),
      h(SpendSummary, { spend }), h(PeakSplitNote, { spend }), h(UsageBreakdown, { spend }));
  }

  // ── 调用链与决策审计 ────────────────────────────────────────────────
  function relatedSwitchEvents(record, events) {
    const start = Date.parse(record.ts);
    if (!Number.isFinite(start) || !Array.isArray(events)) return [];
    const providers = new Set();
    [record.selected, record.route].forEach((item) => { if (item && item.provider) providers.add(item.provider); });
    (record.fallback_providers || []).forEach((item) => { if (item && item.provider) providers.add(item.provider); });
    return events.filter((event) => {
      const ts = Date.parse(event.ts);
      return Number.isFinite(ts) && ts >= start && ts <= start + SWITCH_WINDOW_MS && providers.has(event.provider);
    });
  }

  function keyDims(record) {
    const dims = record.dimensions || {};
    const order = dimOrderFor(dims);
    const high = order.filter((dim) => dims[dim] === "high");
    const pool = high.length ? high : order.filter((dim) => dims[dim] === "medium");
    return pool.slice(0, 2).map((dim) => `${DIM_LABELS[dim] || dim}·${LEVEL_LABELS[dims[dim]] || dims[dim]}`);
  }

  function selectedModel(record) {
    return (record.selected && record.selected.model) || (record.route && record.route.model) || "模型未知";
  }
  function selectedProvider(record) {
    return (record.selected && record.selected.provider) || (record.route && record.route.provider) || "";
  }

  function outcomeStatusMeta(record) {
    const o = record && record.outcome;
    if (!o || o.match === "none") return { label: "待匹配", tone: "neutral", dot: null, symbol: null };
    const st = String(o.task_status || o.exit_reason || "").toLowerCase();
    if (st === "completed") return { label: "完成", tone: "success", dot: "ok", symbol: null };
    if (st === "timeout" || st === "timed_out") return { label: "超时", tone: "warning", dot: null, symbol: "!" };
    if (st === "interrupted" || st === "cancelled") return { label: "中断", tone: "warning", dot: null, symbol: "∥" };
    if (["error", "crashed", "failed", "exception"].includes(st)) return { label: "崩溃", tone: "danger", dot: null, symbol: "×" };
    if (!o.task_status && ["running", "dispatched", "pending", "queued"].includes(String(o.batch_state || "").toLowerCase())) {
      return { label: "进行中", tone: "accent", dot: null, symbol: "…" };
    }
    if (o.task_status) return { label: o.task_status, tone: "neutral", dot: null, symbol: null };
    return { label: "待结果", tone: "neutral", dot: null, symbol: null };
  }

  function OutcomeCell({ record }) {
    const o = record.outcome;
    const meta = outcomeStatusMeta(record);
    const matched = Boolean(o && o.match !== "none");
    return h("span", { className: "qr-decision-row__outcome" },
      h(Badge, { tone: meta.tone, dot: meta.dot, symbol: meta.symbol }, meta.label),
      matched && (o.matches_pick
        ? h("span", { className: "qr-consistency--ok" }, "✓ 按选执行")
        : (o.executed_model
          ? h("span", { className: "qr-consistency--warn" }, `⚠ 实际 ${o.executed_model}`)
          : h("span", { className: "qr-muted" }, "执行模型未知"))),
      matched && o.model_field_conflict && h("span", {
        className: "qr-conflict-note",
        title: `上报模型不一致：上报 ${o.model_field_reported || "未知"}，实际执行 ${o.executed_model || "未知"}`,
        "aria-label": "上报模型不一致",
      }, "ⓘ 上报模型不一致"));
  }

  function summarizeOutcomesJs(decisions) {
    const matched = decisions.map((d) => d && d.outcome).filter((o) => o && o.match !== "none");
    const evaluated = matched.filter((o) => Boolean(o.executed_model));
    const hits = evaluated.filter((o) => o.matches_pick === true).length;
    const durations = matched.map((o) => o.duration_seconds)
      .filter((v) => typeof v === "number" && Number.isFinite(v));
    const timeout = matched.filter((o) => ["timeout", "timed_out"].includes(String(o.task_status || o.exit_reason || "").toLowerCase())).length;
    const crash = matched.filter((o) => ["error", "crashed", "failed", "exception"].includes(String(o.task_status || o.exit_reason || "").toLowerCase())).length;
    return {
      evaluated: evaluated.length, hits, matched: matched.length,
      rate: evaluated.length ? `${Math.round((hits / evaluated.length) * 1000) / 10}%` : "—",
      avgDuration: durations.length ? `${(durations.reduce((a, b) => a + b, 0) / durations.length).toFixed(1)} s` : "—",
      timeout, crash,
    };
  }

  function OutcomeSummaryBar({ decisions, meta }) {
    if (!decisions.length) return null;
    const s = summarizeOutcomesJs(decisions);
    const item = (label, value, suffix) => h("span", { className: "qr-outcome-summary__item", key: label },
      `${label} `, h("strong", null, value), suffix || "");
    return h("div", { className: "qr-outcome-summary", role: "region", "aria-label": "执行结果汇总" },
      item("已评估决策", `${s.evaluated} 条`),
      item("按选执行率", s.rate, `（${s.hits}/${s.evaluated}）`),
      item("平均执行耗时", s.avgDuration),
      item("超时 / 崩溃", `${s.timeout} / ${s.crash}`),
      h("span", { className: "qr-outcome-summary__note" },
        (meta && meta.outcome_note)
        || `共 ${decisions.length} 条留痕，已关联执行 ${s.matched} 条；执行模型取自 sessions，「待匹配」不计入按选执行率。`));
  }

  function ExecutionResultSection({ record }) {
    const o = record.outcome || { pending: true, match: "none" };
    const kv = (label, value) => h("div", { className: "qr-kv" }, h("span", null, label), h("span", null, value));
    const meta = outcomeStatusMeta(record);
    const statusText = `${meta.label}${o.batch_state ? ` · ${o.batch_state}` : ""}`;
    return h("div", { className: "qr-drilldown__section" },
      h("h3", { className: "qr-drilldown__title" }, "执行结果"),
      o.match === "none"
        ? h("p", { className: "qr-drilldown__note" },
          "尚未匹配到实际委派结果：可能是未走委派落库的早期记录，或超出最近委派扫描范围；保持「待匹配」，不做猜测。")
        : [
          kv("执行状态", statusText),
          kv("耗时", typeof o.duration_seconds === "number" ? `${o.duration_seconds.toFixed(2)} s` : "进行中 / 未产生"),
          kv("API 调用次数", o.api_calls != null ? String(o.api_calls) : "未知"),
          kv("输入 / 输出 token", `${o.input_tokens != null ? formatInteger(o.input_tokens) : "未知"} / ${o.output_tokens != null ? formatInteger(o.output_tokens) : "未知"}`),
          kv("成本（估值）", typeof o.cost_usd === "number" ? `USD ${o.cost_usd.toFixed(4)}${o.cost_status === "estimated" ? "（估算）" : ""}` : "未知"),
          kv("变更文件数", o.files_changed != null ? `${o.files_changed} 个` : "未返回"),
          kv("执行模型（来源：sessions）", o.executed_model ? `${o.executed_model}${o.executed_provider ? ` · ${providerShort(o.executed_provider)}` : ""}` : "未匹配到子会话（未知）"),
          kv("与路由选择一致性", o.matches_pick
            ? "✓ 按选执行"
            : (o.executed_model ? `⚠ 实际 ${o.executed_model}（路由选 ${selectedModel(record)}）` : "无法判定（无 sessions 执行模型）")),
          kv("匹配依据", o.match === "goal" ? "目标哈希精确对齐" : "时间窗 ±90s 近似匹配（非精确因果）"),
          o.model_field_conflict && h("p", { key: "conflict", className: "qr-drilldown__warning" },
            `ⓘ 上报模型不一致：结果上报为 ${o.model_field_reported || "未知"}，sessions 实际执行为 ${o.executed_model || "未知"}（执行模型以 sessions 为准）。`),
          o.session_ambiguous && h("p", { key: "amb", className: "qr-drilldown__note" },
            "时间窗口内存在多条子会话记录，已取与派发时间最接近的一条。"),
          o.pending && h("p", { key: "pend", className: "qr-drilldown__note" },
            "委派尚未回传终态结果，当前仅展示已落库的信息。"),
        ]);
  }

  const SAMPLE_DECISIONS = [
    {
      ts: "2026-12-28T23:43:27.428+08:00", backend: "capability_router", task_index: 0,
      goal: "示例：判断本地知识库的索引与同步架构，并说明改判条件。", source: "local",
      dimensions: { long_agentic: "low", coding: "low", reasoning: "high", browser: "low", data_analysis: "low", research: "low", design: "low" },
      difficulty: "high", classifier_reason: "主要需求：reasoning=high", classifier_backend: "decision_model",
      dimension_probs: { long_agentic: 0.9208, coding: 0.9479, reasoning: 0.849, browser: 0.9954, data_analysis: 0.9964, research: 0.9387, design: 0.9896 },
      uncertain_dims: [], group_used: "plan", plans_exhausted: false,
      ranked_top: [
        { provider: "alibaba-token-plan-cn", model: "qwen4-max", tier: "pro", actual_cost_cny_per_m: 2.1696, capability_ref_score: 92.2, cap_tier: 0, demote_reason: "", demoted: false, eligible: true },
        { provider: "kimi-coding", model: "k3.1-pro", tier: "pro", actual_cost_cny_per_m: 4.1812, capability_ref_score: 91.1, cap_tier: 0, demote_reason: "", demoted: false, eligible: true },
        { provider: "alibaba-token-plan-cn", model: "qwen4-35b-a3b", tier: "flash", actual_cost_cny_per_m: 0.1118, capability_ref_score: 75.8, cap_tier: 2, demote_reason: "能力未达标：long_agentic 24.7 < 39.6", demoted: true, eligible: true },
      ],
      selected: { provider: "alibaba-token-plan-cn", model: "qwen4-max", tier: "pro", group: "plan", actual_cost_cny_per_m: 2.1696, capability_ref_score: 92.2, remaining_pct: 96.4994 },
      decision_path: "classified", reason: "alibaba-token-plan-cn/qwen4-max (pro, plan组) 能力参考分=92.2 实际成本¥2.1696/M",
      elapsed_ms: 388.2, route: { provider: "alibaba-token-plan-cn", model: "qwen4-max", label: "cap:qwen4-max", reasoning_effort: "high" },
      fallback_providers: [{ provider: "kimi-coding", model: "k3.1-pro" }],
      outcome: { delegation_id: "deleg_sample1", batch_state: "completed", task_status: "completed", exit_reason: "stop",
        duration_seconds: 51.2, api_calls: 6, input_tokens: 12400, output_tokens: 1830, cost_usd: 0, cost_status: "estimated",
        files_changed: 2, executed_model: "qwen4-max", executed_provider: "alibaba-token-plan-cn", model_field_reported: "k3.2-flash",
        model_field_conflict: true, matches_pick: true, match: "goal", pending: false, session_ambiguous: false },
    },
    {
      ts: "2026-12-28T21:35:10+0800", backend: "capability_router", task_index: 0,
      goal: "示例：机械型批量改写任务。", source: "",
      dimensions: { long_agentic: "low", coding: "low", reasoning: "low", browser: "medium", data_analysis: "medium", research: "medium", design: "medium" },
      difficulty: "low", decision_path: "classified",
      route: { provider: "alibaba-token-plan-cn", model: "qwen4-max" }, group_used: "plan", elapsed_ms: 1078.9,
      outcome: { delegation_id: "deleg_sample2", batch_state: "completed", task_status: "completed", exit_reason: "stop",
        duration_seconds: 18.4, api_calls: 3, input_tokens: 5200, output_tokens: 640, cost_usd: 0.0021, cost_status: "estimated",
        files_changed: 1, executed_model: "qwen4-35b-a3b", executed_provider: "alibaba-token-plan-cn", model_field_reported: "qwen4-35b-a3b",
        model_field_conflict: false, matches_pick: false, match: "goal", pending: false, session_ambiguous: false },
    },
  ];
  const SAMPLE_SWITCH_EVENTS = [
    { ts: "2026-12-28T23:44:10+08:00", provider: "alibaba-token-plan-cn", model: "qwen4-max",
      reason: "rate_limit", http_status: 429, quota_related: true, will_fallback: true,
      note: "示例：触发限流，准备换家。" },
  ];

  function FeedbackBadge({ entry }) {
    if (!entry) return null;
    return entry.verdict === "reasonable"
      ? h(Badge, { tone: "success", symbol: "✓" }, "已标合理")
      : h(Badge, { tone: "danger", symbol: "×" }, "已标不合理");
  }

  function DecisionRow({ record, events, entry, expanded, onToggle }) {
    const linked = relatedSwitchEvents(record, events);
    const dims = keyDims(record);
    return h("button", {
      type: "button", className: "qr-decision-row", "aria-expanded": expanded,
      onClick: onToggle, title: record.goal || "",
    },
      h("span", { className: "qr-decision-row__time" }, formatClock(record.ts)),
      h("span", { className: "qr-decision-row__goal" }, record.goal || "（无任务摘要）"),
      h("span", { className: "qr-decision-row__model" },
        h("strong", null, selectedModel(record)),
        h("span", null, providerShort(selectedProvider(record)))),
      h(OutcomeCell, { record }),
      h("span", { className: "qr-decision-row__dim" },
        dims.length ? dims.map((label) => h("span", { key: label, className: "qr-tag" }, label))
          : h("span", { className: "qr-muted" }, "维度未留痕")),
      h("span", { className: "qr-decision-row__elapsed" }, formatElapsed(record.elapsed_ms)),
      h("span", { className: "qr-decision-row__marks" },
        linked.length > 0 && h(Badge, { tone: "neutral", symbol: "⇄" }, `换家 ×${linked.length}`),
        h(FeedbackBadge, { entry })));
  }

  function DimSection({ record }) {
    const dims = record.dimensions || {};
    const probs = record.dimension_probs || {};
    const rows = dimOrderFor(dims).map((dim) => {
      const level = dims[dim];
      const prob = probs[dim];
      const hasProb = typeof prob === "number" && Number.isFinite(prob);
      return h("div", { key: dim, className: "qr-dim-row" },
        h("span", null, DIM_LABELS[dim] || dim),
        level ? h("span", { className: "qr-muted" }, LEVEL_LABELS[level] || level)
          : h("span", { className: "qr-muted" }, "未留痕"),
        hasProb ? h("div", { className: "qr-track qr-track--sm", role: "meter", "aria-label": `${DIM_LABELS[dim] || dim} 判定置信 P(top)`,
          "aria-valuemin": 0, "aria-valuemax": 1, "aria-valuenow": prob },
          h("span", { style: { width: `${Math.max(0, Math.min(1, prob)) * 100}%` }, "aria-hidden": "true" })) : h("span", null),
        h("span", { className: "qr-dim-row__num" }, hasProb ? `P ${prob.toFixed(2)}` : "P 未留痕"));
    });
    return h("div", { className: "qr-drilldown__section" },
      h("h3", { className: "qr-drilldown__title" }, "四类能力判定（AA Intelligence Index）"),
      rows,
      h("p", { className: "qr-drilldown__note" },
        `难度：${record.difficulty || "未留痕"}${record.classifier_reason ? ` · 判定理由：${record.classifier_reason}` : ""}`));
  }

  function GateSection({ record }) {
    const dims = record.dimensions || {};
    const levels = ["high", "medium"];
    const order = dimOrderFor(dims);
    const top = levels.find((level) => order.some((dim) => dims[dim] === level)) || null;
    const gate = top ? order.filter((dim) => dims[dim] === top) : [];
    const uncertain = Array.isArray(record.uncertain_dims) ? record.uncertain_dims : [];
    return h("div", { className: "qr-drilldown__section" },
      h("h3", { className: "qr-drilldown__title" }, "能力门槛与系数"),
      h("p", { className: "qr-drilldown__note" }, top ? `门槛维度（最高档 ${LEVEL_LABELS[top]}）：${gate.map((dim) => DIM_LABELS[dim] || dim).join("、") || "无"}；系数 ${top === "high" ? "0.85" : "0.75"}（候选逐维得分 ≥ 同组最优 × 系数）。`
        : "全低任务：不设能力门槛，纯按成本排序。"),
      uncertain.length > 0 && h("p", { className: "qr-drilldown__note" },
        `判定不确定、不作门槛的维度：${uncertain.join("、")}（P(top) 低于 0.5 不用来淘汰模型）。`),
      h("p", { className: "qr-drilldown__note" }, "逐维门槛数值未留痕；以上维度与系数按选择器固定规则从留痕等级推得。"));
  }

  function CandidateSection({ record }) {
    const ranked = Array.isArray(record.ranked_top) ? record.ranked_top : [];
    if (!ranked.length) {
      return h("div", { className: "qr-drilldown__section qr-drilldown__section--wide" },
        h("h3", { className: "qr-drilldown__title" }, "候选与淘汰原因"),
        h("p", { className: "qr-drilldown__note" }, "该条留痕未记录候选明细（早期探针记录只保留路由结果）。"));
    }
    const chosen = selectedModel(record);
    return h("div", { className: "qr-drilldown__section qr-drilldown__section--wide" },
      h("h3", { className: "qr-drilldown__title" }, "候选与淘汰原因"),
      h("p", { className: "qr-drilldown__note" }, "cap_tier 为权威分层：0=达标，1=所需维度缺榜单未验证，2=能力未达标；早期记录未留 cap_tier 时按兼容字段说明。"),
      ranked.map((candidate, index) => {
        const isChosen = candidate.model === chosen && candidate.provider === selectedProvider(record);
        const hasTier = typeof candidate.cap_tier === "number";
        let why;
        if (candidate.eligible === false) why = candidate.reject_reason || "硬约束淘汰（额度 / 日限额 / 余额不可用）。";
        else if (isChosen) why = "最终选中：达标候选中按实际成本与余量排序胜出。";
        else if (candidate.demote_reason) why = candidate.demote_reason;
        else if (hasTier && candidate.cap_tier === 1) why = "缺榜单数据（未验证），排在达标者之后。";
        else if (hasTier && candidate.cap_tier === 2) why = "能力未达标，降权排序（仍可作后备）。";
        else if (!hasTier && candidate.demoted === true) why = "降权排序（早期记录未留 cap_tier 分层）。";
        else if (!hasTier && candidate.capability_ref_score == null) why = "所需维度缺少榜单数据（未验证），排在达标者之后。";
        else why = "达标候选，排序靠后（成本 / 余量次序）。";
        return h("div", { key: `${candidate.provider}-${candidate.model}-${index}`, className: "qr-candidate" },
          h("div", { className: "qr-candidate__head" },
            h("span", { className: "qr-candidate__name" }, candidate.model || "模型未知",
              h("span", null, `${providerShort(candidate.provider)} · ${candidate.tier || "档位未知"}`),
              isChosen ? h(Badge, { tone: "accent", symbol: "→" }, "选中") : null,
              hasTier ? h("span", { className: "qr-tag" }, `cap_tier ${candidate.cap_tier}`) : null,
              candidate.demoted === true || candidate.cap_tier === 2 ? h(Badge, { tone: "warning", symbol: "↓" }, "降权") : null,
              candidate.eligible === false ? h(Badge, { tone: "danger", symbol: "×" }, "淘汰") : null),
            h("span", { className: "qr-candidate__cost" },
              `${formatMoney(candidate.actual_cost_cny_per_m, "CNY")}/M · 参考分 ${candidate.capability_ref_score == null ? "缺失" : candidate.capability_ref_score}`)),
          h("p", { className: "qr-candidate__why" }, why));
      }));
  }

  function OutcomeSection({ record, linked }) {
    const selected = record.selected || {};
    const route = record.route || {};
    const kv = (label, value) => h("div", { className: "qr-kv" }, h("span", null, label), h("span", null, value));
    return h("div", { className: "qr-drilldown__section" },
      h("h3", { className: "qr-drilldown__title" }, "最终选择与判定器"),
      kv("模型 / 厂商", `${selectedModel(record)} · ${providerShort(selectedProvider(record))}`),
      kv("档位 / 分组", `${selected.tier || route.tier || "未留痕"} · ${selected.group || record.group_used || "未留痕"}`),
      kv("reasoning_effort", route.reasoning_effort || "未设置"),
      kv("选中时余量", formatPercent(selected.remaining_pct)),
      kv("判定耗时", formatElapsed(record.elapsed_ms)),
      kv("判定器（留痕字段）", record.classifier_backend || "未留痕"),
      h("p", { className: "qr-drilldown__note" },
        "判定器模型以实际留痕字段为准；本条未留痕判定器 token 用量。"),
      record.reason && h("p", { className: "qr-drilldown__note" }, `选择理由：${record.reason}`));
  }

  function LinkedEventsSection({ linked }) {
    return h("div", { className: "qr-drilldown__section" },
      h("h3", { className: "qr-drilldown__title" }, `关联换家事件（${linked.length}）`),
      linked.length === 0
        ? h("p", { className: "qr-drilldown__note" }, "时间窗内没有匹配到换家事件。")
        : linked.map((event, index) => h("div", { key: index, className: "qr-candidate" },
            h("div", { className: "qr-candidate__head" },
              h("span", { className: "qr-candidate__name" }, `${event.provider || "厂商未知"} · ${event.model || "模型未知"}`,
                h("span", null, formatClock(event.ts))),
              h("span", { className: "qr-candidate__cost", title: event.http_status != null ? `HTTP ${event.http_status}` : "" },
                `${event.reason || "原因未知"}${event.will_fallback ? " · 将换家" : ""}`)),
            event.note && h("p", { className: "qr-candidate__why" }, event.note))),
      h("p", { className: "qr-drilldown__note" },
        "关联依据：决策后 10 分钟时间窗内、厂商命中选中或后备名单；是时间相关，不是精确因果。"));
  }

  function FeedbackSection({ record, entry, busy, error, onFeedback, isSample }) {
    const [verdict, setVerdict] = React.useState(entry ? entry.verdict : null);
    const [note, setNote] = React.useState(entry && entry.note ? entry.note : "");
    const id = decisionId(record);
    if (isSample) {
      return h("div", { className: "qr-drilldown__section" },
        h("h3", { className: "qr-drilldown__title" }, "人工评价"),
        h("p", { className: "qr-drilldown__note" }, "示例数据不可标注；切回真实留痕后可评价。"));
    }
    return h("div", { className: "qr-drilldown__section" },
      h("h3", { className: "qr-drilldown__title" }, "人工评价"),
      entry && h("p", { className: "qr-drilldown__note" },
        `当前标记：${entry.verdict === "reasonable" ? "分配合理" : "分配不合理"}${entry.note ? ` · 备注：${entry.note}` : ""}`),
      h("div", { className: "qr-feedback" },
        h("input", {
          className: "qr-note-input", type: "text", maxLength: 300, value: note,
          placeholder: "可选备注（≤300 字）", "aria-label": "评价备注",
          onChange: (event) => setNote(event.target.value),
        }),
        h("div", { className: "qr-feedback__actions" },
          h("div", { className: "qr-feedback__choices" },
            h("button", { type: "button", "aria-pressed": verdict === "reasonable", disabled: busy,
              onClick: () => setVerdict("reasonable") }, "分配合理"),
            h("button", { type: "button", "aria-pressed": verdict === "unreasonable", disabled: busy,
              onClick: () => setVerdict("unreasonable") }, "分配不合理")),
          h("button", { type: "button", disabled: busy || !verdict || (entry && entry.verdict === verdict && (entry.note || "") === note),
            onClick: () => onFeedback(id, verdict, note) }, busy ? "保存中…" : (entry && entry.verdict === verdict && (entry.note || "") === note ? "已保存" : "保存评价"))),
        error && h("p", { className: "qr-feedback__status", "data-tone": "danger", role: "alert" }, error),
        busy && h("p", { className: "qr-feedback__status", "data-tone": "neutral" }, "正在写入标注…"),
        !busy && !error && entry && h("p", { className: "qr-feedback__status", "data-tone": "success" }, "已保存，列表标记已更新。")));
  }

  function DecisionDrilldown({ record, events, entry, busy, error, onFeedback, isSample }) {
    const linked = relatedSwitchEvents(record, events);
    return h("div", { className: "qr-drilldown" },
      h(DimSection, { record }),
      h(GateSection, { record }),
      h(ExecutionResultSection, { record }),
      h(OutcomeSection, { record, linked }),
      h(FeedbackSection, { record, entry, busy, error, onFeedback, isSample }),
      h(CandidateSection, { record }),
      h(LinkedEventsSection, { linked }),
      h("details", { className: "qr-raw" },
        h("summary", null, "原始留痕 JSON（默认收起）"),
        h("pre", null, JSON.stringify(record, null, 2))));
  }

  function DecisionsSection({ state, sample, onToggleSample, expanded, onExpand, feedback, onFeedback, busyId, feedbackError, onRetry }) {
    const payload = state.decisions;
    const usingSample = sample.sample;
    const decisions = usingSample ? SAMPLE_DECISIONS : ((payload && payload.decisions) || []);
    const events = usingSample ? SAMPLE_SWITCH_EVENTS : ((payload && payload.switch_events) || []);
    const marks = usingSample ? {} : ((payload && payload.feedback) || {});
    const notes = (payload && payload.meta && Array.isArray(payload.meta.notes) && payload.meta.notes.length)
      ? payload.meta.notes : DECISION_NOTES;
    const openRecord = expanded && expanded.openId ? (decisions.find((d) => decisionId(d) === expanded.openId) || null) : null;
    const rows = [];
    if (state.loading && !payload && !usingSample) {
      rows.push(h(EmptyState, { key: "loading", title: "正在读取决策留痕…" }, "只读本地 JSONL，不联网。"));
    } else if (state.error && !payload && !usingSample) {
      rows.push(h(Notice, { key: "error", tone: "danger", title: "决策留痕暂时不可读" }, "请稍后重试；额度与用量不受影响。"),
        h("button", { key: "retry", type: "button", onClick: onRetry }, "重新读取"));
    } else if (!decisions.length) {
      rows.push(h("div", { key: "empty", className: "qr-decision-table", style: { padding: "0.75rem 1rem", display: "grid", gap: "0.75rem", justifyItems: "start" } },
        h(EmptyState, { title: "还没有决策留痕" }, "经过能力路由的委派任务会记录在这里；也可以先查看示例了解界面。"),
        h("button", { type: "button", className: "qr-btn--sm", onClick: onToggleSample }, "查看示例")));
    } else {
      rows.push(h("div", { key: "list", className: "qr-decision-table" },
        h("div", { className: "qr-decision-head", "aria-hidden": "true" },
          h("span", null, "时间"), h("span", null, "任务摘要"), h("span", null, "模型 / 厂商"),
          h("span", null, "结果"), h("span", null, "关键维度"), h("span", { style: { textAlign: "right" } }, "判定耗时"), h("span", { style: { textAlign: "right" } }, "标记")),
        h("div", { className: "qr-decision-list", role: "list" },
          decisions.map((record) => {
            const id = decisionId(record);
            const isOpen = expanded.openId === id;
            return h("div", { key: id, className: "qr-decision-item", role: "listitem" },
              h(DecisionRow, { record, events, entry: marks[id], expanded: isOpen, onToggle: () => onExpand(isOpen ? null : id) }));
          }))));
    }
    return h("section", { className: "qr-section", "aria-labelledby": "qr-decisions-title" },
      h("div", { className: "qr-section__head" },
        h("div", { className: "qr-section__title" },
          h("h2", { id: "qr-decisions-title" }, "调用链与决策审计"),
          usingSample && h(Badge, { tone: "warning", symbol: "!" }, "示例数据 · 非真实留痕")),
        h("div", { className: "qr-section__hint" },
          !usingSample && `${decisions.length} 条留痕 · 点击行下钻`),
        usingSample && h("button", { type: "button", className: "qr-btn--sm", onClick: onToggleSample }, "返回真实留痕")),
      h(OutcomeSummaryBar, { decisions, meta: (payload && payload.meta) || null }),
      rows,
      h(Drawer, {
        open: !!openRecord, title: openRecord ? "决策详情" : "", subtitle: openRecord ? (openRecord.goal || "") : "",
        onClose: () => onExpand(null),
      }, openRecord && h(DecisionDrilldown, {
        record: openRecord, events, entry: marks[decisionId(openRecord)],
        busy: busyId === decisionId(openRecord),
        error: feedbackError && feedbackError.id === decisionId(openRecord) ? feedbackError.message : null,
        onFeedback, isSample: usingSample,
      })),
      h("div", { className: "qr-footnote" },
        notes.map((note, index) => h("p", { key: index }, note)),
        payload && payload.meta && payload.meta.outcome_note ? h("p", null, payload.meta.outcome_note) : null));
  }

  function postFeedback(payload) {
    return api("/feedback", { method: "POST", body: payload });
  }

    function CapabilitySection({ state, onRefreshed }) {
      const [busy, setBusy] = React.useState(false);
      const [err, setErr] = React.useState(null);
      const [sel, setSel] = React.useState(null);
      const data = state && state.data;
      const selection = sel || (data && data.selection) || null;
      React.useEffect(() => { if (data && data.selection) setSel(data.selection); }, [data && data.generated_at]);
      function refreshBoard() {
        setBusy(true); setErr(null);
        api("/capability/refresh", { method: "POST", body: {} })
          .then((d) => { if (d && d.ok === false) throw new Error((d.errors && d.errors[0]) || d.message || "刷新失败"); return d; })
          .then(() => { onRefreshed && onRefreshed(); })
          .catch((e) => setErr(e.message || String(e)))
          .finally(() => setBusy(false));
      }
      function toggle(prov, model) {
        if (busy || !selection) return;
        const cur = [];
        selection.providers.forEach((p) => (p.models || []).forEach((m) => { if (m.enabled) cur.push(p.provider + "::" + m.model); }));
        const key = prov + "::" + model;
        const i = cur.indexOf(key);
        if (i >= 0) cur.splice(i, 1); else cur.push(key);
        setBusy(true); setErr(null);
        api("/models/selection", { method: "POST", body: { selected: cur } })
      .then((d) => { if (d && d.ok === false) throw new Error(d.error || d.message || "保存失败"); return d; })
          .then((d) => setSel(d))
          .catch((e) => setErr(e.message || String(e)))
          .finally(() => setBusy(false));
      }
      const dims = selection && Array.isArray(selection.dimensions) ? selection.dimensions : [];
      const providers = selection && Array.isArray(selection.providers) ? selection.providers : [];
      const all = [];
      providers.forEach((p) => (p.models || []).forEach((m) => all.push(m)));
      const picked = all.filter((m) => m.enabled);
      const fmt = (v) => (typeof v === "number" && Number.isFinite(v) ? v.toFixed(1) : "—");
      const num = (v) => (typeof v === "number" && Number.isFinite(v) ? String(v) : "—");
      const priceText = (p) => (p ? num(p.in) + " / " + num(p.out) + " / " + num(p.cache) : "—");
      const provLabel = (k) => { const f = providers.filter((p) => p.provider === k)[0]; return f ? (f.label || k) : k; };
      const withRank = (v, r) => (typeof v === "number" && Number.isFinite(v) ? v.toFixed(1) + (r ? " (#" + r + ")" : "") : "—");
      if (!selection || !providers.length) {
        return h("section", { className: "qr-section" },
          h("div", { className: "qr-section__head" }, h("h2", null, "模型配置与选型"),
            h("button", { type: "button", className: "qr-btn--sm", disabled: busy, onClick: refreshBoard }, busy ? "正在更新…" : "更新榜单")),
          err && h(Notice, { tone: "danger", title: "更新失败" }, err),
          h(EmptyState, { title: "还没有选型数据" }, "点击「更新榜单」刷新能力数据。"));
      }
      return h("section", { className: "qr-section", "aria-labelledby": "qr-models-title" },
        h("div", { className: "qr-section__head" },
          h("h2", { id: "qr-models-title" }, "模型配置与选型"),
          h("span", { className: "qr-section__hint" }, "已选模型才参与路由；成本与能力对比只对已选模型展示"),
          h("button", { type: "button", className: "qr-btn--sm", disabled: busy, onClick: refreshBoard }, busy ? "正在更新…" : "更新榜单")),
        err && h(Notice, { tone: "danger", title: "操作失败" }, err),
        h("h3", { className: "qr-subtitle" }, "已选模型 · 成本与能力对比（" + picked.length + "）"),
        h("div", { className: "qr-table-wrap", tabIndex: 0, role: "region", "aria-label": "已选模型对比，可横向滚动" },
          h("table", { className: "qr-table" },
            h("thead", null, h("tr", null,
              h("th", { scope: "col" }, "模型"),
              h("th", { scope: "col" }, "Provider"),
              h("th", { scope: "col", className: "qr-number" }, "输入/输出/缓存 ¥/M"),
              h("th", { scope: "col", className: "qr-number" }, "AA 指数"),
              dims.map((d) => h("th", { key: d.key, scope: "col", className: "qr-number", title: d.label_en || d.label || d.key }, d.label || d.key)))),
            h("tbody", null, picked.length ? picked.map((m) => h("tr", { key: m.provider + "::" + m.model },
              h("td", null, m.display || m.model),
              h("td", { className: "qr-muted" }, provLabel(m.provider)),
              h("td", { className: "qr-number" }, priceText(m.price)),
              h("td", { className: "qr-number" }, withRank(m.index, m.index_rank)),
              dims.map((d) => h("td", { key: d.key, className: "qr-number", title: (m.scores && m.scores[d.key] != null) ? ("原始分 " + m.scores[d.key] + ((m.dim_ranks && m.dim_ranks[d.key]) ? (" · 池内第 " + m.dim_ranks[d.key]) : "")) : "暂无数据" }, withRank(m.pct && m.pct[d.key], m.dim_ranks && m.dim_ranks[d.key]))))) :
              h("tr", null, h("td", { colSpan: dims.length + 4, className: "qr-muted" }, "还没有选择任何模型"))))),
        h("h3", { className: "qr-subtitle" }, "模型池（点击启用/停用）"),
        providers.map((p) => h("div", { key: p.provider, className: "qr-model-group" },
          h("div", { className: "qr-model-group__title" }, p.label || p.provider),
          h("div", { className: "qr-model-list" }, (p.models || []).map((m) => h("button", {
            key: m.model, type: "button", className: "qr-model-toggle", "aria-pressed": m.enabled ? "true" : "false",
            "data-enabled": m.enabled ? "true" : "false", disabled: busy, onClick: () => toggle(p.provider, m.model) },
            h("span", { className: "qr-model-toggle__box", "aria-hidden": "true" }, m.enabled ? "✓" : ""),
            h("span", { className: "qr-model-toggle__name" }, m.display || m.model),
            h("span", { className: "qr-model-toggle__price" }, priceText(m.price))))))),
        h("p", { className: "qr-table-note" },
          "表内分数为当前候选池内百分位（0-100，100=该维最强，可直接横向比较）；悬停看原始分与池内名次。维度来源：AA 9 项 + LMArena WebDev + DesignArena（设计）+ SuperCLUE（中文，权重低）。「—」= 暂无数据。",
          selection.generated_at ? " 快照 " + String(selection.generated_at).slice(0, 10) + "。" : ""));
    }

  function SettingsSection({ state }) {
    const s = (state && state.data && state.data.settings) || {};
    const rows = [
      ["强调色覆盖", s.accent_color || "跟随 Hermes 主题"],
      ["能力榜刷新周期（天）", typeof s.capability_refresh_days === "number" ? String(s.capability_refresh_days) : "7"],
      ["低水位提醒（%）", typeof s.low_water_pct === "number" ? String(s.low_water_pct) : "20"],
      ["默认页面", s.default_page || "overview"],
      ["显示模型能力", s.show_capability === false ? "隐藏" : "显示"],
      ["显示用量与花费", s.show_spend === false ? "隐藏" : "显示"],
      ["显示决策与审计", s.show_decisions === false ? "隐藏" : "显示"],
    ];
    return h(React.Fragment, null,
      h("section", { className: "qr-section" },
        h("div", { className: "qr-section__head" },
          h("h2", null, "配置"),
          h("span", { className: "qr-section__hint" }, "config.yaml 的 plugins.entries.quota-router.settings；用 hermes plugins config quota-router 或桌面 Plugins 页修改")),
        h("div", { className: "qr-table-wrap" },
          h("table", { className: "qr-table" },
            h("thead", null, h("tr", null, h("th", { scope: "col" }, "配置项"), h("th", { scope: "col" }, "当前值"))),
            h("tbody", null, rows.map((row) => h("tr", { key: row[0] }, h("td", null, row[0]), h("td", { translate: "no" }, row[1]))))))),
      h("section", { className: "qr-section" },
        h("div", { className: "qr-section__head" }, h("h2", null, "授权与维护")),
        h("p", { className: "qr-muted" }, "百炼网页登录态失效时可在页面内重新授权（模型 API Key 不受影响）。"),
        h("div", null, h(BailianReauthButton, { onDone: null }))));
  }


function CostCenterPage({ ctx }) {
  __apiCtx = ctx;
    const [days, setDays] = React.useState(7);
    const [revision, setRevision] = React.useState(0);
    const [state, setState] = React.useState({ loading: true, overview: null, spend: null, health: null,
      overviewError: false, spendError: false, healthError: false });
    const [decisionsState, setDecisionsState] = React.useState({ loading: true, decisions: null, error: false });
    const [capState, setCapState] = React.useState({ loading: true, data: null, error: false });
    const [settingsState, setSettingsState] = React.useState({ loading: true, data: null });
    const [page, setPage] = React.useState(() => {
      try {
        const m = (window.location.hash || "").match(/^#qr\/([a-z]+)/);
        return m && ["overview", "usage", "decisions", "capability", "settings"].indexOf(m[1]) !== -1 ? m[1] : "overview";
      } catch (e) { return "overview"; }
    });
    const [expanded, setExpanded] = React.useState({ openId: null });
    const [sample, setSample] = React.useState({ sample: false });
    const [busyId, setBusyId] = React.useState(null);
    const [feedbackError, setFeedbackError] = React.useState(null);

    React.useEffect(() => {
      let alive = true;
      setState((old) => ({ ...old, loading: true, overviewError: false, spendError: false, healthError: false }));
      setDecisionsState((old) => ({ ...old, loading: true, error: false }));
      Promise.allSettled([
        api("/overview"),
        api(`/spend?days=${days}`),
        api("/health"),
        api("/decisions?limit=100"),
        api("/capability"),
        api("/settings"),
      ]).then(([overview, spend, health, decisions, capability, settings]) => {
        if (!alive) return;
        setState((old) => ({
          loading: false,
          overview: overview.status === "fulfilled" ? overview.value : old.overview,
          spend: spend.status === "fulfilled" ? spend.value : old.spend,
          health: health.status === "fulfilled" ? health.value : old.health,
          overviewError: overview.status === "rejected",
          spendError: spend.status === "rejected",
          healthError: health.status === "rejected",
        }));
        setDecisionsState((old) => ({
          loading: false,
          decisions: decisions.status === "fulfilled" ? decisions.value : old.decisions,
          error: decisions.status === "rejected",
        }));
        setCapState((old) => ({ loading: false, data: capability.status === "fulfilled" ? capability.value : old.data || null, error: capability.status === "rejected" }));
        setSettingsState({ loading: false, data: settings.status === "fulfilled" ? settings.value : null });
      });
      return () => { alive = false; };
    }, [ctx, days, revision]);

    function submitFeedback(id, verdict, note) {
      const payload = decisionsState.decisions;
      if (!payload || busyId) return;
      const previous = (payload.feedback || {})[id] || null;
      const optimistic = { verdict, note: (note || "").slice(0, 300), ts: new Date().toISOString() };
      setBusyId(id);
      setFeedbackError(null);
      setDecisionsState((old) => old.decisions ? {
        ...old, decisions: { ...old.decisions, feedback: { ...(old.decisions.feedback || {}), [id]: optimistic } },
      } : old);
      postFeedback({ id, verdict, note: note || "" }).then(() => {
        setBusyId(null);
      }).catch(() => {
        setBusyId(null);
        setFeedbackError({ id, message: "保存失败，已回滚标记；请稍后重试。" });
        setDecisionsState((old) => {
          if (!old.decisions) return old;
          const feedback = { ...(old.decisions.feedback || {}) };
          if (previous) feedback[id] = previous; else delete feedback[id];
          return { ...old, decisions: { ...old.decisions, feedback } };
        });
      });
    }

    React.useEffect(() => {
      function onHash() {
        try {
          const m = (window.location.hash || "").match(/^#qr\/([a-z]+)/);
          if (m && ["overview", "usage", "decisions", "capability", "settings"].indexOf(m[1]) !== -1) setPage(m[1]);
        } catch (e) {}
      }
      window.addEventListener("hashchange", onHash);
      return () => window.removeEventListener("hashchange", onHash);
    }, []);
    const overview = state.overview;
    const spend = state.spend;
    const hasData = Boolean(overview || spend);
    const fatal = !state.loading && !hasData && state.overviewError && state.spendError;
    const providerErrors = overview ? (overview.providers || []).filter((card) => card.error || card.status === "error").length : 0;
    const fresh = staleInfo(overview, state.health);
    const preferredKey = overview && overview.selection && overview.selection.preferred && overview.selection.preferred.key;
    const qrSettings = (settingsState.data && settingsState.data.settings) || {};
    const qrTabs = [
      { id: "overview", label: "总览与额度" },
      { id: "usage", label: "用量与花费", flag: "show_spend" },
      { id: "decisions", label: "决策与审计", flag: "show_decisions" },
      { id: "capability", label: "模型配置", flag: "show_capability" },
      { id: "settings", label: "设置" },
    ].filter((t) => !t.flag || qrSettings[t.flag] !== false);
    const activePage = qrTabs.some((t) => t.id === page) ? page : "overview";
    function goPage(id) {
      setPage(id);
      try { const target = "#qr/" + id; if (window.location.hash !== target) window.history.replaceState(null, "", target); } catch (e) {}
    }
    const qrPageInit = React.useRef(false);
    React.useEffect(() => {
      if (qrPageInit.current || !settingsState.data) return;
      qrPageInit.current = true;
      try { if ((window.location.hash || "").indexOf("#qr/") === 0) return; } catch (e) {}
      const d = qrSettings.default_page;
      if (typeof d === "string" && ["overview", "usage", "decisions", "capability", "settings"].indexOf(d) !== -1) setPage(d);
    }, [settingsState.data]);
    const accentOverride = settingsState.data && settingsState.data.ok !== false && settingsState.data.settings && typeof settingsState.data.settings.accent_color === "string" && /^#[0-9a-fA-F]{3,8}$/.test(settingsState.data.settings.accent_color) ? settingsState.data.settings.accent_color : null;

    return h("main", { className: "qr-cost-center", "aria-busy": state.loading, style: accentOverride ? { "--qr-accent": accentOverride } : undefined },
      h("style", { "data-quota-router": "theme" }, CSS),
      h("div", { className: "qr-sr-only", role: "status", "aria-live": "polite" }, state.loading ? "正在读取额度与用量…" : "读取完成"),
      h("header", { className: "qr-header" },
        h("div", { className: "qr-header__copy" },
          h("div", { className: "qr-title-row" }, h("span", { className: "qr-title-accent", "aria-hidden": "true" }), h("h1", null, "成本中心")),
          h("p", { className: "qr-subtitle" }, "额度、用量估算与真实现金支出，三层不混算。")),
        h("div", { className: "qr-controls" },
          h("span", { className: "qr-header__meta" },
            h("span", null, fresh.asOf ? `更新于 ${formatDateTime(fresh.asOf)}` : "采集时间未知"),
            fresh.stale && h("span", { className: "qr-header__sep" }, h(Badge, { tone: "warning", symbol: "!" }, "数据已陈旧"))),
          h("label", { className: "qr-range" }, "范围",
            h("span", { className: "qr-select" },
              h("select", { name: "days", autoComplete: "off", value: days, onChange: (event) => setDays(Number(event.target.value)) },
                [[1, "近 24 小时"], [7, "近 7 天"], [30, "近 30 天"], [90, "近 90 天"]].map(([value, label]) => h("option", { key: value, value }, label))))),
          h("button", { type: "button", disabled: state.loading, onClick: () => setRevision((value) => value + 1) }, state.loading ? "刷新中…" : "刷新"))),
      h("nav", { className: "qr-primary-nav", role: "tablist", "aria-label": "成本中心导航" },
        qrTabs.map((t) => h("button", { key: t.id, type: "button", role: "tab", "aria-selected": activePage === t.id, onClick: () => goPage(t.id) }, t.label))),
      activePage === "overview" && h("p", { className: "qr-overview-link" },
        h("button", { type: "button", className: "qr-btn--sm", onClick: () => goPage("capability") }, "配置模型（模型选型）→")),
      fresh.stale && h(Notice, { tone: "warning", title: "数据已陈旧" }, "当前显示上次成功采集的结果，刷新只会重读本地快照。"),
      state.healthError && hasData && h(Notice, { tone: "warning", title: "健康状态暂未更新" }, "额度和用量仍可查看；请稍后重试。"),
      state.overviewError && overview && h(Notice, { tone: "warning", title: "额度刷新失败，仍显示上次结果" }, "请稍后重试。"),
      state.loading && !hasData && h(EmptyState, { title: "正在读取额度与用量…" }, "正在读取本地快照与账本。"),
      fatal && h(React.Fragment, null,
        h(EmptyState, { title: "暂时无法读取成本中心" }, "请稍后重试；若持续失败，请检查本地采集与账本状态。"),
        h("button", { type: "button", onClick: () => setRevision((value) => value + 1) }, "重新读取")),
      !fatal && activePage === "overview" && overview && h(React.Fragment, null,
        h(Recommendation, { selection: overview.selection || {} }),
        h("section", { className: "qr-section", "aria-labelledby": "qr-provider-title" },
          h("div", { className: "qr-section__head" },
            h("h2", { id: "qr-provider-title" }, "订阅与额度"),
            h("span", { className: "qr-section__hint" }, "大数字与进度条均为已用占比 · 订阅取最受限窗口")),
          providerErrors > 0 && h(Notice, { tone: "danger", title: `${providerErrors} 家厂商采集异常` }, "异常已标在对应卡片上，其他厂商不受影响。"),
          (overview.providers || []).length ? h("div", { className: "qr-provider-grid" },
            overview.providers.map((card) => h(ProviderCard, { key: card.key || card.name, card, isPreferred: Boolean(preferredKey && card.key === preferredKey), onRetry: () => setRevision((value) => value + 1) }))) :
            h(EmptyState, { title: "还没有额度数据" }, "采集器写入本地快照后，这里会显示四家额度。"))),
      !fatal && activePage === "overview" && !overview && state.overviewError && h(Notice, { tone: "danger", title: "额度暂时不可用" }, "用量数据仍可查看，请稍后重试额度读取。"),
      !fatal && activePage === "usage" && spend && h(SpendSection, { spend, error: state.spendError }),
        !fatal && activePage === "capability" && h(CapabilitySection, { state: capState, onRefreshed: () => setRevision((value) => value + 1) }),
        !fatal && activePage === "settings" && h(SettingsSection, { state: settingsState }),
      !fatal && activePage === "usage" && !spend && state.spendError && h("section", { className: "qr-section" },
        h("h2", null, "用量与花费"), h(EmptyState, { title: "用量暂时不可用" }, "账本暂不可读，请稍后重试。")),
      !fatal && activePage === "decisions" && h(DecisionsSection, {
        state: decisionsState, sample,
        onToggleSample: () => setSample((old) => ({ sample: !old.sample })),
        expanded, onExpand: (openId) => setExpanded({ openId }),
        feedback: (decisionsState.decisions && decisionsState.decisions.feedback) || {},
        onFeedback: submitFeedback, busyId, feedbackError,
        onRetry: () => setRevision((value) => value + 1),
      }));
  }

export default {
  id: "quota-router",
  name: "成本中心",
  description: "四家额度、订阅用量、真实现金支出与决策审计",
  register(ctx) {
    ctx.registerMany([
      { id: "page", area: ROUTES_AREA, data: { path: "/quota-router" }, render: () => React.createElement(CostCenterPage, { ctx }) },
      { id: "nav", area: SIDEBAR_NAV_AREA, data: { path: "/quota-router", label: "成本中心", codicon: "graph" } },
    ]);
  },
};
