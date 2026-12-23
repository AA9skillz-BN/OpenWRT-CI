# ZWRT 全系统可视化升级 — 第 3 批（Store / Fix / AI / Wizard）详细设计规格

- **日期**：2026-12-23
- **状态**：已审批并完成交付（`v1.1.0` 已发布）
- **延续架构**：方案 A（各插件仓库纯原生 SVG 自包含 + 统一明暗语义 Token，零第三方图表库，零常驻进程，零新增安装文件路径）
- **适用仓库（第 3 批）**：
  - `AA9skillz-BN/luci-app-zwrt-store`（`v1.0.0` → `v1.1.0`）
  - `AA9skillz-BN/luci-app-zwrt-fix`（`v1.0.0` → `v1.1.0`）
  - `AA9skillz-BN/luci-app-zwrt-ai`（`v1.0.0` → `v1.1.0`）
  - `AA9skillz-BN/luci-app-zwrt-wizard`（`v1.0.0` → `v1.1.0`）
  - `AA9skillz-BN/OpenWRT-CI`（`Profiles/packages.lock.json` 锁同步与 `BUILD-CHECKS.yml` 门禁验收）

---

## 1. 设计目标、反目标与全局硬约束（Global Constraints）

### 1.1 目标
完成 ZWRT 全系统可视化升级路线图的最后一批（4 个运维/配置/诊断核心插件），将纯文字状态条与静态表格升级为高可读、低开销的原生 SVG 实时可视化体验：
1. **`luci-app-zwrt-store v1.1.0`**：Overlay 存储构成条（严格区分 Overlay Flash 与 tmpfs 内存，含 15 MB 守卫红线标尺）+ 4 阶段热更新微流水线（实时追踪 `下载解压 → 语法预检 → 备份落盘 → 重载生效` 及失败定位）。
2. **`luci-app-zwrt-fix v1.1.0`**：90 秒 LuCI 看门狗实时脉冲环（实时展示 `1/2 → 2/2` 连续健康探测与 `3 次失败强制回滚` 状态机）+ 3 层服务健康拓扑卡（替代原纯文本表格，保留单服务重启）。
3. **`luci-app-zwrt-ai v1.1.0`**：6 维本地健康雷达图 + 子弹评分条（`WAN/5G`、`DNS`、`防火墙`、`TurboACC`、`温控`、`存储`），在调用 LLM 前基于脱敏快照零 Token 即时渲染，并在设置页与 `⌘K` 侧滑抽屉双端可用、点击维度直接带上下文向 AI 提问。
4. **`luci-app-zwrt-wizard v1.1.0`**：6 步 SVG 进度连线轨道 + 实时网络拓扑预览卡（向导内每次键入/切换实时重绘且不丢输入框焦点，并在启动页复用于只读拓扑总览）。

### 1.2 反目标（Non-Goals / Anti-Goals）
- **零第三方图表库 / 零跨包前端耦合**：不引入 ECharts / Chart.js / D3 / jQuery，不新建共享前端包。
- **零新增后台常驻守护进程与零 Flash 轮询写入**：看门狗与热更新实时进度文件仅写入 RAM `/tmp`，保护路由器 Flash 寿命。
- **零新增 Makefile 安装文件路径**：所有前端可视化逻辑分别内聚于现有 `overview.js` / `drawer.js` / `modal.js` / `launcher.js` 与各自现有 `.css` 文件中，完全兼容既有打包脚本与热更新清单。
- **零隐私泄露与零实体机改动**：`zwrt-ai` 快照新增字段严禁输出 WAN/LAN/DNS IP、MAC、IMEI、IMSI、ICCID、Wi-Fi 密码或 API Key；`zwrt-wizard` 拓扑预览严禁显示任何密码明文；开发与回归不触碰线上实体路由器（`192.168.88.1`）。

### 1.3 跨四仓库统一工程规范（吸收第 1/2 批经验）
- **主题与色彩安全**：
  - 全量兼容 ZWRT 主题明/暗、Aurora 暗色（`:root[data-theme="dark"]` 与 `html.dark`）以及 Bootstrap 回退。
  - `luci-app-zwrt-fix/overview.css` 严禁出现 `--zwrt-` 变量名或 `rgba(255, 255, 255` 字面量（既有回归契约要求）。
- **无障碍与非纯色编码**：
  - 告警/失败/守卫红线/停用态必须叠加第二视觉通道（斜纹/虚线/状态图标 `✓` `✕` `!` `○` + 中文文案）。
  - 凡具备 `tabindex="0" role="button"` 的 SVG/交互节点必须同时绑定 `click` 与 `keydown`（`Enter` / ` `）。
  - 所有呼吸/脉冲/虚线流动动效必须同时在 `@media (prefers-reduced-motion: reduce)` 与 `html[data-aurora-motion="off"]` 下彻底关闭。
  - 数字、百分比、倒计时统一使用 `font-variant-numeric: tabular-nums`。
- **SVG CJK 文本防溢出与 XSS 安全**：
  - 凡渲染外部/用户输入或可能含中文的标签（主机名、SSID、补丁 ID、组件名、维度摘要），在 SVG 框体内均使用嵌套 `<svg x="..." y="..." width="..." height="..." overflow="hidden">` 配合按 CJK 双宽权重截断，并经 `escHtml` 转义或 LuCI `E()` / `textContent` 安全写入。
- **`ucode` 与脚本安全**：
  - 全部 `PKGARCH:=all`、Makefile 禁用 `$$f`、`.uc` 禁用 `/\x00/` 与 PCRE `(?:`。
  - `.uc` 中 `fp.read('line')` 必须以 `&& length(line) > 0` 终止；`json()` 返回值必须先验证 `type(x) == 'object'` / `'array'`；`int()` 结果做 `n == n`（NaN）校验；不假设精简单测 mock 的 `uci.cursor()` 具备 `foreach`（调用前判断 `type(c.foreach) == 'function'`）。
  - POSIX `sh` 脚本必须通过 `sh -n`，无 Bash 专属数组/语法，后台子进程保留 `9>&-` 防止 `flock` FD 泄漏。

### 1.4 备选方案回顾（Approaches）
- **方案 A（已选定）**：4 个独立仓库各自采用纯原生内联 SVG + 复用现有 RPC/最小只读扩展 + 零新增安装文件。优势：热更新独立自治、单包体积增量 < 12 KB、零运行时跨包依赖风险。
- **方案 B（已排除）**：抽离共享 `luci-lib-zwrt-viz` 前端图表库。缺点：破坏 12 组件独立热更新与单包安装自治，引入版本锁死与加载顺序耦合。
- **方案 C（已排除）**：在客户端/服务端引入第三方图表或常驻采集进程。缺点：增大 Flash 与内存占用，违背 ZWRT 零常驻轻量设计原则。

---

## 2. 模块一：`luci-app-zwrt-store`（`v1.0.0` → `v1.1.0`）

### 2.1 后端只读存储构成与热更新阶段埋点（`root/usr/sbin/zwrt-store`）

> 零新增 ACL（复用 `luci.zwrt_store.status` 与 `luci.zwrt_store.hot_list`），`zwrt-store.uc` 无需改动签名。

#### 2.1.1 Overlay 存储构成采集（`cmd_status()`）
- 版本升级：`version` 由 `"1.0.0"` 升级为 `"1.1.0"`。
- 严格区分 **Overlay 闪存** 与 **RAM `/tmp` 临时缓存**（绝不把 `/tmp` 计入 Overlay 占用）：
  1. `total_kb` / `free_kb` / `min_free_kb`：继续沿用既有 `total_overlay_kb()`、`free_overlay_kb()` 与 `cfg_get min_free_kb 15360`（保持顶层字段 100% 向后兼容）。
  2. `used_kb`：`total_kb > free_kb ? (total_kb - free_kb) : 0`。
  3. `hot_backup_kb`：Overlay 上的热更新回滚备份大小（`${HOT_STATE_DIR}/backups`，至多 12 个小归档，<1ms 完成）：
     - 若环境变量 `ZWRT_STORE_MOCK_HOT_BACKUP_KB` 已设则直接取其数值（便于确定性单测）；否则若 `[ -d "${HOT_STATE_DIR}/backups" ]`，取 `du -sk "${HOT_STATE_DIR}/backups" 2>/dev/null | awk '{print $1}'`（目录为空或无文件时归零）。
  4. `pkg_cache_kb`：仅统计**位于 Overlay 上**的包缓存（`${SR}/etc/apk/cache`，不扫 `/var` 或 `/tmp`）：
     - 若 `ZWRT_STORE_MOCK_CACHE_KB` 已设则取其值；否则若 `[ -d "${SR}/etc/apk/cache" ]` 且非空，取 `du -sk`；否则 `0`。
  5. `tmp_cache_kb`：独立上报 RAM `/tmp` 可清理缓存（`${UPLOAD_DIR}` + `${SR}/tmp/opkg-lists`）：
     - 若 `ZWRT_STORE_MOCK_TMP_CACHE_KB` 已设则取其值；否则汇总两目录存在时的 `du -sk`（仅作为图例旁辅助提示，不叠入 Overlay 构成条）。
  6. 防止子项之和大于 `used_kb`（如 mock 极端值）：后端原样返回真实数值，前端布局函数做比例钳位保护。
- `cmd_status()` 新增 `storage` 对象（保留原全部顶层键不变）：
  ```json
  "storage": {
    "total_kb": 102400,
    "used_kb": 25000,
    "free_kb": 77400,
    "min_free_kb": 15360,
    "hot_backup_kb": 1200,
    "pkg_cache_kb": 0,
    "tmp_cache_kb": 320
  }
  ```

#### 2.1.2 4 阶段热更新微流水线埋点（`cmd_hot_apply()` / `cmd_hot_apply_all()` / `cmd_hot_rollback()`）
- 定义 4 个确定性物理阶段（顺序编号 `1..4`）：
  1. `download`（阶段 1）：下载归档、校验路径穿越、解压并校验 `Makefile PKG_NAME`
  2. `verify`（阶段 2）：逐文件执行 JSON / `ucode` / POSIX `sh` 语法预检与 `/etc/config/*` 保护过滤
  3. `backup`（阶段 3）：打包原文件回滚备份并原子 `cp + chmod + mv -f` 替换落盘
  4. `reload`（阶段 4）：清理 LuCI 缓存、重载 `rpcd`/组件服务并刷新仪表盘缓存
- 新增内部选项 `--track-op`（由 `cmd_hot_apply --background` 与 `cmd_hot_apply_all` 内部传递，并附带 `--op-action`、`--op-done`、`--op-total`）：
  - 当开启 `--track-op` 时，`cmd_hot_apply` 在进入每个阶段前调用 `hot_write_op` 原子写入 `HOT_OP_FILE`，包含字段：
    ```json
    {
      "action": "apply",
      "state": "running",
      "stage": "verify",
      "stage_index": 2,
      "failed_stage": "",
      "current_id": "zwrt-dash",
      "current_name": "ZWRT 硬件仪表盘",
      "done": 0,
      "total": 1,
      "message": "正在执行语法与配置预检：ZWRT 硬件仪表盘…"
    }
    ```
  - 同步返回错误 JSON（无论是否 `--track-op`）时均附带 `"stage": "<当前失败阶段>"`（例如校验失败返回 `{"ok":false,"stage":"verify","error":"ucode 语法校验失败: ..."}`），以便后台包装器在失败时精确写入 `state: "failed", stage: "<err_stage>", failed_stage: "<err_stage>"`。
  - 单组件与批量热更新全部成功时，写入 `state: "completed", stage: "reload", stage_index: 4, failed_stage: ""`；批量任务全部失败时写入 `state: "failed", stage: "<last_fail_stage>", failed_stage: "<last_fail_stage>"`；批量任务部分成功（`0 < ok_c < total`）时显式写入 `state: "partial", stage: "<last_fail_stage>", failed_stage: "<last_fail_stage>", ok_count: ok_c, fail_count: (total - ok_c)`（前端据此渲染「部分成功 · 失败于 `<阶段>`」琥珀告警态与 `warn` 提示，不误报全绿）。
  - 回滚操作（`action: "rollback"`）保持独立 `action: "rollback"`，前端按回滚状态高亮对应提示而不误套 4 阶段下载流水线。

### 2.2 前端 SVG 组件与交互（`overview.js` + `overview.css` + `Makefile`）

1. **版本**：`Makefile` `PKG_VERSION:=1.1.0`；`overview.js` 加载 `overview.css?v=1.1.0`。
2. **纯函数导出（挂载至 view 原型便于 Node 单测）**：
   - `escHtml(s)`
   - `computeStorageAnatomy(status)`：
     - 输入 `status`（兼容同时存在 `status.storage` 或仅有旧版顶层 `free_kb`/`total_kb`/`min_free_kb`）。
     - 当 `total_kb <= 0` 时返回 `{ valid: false }`。
     - 精确计算分段百分比（总和恒为 `100%`，零负数、零 `NaN`）：
       - `usedKb = clamp(total_kb - free_kb, 0, total_kb)`
       - `hotBakKb = clamp(hot_backup_kb, 0, usedKb)`
       - `pkgCacheKb = clamp(pkg_cache_kb, 0, usedKb - hotBakKb)`
       - `sysUsedKb = usedKb - hotBakKb - pkgCacheKb`
       - `guardReserveKb = Math.min(free_kb, min_free_kb)`
       - `safeFreeKb = Math.max(0, free_kb - min_free_kb)`
       - `guardMarkerPct = clamp(((total_kb - min_free_kb) / total_kb) * 100, 0, 100)`
       - `belowGuard = free_kb < min_free_kb`
     - 返回 `{ valid: true, totalKb, usedKb, freeKb, minFreeKb, safeFreeKb, guardReserveKb, sysUsedKb, hotBakKb, pkgCacheKb, tmpCacheKb, usedPct, guardMarkerPct, belowGuard, segments }`。
   - `renderStorageAnatomySvg(model)`：
     - 渲染响应式内联 SVG（`viewBox="0 0 640 54"`）：
       - 上方标注守卫线标尺标签（`安全守卫线 · 留足 15.0 MB`），自动防左右边缘裁切（当 `guardMarkerPct > 84` 时标签左对齐至标线左侧；`< 16` 时右对齐至右侧）。
       - 主分段条（`y=20, height=16, rx=8` + `<clipPath>` 圆角裁切）：依次绘制 `系统与已装软件`（`var(--brand, #2563eb)`）、`热更新回滚备份`（`var(--info, #0891b2)`）、`可清理包缓存`（`var(--warning, #d97706)`）、`安全可用空间`（`var(--success, #16a34a)` 柔光半透明）、`守卫保留区`（`<pattern>` 斜纹，健康时浅琥珀斜纹、跌破红线时危险红斜纹）。
       - 垂直红线标记（`x = guardMarkerX`, `stroke="var(--danger, #dc2626)"`, `stroke-dasharray="3 2"` + 顶部小三角标针）。
     - 挂载位置：紧贴 `.zst-hero` 底部内部（作为 Hero 卡片的存储解剖条区域），下方一行紧凑图例列出各段精确 `fmtKb`，若 `belowGuard` 则显示高对比警示徽标 `⚠ 低于守卫线 · 已拦截新装`；若 `tmpCacheKb > 0` 则附带轻型 `清理 tmp 缓存 (XX KB)` 快捷按钮直接触发 `callCacheClean()`。
   - `computeHotPipelineModel(operation)`：
     - 输入 `state.hot.operation`（可为 `null`）。
     - 4 阶段固定元数据：`download`（`下载解压`）、`verify`（`语法预检`）、`backup`（`备份落盘`）、`reload`（`重载生效`）。
     - 状态映射规则：
       - 无 `operation`：全部 4 阶段为 `'idle'`（待命预览态，展示安全流程说明）。
       - `action === 'rollback'`：返回 `{ mode: 'rollback', state, message, currentName }`（渲染回滚专用状态条，避免与 4 阶段混淆）。
       - `state === 'running'`：`< stageIdx` 为 `'done'`、`=== stageIdx` 为 `'active'`、`> stageIdx` 为 `'pending'`。
       - `state === 'completed'`：全部 4 阶段为 `'done'`。
       - `state === 'partial'`：设 `failIdx` 为 `failed_stage` 对应序号（缺省回退 `4`），`< failIdx` 为 `'done'`、`=== failIdx` 为 `'partial'`（琥珀警示节点 + `!`）、`> failIdx` 为 `'pending'`，并标示 `部分成功（成功 X/Y）`。
       - `state === 'failed'`：设 `failIdx` 为 `failed_stage` 对应序号（缺省回退 `stage_index || 1`），`< failIdx` 为 `'done'`、`=== failIdx` 为 `'failed'`、`> failIdx` 为 `'pending'`。
   - `renderHotPipelineSvg(pipeModel)`：
     - 渲染 `viewBox="0 0 640 78"` 横向 4 节点 SVG 流水线：
       - 节点中心 `x = 80, 240, 400, 560`，`y = 28`，半径 `r = 13`。
       - 连线：已完成段实线绿（`var(--success, #16a34a)`）、进行中段虚线流动蓝（`var(--brand, #2563eb)`，在减动效模式下静止）、失败段虚线红（`var(--danger, #dc2626)`）、未达段中性灰线。
       - 节点双通道编码：`done` 实心绿 + `✓`；`active` 实心蓝 + 外圈脉冲环（减动效静止）+ 序号；`failed` 实心红 + 虚线告警环 + `✕`；`pending`/`idle` 镂空描边 + 序号。
       - 节点下方居中中文阶段名，右上角展示进度摘要（如 `1/3 组件 · 阶段 2/4` 或 `失败于「语法预检」`）。
     - 挂载位置：`renderHot()` 内、工具栏与组件卡片网格之间（替代或升级原纯文字 `.zst-banner`）。
     - **自动续接轮询**：进入 `#hot` 标签页时若 `state.hot.operation && state.hot.operation.state === 'running'` 且 `state.hotTimer == null`，自动启动 `pollHotOp()`，直至状态离开 `running` 后自动停止并刷新 `status` 与 `hot_list`。

---

## 3. 模块二：`luci-app-zwrt-fix`（`v1.0.0` → `v1.1.0`）

### 3.1 后端 90 秒看门狗实时状态落盘（`root/usr/sbin/zwrt-fix`）

> 零新增 ACL（复用 `luci.zwrt_fix.status`），状态文件落盘于 RAM `/tmp`，零 Flash 写入磨损。

1. **新增临时状态文件**：`WATCH_STATE_FILE="${TMP_DIR}/zwrt-fix-watch.json"`。
2. **新增原子写入函数 `write_watch_state()`**：
   - 参数：`id`, `state`（`probing` | `verified` | `rolled_back` | `timeout`）, `step`, `max_steps`（固定 `6`）, `ok_streak`, `fail_streak`, `interval`, `started_at`, `last_probe_ok`（`true`/`false`/`null`）, `message`。
   - 同时记录当前进程 `pid`（`$$`）与 `updated_at`（`$(date +%s)`），写入 `${WATCH_STATE_FILE}.tmp.$$` 后 `mv -f` 原子替换。
3. **`cmd_watch()` 进程隔离、防竞态预写入与实时汇报**：
   - **独立进程拉起（修复 POSIX `sh` 子壳 `$$` 陷阱）**：`cmd_apply()`（`reboot_required == false` 且 `ZWRT_FIX_WATCH_SYNC != 1`）与 `cmd_boot()` 不再使用 `( cmd_watch "$id" ) &`（在 POSIX `sh`/BusyBox `ash` 中子壳 `$$` 为父进程 PID，毫秒后即退出会导致 `kill -0` 误判僵尸），改为复用 `main()` 已有子命令拉起独立子进程：`sh "$0" watch "$id" </dev/null >/dev/null 2>&1 9>&- &`，捕获真实子进程 `wpid=$!`；`cmd_apply()` 在返回 `{ ok: true, watch_started: true }` 前立即以 `pid=$wpid` 预写入初始 `state="probing"` 至 `$WATCH_STATE_FILE`，彻底消除前端收到 `watch_started` 后立刻 `refreshAll()` 读到旧 `standby` 导致误停轮询的启动竞态。
   - **需重启补丁清理旧态**：`cmd_apply()` 在写入 `$REBOOT_WATCH_FILE`（`reboot_required == true`）前先删除残留 `$WATCH_STATE_FILE`，保证后续 `status` 立即呈现新补丁的 `pending_reboot`。
   - **中途人工撤销防复写**：`cmd_watch()` 在每轮 `probe_luci_health` 前以及每次调用 `write_watch_state` 前均检查 `[ -f "${APPLIED_DIR}/${id}.json" ]`；若该补丁已被人工撤销删除，看门狗立即安静退出（不覆写 `$WATCH_STATE_FILE`，也不误触发强制回滚）。同时 `cmd_undo`（`reason == "manual_undo"`）在发现 `$WATCH_STATE_FILE` 记录的是当前 `$id` 时，若在真实系统（`[ -z "$SR" ]`）且 `pid` 为有效数字则先 `kill "$wpid"`（忽略已退出错误），再移除 `$WATCH_STATE_FILE`。
   - 启动时记录 `started_at=$(date +%s)`，写入 `state="probing", pid=$$, step=0, ok_streak=0, fail_streak=0, last_probe_ok=null, message="90 秒 LuCI 健康看门狗已启动，等待第 1 次探测…"`。
   - 每轮循环（`step = 0..5`，探测后递增为 `cur_step=$((step + 1))`）：
     - 若 `probe_luci_health` 成功：`ok_streak += 1, fail_streak = 0`。
       - 若 `ok_streak >= 2`：标记 `verified = true`、清理 `REBOOT_WATCH_FILE`、追加 `watchdog_verified` 审计，并写入 `state="verified", step=$cur_step, ok_streak=$ok_streak, fail_streak=0, last_probe_ok=true, message="LuCI 健康探测连续 2/2 通过，补丁已锁定验证"`。
       - 否则写入 `state="probing", step=$cur_step, ok_streak=$ok_streak, fail_streak=0, last_probe_ok=true, message="第 ${cur_step}/6 轮探测通过（1/2），等待下一次连续确认…"`。
     - 若 `probe_luci_health` 失败：`fail_streak += 1, ok_streak = 0`。
       - 若 `fail_streak >= 3`：执行强制回滚、清理 `REBOOT_WATCH_FILE`，并写入 `state="rolled_back", step=$cur_step, ok_streak=0, fail_streak=$fail_streak, last_probe_ok=false, message="连续 3 次健康探测失败，已自动回滚补丁"`。
       - 否则写入 `state="probing", step=$cur_step, ok_streak=0, fail_streak=$fail_streak, last_probe_ok=false, message="第 ${cur_step}/6 轮探测失败（${fail_streak}/3），达到 3 次将自动回滚…"`。
   - 循环结束未形成判定：清理 `REBOOT_WATCH_FILE`、追加 `watchdog_timeout` 审计，写入 `state="timeout", step=6, ok_streak=$ok_streak, fail_streak=$fail_streak, last_probe_ok=null, message="90 秒看门狗未形成连续判定，已退出"`。
4. **`cmd_status()` 暴露 `watchdog` 对象**：
   - `version` 升级为 `"1.1.0"`。
   - `watchdog` 解析优先级（消除历史残态压过待重启补丁的问题）：
     1. 若 `$WATCH_STATE_FILE` 存在且为合法 JSON，**且**（`$REBOOT_WATCH_FILE` 不存在，或 `$WATCH_STATE_FILE` 中 `state == "probing"`，或 `id == rw_id`）：读取内容并注入当前 `server_now`（`$(date +%s)`）、`window_sec`（`interval > 0 ? interval * max_steps : 90`）及 `elapsed_sec`（`max(0, server_now - started_at)`）。
        - **僵尸进程保护**：若 `state == "probing"` 且（在真实系统 `[ -z "$SR" ]` 下 `pid` 进程已不存在 `kill -0 "$wpid"` 失败，或 `server_now - updated_at > 180`），自动将其降级为 `state: "timeout"`，避免意外崩溃后界面永久卡死在探测中。
     2. 否则若 `$REBOOT_WATCH_FILE` 存在（`reboot_watch_id != ""`）：返回 `{ state: "pending_reboot", id: rw_id, step: 0, max_steps: 6, ok_streak: 0, ok_target: 2, fail_streak: 0, fail_limit: 3, window_sec: 90, elapsed_sec: 0, message: "待重启路由器后自动启动 90 秒看门狗健康验证" }`。
     3. 否则返回待命态：`{ state: "standby", id: "", step: 0, max_steps: 6, ok_streak: 0, ok_target: 2, fail_streak: 0, fail_limit: 3, window_sec: 90, elapsed_sec: 0, message: "90 秒看门狗就绪：补丁应用后需连续 2/2 探测通过，连续 3 次失败自动回滚" }`。
   - 看门狗自动回滚（`reason == "watchdog_rollback"`）保留 `$WATCH_STATE_FILE` 以供前端展示「已自动回滚」视觉状态。

### 3.2 前端看门狗脉冲环与 3 层服务健康拓扑卡（`overview.js` + `overview.css` + `Makefile`）

1. **版本与样式安全**：
   - `Makefile` `PKG_VERSION:=1.1.0`；`overview.js` 引用 `overview.css?v=1.1.0`。
   - `overview.css` 严格遵守无 `--zwrt-` 与无 `rgba(255, 255, 255` 契约，全部使用 `var(--surface, rgba(127,127,127,0.08))`、`var(--hairline, ...)`、`var(--brand, ...)`、`var(--success, ...)`、`var(--warning, ...)`、`var(--danger, ...)`。
2. **纯函数导出（挂载至 view 原型便于 Node 单测）**：
   - `escHtml(s)`
   - `computeWatchdogViewModel(status)`：
     - 标准化 `status.watchdog`（若缺失则兼容旧后端 `status.reboot_watch_id` 推导 `pending_reboot` 或 `standby`）。
     - 计算 `progressPct`（`0..100`）：`verified` / `rolled_back` / `timeout` → `100`；`standby` / `pending_reboot` → `0`；`probing` → 当 `window_sec > 0 && elapsed_sec > 0` 时取 `clamp(Math.round(elapsed_sec / window_sec * 100), Math.round(step / max_steps * 100), 99)`，否则取 `Math.round(step / max_steps * 100)`。
     - 计算 `remainingSec`：`probing` 时 `Math.max(0, window_sec - elapsed_sec)`，其余为 `0`。
     - 计算探测节点状态：`probe1`（`done` / `active` / `fail` / `idle`）、`probe2`（`done` / `active` / `fail` / `idle`）与 `failRatio`（`fail_streak / 3`）。
   - `renderWatchdogRingSvg(vm)`：
     - 渲染 `viewBox="0 0 112 112"` SVG 脉冲环：
       - 底轨圆 `r=44`，主弧 `r=44`（`C = 2 * Math.PI * 44 ≈ 276.46`），外脉冲光环 `r=50`（仅 `probing` 态启用 CSS 呼吸动效，并在 `prefers-reduced-motion: reduce` 与 `html[data-aurora-motion="off"]` 下静止）。
       - 双通道编码：`standby` 虚线底轨 + `90s` / `就绪`；`pending_reboot` 琥珀虚线轨 + `待重启`；`probing` 品牌色进度弧 + `XXs` + `探测 ok/2`；`verified` 绿色满环 + `✓ 2/2`；`rolled_back` 红色满环 + 内虚线告警环 + `↺ 已回滚`；`timeout` 琥珀环 + `! 超时`。
   - `computeServiceTopology(services)`：
     - 将 `service_audit` 返回的服务按 3 层路由平面分组（任何未知额外服务自动归入扩展平面，不丢弃）：
       1. `control`（管理平面）：`uhttpd`（LuCI Web 服务）、`rpcd`（UBUS RPC 总线）
       2. `network`（网络与转发平面）：`dnsmasq`（DNS / DHCP）、`firewall`（nftables 防火墙）、`fm350d`（5G 蜂窝守护）
       3. `modules`（ZWRT 扩展服务）：`zwrt-fancontrol`（温控风扇守护）、`zwrt-behav`（终端管控规则）、`zwrt-pbr`（策略路由规则）
     - 每层计算聚合健康态：`bad`（存在已安装且未运行的 `daemon`）、`ok`（至少 1 个运行/生效且无 `bad`）、`idle`（全部按需待命或未安装），并输出汇总计数（`runningCount`、`downCount`、`standbyCount`、`uninstalledCount`）。
   - `renderServiceTopologySvg(topo)`：
     - 渲染紧凑 3 层依赖流向 SVG（`viewBox="0 0 640 84"`）：`Web 管理平面 ──▶ 网络与转发平面 ──▶ ZWRT 扩展模块`，3 个平面圆角节点随聚合健康态变色并附双通道状态图标（`✓` / `○` / `✕`）与中文计数（如 `2/2 正常`），节点文字使用 `<svg overflow="hidden">` 安全防溢出。
3. **UI 挂载与轮询生命周期**：
   - **Patches 标签页顶部**：将原纯文字 `.zfx-notice` 升级为 **看门狗实时状态卡 + 信任模型横条**（左侧脉冲环 SVG，右侧 `探测 1/2 → 探测 2/2` 步进胶囊 + `失败容忍 X/3` 指示条 + 目标补丁 ID + 信任边界摘要）。
   - **自动 3s 轮询**：当 `watchdog.state === 'probing'`（含点击「开始应用」后返回 `watch_started: true` 或页面载入时正处于探测期），启动单个去重 `watchTimer`（每 3000ms 调用 `callStatus()` 更新看门狗卡片和补丁列表）；一旦转为 `verified` / `rolled_back` / `timeout` / `standby` 立刻 `clearInterval` 并弹出通知。
   - **Heal 标签页**：将原 `关键服务健康矩阵` 纯文本 `<table>` 升级为 **3 层服务健康拓扑图 + 分组响应式拓扑卡片网格**，每张服务卡展示中文角色名、`<code>` 服务名、模式徽标（`常驻守护` / `一次性规则`）、双通道状态徽标及防连点「重启服务」按钮。

---

## 4. 模块三：`luci-app-zwrt-ai`（`v1.0.0` → `v1.1.0`）

### 4.1 后端零 PII 6 维快照补齐（`root/usr/share/rpcd/ucode/zwrt-ai.uc`）

> 零新增 ACL（复用 `luci.zwrt_ai.snapshot`），严守零 PII 脱敏红线（绝不输出 IP/MAC/IMEI/IMSI/ICCID/密码/密钥）。

1. `get_config.version` 升级为 `"1.1.0"`。
2. 在现有 `collectSanitizedSnapshot()` 中补充 4 个轻量只读结构（原有 `device` / `memory` / `conntrack` / `turboacc` / `fan` / `modem_5g` / `zram_swap` / `dmesg_errors` 100% 保持原结构向后兼容）：
   - **`wan`**（零 fork，纯读 `/proc/net/route` 与 `/sys/class/net/<iface>/operstate`）：
     - 首先检查 `let routeRaw = readfile(sp('/proc/net/route'))`；若 `routeRaw == null`（例如最小 `SYSROOT` 未提供该文件），输出 `{ probed: false, default_route: false, default_iface: '', carrier_up: null }`（前端降级为 `N/A`，不误报断线）。
     - 若文件存在（`probed: true`）：遍历行（跳过表头），查找第 2 列（Destination）等于 `'00000000'` 且第 4 列十六进制 Flags 含 UP 位（`(hex(cols[3]) & 1) != 0`）的首行；仅提取 Linux 接口名 `default_iface`（如 `eth1` / `wwan0`），**绝不解析或返回 Gateway/IP 字段**！
     - 读取 `readTrim('/sys/class/net/' + iface + '/operstate')`（`'up'` / `'unknown'` 视为 `carrier_up: true`，`'down'` 为 `false`，缺失为 `null`）。
     - 结构：`{ probed: bool, default_route: bool, default_iface: string, carrier_up: bool|null }`。
   - **`dns`**（零 fork，纯读 UCI + resolv 非回环行计数 + PID 文件存在性）：
     - 若 `type(c.foreach) == 'function'`，读取首个 `dhcp/dnsmasq` 的 `port`（`port != '0'` 则 `port_enabled: true`）、`noresolv` 及静态 `server` 列表长度（过滤空项与回环地址，**仅记整数个数、绝不输出 DNS IP/域名**）；否则默认 `port_enabled: true, noresolv: false, static_count: 0`。
     - 上游计数 `upstream_count`：先读 `let autoRes = readfile(sp('/tmp/resolv.conf.d/resolv.conf.auto'))`；**仅当 `autoRes == null`（文件不存在，而非文件为空）时**才回退读取 `readfile(sp('/etc/resolv.conf'))`。逐行匹配 `nameserver <addr>` 时，**显式排除回环地址**（`127.0.0.1`、`::1`、`0.0.0.0`、`localhost`），防止无上游 DNS 时把 OpenWrt 本地回环 stub 误算为健康上游！若 `noresolv` 开启且 `static_count > 0`，则叠加 `static_count`。
     - 检查 `dnsmasq` 运行态：检查 `glob(sp('/var/run/dnsmasq/*.pid'))` / `glob(sp('/tmp/run/dnsmasq/*.pid'))`（若无 `glob` 则回退 `access(sp('/var/run/dnsmasq/dnsmasq.pid'), 'r') || access(sp('/tmp/run/dnsmasq/dnsmasq.pid'), 'r')`）；在真实系统（`!SYSROOT`）下进一步校验 `/proc/<pid>/comm` 存在，防残留死 PID 文件。若 `SYSROOT` 下既无 resolv 文件也无 pid 文件且无 UCI dnsmasq 配置，则标注 `probed: false`（供前端优雅降级为 `N/A` 而不误报异常）。
     - 结构：`{ probed: bool, running: bool, port_enabled: bool, upstream_count: int }`。
   - **`firewall`**（零 fork，纯读 UCI + `access`，与 OpenWrt `firewall4` 及 `luci-theme-zwrt/fw-audit.js` 严格对齐）：
     - `fw4_present`: `!!access(sp('/usr/sbin/fw4'), 'x') || !!access(sp('/sbin/fw4'), 'x') || !!access(sp('/etc/config/firewall'), 'r')`。
     - `syn_flood`：若 `type(c.foreach) == 'function'`，遍历 `firewall/defaults`，**优先读取 `synflood_protect`、其次回退旧名 `syn_flood`**；命中 `'1'` 为 `true`，命中 `'0'` 或未设置时默认 `false`（与 `fw4` 默认语义及 `fw-audit.js` 完全一致）；若无 `defaults` 节或无 `foreach` 则为 `null`。
     - `probed`：`fw4_present || snap.conntrack.max > 0 || syn_flood != null`。
     - 结构：`{ probed: bool, fw4_present: bool, syn_flood: bool|null }`。
   - **`storage`**（与 `zwrt-dash.uc` 一致的单次轻量 `df -Pk`；`SYSROOT` 读 mock 文件）：
     - 在 `SYSROOT` 模式：读取 `readTrim('/tmp/mock-overlay-df')`（格式 `<total_kb> <free_kb>`）；若不存在返回 `{ total_kb: null, free_kb: null, used_pct: null }`。
     - 在真实路由器：执行 `popen('df -Pk /overlay 2>/dev/null || df -Pk / 2>/dev/null', 'r')`，读取第 2 行解析第 2 列 `total_kb` 与第 4 列 `free_kb`（正则 `/^[0-9]+$/` + `NaN` 校验），计算 `used_pct`。
     - 结构：`{ total_kb: int|null, free_kb: int|null, used_pct: int|null }`。

### 4.2 前端 6 维本地健康雷达图与子弹评分条（`drawer.js` + `overview.js` + `ai.css` + `Makefile`）

1. **版本与零新增文件**：
   - `Makefile` `PKG_VERSION:=1.1.0`；`overview.js` 与 `drawer.js` 引用 `ai.css?v=1.1.0`。
   - 全部评分与 SVG 渲染逻辑内聚在 `drawer.js`（作为 `aiDrawer` baseclass 的导出方法 `computeHealthScores`、`renderHealthRadarSvg`、`renderHealthPanel`），供 `drawer.js`（`⌘K` 抽屉）与 `overview.js`（设置诊断主页）直接复用！
2. **6 维确定性本地评分引擎（`computeHealthScores(snap)` — 纯函数可单测）**：
   - 固定 6 轴顺序（顺时针自 12 点方向起始）：
     1. `wan_5g`（`WAN / 5G`）：
        - 存在 `modem_5g` 时：若 `pdp_active` 则自 100 按 `sinr`（`<3`: -40, `<10`: -18）与 `rsrp`（`<-112`: -35, `<-100`: -15, `<-90`: -5）扣分；若 `!pdp_active` 且有线默认路由在线（`wan.probed !== false && wan.default_route`）则 `70`（`5G 待机 · 有线主用`），否则 `25`（`5G 链路未激活`）。
        - 无 `modem_5g` 但存在 `wan && wan.probed !== false` 时：`default_route && carrier_up !== false` → `95`；`default_route && carrier_up === false` → `55`；`!default_route` → `25`。
        - 两者均缺失或 `wan.probed === false` → `score: null, status: 'na', detail: '未采集'`。
     2. `dns`（`DNS 解析`）：
        - 若 `!snap.dns || snap.dns.probed === false` → `score: null, status: 'na', detail: '未采集'`。
        - `port_enabled === false` → `75`（`本地 DNS 已旁路`）；`!running` → `20`（`dnsmasq 未运行`）；`upstream_count === 0` → `45`（`无上游服务器`）；`upstream_count === 1` → `85`；`>= 2` → `100`。
     3. `firewall`（`防火墙`）：
        - 若 `(!snap.firewall || snap.firewall.probed === false) && !(snap.conntrack && snap.conntrack.max > 0)` → `score: null, status: 'na', detail: '未采集'`（确保空对象 `{}` / RPC 失败时不编造分数）。
        - 基准 `100`：`snap.firewall && snap.firewall.fw4_present === false` 扣 40；`snap.firewall && snap.firewall.syn_flood === false` 扣 10；`conntrack` 占比 `>=90%` 扣 45、`>=75%` 扣 20、`>=50%` 扣 8；`dmesg_errors.length >= 10` 扣 10。钳位 `[10, 100]`。
     4. `turboacc`（`TurboACC`）：
        - 若 `!snap.turboacc || typeof snap.turboacc !== 'object' || !Object.keys(snap.turboacc).length` → `score: null, status: 'na', detail: '未采集'`。
        - 对齐 `luci-app-zwrt-turboacc` 全部合法引擎：当 `fastpath` 属于 `flow_offloading` / `fast_classifier` / `shortcut_fe_cm` / `mediatek_hnat` / `qca_nss_ecm`（并兼容旧值 `shortcut_fe`）时基准 `80`：满足 `hw_offload === true || fastpath === 'shortcut_fe_cm' || fastpath === 'mediatek_hnat' || fastpath === 'qca_nss_ecm'` 加 `10`，`tcp_cc === 'bbr'` 加 `5`，`String(fullcone) === '1' || String(fullcone) === '2'` 加 `5`；若 `disabled` / 未启用则基准 `55`（`bbr` `+10`，FullCone `'1'|'2'` `+5`，属关注项而非严重故障）。钳位 `[10, 100]`。
     5. `thermal`（`温控`）：
        - 取 `fan.cpu_temp_c` 与 `modem_5g.modem_temp_c` 中有效数值的最大值 `peakTemp`；若均缺失 → `score: null, status: 'na', detail: '无传感器'`。
        - 映射：`<=55°C` → `100`；`<=65°C` → `88`；`<=75°C` → `72`；`<=85°C` → `48`；`>85°C` → `20`。
     6. `storage`（`存储与内存`）：
        - 读取 `storage.free_kb` / `storage.used_pct` 与 `memory.MemTotal` / `memory.MemAvailable`；若两者均无有效数据 → `score: null, status: 'na', detail: '未采集'`。
        - 基准 `100`，采用两套独立的互斥阶梯扣分（避免小容量 64 MB 路由在 15 MB 边界被双重扣分）：
          - Overlay 阶梯（互斥 `else if`）：`free_kb < 5120` 扣 55；`else if free_kb < 15360` 扣 35；`else if used_pct >= 90` 扣 25；`else if used_pct >= 80` 扣 12。
          - 内存阶梯（互斥 `else if`）：`memUsedPct >= 92` 扣 35；`else if memUsedPct >= 82` 扣 18；`else if memUsedPct >= 72` 扣 8。
        - 钳位 `[10, 100]`。
   - **RPC 失败 / 空快照保证**：`computeHealthScores({})` 全部 6 维为 `'na'` 且 `overall === null`（界面渲染中性空态提示，绝不伪造虚高综合分）。
   - 状态分级：`score == null` → `'na'`；`>= 80` → `'ok'`（`健康`）；`50..79` → `'warn'`（`关注`）；`< 50` → `'bad'`（`异常`）。
   - 综合评分 `overall`：所有非 `na` 维度的算术平均（四舍五入），全 `na` 时为 `null`。
   - 每轴附带预生成的上下文提示词 `prompt`（例如针对该维度当前得分与实测摘要的中文排查提问），供点击一键触发 AI 诊断。
3. **纯原生 SVG 6 维雷达图（`renderHealthRadarSvg(model, opts)`）**：
   - `viewBox="0 0 280 236"`，中心 `(140, 118)`，最大半径 `R = 76`。
   - 3 层六边形网格（`33%` / `66%` / `100%`）+ 6 条轴线 + 数据多边形（半透明填充 + 品牌/状态描边；`na` 维度落于 `0.2 * R` 内虚线基点并以空心灰点标注，不产生 `NaN`）。
   - 6 个可交互顶点与外围中文轴标签（`<g class="zai-radar-pt" tabindex="0" role="button" data-axis="...">`，支持 `click` 与 `Enter`/`Space` 触发 `onSelectAxis(axis)`）。
   - 中心显示综合分大字（tabular-nums）+ 副标签 `综合健康`。
4. **6 行子弹评分条（Bullet Score Bars，含双通道视觉编码）**：
   - 每行对应一个维度：左侧维度名 + 状态图标（`✓` / `!` / `✕` / `—`），中间子弹轨道（背景 3 段灰度定性区间 `0–49 / 50–79 / 80–100` + `80` 分达标竖刻度线 + 实心当前得分柱），右侧等宽分数（`XX 分` 或 `N/A`）+ 精简实测指标文案 + `问 AI` 快捷按钮。
5. **双端挂载**：
   - **`overview.js`（主页）**：在 `.zai-hero` 与 `.zai-grid` 之间新增全宽卡片 `<section class="zai-card zai-health-card">`，桌面端左右双栏（左 6 维雷达图 + 右 6 行子弹条，附 `重新体检` 按钮刷新 `callSnapshot()`），点击任意维度/「问 AI」直接呼出 `aiDrawer.open(axis.prompt)`。
   - **`drawer.js`（`⌘K` 侧滑抽屉）**：打开抽屉时异步拉取 `callSnapshot()`（不阻塞界面，不消耗 LLM Token），在对话流顶部渲染可折叠的紧凑健康面板（综合得分胶囊 + 雷达图 + 6 项精简子弹条；展开/折叠状态可切换，开始多轮对话后自动收起为单行摘要条以免遮挡聊天记录，随时可点开）。

---

## 5. 模块四：`luci-app-zwrt-wizard`（`v1.0.0` → `v1.1.0`）

### 5.1 后端与打包版本（`zwrt-wizard.uc` + `Makefile`）

- `zwrt-wizard.uc` 已有 `collectStatus()` 字段（`system`、`lan`、`wan`、`wifi`、`capabilities`、`modem`、`led`、`fan`）已完全满足拓扑预览需要，**无需任何新 RPC 或新 ACL**，仅将 `version` 升级为 `"1.1.0"`。
- `Makefile` `PKG_VERSION:=1.1.0`；`modal.js` 与 `launcher.js` 加载 `wizard.css?v=1.1.0`。

### 5.2 6 步 SVG 进度连线与实时网络拓扑预览卡（`modal.js` + `launcher.js` + `wizard.css`）

> 全部纯函数逻辑挂载至 `wizModal`（`modal.js` baseclass）导出：`buildStepRailSvg`、`computeTopologyModel`、`renderTopologySvg`，供向导弹窗与启动页共同复用，零新增文件。

1. **6 步 SVG 进度连线（`buildStepRailSvg(stepIdx, totalSteps)`）**：
   - 宽屏（`> 640px`）在 `.zwz-rail` 顶部嵌入精确对齐 6 等分列中心的横向连线 SVG（`viewBox="0 0 660 28"`，6 节点中心 `x = 55 + i * 110, y = 14`）：
     - 5 段连线：已通过段（`i < stepIdx`）采用实心绿线（`var(--zw-ok, #10b981)`），未达段采用浅灰虚线（`stroke-dasharray="4 3"`）。
     - 6 个节点圆：已完成节点（`i < stepIdx`）为实心绿圆 + 白色 `✓`；当前步骤（`i === stepIdx`）为实心蓝圆 + 双层聚焦光环（在减动效模式下无呼吸动画）；未达步骤为空心描边圆 + 步骤号。
   - 下方保留 6 个可点击 `<button type="button" class="zwz-step" aria-current="step|false">` 步骤标签按钮（保留既有步骤跳转校验逻辑与键盘访问性）。
   - 窄屏（`<= 640px`）：隐藏宽屏 6 点连线，切换为单行紧凑进度条 SVG + 既有 `3 × 2` 步骤网格，确保移动端永不拥挤裁切。
2. **实时网络拓扑预览模型（`computeTopologyModel(orig, draft)` — 纯函数可单测）**：
   - 兼容两种调用模式：
     - **向导实时草稿模式**（`draft` 非空）：逐项对比 `orig` 与 `draft`，精准标注变更节点（`changed: true`，完全对齐 `buildPlan(orig, draft)` 的变更语义）。
     - **启动页只读总览模式**（`draft == null`）：直接从 `orig` 生成当前实态拓扑（所有 `changed: false`）。
   - **安全与健壮性**：
     - 严禁输出任何密码明文（root 密码、PPPoE 密码、Wi-Fi 密码）；若密码待更新仅以布尔 `keyChanged: true` 渲染安全锁徽标 `已设新密`。
     - 若用户正在键入不完整 IPv4（如 `192.168.1.`），`lanIpValid = validIpv4(lanIp)` 标为 `false`，节点显示告警徽标 `⚠ 格式待完善` 而不报错。
   - **3 列节点模型**：
     - `uplinks[]`：
       - 有线 WAN：`proto`（`DHCP` / `PPPoE` / `STATIC`）、摘要（静态模式显示 IP，PPPoE 显示脱敏/截断账号，DHCP 显示 `自动获取`）、`changed`。
       - 5G FM350（仅 `orig.capabilities.modem === true` 时包含）：`auto_apn ? '自动 APN' : (apn || '默认 APN')`、`changed`。
     - `router`：`hostname`、`model`、`lanIp`、`lanMask`、`lanIpValid`、`dhcpEnabled`、`hwTags[]`（风扇模式、夜间熄灯时段）、`changed`。
     - `downlinks[]`：
       - 有线 LAN 子网节点（显示 `LAN · <ip>` 与 `DHCP 开/关`）。
       - Wi-Fi AP 节点（最多独立展示 3 个频段；超出 3 个时合并为 `+N 个无线接口`；无无线接口的软路由/x86 仅展示有线 LAN 节点）：含 `band`、`ssid`、`disabled`、`hidden`、`keyChanged`、`changed`。
3. **实时网络拓扑 SVG 渲染器（`renderTopologySvg(model)`）**：
   - `viewBox="0 0 680 156"`（若右列节点达 4 个自动平滑扩展高度至 `188`，零拥挤）。
   - 三列圆角卡片节点 + 两侧平滑三次贝塞尔连线：
     - 已停用 Wi-Fi 节点：淡化虚线边框 + 虚线连线 + `已停用` 文字徽标（非纯色可辨）。
     - 有待应用变更的节点与连线：高亮品牌色描边 + 节点右上角 `待变更` 微标签（确认步清晰对应双轨清单）。
     - 全部文字标签放入嵌套 `<svg overflow="hidden">` 并做 CJK 权重截断，杜绝长 SSID 或长中文主机名溢出边框。
4. **零失焦实时联动与双端挂载**：
   - **`modal.js`**：在 `.zwz-body` 顶部渲染可折叠的 `.zwz-topo-card`（默认展开，附 `收起/展开拓扑` 按钮以适配小屏笔记本）。在步骤 `system` / `uplink` / `wifi` / `lan` 的每个表单控件 `input`/`change` 事件中调用轻量 `refreshTopo()`，**仅更新 `[data-zwz="topo-host"]` 内容**而不重建下方表单 DOM，保证键入时 100% 不丢焦点！在 `confirm` 步骤展示完整高亮变更拓扑。
   - **`launcher.js`**：在 `.zwz-hero` 与 `.zwz-grid` 之间新增 `<section class="zwz-info-card zwz-topo-overview">`，调用 `wizModal.renderTopologySvg(wizModal.computeTopologyModel(st, null))` 展示当前路由器实时网络拓扑预览。

---

## 6. 留给实现者自行裁决的细节（Builder Discretion）

- SVG 内部精细圆角、字体字号（`10px–13px`）、微间距与悬停过渡时长可在遵守全局 token 与可读性前提下微调。
- 单元测试组织方式：在各仓库既有 `tests/test_*.py` 中新增 Node.js 逻辑单测（验证纯布局/评分/拓扑/状态机函数与 XSS/边界条件）、Shell/ucode 契约与模拟测试（验证新增 JSON 字段、边界容错、零 PII 与防僵尸进程保护）及 CSS/JS 静态契约检查。
- 轮询清理细节：确保页面内定时器均做好单一句柄去重，避免重复点击或切换标签页产生并发轮询。

---

## 7. 验证与发布门禁（Acceptance Criteria）

1. **本地 TDD 闭环**：4 个仓库各自先写失败测试（RED）再实现（GREEN），覆盖全部新增纯函数、边界值（0 容量 / 跌破 15MB / 无传感器 / 无 5G / 无 Wi-Fi / 非法 IPv4 / 看门狗 1/2→2/2 与 3x 回滚 / 零 PII 校验 / CJK 截断）与 `Makefile` 安装清单验证。
2. **整支跨仓代码审查**：实现完成后由独立只读审查子代理执行跨 4 仓库 `git diff` 审查（重点检查 OpenWrt `ucode` C 语义、POSIX `sh` 兼容性、XSS/PII 安全、暗色契约与无障碍）。
3. **真实 `ucode` GitHub Actions CI + Release**：推送 4 仓库至 `origin main`，确认 4 个仓库的 GitHub Actions CI 全部绿灯后发布 `v1.1.0` Release。
4. **`OpenWRT-CI` 锁同步门禁**：更新 `Profiles/packages.lock.json` 中 4 个插件的 `ref` 与 `sha256`（同步归档第 3 批规格与计划文档），推送并确认 `BUILD-CHECKS.yml` 双作业（`Fast offline gate` + `Upstream & compilation integration tests`）全绿。
