// quota-router 前端构建：唯一源码 frontend/src/ui.js → 产出两端产物
//   dashboard/dist/index.js  （web dashboard：IIFE + SDK fetchJSON）
//   desktop/plugin.js         （desktop：ESM + ctx.rest）
// 用法：node frontend/build.mjs
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const src = fs.readFileSync(path.join(here, "src/ui.js"), "utf8");

const stamp = new Date().toISOString().replace(/[-:T]/g, "").slice(0, 14);
for (const rel of ["dashboard/dist/index.js", "desktop/plugin.js"]) {
  const f = path.join(root, rel);
  if (fs.existsSync(f)) fs.copyFileSync(f, `${f}.bak-${stamp}`);
}

/* ---------------- web dashboard ---------------- */
const WEB_HEAD = `(() => {
  "use strict";

  const { React, fetchJSON } = window.__HERMES_PLUGIN_SDK__;
  const h = React.createElement;
  const api = (p, o) => {
    const opt = Object.assign({}, o || {});
    if (opt.body !== undefined && typeof opt.body !== "string") {
      opt.body = JSON.stringify(opt.body);
      opt.headers = Object.assign({ "Content-Type": "application/json" }, opt.headers || {});
    }
    return fetchJSON("/api/plugins/quota-router" + p, opt);
  };

`;
const WEB_TAIL = `
  window.__HERMES_PLUGINS__.register("quota-router", CostCenterDashboard);
})();
`;
const webOut = WEB_HEAD + src + WEB_TAIL;

/* ---------------- desktop plugin ---------------- */
const DESK_HEAD = `import React from "react";
import { ROUTES_AREA, SIDEBAR_NAV_AREA } from "@hermes/plugin-sdk";

const h = React.createElement;
let __apiCtx = null;
const api = (p, o) => __apiCtx.rest(p, o);

`;
const DESK_TAIL = `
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
`;
let deskBody = src;
if (!deskBody.includes("function CostCenterDashboard() {")) throw new Error("CostCenterDashboard not found");
deskBody = deskBody.replace(
  "function CostCenterDashboard() {",
  "function CostCenterPage({ ctx }) {\n  __apiCtx = ctx;"
);
if (!deskBody.includes("}, [days, revision]);")) throw new Error("useEffect deps anchor not found");
deskBody = deskBody.replace("}, [days, revision]);", "}, [ctx, days, revision]);");

fs.writeFileSync(path.join(root, "dashboard/dist/index.js"), webOut);
fs.writeFileSync(path.join(root, "desktop/plugin.js"), DESK_HEAD + deskBody + DESK_TAIL);
console.log("built:", "dashboard/dist/index.js", webOut.length, "|", "desktop/plugin.js", DESK_HEAD.length + deskBody.length + DESK_TAIL.length);
