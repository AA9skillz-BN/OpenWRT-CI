# ZWRT 全系统可视化升级 — 第 2 批（PBR / Behav / Files）详细设计规格

- **日期**：2026-12-22
- **状态**：待审批（Brainstorming 规格评审）
- **延续架构**：方案 A（各插件仓库纯原生 SVG 自包含 + 统一 `--zw-*` 明暗语义 Token，零第三方图表库，零常驻进程，零新增安装文件路径）
- **适用仓库（第 2 批）**：
  - `AA9skillz-BN/luci-app-zwrt-pbr`（`v1.0.0` → `v1.1.0`）
  - `AA9skillz-BN/luci-app-zwrt-behav`（`v1.0.0` → `v1.1.0`）
  - `AA9skillz-BN/luci-app-zwrt-files`（`v1.0.0` → `v1.1.0`）
  - `AA9skillz-BN/OpenWRT-CI`（`Profiles/packages.lock.json` 锁同步与 `BUILD-CHECKS.yml` 门禁验收）

---

## 1. 设计目标与工程硬约束（Global Constraints）

1. **三项高交互可视化能力闭环**：
   - **`zwrt-pbr v1.1.0`**：交互式多出口 SVG 桑基分流图（保持 `root/usr/sbin/zwrt-pbr` 防火墙数据面零改动，按 nftables 规则现有 `counter` 命中次数加权线宽）+ Trace 追踪路径高亮与流向动画。
   - **`zwrt-behav v1.1.0`**：交互式 24 小时跨午夜可点击甘特时段表（含路由器当前时刻红线、草稿即点即预览与一键保存）+ 单设备 HTB 带宽占比条 & 日/月流量配额 SVG 环形仪表。
   - **`zwrt-files v1.1.0`**：交互式磁盘/目录空间 Squarified SVG Treemap（纯 `ucode` 沙箱有界统计 `du` RPC，点击目录块下钻、支持返回上级与跳转文件浏览）+ 流式上传实时速率迷你曲线与 ETA 进度条。
2. **零新增依赖与零常驻进程**：
   - 纯原生 SVG + LuCI JS + `ucode`；零 ECharts / Chart.js / D3 / jQuery / Python；零后台常驻守护进程；零新增 Makefile 安装文件路径（全部前端逻辑直接内聚在各自 `overview.js` / `overview.css` 中）。
3. **明暗双模、移动端与无障碍达标**：
   - 全量消费 `--zw-*` 语义变量并提供 Bootstrap 回退色，同时声明 `:root[data-theme="dark"]` 与 `html.dark` 暗色规则。
   - 非纯色编码：离线回退/严格阻断、断网时段、配额超限均叠加虚线/斜纹/图标/文字标签；可交互 SVG 节点提供 `tabindex="0"`、`role="button"`、`aria-label` 与 `Enter`/`Space` 触发。
   - 动效抑制：严格同时响应 `@media (prefers-reduced-motion: reduce)` 与 `html[data-aurora-motion="off"]`。
   - 卡片内边距与窄屏安全：全部新卡片保留统一内边距，并在 `<= 620px` 移动端不产生静默裁切。
   - 全量字符串安全转义：规则名、设备名、域名、文件名在拼入 SVG/HTML 前必须经 `escHtml` 转义或使用 `textContent` / LuCI `E()` 构造。
   - `ucode` 安全：`PKGARCH:=all`、Makefile 禁用 `$$f`、`.uc` 禁用 `/\x00/` 与 PCRE `(?:`。

---

## 2. 模块一：`luci-app-zwrt-pbr`（`v1.0.0` → `v1.1.0`）

### 2.1 后端实时 nftables 计数器读取（`root/usr/share/rpcd/ucode/zwrt-pbr.uc`）

1. **零新增 ACL、防火墙数据面零改动**：复用已有只读 RPC `luci.zwrt_pbr.state`，**不修改 `root/usr/sbin/zwrt-pbr`**（避免触碰现网转发路径；注：由于 `ct state established,related ct mark != 0 return` 位于策略规则之前且 TurboACC 硬件分载流量不经过 nftables，放行规则的 `counter` 反映的是**新建流命中次数**，而 `strict` 阻断规则反映的是**拦截包计数**，前端将诚实按「命中计数」标注，不误导为全流总字节）。
2. **新增 `readNftCounters(enabled)`**：
   - 若 `!enabled`：直接返回 `{}`（零外部调用）。
   - 在 `SYSROOT` 模式：尝试读取 `readfile(sp('/tmp/mock-nft-json'))`；真实路由模式：使用 `popen('nft -j list table inet zwrt_pbr 2>/dev/null', 'r')` 读取 JSON（若命令失败或表不存在则安静返回 `{}`）。
   - 解析 `parsed.nftables` 数组：对每个含 `entry.rule` 且 `entry.rule.comment` 以 `'pbr:'` 开头的规则（与 `root/usr/sbin/zwrt-pbr:259` 的 `comment "pbr:${sec}"` 严格对应），提取 `sec = substr(comment, 4)`，遍历 `entry.rule.expr` 查找含 `counter` 对象的项，累加（同 section 如存在多条规则时安全求和）`{ packets, bytes }`。
3. **`state` 返回体向后兼容扩展**：
   - `version` 升级为 `'1.1.0'`。
   - `rules[]` 每条规则新增只读数值字段 `hits_packets`（整数，默认 `0`）与 `hits_bytes`（整数，默认 `0`）。

### 2.2 前端 SVG 桑基分流图与 Trace 路径高亮（`overview.js` + `overview.css`）

1. **资源版本**：`overview.css?v=1.1.0`；`Makefile` `PKG_VERSION:=1.1.0`。
2. **纯函数导出（挂载至 view 原型便于 Node 单测）**：
   - `escHtml(s)`、`fmtBytes(n)`。
   - `computeSankeyLayout(uplinks, rules, globalCfg, traceResult)`：
     - **坐标系**：`viewBox="0 0 760 H"`（`H = Math.max(200, Math.min(400, 44 + Math.max(leftNodes.length, rightNodes.length) * 44))`）。
     - **左列（规则/源流量节点，`x = 14, w = 166`）**：
       - 取已启用的规则（按 `priority` 升序，最多展开 `7` 条独立规则节点；超出 7 条时合并为第 8 条聚合节点 `+N 条其他规则`，累加其命中计数）。
       - 最底部固定追加 `其余局域网流量 (默认)` 兜底源节点（`id: '__default_src__'`）。
       - 停用规则不占主动流道，但当无任何启用规则或总开关关闭时仍渲染预览拓扑与状态角标。
     - **右列（出口汇节点，`x = 580, w = 166`）**：
       - 自动发现的各上行口（`wan`, `fm350`, `usbwan`, ...）节点，显示在线/离线标记、`mark` 与该出口汇总命中次数（`N 次命中`）。
       - 固定追加 `系统默认路由` 节点（`id: '__default_dst__'`），承接兜底流量与离线回退（`fallback`）流量。
       - 仅当存在至少一条目标离线且 `on_fail == 'strict'` 的规则，或当前 `traceResult.action === 'drop_strict'` 时，追加 `严格阻断 (DROP)` 节点（`id: '__drop_dst__'`）。
     - **中间三次贝塞尔流带（`links[]`）**：
       - **权重模式**：若任意启用规则存在 `hits_packets > 0`（以 `hits_packets` 为主权重，因放行规则仅统计首包/新流命中，包计数比首包字节更直观可比），标记 `weightMode = 'live'`（标题角标 `按规则命中计数加权`），以对数平滑映射 `strokeWidth = clamp(3 + Math.log10(1 + hits) / Math.log10(1 + maxHits) * 13, 3, 16)`，防止高频规则压扁低频规则；若全部计数器为 0，标记 `weightMode = 'preview'`（角标 `规则拓扑预览`），统一采用清爽基准线宽 `6px`。
       - **路由去向与双通道编码**：
         - 目标在线：连向目标出口节点，`kind: 'target'`，实线半透明主题/出口色流带。
         - 目标离线 + `fallback`：连向 `系统默认路由`，`kind: 'fallback'`，琥珀色虚线流带（`stroke-dasharray="6 4"`）+ 提示标注「离线回退」。
         - 目标离线 + `strict`：连向 `严格阻断 (DROP)`，`kind: 'drop'`，红色短虚线流带（`stroke-dasharray="4 3"`）+ `✕` 阻断徽标。
         - 兜底源节点：中性低饱和实线连向 `系统默认路由`（`kind: 'default'`）。
       - **Trace 路径高亮匹配**：
         - 当 `traceResult` 非空时：
           - 若 `traceResult.matched === true` 且命中规则在左列独立节点（或归属溢出聚合节点）中，对应左节点、连线、目标右节点标记 `traced: true`；其余连线标记 `dimmed: true`。
           - 若 `traceResult.matched === false`（未命中规则或总开关关闭），高亮兜底源节点 → `系统默认路由` 路径。
3. **交互与布局**：
   - 在 `.zp-uplinks` 与 Trace 沙盒卡片之间新增 `<section class="zp-card zp-sankey-card">`：
     - 头部：标题 `多出口策略分流图` + 权重模式胶囊 + （存在 Trace 高亮时）`清除追踪高亮` 按钮 + `刷新计数` 按钮（调用 `reload()`）。
     - 主体：响应式 SVG 容器（窄屏自动等比缩放，最小可读宽度下允许横向轻滑不裁切）+ 底部交互详情 HUD 条（默认显示汇总，悬停/聚焦任意规则节点或流带时即时展示规则名、匹配条件、目标出口/动作及 `hits_packets` 包 / `hits_bytes` 字节）。
     - 点击左列独立规则节点直接打开已有 `openRuleModal(rule)` 编辑弹窗；键盘 `Tab` + `Enter`/`Space` 等效触发。
   - 在 Trace 沙盒点击「追踪测试」得到 `res` 后，自动更新 `lastTrace = res` 并重绘桑基图，激活高亮路径与柔和流向虚线动画（在 `prefers-reduced-motion: reduce` 与 `html[data-aurora-motion="off"]` 下保持静止高亮）。

---

## 3. 模块二：`luci-app-zwrt-behav`（`v1.0.0` → `v1.1.0`）

### 3.1 后端路由器时钟输出（`root/usr/share/rpcd/ucode/zwrt-behav.uc`）

1. **零 fork、零新增 ACL**：在 `overview.call()` 中使用 `ucode` 原生 `localtime()` 读取路由器当前本地时间（`ZWRT_BEHAV_MOCK_TIME` 环境变量格式 `HH:MM:D` 可在测试中覆盖，如 `01:30:1`），向返回体追加只读对象：
   ```json
   "version": "1.1.0",
   "server_time": { "hhmm": "01:30", "hour": 1, "minute": 30, "dow": 1 }
   ```
   （`dow` 统一转为 ISO 星期 `1`–`7`，周一=`1`、周日=`7`，与 `sched_days` `'1,2,3,4,5,6,7'` 完全一致：`wday == 0 ? 7 : wday`。）

### 3.2 前端交互式 24h 跨午夜甘特时段表（`overview.js` + `overview.css`）

1. **资源版本**：`overview.css?v=1.1.0`；`Makefile` `PKG_VERSION:=1.1.0`。
2. **纯函数导出（挂载至 view 原型便于 Node 单测）**：
   - `parseHHMM(s)` → 分钟数 `0..1439`（非法回退 `0`）。
   - `computeHourMask(startHHMM, endHHMM, enabled)` → 长度 24 的布尔数组 `mask[0..23]`：
     - 若 `!enabled` 返回全 `false`。
     - 设 `sMin = parseHHMM(startHHMM)`、`eMin = parseHHMM(endHHMM)`；小时格 `h` 覆盖 `[h*60, h*60+60)`，以其中心点 `mid = h * 60 + 30` 判定：
       - 若 `sMin === eMin`：返回全 `false`（空窗）。
       - 若 `sMin < eMin`（同日窗，如 `09:00–17:00`）：`mid >= sMin && mid < eMin`。
       - 若 `sMin > eMin`（跨午夜窗，如 `23:00–07:00`）：`mid >= sMin || mid < eMin`（小时 `23, 0, 1, 2, 3, 4, 5, 6` 为 `true`）。
   - `toggleScheduleHour(curEnabled, curStart, curEnd, clickedHour)` → `{ sched_enabled, sched_start, sched_end, clamped_24h }`：
     - 严格满足单连续窗口（含跨午夜回绕）UCI 语义（`root/usr/sbin/zwrt-behav:34` 将 `start == end` 视为空窗，故时段计划最多覆盖 23 小时）：
       - 若当前未启用或全空：点击小时 `h` 启用 1 小时窗口 `{ sched_enabled: true, sched_start: pad2(h)+':00', sched_end: pad2((h+1)%24)+':00', clamped_24h: false }`。
       - 若当前已启用：对 `mask` 翻转 `clickedHour` 位：
         - 若翻转后全 `false`：返回 `{ sched_enabled: false, sched_start: curStart, sched_end: curEnd, clamped_24h: false }`。
         - 若翻转后全 `true`（在 23 小时窗中点击最后 1 格放行小时）：**保持原 23 小时窗不变**，返回 `{ sched_enabled: true, sched_start: curStart, sched_end: curEnd, clamped_24h: true }`；前端检测到 `clamped_24h === true` 时立即给出明确提示（`zwToast('分时段计划最多覆盖 23 小时；全天断网请直接使用「一键断网」', 'info')`），既不静默无响应，也不意外改写用户未点击的其他小时。
         - 若翻转后存在**恰好 1 段**连续（允许跨 23→0 环绕）的 `true` 区间 `[sH, eH)`：直接返回 `{ sched_enabled: true, sched_start: pad2(sH)+':00', sched_end: pad2(eH)+':00', clamped_24h: false }`（自然支持在起止边界向内收缩或向外扩格！）。
         - 若翻转后拆分为多段（如在长时段中间点击或远处点击）：
           - 若 `clickedHour` 原为 `false`（在当前窗口外点击）：向更近的一侧边界桥接扩展包含 `clickedHour`，构成最短跨午夜/同日单连续窗（若桥接后覆盖全 24 格则同样返回 `clamped_24h: true`）。
           - 若 `clickedHour` 原为 `true`（在窗口中间点击）：截断较短的一侧，保留含另一端点的连续窗。
         - 返回值保证永远满足 `isValidHHMM(sched_start) && isValidHHMM(sched_end)` 且 `sched_start != sched_end`，与后端 `save_device` 100% 兼容！
   - `buildQuotaRingSvg(usedBytes, quotaMb, period)` → 内联 `44×44` SVG 环形仪表 HTML（`r = 17`，精确 `stroke-dasharray`，百分比 `<75%` 绿 / `75%–89%` 琥珀 / `>=90%` 红，中心等宽数字 `XX%`）。
3. **甘特面板 UI 与交互**：
   - 位置：放在 `.zb-kpis` 与 `.zb-toolbar` 之间（`<section class="zb-gantt-panel">`）。
   - 展示范围：列出所有 `managed === true` 的终端（按「已启用定时」优先，最多首屏展示 8 台并提供「展开全部」切换）；若尚无受控终端，展示简洁引导卡（附 `+ 为设备设置时段` 按钮调用 `openEditModal`）。
   - **时间标尺与实时红线**：顶部 24h 刻度标尺（`00`, `04`, `08`, `12`, `16`, `20`, `24`），叠加贯穿全部设备行的垂直红线指示器（`left: ((hour*60 + minute)/1440)*100%`，带 `当前 HH:MM` 微标签）。
   - **每行交互**：
     - 左侧设备信息：设备名（点击打开完整编辑弹窗）、当前窗口文案（如 `23:00–07:00` 或 `未设定时`）、若今日 `dow` 不在 `sched_days` 内则显示 `今日未生效` 徽标。
     - 右侧 24 格可点击轨道（`<button type="button" class="zb-g-cell is-block|is-allow" data-h="0..23" aria-pressed="..." aria-label="...">`）：
       - 断网时段格（`.is-block`）采用柔和红/琥珀底色 + **斜纹纹理**（非纯色编码），放行格（`.is-allow`）采用清晰浅底边框。
       - 点击任意小时格立即更新该 MAC 的前端草稿状态 `pendingSched[mac]` 并重绘该行，同时在该行右侧浮现 **`保存 HH:MM–HH:MM`** 与 **`撤销`** 两个轻量操作按钮（避免连续微调边界时每点一格都触发 `nftables`/`tc` 重载！点击「保存」时才一次性调用 `callSaveDevice(...)` 落盘生效）。
   - **编辑弹窗同步**：在 `openEditModal(dev)` 的定时断网卡内嵌入只读/可点 24h 迷你甘特预览条，与 `sStart` / `sEnd` / `schedCb` 双向实时联动！
4. **设备卡片 HTB 限速占比条 & 配额 SVG 环形仪表**：
   - 在 `.zb-card` 内：
     - 当 `d.quota_mb > 0` 时，在卡片右侧动作区前渲染 `buildQuotaRingSvg(d.used_bytes, d.quota_mb, d.quota_period)` 环形微图 + 文字摘要（保留并替代原有简陋单线进度条，或作为紧凑视觉区）。
     - 当 `d.down_kbps > 0 || d.up_kbps > 0` 时，展示紧凑双行 HTB 限速可视化条（下载相对 `global.total_dl_mbps * 1000` 占比 + 上传相对基准条，带等宽速率文字 `↓ 20 Mbps` / `↑ 8 Mbps`）。

---

## 4. 模块三：`luci-app-zwrt-files`（`v1.0.0` → `v1.1.0`）

### 4.1 后端纯 `ucode` 沙箱有界目录统计 RPC：`du`（`root/usr/share/rpcd/ucode/zwrt-files.uc` + ACL）

1. **ACL 更新（`root/usr/share/rpcd/acl.d/luci-app-zwrt-files.json`）**：
   - 在 `luci-app-zwrt-files.read.ubus["luci.zwrt_files"]` 与 `luci-app-zwrt-files-disk.read.ubus["luci.zwrt_files"]` 中均追加 `"du"`（只读权限）。
2. **`roots` 版本升级**：`version` 升级为 `'1.1.0'`。
3. **新增只读 RPC `du`（零 fork、防符号链接环、同挂载点约束、有界耗时）**：
   - 参数：`{ path: '' }`。
   - 沙箱校验：首步调用 `resolveSandboxed(req.args.path, false)`；失败立即返回 `{ ok: false, error: 'outside_sandbox' }`；非目录返回 `{ ok: false, error: 'not_a_directory' }`。
   - 使用 `lstat` 获取目标目录 `baseDev = rootSt.dev`：
     - 遍历目标目录直接子项（`lsdir(res.host)`）：
       - 跳过 `.`、`..`；用 `lstat(childPath)` 读取属性（**绝不跟随符号链接**，符号链接仅按自身元数据大小计入或计为 `0`，杜绝死循环与越狱！）。
       - 普通文件：直接计入 `{ name, path, type: 'file', bytes: est.size || 0, drillable: false, is_mount: false }`。
       - 子目录：允许进入直接子挂载点（例如 `/mnt` 位于 `/overlay`，而外接盘挂载于 `/mnt/sda1` 时 `est.dev != baseDev`），将该子目录自身的 `childDev = est.dev` 作为其子树遍历的同文件系统边界（内部再遇嵌套跨挂载点才停止），并附加标记 `is_mount: (est.dev != baseDev)` 供前端展示「挂载盘」标识；子树遍历使用显式栈（最大深度 `MAX_DEPTH = 3`，整个 `du` 调用共享全局扫描上限 `MAX_ENTRIES = 4000`；超出时置 `truncated = true` 并停止下钻），统计该子目录累计 `bytes` 与 `children_count`。
   - 结果按 `bytes` 降序排序：保留前 `30` 项，若超出 30 项则将剩余项汇总为 1 条 `{ name: '其他 ' + restCnt + ' 项', path: '', type: 'other', bytes: restBytes, drillable: false, is_mount: false }`。
   - 返回体：
     ```json
     {
       "ok": true,
       "path": "/mnt",
       "root": "/mnt",
       "total_bytes": 12582912,
       "truncated": false,
       "items": [
         { "name": "sda1", "path": "/mnt/sda1", "type": "directory", "bytes": 10485760, "children_count": 3, "drillable": true, "is_mount": true },
         { "name": "note.txt", "path": "/mnt/note.txt", "type": "file", "bytes": 2097152, "drillable": false, "is_mount": false }
       ]
     }
     ```

### 4.2 前端交互式空间 Treemap 与流式上传速率曲线（`overview.js` + `overview.css`）

1. **资源版本**：`overview.css?v=1.1.0`；`Makefile` `PKG_VERSION:=1.1.0`。
2. **纯函数导出（挂载至 view 原型便于 Node 单测）**：
   - `computeTreemapLayout(items, width, height)`：
     - 纯 JS **Squarified Treemap** 布局算法：过滤 `bytes > 0` 条目并降序排列，迭代沿当前剩余矩形短边切分行/列并优化最差长宽比，输出 `Array<{ item, x, y, w, h, pct, category }>`，保证所有输出坐标均有限非 `NaN`、无负宽高且完整覆盖 `[0, width] × [0, height]`。
     - 分类配色键 `category`（非纯色区分辅以类型徽标）：
       - 目录 → `'dir'`（主强调色 `--zw-accent`）
       - 压缩包/镜像（`.tar/.gz/.zip/.img/.bin/.ipk/.7z`）→ `'archive'`（星云紫）
       - 媒体（`.mp4/.mkv/.jpg/.png/.webp/.mp3/.flac`）→ `'media'`（极光青）
       - 配置/文本（`.conf/.yaml/.yml/.json/.txt/.log/.sh`）→ `'text'`（翡翠绿）
       - 其他 → `'other'`（柔和中性蓝灰）
   - `buildUploadSparkline(samples, width, height)`：
     - 接收传输速率采样点数组 `[{ ts, bps }]`（最多 24 点），生成 `viewBox="0 0 120 24"` 的 `{ hasPoint, lineD, areaD, peakBps }`（0 点空、1 点水平基线、多点自适应峰值的平滑折线，垂直内缩 `2px` 防裁切）。
3. **存储与空间 Treemap 视图（Tab 3「存储与白名单目录」）**：
   - 保留现有磁盘卡片网格 `.zf2-disk-grid`（并升级为点击属于授权白名单内的挂载点卡片可直接切换到该目录 Treemap）。
   - 在磁盘卡片上方（或紧贴下方）新增交互式 **目录空间占用 Treemap 面板**（`.zf2-tm-card`）：
     - 顶部工具栏：白名单根目录切换胶囊（`/mnt`, `/opt`, `/tmp`, …）、面包屑导航（可点击任意上级路径回退）、`← 返回上级` 按钮、`在文件浏览中打开` 快捷跳转按钮（一键切至 Tab 1 并定位到该目录）。
     - 中央原生 SVG Treemap（`viewBox="0 0 720 260"`）：
       - 每个砖块 `<g class="zf2-tm-tile is-cat-<cat>" tabindex="0" role="button" data-idx="..." aria-label="...">` 渲染圆角矩形与居中/左上文本（仅当 `w >= 64 && h >= 30` 时显示截断名称，当 `w >= 64 && h >= 44` 时第二行显示 `fmtSize(bytes) · pct%`，防止极小砖块文字重叠溢出！）。
       - 点击或回车触发：若 `item.drillable && item.type === 'directory'`，自动调用 `callDu(item.path)` 下钻刷新 Treemap；文件砖块点击锁定底部详情条展示路径与快捷操作。
     - 底部详情 HUD 条（实时响应悬停/聚焦展示完整文件名、类型、精确字节与占比%）+ 分类图例（目录 / 镜像压缩 / 媒体 / 文本配置 / 其他）+ 仅当 `truncated === true` 时显示提示 `目录项超 4,000，已按前 4,000 项估算`。
     - 空目录或全 0 字节目录显示清晰空状态 `当前目录暂无占用空间的文件`。
4. **流式上传实时速率迷你曲线（Tab 1「文件浏览与流式传输」）**：
   - 升级 `uploadRawFile(file, progEl)`：
     - 记录 `startTime`、`lastTime`、`lastLoaded` 及 `rateSamples[]`（每 ≥150ms 采样一次瞬时 `bps = (loaded - lastLoaded) / dtSec`，最多保留 24 点）。
     - 实时渲染结构化上传进度面板（包含文件名、进度百分比条、实时速率 `fmtSize(curBps) + '/s'`、已传/总大小、预估剩余时间 `ETA` 以及内联 `120×24` SVG 速率迷你曲线）。
     - 上传完成后 Toast 追加平均速率摘要（如 `上传成功：firmware.bin (12.4 MB · 均值 16.8 MB/s)`）。

---

## 5. 测试与验证计划（TDD RED → GREEN）

每仓均遵循 RED → GREEN TDD，并同步覆盖真实 `ucode` CI 与 Node 纯逻辑测试：
1. **`luci-app-zwrt-pbr/tests/test_pbr.py`**：
   - 真实 `ucode` 测试：写入含多条 `comment: "pbr:r1"` / `"pbr:r2"` 与 `counter` 的 `/tmp/mock-nft-json`，验证 `state.call()` 返回 `version == '1.1.0'` 及精确 `hits_packets` / `hits_bytes`（以及停用或缺失文件时安全归零）。
   - Node 纯逻辑测试：加载 `overview.js` 测试 `computeSankeyLayout`（实时计数对数加权 vs 全零预览模式、在线目标 / 离线 fallback / 离线 strict DROP 分流、超过 7 条规则溢出聚合、Trace 匹配命中高亮与未命中默认路由高亮、恶意规则名 XSS 转义）。
   - 打包与语法：`PKG_VERSION:=1.1.0`、`?v=1.1.0`、CSS 配平与暗色/减动效契约、`BuildPackage` 安装夹具、`node --check`、`sh -n`。
2. **`luci-app-zwrt-behav/tests/test_behav.py`**：
   - 真实 `ucode` 测试：设置 `ZWRT_BEHAV_MOCK_TIME=01:30:1`，验证 `overview.call()` 返回 `version == '1.1.0'` 及 `server_time == { hhmm: '01:30', hour: 1, minute: 30, dow: 1 }`。
   - Node 纯逻辑测试：加载 `overview.js` 测试 `computeHourMask`（同日 `09:00–17:00`、跨午夜 `23:00–07:00`、禁用、空窗 `00:00–00:00`）、`toggleScheduleHour`（从未启用点击单格、边界扩展、跨午夜边界收缩、取消最后一格自动停用、24 格全满防 `start==end` 保护、中间截断）、`buildQuotaRingSvg`（0%/50%/80%/100% 颜色等级与零 `NaN`）。
   - 打包与语法：`PKG_VERSION:=1.1.0`、`?v=1.1.0`、CSS 配平与暗色/减动效契约、`BuildPackage` 安装夹具、`node --check`、`sh -n`。
3. **`luci-app-zwrt-files/tests/test_files.py`**：
   - 真实 `ucode` 测试：在 mock sysroot 下构造多层目录、大文件、小文件与指向 `/etc/passwd` 的符号链接，验证 `du.call()` 严格拦截沙箱外路径（`/etc` → `outside_sandbox`）、不跟随符号链接、精确累加递归字节、降序排列且 `roots.version == '1.1.0'`；验证 ACL 包含 `"du"`。
   - Node 纯逻辑测试：加载 `overview.js` 测试 `computeTreemapLayout`（总面积覆盖、无 `NaN`/负尺寸、单文件、多分类、0 字节空列表）与 `buildUploadSparkline`（0 点、1 点水平基线、多点归一化无越界）。
   - 打包与语法：`PKG_VERSION:=1.1.0`、`?v=1.1.0`、CSS 配平与暗色/减动效契约、`BuildPackage` 安装夹具、`node --check`、`sh -n`。
4. **`OpenWRT-CI`**：三仓真实 `ucode` CI 全部绿灯并发布 `v1.1.0` Release 后，更新 `Profiles/packages.lock.json` 并确认 `BUILD-CHECKS.yml` 双 Job 绿灯。

---

## 6. 实施裁量边界（Builder Discretion）

- 桑基图出口色板轮转顺序、贝塞尔控制点曲率系数与悬停高亮过渡时长可按可读性微调。
- 甘特图单设备展开阈值（默认 8 行）、编辑弹窗迷你甘特条的尺寸与配色细节可在保持 `--zw-*` 语义下微调。
- Treemap 砖块内部截断字数阈值及 `du` 测试用的文件树 fixture 规模可在保证覆盖上述所有边界的前提下自定。
