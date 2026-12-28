# ZWRT 可视化动效全面升级设计规范（吸收 `netqmon` 动画工程 5 大精华）

> **改造范围**：不新增插件仓库、不新增后端常驻进程、不修改 `ucode` RPC 与 UCI 契约；直接在现有 **`AA9skillz-BN/luci-theme-zwrt`**（`v2.8.1` → `v2.9.0`）与 **`AA9skillz-BN/luci-app-zwrt-dash`**（`v2.8.0` → `v2.9.0`）两大核心前端仓库落地 5 项动效与可视化升级，并同步 `AA9skillz-BN/OpenWRT-CI` 的 `Profiles/packages.lock.json`。

---

## 1. 背景与目标（Intent & Why）

在调研 `jarvis2f/netqmon` 后，确认无需新建重型 eBPF 监控插件，但其前端可视化动画的 5 项工程设计高度契合 ZWRT 现有仪表盘与极光主题，能够显著消除当前界面的机械跳动感、提升交互空间层次，并兼顾移动端省电：

1. **当前拓扑图（`zwrt-dash/topology.js`）**：每次 3s 轮询重建 `container.innerHTML` + CSS `stroke-dasharray` 虚线，刷新时动画相位重置跳动，且视觉仅靠单色虚线表达速率。
2. **当前动画省电机制**：仅有 `visibilitychange` 停轮询与手动 `low_power` 按钮，缺少 `IntersectionObserver` 视口外零帧冻结、以及手机触屏端自动降帧/降 DPR/降粒子密度机制。
3. **当前悬停交互（雷达 / 拓扑 / 防火墙管线）**：缺乏「聚光灯暗淡其余、聚焦当前路径」且不中断动画相位的空间层次；Wi-Fi 雷达多设备时缺少自动碰撞避让标签。
4. **当前主题缓动与立体反馈（`luci-theme-zwrt`）**：`tokens.css` 仅有一条通用 `--zw-ease` 曲线；AP3000M CNC 数字孪生与核心状态卡缺乏克制的桌面端 3D 微倾与高光反馈。
5. **当前吞吐泳道图（`zwrt-dash/charts.js`）**：每次刷新重插整段 SVG DOM，导致悬停十字准星闪烁消失；且突发峰值滑出窗口时 Y 轴上限瞬间下坠造成画面突兀跳跃。

---

## 2. 方案选型（Approaches）

| 方案 | 说明 | 优缺点与取舍 |
| :--- | :--- | :--- |
| **方案 A（选定）：主题层提供共享动效基座 + 仪表盘层原生 Canvas/SVG 增量引擎（带独立降级适配）** | `luci-theme-zwrt` 提供全局 `window.zwrtMotion` 调度器/微倾工具、4 档语义缓动 Token 与防火墙流向聚光灯；`luci-app-zwrt-dash` 优先接入 `window.zwrtMotion`，同时内置轻量独立适配器（在 Bootstrap/Argon 等其他主题下依然完整工作） | 零外部库、保持 `PKGARCH:=all` 轻量体量与 `zwrt-store` 热更新兼容；主题与插件协同统一且零硬耦合 |
| 方案 B（未选）：全部逻辑孤立塞入 `luci-app-zwrt-dash` | 不改动 `luci-theme-zwrt` | 主题缓动仍只有单曲线，防火墙管线图无法获得聚光灯交互，且其他 ZWRT 插件无法共享视口降载调度器 |
| 方案 C（未选）：引入 `framer-motion` / `d3` / `echarts` 等第三方动画图表库 | 用成熟前端库替代手写 Canvas/SVG | 破坏原生 LuCI 零打包架构，增加数百 KB 静态资源与浏览器解析开销，不符合 ZWRT 极简高性能原则 |

---

## 3. 目标、非目标与硬约束

### 目标（Goals）
1. **光纤粒子光束拓扑 + 持久 DOM 增量更新**：`zwrt-dash` 拓扑图切换为 Canvas 2D 光纤粒子光束 + 持久 DOM 节点增量刷新，轮询刷新零闪烁、动画相位永不断裂、速率变化平滑缓动。
2. **四重自动降载调度器（`window.zwrtMotion`）**：统一响应 `IntersectionObserver`（滚出视口 0% CPU）、`document.hidden`（切后台冻结）、`(pointer: coarse)`（触屏自动 24fps + `dpr=1` + 40% 粒子密度）与 `prefers-reduced-motion` / `html[data-aurora-motion="off"]`。
3. **零重绘「聚光灯」悬停聚焦 + 正弦粒子淡入淡出 + AABB 标签避让**：同时落地到 `zwrt-dash` 拓扑图、Wi-Fi 极坐标雷达与 `luci-theme-zwrt` 防火墙管线图。
4. **分层语义缓动 Token + 克制桌面 3D 微倾**：`tokens.css` 升级 4 档物理语义曲线；桌面端仅对视觉焦点载体——`zwrt-dash` 的 AP3000M CNC / 矢量硬件数字孪生画框（`.zd-cnc-frame` / `.zd-cnc-frame-lg`）与防火墙总览静态 KPI 卡（`.zw-fw-kpi`）增加 `±2.2°–3°` 3D 微倾与微弱边缘高光（触屏、节能与减弱动态模式下彻底关闭；`zwrt-dash` 高频 3s 刷新的 6 枚 `.zd-kpi-card` 保持静止稳定，避免高频读写晃动）。
5. **吞吐泳道命令式 SVG 更新 + Y 轴上限阻尼**：保持 SVG 骨架常驻，仅命令式更新 `d`/`cx`/`cy` 属性与文字，保留悬停十字准星，Y 轴上升瞬时响应、下降平滑阻尼。

### 非目标与反目标（Non-Goals & Anti-Goals）
- **不改任何后端文件**：不改 `zwrt-dash.uc`、`zwrt-theme.uc`、UCI 配置结构、ACL 或 `menu.d`（确保与现有已装固件 100% 向后兼容）。
- **绝不新增 `backdrop-filter: blur()`**：严禁把毛玻璃叠在 Canvas 粒子画布或高频刷新卡片上。
- **绝不引入未转义动态 HTML**：增量 DOM 更新优先用 `textContent` / `setAttribute` / `classList`，需要拼接 HTML 片段时必须经 `zfmt.escHtml()`。
- **绝不产生内存/监听器泄漏**：持久 DOM 化后必须采用事件委托防止重复绑监听，且 `overview.js` 页面销毁（`cleanupView`）必须注销所有 `rAF`、`IntersectionObserver`、`ResizeObserver`、`MutationObserver` 与指针事件。
- **保证预压缩资产同步**：`luci-theme-zwrt` 修改 CSS/JS 后必须运行 `python3 scripts/build_bundle.py` 重新生成 `zwrt.min.css`、`zwrt.min.css.gz`、`zw-ui.js.gz`、`menu-zwrt.js.gz` 并通过 `--check` 校验。

---

## 4. 详细设计

### 模块一：`luci-theme-zwrt` 共享动效基座与防火墙管线聚光灯（`v2.9.0`）

#### 1.1 分层语义缓动 Token（`htdocs/luci-static/zwrt/css/tokens.css` + `base.css` / `components.css` / `firewall.css`）
在 `:root` 中保留原有 `--zw-ease: cubic-bezier(0.22, 1, 0.36, 1)` 完全兼容，同时新增语义分层曲线与时长 Token：
- `--zw-ease-snap: cubic-bezier(0.2, 0.8, 0.2, 1);` / `--zw-dur-fast: 120ms;`（按钮、切换开关、筛选胶囊、悬停微反馈）
- `--zw-ease-smooth: cubic-bezier(0.22, 1, 0.36, 1);` / `--zw-dur-med: 240ms;`（面板展开、抽屉滑出、聚光灯透明度切换）
- `--zw-ease-spring: cubic-bezier(0.34, 1.45, 0.64, 1);` / `--zw-dur-spring: 300ms;`（Toast 入场、状态徽章轻弹性提示）
- `--zw-ease-exit: cubic-bezier(0.4, 0, 1, 1);` / `--zw-dur-exit: 160ms;`（退出消隐）

在 `base.css` 中保持 `@media (prefers-reduced-motion: reduce)` 的全局 `0.01ms` 无障碍降级规则不变；**`[设计拍板]` 不把 `:root[data-aurora-motion="off"]` 放入通配符 `*, *::before, *::after` 过渡杀手规则**——`aurora_motion="off"` 仅关闭持续/装饰型动画（极光背景微呼吸、拓扑 Canvas 粒子流、雷达呼吸光环、3D 微倾），保留按钮/弹窗/聚光灯等短促功能性过渡，确保与设置页「静态极光 / 极光微呼吸」文案语义完全一致。在 `components.css` 与 `firewall.css` 中将对应组件过渡按语义切换到 `--zw-ease-snap` / `--zw-ease-smooth` / `--zw-ease-spring`。

#### 1.2 全局动效调度器与 3D 微倾工具（`htdocs/luci-static/zwrt/zw-ui.js`）
在现有 `zw-ui.js` 中扩展并挂载 `window.zwrtMotion`（严格 ES5 兼容风格，与现有 `zw-ui.js` 保持一致）：
- `window.zwrtMotion.getProfile()`：返回实时能力画像（`[设计拍板]` 明确区分系统无障碍 `reduced` 与持续动效开关 `ambientOff`）：
  ```js
  {
    reduced: Boolean,      // 仅系统 prefers-reduced-motion: reduce
    auroraOff: Boolean,    // html[data-aurora-motion="off"]
    ambientOff: Boolean,   // reduced || auroraOff（关闭持续粒子/呼吸/3D微倾，不扼杀短功能过渡）
    coarse: Boolean,       // matchMedia('(pointer: coarse)')
    hidden: Boolean,       // document.visibilityState === 'hidden'
    fps: Number,           // ambientOff ? 0 : (coarse ? 24 : 60)
    maxDpr: Number,        // coarse ? 1 : Math.min(2, window.devicePixelRatio || 1)
    densityScale: Number,  // ambientOff ? 0 : (coarse ? 0.4 : 1.0)
    allowTilt: Boolean     // !ambientOff && !coarse
  }
  ```
- `window.zwrtMotion.observe(el, onChange, opts)`：
  - 为目标元素建立单一生命周期句柄，统一监听：
    1. `IntersectionObserver`（`threshold: 0.02`，无 IO 环境默认 `inView = true`）；
    2. `document.visibilitychange`；
    3. `matchMedia('(prefers-reduced-motion: reduce)')` 与 `matchMedia('(pointer: coarse)')` 变更；
    4. `MutationObserver` 监听 `document.documentElement` 的 `data-aurora-motion` 属性变化；
  - 计算 `active = inView && !hidden && !ambientOff && !manualPaused && !opts.lowPower` 并回调 `onChange(state)`；
  - 返回句柄 `{ setPaused(bool), setLowPower(bool), getState(), destroy() }`，调用 `destroy()` 彻底解绑全部观察者。
- `window.zwrtMotion.bindTilt(el, opts)`：
  - 默认 `maxDeg = 3`、`perspective = 900`；仅在 `getProfile().allowTilt === true` 时响应 `pointermove`（限定 `ev.pointerType !== 'touch'`）；
  - 使用单帧 `rAF` 合批更新 `el.style.transform = 'perspective(900px) rotateX(...) rotateY(...)'` 与 CSS 变量 `--zw-glare-x` / `--zw-glare-y`（纯径向渐变高光，零 `backdrop-filter`）；
  - `pointerleave` / `pointercancel` 或进入 `ambientOff`/`coarse` 状态时立即平滑复位并清理 inline transform；
  - 在 `zw-ui.js` `boot()` 与增量 `MutationObserver` 中自动扫描 `[data-zw-tilt]` 元素（不重复绑定，带清理能力）；为 `firewall.js` 的 `.zw-fw-kpi` 静态汇总卡添加 `data-zw-tilt="subtle"`（最大 `2.2°`）。

#### 1.3 防火墙管线图「聚光灯路径聚焦」（`htdocs/luci-static/resources/zwrt-theme/nft-flow.js` + `firewall.css`）
- 在 `renderPipeline(stages)` 中为每个阶段节点（`ingress`, `prerouting`, `input`, `output`, `forward`, `postrouting`, `egress`）、本机徽章（`local`）与箭头连接符（`.zw-nft-conn`）标注 `data-stage-id` 与 `data-path-groups`（`local` 分支路径为 `ingress -> prerouting -> input -> local -> output -> postrouting -> egress`；`forward` 分支路径为 `ingress -> prerouting -> forward -> postrouting -> egress`；共享阶段 `ingress/prerouting/postrouting/egress` 同时归属两侧或高亮完整可达路径）。
- 悬停或键盘聚焦任一激活的 `.zw-nft-node` 时，**仅通过切换 `.zw-nft-pipeline.has-spotlight` 与相关节点/箭头的 `.is-spot` class** 实现聚光灯聚焦（非路径节点与箭头平滑降为 `opacity: 0.25`，焦点路径节点微亮边框与箭头流动感），**零 DOM 重建**；移出或失焦立即恢复。
- `nftModel` / `nftFlow` 暴露纯函数辅助（如 `getStageSpotlightSet(hookId)`）供 `tests/test_firewall_models.mjs` 单测断言路径集合正确性。

---

### 模块二：`luci-app-zwrt-dash` 5 项动效深度升级（`v2.9.0`）

#### 2.1 轻量独立动效适配模块（新增 `htdocs/luci-static/resources/zwrt_dash/motion.js` 并纳入 `Makefile` 安装清单）
- 作为 LuCI `baseclass` (`zwrt_dash.motion`)，封装对 `window.zwrtMotion` 的透明代理：
  - 若运行在 `luci-theme-zwrt v2.9.0+` 下，直接委托 `window.zwrtMotion.observe` / `bindTilt` / `getProfile`；
  - 若运行在 Bootstrap / Argon 或旧版主题下，内置同等精简实现（`IntersectionObserver` + `visibilitychange` + `coarse`/`reduced-motion` + `data-aurora-motion` 检测 + `bindTilt`），保证 `zwrt-dash` 独立可用零退化。
- 提供纯数学辅助函数（便于 Node.js 精确单元测试）：
  - `smoothCubicPoint(p0x, p0y, p1x, p1y, t, vertical)`：返回曲线上坐标 `{ x, y, nx, ny }`（含单位法向量，支持桌面水平布局与移动端纵向堆叠布局）；
  - `beamMetrics(bytesPerSec, profile)`（`[设计拍板]` 统一使用 **bytes/sec**，与 `topology.js` 既有 `wireDuration` 及 `derived.*Rate` 单位完全一致，避免 8× 单位混淆）：`< 2048 B/s` 视为空闲（`width = 0, count = 0`）；`2 KB/s` 至 `100 MB/s+` 对数插值计算光纤束宽度（桌面 `8–20px` / 触屏 `6–14px`）、目标粒子数（桌面 `14–64`，乘以 `densityScale`）与速度（`48–190 px/s`）；
  - `stepSmoothRate(current, target, dtSec)`：指数平滑逼近速率；
  - `sineEnvelopeAlpha(t)`：返回 $0.25 + 0.75\sin(\pi t)$。

#### 2.2 拓扑图：Canvas 2D 光纤粒子光束 + 持久 DOM 增量更新 + 聚光灯 + 硬件孪生 3D 微倾（`topology.js` + `drawer.js` + `overview.js` + `overview.css`）
- **图层结构**（`.zd-topo-stage` 内）：
  1. `.zd-topo-backdrop`（`z-index: 0`）：原有暗点网格与 PCB 走线；
  2. `<canvas class="zd-topo-canvas" aria-hidden="true">`（`z-index: 1`）：Canvas 2D 光纤粒子光束层；
  3. `<svg class="zd-topo-wires" aria-hidden="true">`（`z-index: 1`）：底层柔和轨道线、主上行三行速率标签，以及在「节能/暂停/减弱动态/无 Canvas」时自动显现的静态虚线降级轨道；
  4. `.zd-topo-grid`（`z-index: 2`）：持久化 `.zd-node` 卡片网格；
  5. 右上角精巧动效开关按钮 `.zd-topo-motion-btn`（`[设计拍板]` `manualPaused` 持久化于 `localStorage` 键 `zw-dash-topo-paused`，不改 UCI；遵循严格优先级 `active = inView && !hidden && !ambientOff && !lowPower && !manualPaused`——当 `low_power` 或 `ambientOff` 开启时，按钮置为禁用态并提示「已由节能/静态模式暂停」，绝不与全局省电/无障碍开关冲突；否则可随时独立启停拓扑粒子而不影响 3s 数据轮询）。
- **持久 DOM 增量更新**：
  - 每次 `renderTopology(container, data, derived, opts)` 先构建结构签名 `topoSig`（含 `compact` 标志、各列节点 ID 序列与 `isAp3000m` 标志）。
  - 若 `container._zdTopoState && container._zdTopoState.sig === topoSig`：**保留现有 `.zd-topo-stage`、`<canvas>`、`<svg>`、粒子数组与所有 `.zd-node` DOM 元素**，仅逐节点更新文本内容、状态 class、信号点、AP3000M CNC 徽章/LED 状态与 SVG 轨道速率标签（文字速率节流 ≥ 300ms），并把最新 `connections` 目标速率喂给 Canvas 动画引擎做平滑过渡！
  - 若 `topoSig` 变化：保留已有的 `smoothRates`（按 `from->to` 键迁移）与 `manualPaused` 状态，仅重建网格与轨道几何，重新绑定 `.zd-cnc-frame` 的 `bindTilt`。
- **Canvas 2D 光纤粒子光束渲染**：
  - 在 `motion.observe(stage, ...)` 激活且未暂停时启动 `rAF` 节流循环（按 `profile.fps` 控帧，桌面 60fps、触屏 24fps；`dt` 钳位在 `<= 0.05s` 防切屏归来粒子飞跃）；
  - 每个连接维护粒子池（每颗粒子含 `t`、`speedJitter`、`lateral = (Math.random() + Math.random() - 1) * 0.95`、`radius`、`alphaScale`）；
  - 绘制顺序：先绘制柔和光束底带（宽 `beamW`、低透明主色），再批量绘制核心高亮粒子（沿法线偏移 `lateral * beamW * 0.48`，透明度乘以 `sineEnvelopeAlpha(t)` 和聚光灯系数）；颜色从计算样式读取 `--zd-dl` / `--zd-accent` / `--zd-wire-idle` 并随主题切换刷新缓存；
  - 处于暂停、`lowPower` 或 `ambientOff` 时，清空 Canvas 仅保留 SVG 柔和轨道与速率标签，CPU 占用为 0%。
- **拓扑聚光灯悬停聚焦（`computeTopoSpotlight(nodeId, connections)`）**：
  - 在 `stage` 上通过事件委托监听 `.zd-node` 的 `pointerenter`/`pointerleave` 与 `focusin`/`focusout`；
  - `[设计拍板]` 明确路径遍历语义（每条连线携带 `online` 与 `primary` 元数据）：
    - **悬停下游节点**（SSID / 射频 / 有线中枢 / 网口）：高亮其下游子节点、自身、上游父链直至 `center-twin`，并仅高亮进入 `center-twin` 的**在线上行链路**（若上行均离线则回退主上行 `primary`），离线/备用上行保持暗淡，直指真实出网路径；
    - **悬停某条上行**（`up-5g` 或 `up-wan`）：高亮该上行 → `center-twin` → 全部在线下游路径，同时暗淡另一条上行以做通道隔离；
    - **悬停 `center-twin`**：高亮 `center-twin` 及全部**在线**直连/子链，离线端口与离线射频保持暗淡；
  - 给 `stage` 添加 `.has-spotlight`，给命中 `.zd-node` 添加 `.is-spot`（非命中节点 CSS 过渡至 `opacity: 0.28`），Canvas 渲染器对非命中连线直接乘以 `0.15` 透明度，**不重置粒子位置、不重建 DOM**。
- **硬件数字孪生 3D 微倾**：
  - `[设计拍板]` 仅绑定到内部硬件视觉画框 **`.zd-cnc-frame`**（而非整张 `.zd-node-twin` 按钮），避免 `.zd-twin-foot` 底部文字因 3D 透视变换产生发虚；同时在右侧详情抽屉 `drawer.js` 打开设备详情时为大图 **`.zd-cnc-frame-lg`** 同步绑定 `motion.bindTilt(..., { maxDeg: 3 })`，并在 `drawer.destroy()` / 关闭抽屉时彻底解绑（触屏 / `lowPower` / `ambientOff` 自动关闭）。
- **事件委托与彻底清理（`overview.js`）**：
  - `bindTopologyClicks()` 改为在 `topo-host` 上单次事件委托（检查 `host._zdClickBound` 防重复绑定）；
  - 导出 `ztopo.destroyTopology(container)`，在 `overview.js` 的 `cleanupView()` 中调用，彻底停止 `rAF`、断开 `ResizeObserver` / `motion` 观察器并解绑 tilt。

#### 2.3 Wi-Fi 极坐标雷达：AABB 标签避让 + 聚光灯聚焦 + 悬停状态保持（`charts.js` + `overview.js` + `overview.css`）
- 新增纯函数 `layoutRadarLabels(nodes, opts)`（导出供 Node.js 单元测试）：
  - 输入雷达节点列表与画布边界（`320 x 260`，避开中心 AP 区域 `cx=160, cy=130, r=24` 与四周留白）；
  - 优先级排序：`weak` 弱信号终端优先 → 实时速率 `_rateTotal` 降序 → 信号由弱到强；
  - 最多放置 `maxLabels`（默认 8 个，避免密集拥挤），每个标签测试 6 个候选偏移方位（上方、右上方、右侧、下方、左下方、左侧），用 AABB 矩形碰撞检测跳过任何与已放标签、节点圆心或中心 AP 重叠的候选；全冲突则该次要标签自动退让隐藏（悬停仍可在 HUD 查看完整信息）。
- **零重绘聚光灯与悬停期实时刷新**：
  - 渲染时把每个节点的圆点 `<g class="zd-radar-node">` 与可选标签 `<g class="zd-radar-lbl" data-mac="...">` 绑定同一 `data-mac`；
  - 悬停或键盘聚焦任一节点时，给 `.zd-radar-svg` 加 `.has-spotlight`，给对应 `data-mac` 的节点与标签加 `.is-spot`（其余节点与标签平滑淡出到 `opacity: 0.18`），绝不重绘 SVG 也不打断活跃终端的光环呼吸动画；
  - `[设计拍板]` 移除 `overview.js` 中原先用于规避整块重绘闪断的 `lanesBusy` / `radarBusy` 悬停冻结门控（并同步更新 `tests/test_dash.py` 中的旧契约断言为增量刷新契约）：
    - 雷达在 `container._zdRadarHoverMac` 记录当前悬停 MAC，3s 轮询照常增量更新点位与 HUD 实时数据；若该 MAC 在刷新后已离线消失，则平滑退出聚光灯并恢复默认 HUD 提示；
    - 提供 `destroyCharts(lanesHost, radarHost)` 在 `cleanupView()` 中统一清理状态与监听。

#### 2.4 多泳道吞吐图：命令式 SVG 增量更新 + `2.5` 友好刻度 + Y 轴上限阻尼（`charts.js` + `overview.js`）
- **升级 `niceCeiling(maxVal, unit)`**：将归一化分档从 `1.2 / 2 / 5 / 10` 升级为更符合人类带宽直觉的 **`1 / 1.5 / 2 / 2.5 / 5 / 10`**（例如 25 Mbps、250 Kbps 而不是尴尬的 50 Mbps 留半片空白）。
- **新增纯函数 `dampCeiling(prevCeil, targetCeil)`**（导出供 Node.js 单元测试）：
  - 若 `!prevCeil || prevCeil <= 0 || targetCeil >= prevCeil`：立即返回 `targetCeil`（流量拉升瞬间抬高坐标轴，绝不削顶）；
  - 若 `targetCeil < prevCeil`：执行阻尼平滑 `next = prevCeil + (targetCeil - prevCeil) * 0.25`，当 `(prevCeil - targetCeil) / prevCeil <= 0.04` 时对齐收敛至 `targetCeil`，彻底消除突发峰值离开窗口时曲线整体竖直跳动。
- **命令式增量更新（零 `innerHTML` 重建，移除 `lanesBusy` 冻结）**：
  - 在 `container._zdLanesState` 缓存 `{ sig, ceilByKey, laneEls, hoverRatio, hoverClientX, hoverClientY }`（`sig = chartStyle + ':' + laneTitles.join('|')`）；
  - 当 `sig` 未变且为 `area` 模式时，**复用全部泳道 DOM 与 `<svg>`**，仅：
    1. 更新左侧当前速率 / 峰值 / 上限 `textContent`；
    2. 命令式调用 `path.setAttribute('d', ...)` 更新下行/上行折线与面积路径、`circle.setAttribute('cx'/'cy', ...)` 更新末端圆点；
    3. 更新底部时间轴文字；
    4. 若用户当前正悬停查看十字准星（`hoverRatio != null`），随 3s 轮询用最新滑动时间戳与速率无缝刷新准星位置与浮窗数值，**不再冻结也不闪烁消失**！
  - `bar` 柱状图模式也仅增量更新柱状 `<g class="zd-bars-layer">` 与文字，同样保留外层泳道骨架与悬停准星。

---

## 5. 交给实现者的设计自由度（Left to the Builder）

- Canvas 光纤粒子圆点绘制细节（如核心亮斑双层填充或渐变半径比例、微调粒子速度系数与最大数量上限）。
- `layoutRadarLabels` 字符宽度估算系数与 6 个候选偏移坐标的微调像素值（须确保经单测验证零 AABB 重叠且全部落在 `viewBox` 边界内）。
- `overview.css` / `firewall.css` 中聚光灯淡出透明度（`0.15–0.28` 区间）与高光渐变色值在亮/暗/AMOLED 三种模式下的视觉平衡。

---

## 6. 验收门禁（Acceptance Gate）

1. **`luci-theme-zwrt` 验证（`v2.9.0`）**：
   - `python3 scripts/build_bundle.py --check` 通过（`zwrt.min.css` 及 3 个 `.gz` 伴生文件 100% 同步）；
   - `node --check` 校验所有修改 JS 语法无误；
   - `node tests/test_firewall_models.mjs` 新增并验证 `nft-flow` 阶段聚光灯路径集合断言；
   - `python3 -m unittest tests/test_theme.py` 新增并验证：4 档语义缓动 Token 存在且被消费、`window.zwrtMotion`（`getProfile` / `observe` / `bindTilt` 触屏与 `reduced-motion` 自动降载、解绑清理）在 Node DOM 沙箱下的真实行为测试、`Makefile` 打包与资产完整性全部通过；
   - GitHub Actions CI 全绿 + 发布 `v2.9.0`。
2. **`luci-app-zwrt-dash` 验证（`v2.9.0`）**：
   - `node --check` 校验 `motion.js`、`topology.js`、`charts.js`、`overview.js`；
   - `python3 -m unittest tests/test_dash.py` 新增并验证：
     - `motion.js` 曲线坐标/法线、对数光纤宽度、三角分布与正弦包络、降载降密与独立 fallback 行为；
     - `topology.js` 持久 DOM 复用（相同 `topoSig` 不重建节点、变化时迁移平滑速率）、拓扑聚光灯连通子图计算、`destroyTopology` 清理；
     - `charts.js` `niceCeiling`（含 `2.5` 档）、`dampCeiling` 瞬升缓降阻尼、`layoutRadarLabels` 零重叠碰撞避让与边界约束、`renderThroughputLanes` 命令式 `setAttribute('d')` 增量更新与悬停保持；
     - `Makefile` 含 `motion.js` 安装规则及模拟 `BuildPackage` 安装测试全部通过；
   - GitHub Actions CI 全绿 + 发布 `v2.9.0`。
3. **生态集成（`OpenWRT-CI`）**：
   - 同步 `Profiles/packages.lock.json` 指向 `luci-theme-zwrt v2.9.0` 与 `luci-app-zwrt-dash v2.9.0`，触发并确认 `BUILD-CHECKS.yml` 全绿。
