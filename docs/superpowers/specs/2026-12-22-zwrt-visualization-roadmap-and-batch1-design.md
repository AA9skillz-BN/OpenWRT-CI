# ZWRT 全系统可视化升级总蓝图与第 1 批详细设计规格

- **日期**：2026-12-22
- **状态**：待审批（Brainstorming 规格评审）
- **决策确认**：方案 A（各插件仓库自包含纯原生 SVG + 统一 ZWRT CSS Token）· 按第 1 批 → 第 2 批 → 第 3 批独立闭环推进
- **适用仓库（第 1 批）**：
  - `AA9skillz-BN/luci-app-zwrt-dash`（`v2.6.2` → `v2.7.0`）
  - `AA9skillz-BN/luci-theme-zwrt`（`v2.6.2` → `v2.7.0`）
  - `AA9skillz-BN/OpenWRT-CI`（`Profiles/packages.lock.json` 锁同步与 `BUILD-CHECKS.yml` 门禁验收）

---

## 1. 设计目标与反目标（Intent & Non-Goals）

### 1.1 目标
1. **将 ZWRT 从「单页仪表盘可视化」升级为「全系统一致的数据视觉体验」**：补齐当前仪表盘深层诊断视图与全局侧边栏实时脉搏，并为第 2 批（策略路由 / 行为管控 / 文件存储）与第 3 批（商店 / 补丁自愈 / AI 诊断 / 向导）建立统一视觉与工程规范。
2. **极简轻量与零额外系统负担**：
   - 纯原生 SVG + LuCI 原生 JS + `ucode`，**零第三方图表库**（不引入 ECharts / Chart.js / D3 / jQuery）。
   - **零新增后台常驻守护进程**，全部遥测复用现有 `/proc`、`sysfs`、`ubus` 读路径与前端环形缓冲（Ring Buffer）。
   - 第 1 批保持零新增安装文件路径，不破坏 `OpenWRT-CI/Profiles/AP3000M.json`、`device-build.py` 与 `zwrt-store` 独立热更新兼容性。
3. **明暗双模与无障碍达标**：
   - 全量消费 `--zw-*` / `--zd-*` 语义 CSS 变量，同时兼容 ZWRT 主题（明/暗 + 5 强调色）、Aurora 暗色（`html.dark`）以及无主题回退（Bootstrap）。
   - 遵循信息无障碍原则：**绝不单靠颜色编码状态**（辅以形状、虚线告警环、高度/纹路差异、明确中文图例与键盘焦点/ARIA 标签），严格响应 `prefers-reduced-motion: reduce` 与仪表盘 `low_power` 节能模式。
4. **全架构硬件自适应降级**：在无 Wi-Fi 射频的 x86/软路由、无 5G 模组的纯有线路由或空终端场景下，所有新增图表均平滑降级或隐藏，不产生空白占位或运行时报错。

### 1.2 显式反目标（Non-Goals / Anti-Goals）
- **不新建跨仓库共享前端图表库包**（已排除方案 B）：避免破坏 `zwrt-store` 独立热更新及单包编译自治。
- **不引入磁盘持久化时序数据库**（无 SQLite / RRD / 写闪存日志）：所有历史曲线与热力条仅驻留浏览器内存或轻量 `sessionStorage`，保护路由器 Flash 寿命。
- **不在本次批次修改第 2/3 批插件源码**：第 2 批与第 3 批将在第 1 批发布并绿灯闭环后，各自先出详细规格再逐批交付。
- **不触碰线上实体路由器**（`192.168.88.1`）：全部开发与回归通过本地单元/契约/真实 `ucode` 测试与 GitHub Actions CI 完成。

---

## 2. 全系统统一视觉规范（跨三批共享准则）

| 视觉维度 | 统一规范 |
| :--- | :--- |
| **渲染载体** | 原生内联 SVG（固定 `viewBox` + 响应式容器），交互提示优先采用卡片内轻量浮层与键盘 `tabindex="0"` / `role="button"` |
| **色彩 Token** | 主色 `var(--zw-accent, var(--zd-accent, #2563eb))` · 成功 `var(--zw-ok, var(--zd-ok, #059669))` · 告警 `var(--zw-warn, var(--zd-warn, #d97706))` · 危险 `var(--zw-danger, var(--zd-bad, #dc2626))` · 次级线条 `var(--zw-divider, var(--zd-border))` |
| **非纯色编码** | 告警/弱信号/异常节点必须叠加第二视觉通道（虚线外环、独立高度/镂空框、状态文字或图标徽标） |
| **动效降级** | 当 `@media (prefers-reduced-motion: reduce)`、`html[data-aurora-motion="off"]` 或 `.zd-page.is-lowpower` 任一成立时，关闭呼吸/脉冲动画 |
| **数字排版** | 全部实时数值、百分比、速率与时间戳使用 `font-variant-numeric: tabular-nums` + 等宽字体栈，防止 3s/8s 轮询跳动 |
| **工程安全** | `PKGARCH:=all`、Makefile 禁用 `$$f`、`.uc` 禁用 `/\x00/` 与 PCRE `(?:`、无裸 `eval`/未转义 `innerHTML`（外部字符串必须经 `escHtml` 转义） |

---

## 3. 全三批可视化总路线图

| 批次 | 目标仓库与版本 | 核心可视化能力 | 交付闭环 |
| :--- | :--- | :--- | :--- |
| **第 1 批（本规格详述）** | `luci-app-zwrt-dash v2.7.0`<br>`luci-theme-zwrt v2.7.0` | 1. **Wi-Fi 信号极坐标雷达图**（3 圈 RSSI 阈值 + 点击开抽屉）<br>2. **近 5 分钟网络质量热力条**（与吞吐时间轴 1:1 同步）<br>3. **零 fork Conntrack 协议分布环 + Top 5 活跃终端速率条**<br>4. **全局侧边栏实时遥测迷你曲线**（零额外 RPC + `sessionStorage` 跨页续接） | TDD + 真实 `ucode` CI + Release `v2.7.0` + `OpenWRT-CI` lock 同步绿灯 |
| **第 2 批（后续详规）** | `luci-app-zwrt-pbr v1.1.0`<br>`luci-app-zwrt-behav v1.1.0`<br>`luci-app-zwrt-files v1.1.0` | 1. PBR 多上行 SVG 桑基分流图（线宽映射 nft 命中计数）+ Trace 路径高亮<br>2. Behav 24h 跨午夜可点击甘特时段表（含当前时间红线）+ HTB/配额微环<br>3. Files 交互式磁盘/目录空间 Treemap（可点击下钻）+ 传输速率微曲线 | 独立规格评审 → TDD → CI → Release `v1.1.0` → lock 同步 |
| **第 3 批（后续详规）** | `luci-app-zwrt-store v1.1.0`<br>`luci-app-zwrt-fix v1.1.0`<br>`luci-app-zwrt-ai v1.1.0`<br>`luci-app-zwrt-wizard v1.1.0` | 1. Store Overlay 存储构成条（15MB 安全红线）+ 4 阶段热更新微流水线<br>2. Fix 90s LuCI 看门狗脉冲环（`1/2 → 2/2` 探测与回滚状态）+ 服务拓扑卡<br>3. AI 6 维本地健康雷达/子弹评分条（调用 LLM 前基于脱敏快照即时渲染）<br>4. Wizard 6 步 SVG 进度连线 + 实时网络拓扑预览卡 | 独立规格评审 → TDD → CI → Release `v1.1.0` → lock 同步 |

---

## 4. 第 1 批详细设计规格

### 4.1 仓库一：`luci-app-zwrt-dash`（`v2.6.2` → `v2.7.0`）

> 所有新增 JS 渲染逻辑均放入现有 `model.js`、`charts.js`、`overview.js` 与 `overview.css`，**不新增任何文件**，完全兼容现有 `Makefile` 与热更新清单。

#### 4.1.1 后端零 Fork 协议分桶（`root/usr/share/rpcd/ucode/zwrt-dash.uc`）

1. **复用单次遍历**：修改现有 `readConntrackStats()`（已按行读取 `/proc/net/nf_conntrack`，上限 `8000` 行），在同一 `while` 循环内零正则、零 fork 解析每行协议与原始方向目标端口：
   - 协议判定：使用 `index(line, ' tcp ') >= 0` / `index(line, ' udp ') >= 0`（兼容 `ipv4` 与 `ipv6` 行首格式）。
   - 目标端口提取：查找该行**首次**出现的 `dport=`（Linux `nf_conntrack` 固定先输出原始方向五元组、再输出应答方向，因此首次 `dport=` 即客户端访问的服务端端口），截取至下一个空白字符。
   - 5 桶计数 `protocols`：
     - `https`：`tcp` 且 `dport == '443'`
     - `quic`：`udp` 且 `dport == '443'`
     - `dns`：（`tcp` 或 `udp`）且（`dport == '53'` 或 `dport == '853'`，同时覆盖传统 DNS 与 DoT/DoQ）
     - `http`：`tcp` 且 `dport == '80'`
     - `other`：其余所有连接（ICMP、其他端口 TCP/UDP、无 `dport=` 的条目）
   - 同步记录 `sampled = lines`（实际解析行数），当系统连接数 `count > 8000` 时供前端诚实标注抽样基准。
   - 保持现有 `per_ip` 统计逻辑不变（当 `src=` 缺失时不计入 `per_ip`，但该行仍正常计入 `protocols` 与 `sampled`）。
2. **`summary` 返回体向后兼容扩展**：
   - `version` 升级为 `'2.7.0'`。
   - `conntrack` 对象扩展为：
     ```json
     "conntrack": {
       "count": 412,
       "max": 16384,
       "sampled": 412,
       "protocols": {
         "https": 210,
         "quic": 84,
         "dns": 36,
         "http": 12,
         "other": 70
       }
     }
     ```
   - 不变更任何现有 ACL（`luci.zwrt_dash.summary` 已在 `root/usr/share/rpcd/acl.d/luci-app-zwrt-dash.json` 读白名单中）。

#### 4.1.2 前端状态引擎：`qualityHist` 环形缓冲（`htdocs/luci-static/resources/zwrt_dash/model.js`）

1. **状态扩充**：在 `createStore().state` 中新增：
   - `uplinkErrPrev: null`（记录 `{ iface, totalErr }`，仅在同接口且新值 ≥ 旧值时计算增量 `errDelta`，避免接口切换或计数器归零时误报）。
   - `qualityHist: []`（长度上限 `MAX_SAMPLES = 100`，与 `tsHist` 严格 1:1 同索引对齐，覆盖近 5 分钟）。
2. **纯函数导出 `evaluateQualitySample(data, ctx)`**（便于 Node 单元测试覆盖全部边界分支）：
   - 输入 `ctx = { nowMs, cpuPct, upRx, upTx, errDelta }`。
   - 关键指标计算：
     - `up = data.uplink || data.wan || {}`；`fm = data.fm350 || {}`；`wn = data.wan || {}`；`ct = data.conntrack || {}`。
     - `upOnline = (up.primary === 'fm350') ? !!fm.active : !!wn.up`。
     - `sinr`：仅当 `up.primary === 'fm350'` 且 `fm.sinr != null && isFinite(Number(fm.sinr))` 时取 `Number(fm.sinr)`，否则 `null`。
     - `rsrp`：仅当 `up.primary === 'fm350'` 且 `fm.rsrp != null && isFinite(Number(fm.rsrp))` 时取 `Number(fm.rsrp)`，否则 `null`。
     - `conntrackPct = (ct.max > 0) ? Math.min(100, Math.round((Number(ct.count || 0) / Number(ct.max)) * 100)) : 0`。
   - 确定性 4 级判定（按优先级从高到低匹配首个原因）：
     1. **`down`**（断线）：`!upOnline` → 原因 `'主上行链路已断开'`。
     2. **`bad`**（异常）：满足任一条件：
        - `errDelta >= 5` → `'上行错包突发 (+' + errDelta + ')'`
        - `sinr != null && sinr < 3` → `'5G 信噪比极低 (SINR ' + sinr + ' dB)'`
        - `rsrp != null && rsrp < -112` → `'5G 信号极弱 (RSRP ' + rsrp + ' dBm)'`
        - `cpuPct >= 92` → `'处理器满载 (' + cpuPct + '%)'`
        - `conntrackPct >= 90` → `'连接追踪表临近上限 (' + conntrackPct + '%)'`
     3. **`warn`**（波动）：满足任一条件：
        - `errDelta > 0` → `'上行存在少量错包 (+' + errDelta + ')'`
        - `sinr != null && sinr < 10` → `'5G 信噪比偏低 (SINR ' + sinr + ' dB)'`
        - `rsrp != null && rsrp < -100` → `'5G 信号偏弱 (RSRP ' + rsrp + ' dBm)'`
        - `cpuPct >= 75` → `'处理器负载偏高 (' + cpuPct + '%)'`
        - `conntrackPct >= 75` → `'连接数占比较高 (' + conntrackPct + '%)'`
     4. **`ok`**（正常）：其余情况 → 若 5G 且有 `sinr` 则 `'5G 链路稳定 · SINR ' + sinr + ' dB'`，否则 `'主上行链路稳定'`。
   - 返回条目结构：
     ```js
     {
       ts: nowMs,
       level: level, // 'ok' | 'warn' | 'bad' | 'down'
       reason: reason,
       primary: up.primary || 'wan',
       rx: upRx,
       tx: upTx,
       errDelta: errDelta,
       sinr: sinr,
       rsrp: rsrp,
       cpuPct: cpuPct,
       conntrackPct: conntrackPct
     }
     ```
   - `ingest()` 将返回值 `pushRing(state.qualityHist, sample)` 并通过 `derived.qualityHist` 输出。

#### 4.1.3 三项纯原生 SVG 可视化组件（`htdocs/luci-static/resources/zwrt_dash/charts.js`）

保持现有导出（`niceCeiling`, `buildSmoothPath`, `renderKpiSparkline`, `renderMiniRateSparkline`, `renderSignalSparkline`, `renderSpectrumBar`, `renderThroughputLanes`）全部签名不变，新增以下纯函数与渲染器：

##### 组件 1：Wi-Fi 客户端极坐标信号雷达（`computeRadarLayout` + `renderWifiRadar`）
- **坐标系与同心环**：
  - SVG `viewBox="0 0 320 260"`，中心 AP 坐标 `(160, 130)`，最大绘图半径 `R = 104`。
  - 3 圈同心 RSSI 阈值环（由内向外）：
    - 内圈（极佳边界 `-55 dBm`）：`r = 35`，标签 `-55`
    - 中圈（良好边界 `-70 dBm`）：`r = 70`，标签 `-70`
    - 外圈（弱信号边界 `-85 dBm`）：`r = 104`，标签 `-85 dBm`
  - 十字极坐标辅助线 + 中心路由器 AP 实心圆点与 `AP` 微标签。
- **确定性位置映射（`computeRadarLayout(clients, opts)` — 纯函数可单测）**：
  - 筛选 `c.type === 'wifi' && c.signal_dbm != null && isFinite(Number(c.signal_dbm))`；若 `opts.bandFilter !== 'all'`，额外按 `c.band_key === opts.bandFilter` 过滤。
  - **半径**：将 `signal_dbm` 钳位至 `[-92, -35]`，按分段线性映射使 `-55 dBm → r=35`、`-70 dBm → r=70`、`-85 dBm → r=104`（超出 `-85` 线性延伸至 `r=112`，强于 `-55` 线性压缩至 `[14, 35]`），确保每个终端精确落在其对应阈值环内/外，**视觉位置与数字阈值完全一致**。
  - **方位角**：对标准化小写 MAC 执行确定性 FNV-1a 32-bit 哈希。当 `bandFilter === 'all'` 且存在多频段时，按频段分区分配扇区（`5g` 占右/上半区、`2g` 占左/下半区、`6g` 占左上扇区），避免频段混杂；单一频段视图时均匀铺满 `0..360°`。
  - **防重叠排斥**：2 轮确定性角距排斥算法（同一半径附近欧氏距离 `< 15px` 时沿切向微调角度），确保每轮 3s 刷新节点位置稳定不抖动且不互相遮挡。
- **双通道视觉编码与交互**：
  - 节点填充色表示频段：`5g` → `var(--zd-accent)`，`2g` → `var(--zd-dl)`，`6g` → `var(--zd-ul)`。
  - 弱信号节点（`signal_dbm < -75 && !c.ignore_signal_warn`）叠加**虚线告警外环**（`stroke="var(--zd-warn)"` + `stroke-dasharray="3 2"`），非纯色即可辨识。
  - 高流量活跃终端（`_rateTotal > 128000` 且未开启 `lowPower`）叠加轻微静态/柔和外晕（在 `prefers-reduced-motion` 与 `.is-lowpower` 下静止）。
  - 顶部频段筛选胶囊：`全部` + 动态列出当前 `radios` 存在的频段（`5 GHz` / `2.4 GHz` / `6 GHz`），选中态由 `overview.js` 的 `radarBand` 状态保持，不因 3s 刷新重置。
  - 每个雷达点位 `<g class="zd-radar-node" tabindex="0" role="button" data-mac="..." aria-label="...">`：
    - 悬停或键盘聚焦显示锚定在雷达卡内的详情浮条（设备名、频段/SSID、精确 `dBm`、协商下行/上行 Mbps、体验评分与等级）。
    - 点击或按 `Enter` / `Space` 触发 `opts.onSelectClient(mac)`，无缝拉出右侧既有 Inspector 详情抽屉。
  - 底部固定无障碍计数脚标：`极佳 ≥-55 (N)` · `良好 -55~-70 (N)` · `偏弱 <-70 (N)`；无在线无线终端时展示清晰空状态提示。

##### 组件 2：近 5 分钟网络质量热力条（`renderQualityHeatmap`）
- **嵌入位置**：紧贴 `.zd-chart-panel` 内 `[data-zd="lanes-host"]` 下方（`<div class="zd-quality-host" data-zd="quality-host"></div>`），与上方吞吐量 5 分钟时间轴形成垂直对齐的「流量 × 质量」双视窗。
- **布局与数据结构**：
  - 头部单行展示标题 `链路质量热力条` + 实时统计摘要 `在线率 XX% · 正常 N / 波动 N / 异常 N`（若存在断线则显示 `断线 N`）。
  - 渲染最近最多 `60` 格（当 `qualityHist.length > 60` 时展示最新 60 格，或均匀压缩至 60 格——**明确策略：直接展示 `qualityHist` 全部样本，最多 100 格，与上方 `tsHist` 100 采样点 1:1 严格对齐**；当样本 `< 20` 时左侧填充浅灰未采集占位格，保证条带宽度稳定不跳动）。
  - 每格 `<button type="button" class="zd-hm-cell is-<level>" data-idx="...">`：
    - `is-ok`：实心 `var(--zd-ok)` 满高块
    - `is-warn`：`var(--zd-warn)` 78% 高度块 + 斜纹叠加（非纯色区分）
    - `is-bad`：`var(--zd-bad)` 满高块 + 顶部警示亮边
    - `is-down`：透明镂空 + `var(--zd-bad)` 虚线框（黑白模式下亦一眼看出断联）
  - 悬停或键盘聚焦任意格时，在热力条上方/下方轻量提示条中展示：`HH:MM:SS · [状态标签] 原因 · ↓/↑ 速率 · CPU XX%`（5G 上行附加 `SINR / RSRP`）。
  - 底部紧凑图例：`正常` / `波动` / `异常` / `断线`（各自带对应的实心/斜纹/警示/镂空色块示例）。

##### 组件 3：实时 Conntrack 协议分布环 + Top 5 活跃终端排行（`renderConntrackInsights`）
- **左半区：协议分布 SVG 环形图**：
  - `viewBox="0 0 140 140"`，圆环中心 `(70, 70)`，半径 `r = 50`，`stroke-width = 16`。
  - 使用精确周长 `C = 2 * Math.PI * 50` 计算 5 类协议（`HTTPS` / `QUIC` / `DNS` / `HTTP` / `其他`）的 `stroke-dasharray` 与 `stroke-dashoffset`，仅渲染计数 `> 0` 的分片，总和归一化至 100%。
  - 圆环中心双行文字：大号数字 `count`（活跃连接总数）+ 副标签 `占上限 XX%`（`max > 0` 时）或 `活跃连接`。
  - 环旁/下方列出 5 行精简图例（色点 + 协议名 + 精确条数 + 占比 `%`）；仅当 `conntrack.sampled >= 8000 && conntrack.count > conntrack.sampled` 时展示小字注释 `分布基于前 8,000 条连接抽样`（避免 `/proc` 非原子读取在低连接数下的微小计数差误触抽样提示）。
  - 当 `count === 0` 或无 `protocols` 字段时，绘制中性底环并显示 `暂无活跃连接`。
- **右半区：Top 5 活跃终端速率/连接横条**：
  - 数据源复用 `derived.clients`（零额外数据拉取）：
    - 若存在任意终端 `_rateTotal > 0`：按 `_rateTotal` 降序取 Top 5，角标显示 `按实时速率`，每行以 Top 1 速率为基准渲染水平占比条，右侧展示 `↓/↑` 总速率（遵循全局 `prefs.unit` 的 `Mbps` / `MB/s` 切换！）及活跃连接数。
    - 若全网空闲（所有终端 `_rateTotal === 0`）：自动降级为按 `conns` 降序取 Top 5，角标显示 `按活跃连接`，以最大连接数为基准渲染占比条。
  - 每行均为 `<button type="button" class="zd-top-cli-row" data-mac="...">`，点击或键盘回车直接触发 `opts.onSelectClient(mac)` 打开右侧 Inspector 抽屉。

#### 4.1.4 页面挂载与自适应布局（`overview.js` + `overview.css` + `Makefile`）

1. **DOM 结构挂载**（`overview.js`）：
   - 版本查询参数统一从 `?v=2.6.2` 升级为 `?v=2.7.0`。
   - `.zd-chart-panel` 内 `[data-zd="lanes-host"]` 下方新增 `<div class="zd-quality-host" data-zd="quality-host"></div>`。
   - `.zd-bento-mid` 与 `.zd-clients-panel` 之间新增视觉洞察双栏容器：
     ```html
     <section class="zd-bento-insights" data-zd="insights-row">
       <article class="zd-panel zd-radar-panel" data-zd="radar-panel">
         <div class="zd-radar-host" data-zd="radar-host"></div>
       </article>
       <article class="zd-panel zd-ct-panel" data-zd="conntrack-panel">
         <div class="zd-ct-host" data-zd="conntrack-host"></div>
       </article>
     </section>
     ```
   - 在 `renderAll(data, derived)` 中调用新增的 `renderQualityHeatmap`、`renderWifiRadar`（当 `radios.length === 0` 时隐藏 `[data-zd="radar-panel"]` 并给 `[data-zd="insights-row"]` 添加 `.is-single` 使其单栏铺满）及 `renderConntrackInsights`。
   - 为避免用户正在悬停雷达或热力条查看详情时 3s 刷新打断体验：将工具提示 DOM 保持在宿主内并在鼠标悬停/键盘聚焦该宿主时跳过该子区域重绘或仅刷新数据文本（具体策略见第 6 节 Builder Discretion：若用户正在悬停/聚焦 `[data-zd="radar-host"]` 或 `[data-zd="quality-host"]`，延迟至 `mouseleave`/`blur` 后立刻按 `latestData` 补刷一次，体验丝滑且实现极简！）。
2. **响应式与明暗样式**（`overview.css`）：
   - `.zd-bento-insights` 桌面端采用 `grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr); gap: 14px;`；`.zd-bento-insights.is-single` 及 `@media (max-width: 960px)` 均切换为 `grid-template-columns: minmax(0, 1fr)`。
   - 全部新增样式仅使用 `.dt-page.zd-page` 既有的 `--zd-*` 变量，自动继承 ZWRT 明暗与 Aurora 暗色；在 `@media (prefers-reduced-motion: reduce)` 与 `.zd-page.is-lowpower` 下禁用任何过渡/脉冲动画。
3. **版本打包**（`Makefile`）：`PKG_VERSION:=2.7.0`。

---

### 4.2 仓库二：`luci-theme-zwrt`（`v2.6.2` → `v2.7.0`）

#### 4.2.1 后端零 Fork 原始 CPU Jiffies 扩展（`root/usr/share/rpcd/ucode/zwrt-theme.uc`）

1. 在现有 `readTelemetry()` 中新增零 fork `/proc/stat` 首行读取（不使用任何服务端跨请求可变状态，天然多标签页安全）：
   - 解析以 `cpu ` 开头的首行各数值字段：`cpu_total` = 所有数值列之和，`cpu_idle` = `idle`（第 4 数值列）+ `iowait`（第 5 数值列，若存在）。
   - 解析失败时保持 `cpu_total: null, cpu_idle: null`。
2. 返回体向后兼容扩展：
   ```json
   {
     "ok": true,
     "load1": "0.24",
     "mem_pct": 38,
     "temp_c": 49,
     "cpu_total": 124580,
     "cpu_idle": 112100
   }
   ```
   现有 `load1`、`mem_pct`、`temp_c` 字段名称与类型 100% 保持不变。

#### 4.2.2 侧边栏遥测容器扩展（`ucode/template/themes/zwrt/header.ut`）

在 `#zw-telemetry` 内、`.zw-tel-row` 与 `.zw-tel-bar` 之间嵌入紧凑 SVG 迷你曲线容器（**保留 `#zw-tel-text`、`.zw-tel-bar`、`#zw-tel-fill` 原样不变**，保证 100% 兼容既有布局与回归测试）：

```html
<span class="zw-tel-spark-wrap" aria-hidden="true">
	<svg class="zw-tel-spark" id="zw-tel-spark" viewBox="0 0 180 20" preserveAspectRatio="none">
		<path class="zw-tel-spark-area" id="zw-tel-spark-area" d=""/>
		<path class="zw-tel-spark-line" id="zw-tel-spark-line" d=""/>
		<circle class="zw-tel-spark-dot" id="zw-tel-spark-dot" cx="0" cy="0" r="2.2" style="display:none"/>
	</svg>
</span>
```

#### 4.2.3 零额外 RPC 环形缓冲与 SVG 曲线渲染（`htdocs/luci-static/resources/menu-zwrt.js`）

1. **零额外请求**：完全复用 `initTelemetry()` 既有的 8 秒轮询（`callTelemetry()`）与 `document.hidden` 后台休眠机制。
2. **跨页续接的轻量 `sessionStorage` 缓冲**：
   - Key：`zw-tel-hist-v1`，存储 `{ prevCpu: { total, idle }, samples: [{ ts, v }] }`，上限 `16` 个点（约 2 分钟窗口），每次读取自动剔除超过 5 分钟（`300000ms`）的陈旧点。
   - **采样值 `v`（0–100）计算策略**：
     - 当本次与上次均有有效 `cpu_total`/`cpu_idle` 且 `cpu_total > prevCpu.total`：计算真实 CPU 占用率 `clamp(Math.round(((dTot - dIdle) / dTot) * 100), 0, 100)`。
     - 首次采样（尚无 CPU 差值）或目标内核无 `/proc/stat` 时：平滑回退至归一化 1 分钟负载 `clamp(Math.round(parseFloat(load1) * 50), 0, 100)`，再无则回退至 `mem_pct`。
3. **纯函数 `buildTelemetrySpark(samples, width, height)`**（挂载或结构化便于 Node 单元测试直接验证）：
   - `width = 180`, `height = 20`, 垂直内边距 `pad = 2.5`（确保 `0%` 与 `100%` 曲线不被裁切）。
   - 若 `samples.length === 0`：返回空路径与 `hasPoint: false`。
   - 若 `samples.length === 1`：绘制一条从 `x = 0` 到 `x = width` 的水平基线与闭合面积路径，实时端点落在 `(width, y)`，避免首次打开页面出现空白折线框。
   - 若 `samples.length >= 2`：按等距 X 轴生成折线/平滑贝塞尔路径 `lineD`、向下闭合至底部 `height` 的填充路径 `areaD`、以及最新点 `(lastX, lastY)`。
4. **告警联动与无障碍描述**：
   - 保持 `#zw-tel-text` 紧凑单行文案（`LD X.XX · MEM XX% · XX°C`），不撑宽 220px 侧边栏。
   - 动态更新 `box.title` 与 `box.setAttribute('aria-label', ...)` 为完整状态摘要（如 `点击打开实时仪表盘 · CPU 18% · 负载 0.24 · 内存 38% · 49°C`）。
   - `warn` 条件扩展为 `(r.mem_pct >= 85) || (r.temp_c !== null && r.temp_c >= 72) || (cpuPct !== null && cpuPct >= 88)`，触发 `.is-warn` 后迷你曲线描边、填充与端点同步切换至 `--zw-warn` / `--zw-danger`。

#### 4.2.4 样式、资源打包与版本（`layout.css` + `scripts/build_bundle.py` + `Makefile`）

1. 在 `htdocs/luci-static/zwrt/css/layout.css` 新增 `.zw-tel-spark-wrap`（舒适模式高 `20px`，`html[data-density="compact"]` 下紧凑为 `15px`）、`.zw-tel-spark-area`（主题强调色低透明填充）、`.zw-tel-spark-line`（`1.5px` 描边）、`.zw-tel-spark-dot`（端点实心圆点）及 `.zw-telemetry.is-warn` 告警配色。
2. 在 `@media (prefers-reduced-motion: reduce)` 与 `html[data-aurora-motion="off"]` 下禁用端点过渡/脉冲效果。
3. 执行 `python3 scripts/build_bundle.py` 重新生成 `zwrt.min.css`、`zwrt.min.css.gz`、`zw-ui.js.gz`、`menu-zwrt.js.gz`，并用 `python3 scripts/build_bundle.py --check` 确认产物严格同步。
4. `Makefile` 升级 `PKG_VERSION:=2.7.0`（`config.uc` 的 `assetRev()` 基于文件 mtime 自动刷新浏览器缓存版本号）。

---

### 4.3 仓库三：`OpenWRT-CI` 集成与锁同步

1. 待 `luci-app-zwrt-dash v2.7.0` 与 `luci-theme-zwrt v2.7.0` 各自推送 `main`、GitHub Actions（含真实 `ucode` 编译测试）全部绿灯并发布 Release Tag `v2.7.0` 后：
2. 更新 `OpenWRT-CI/Profiles/packages.lock.json` 中 `zwrt` 与 `zwrt-dash` 的 commit SHA。
3. 推送并确认 `OpenWRT-CI` 的 `BUILD-CHECKS.yml` 双 Job（`Fast offline gate` + `Upstream & compilation integration tests`）全部通过。

---

## 5. 测试与验证计划（TDD RED → GREEN）

### 5.1 `luci-app-zwrt-dash`（`tests/test_dash.py`）
1. **后端真实 `ucode` 测试**：构造包含 IPv4/IPv6、TCP 443（HTTPS）、UDP 443（QUIC）、UDP 53 / TCP 853（DNS）、TCP 80（HTTP）、ICMP/其他端口的模拟 `/proc/net/nf_conntrack`，运行真实 `ucode` 验证 `summary.conntrack.protocols` 各桶计数、`sampled`、`per_ip` 与 `version == '2.7.0'` 精确无误，且无 PCRE `(?:` 或 `/\x00/`。
2. **前端纯逻辑 Node 测试**：
   - `model.js`：`evaluateQualitySample` 与 `store.ingest()` 覆盖 `ok` / `warn`（SINR < 10、错包 +1、CPU 80%）/ `bad`（错包 +5、SINR < 3、CPU 95%、conntrack 92%）/ `down`（主上行断线），以及接口切换/计数器回绕时 `errDelta === 0` 防误报、`qualityHist` 与 `tsHist` 等长且上限 100。
   - `charts.js`：
     - `computeRadarLayout` 验证相同 MAC 多次调用坐标完全确定、`-55/-70/-85 dBm` 精确落在对应半径、弱信号标记 `weak: true`（受 `ignore_signal_warn` 控制）、密集同 RSSI 终端经防重叠排斥后最小间距满足要求、频段过滤正确。
     - `renderWifiRadar`、`renderQualityHeatmap`、`renderConntrackInsights` 在最小 DOM stub 下输出合法 SVG、转义恶意 SSID/设备名（防 XSS）、处理 0 终端/0 连接/全空闲速率降级按连接排序/抽样注记等边界场景。
3. **契约与打包验证**：`Makefile` `PKG_VERSION:=2.7.0`、OpenWrt `BuildPackage` 安装夹具、CSS 大括号配平、明暗主题选择器、`node --check` 全部 7 个 JS 模块、`sh -n` 脚本校验。

### 5.2 `luci-theme-zwrt`（`tests/test_theme.py`）
1. **后端真实 `ucode` 测试**：`zwrt-theme.uc` 与 `header.ut`/`footer.ut`/`sysauth.ut` 全部通过真实 `ucode -c` / `ucode -T -c` 语法编译，并在 `-L <tmp_mock_dir>` 下使用 mock `fs.uc` / `uci.uc`（不依赖 CI 编译 `fs.so`）模拟 `/proc/stat`、`/proc/loadavg`、`/proc/meminfo` 执行 `telemetry` 方法，验证返回 `cpu_total`、`cpu_idle` 及原有 `load1`/`mem_pct`/`temp_c` 字段。
2. **前端纯逻辑 Node 测试**：验证 `buildTelemetrySpark` 在 0 点、1 点（水平基线）、多点（0%/50%/100% 边界不越界）、`sessionStorage` 过期点清理与 CPU 差值计算（含首次无差值回退）全部正确。
3. **打包同步与契约测试**：`PKG_VERSION:=2.7.0`、`header.ut` 保留 `zw-tel-fill` 并新增 `zw-tel-spark`、`layout.css` 样式与 `prefers-reduced-motion` 契约、`python3 scripts/build_bundle.py --check` 严格通过、`node --check` 全部 JS 通过。

---

## 6. 实施裁量边界（Builder Discretion）

以下细部交由实施阶段按最佳工程实践决定，无需二次拍板：
- **悬停期间防打断细节**：当鼠标正悬停或键盘聚焦在雷达/热力条内部时，可采用「标记脏位 + `mouseleave`/`blur` 立即补刷」或「仅就地更新提示文案而不销毁触发节点」，确保用户读数不被 3s 轮询打断。
- **SVG 具体微调参数**：同心环虚线间隔、文字字号（`9px–11px`）、雷达提示条自动左右防溢出翻转阈值、协议环 5 色在暗色模式下的亮度微调，只要严格遵守 `--zd-*`/`--zw-*` Token 体系与对比度可读性即可。
- **单测 DOM Stub 写法**：`test_dash.py` / `test_theme.py` 中用于 Node 断言渲染结果的轻量容器 mock 结构可按测试简洁度自定。
