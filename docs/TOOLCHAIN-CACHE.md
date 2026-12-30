# 工具链与构建缓存设计

`DEVICE-CORE.yml` 面向当前 AP3000M 及未来新增单机型流程共用此实现。
安装产物缓存（`SCHEMA = 4`）仅接受完整内容 key 精确命中，固定构建路径为 `/mnt/build_wrt`。不同机型只有实际依赖指纹完全一致时才共享；同平台不等于必然共享。

## Toolchain 缓存输入（v4 精准收窄）

`.github/scripts/toolchain_cache.py` 用 OpenWrt Make 规则展开实际 host tools、toolchain 列表、stamp 路径、CPU/ABI、编译与链接参数及内核版本，并自动提取这些源码实际引用的 `CONFIG_*` 符号。

* **精准源码输入**：计算 `tools/`、`toolchain/`、`config/`、根 `Makefile`/`rules.mk`/`Config.in`、`include/subdir.mk`、核心构建脚本（`timestamp.pl`/`download.pl`/`patch-kernel.sh`/`quilt-patch.sh`/`flist`/`rstrip.sh`/`config`/`noop.sh`/`xxdi.pl`）、当前活跃内核版本对应的 `target/linux/generic/*-<KERNEL_PATCHVER>` 目录，以及 Make 探针实际展开的 `MAKEFILE_LIST` 文件。仅当 `tools-y` 实际包含 `rust` 时才纳入核心 Rust 规则与包装脚本（`include/rust-values.mk`/`include/rust-host-build.mk`/`scripts/rust-cc-wrapper.sh`/`scripts/rust-target-wrapper.sh`）；关闭宿主 Rust 工具链（`CONFIG_RUST_TOOLCHAIN_NONE=y`）时自动排除非活跃的 `tools/{rust,bindgen,cbindgen,corrosion,sccache}/` 目录，避免上游 Rust 更新触发全量工具链冷编译。
  * 不再哈希无关的 `include/image.mk`、`scripts/projectsmirrors.json` 或非当前内核分支（如 6.6/6.12），消除 `latest` 模式下的大量虚假失效。
* **精准宿主输入**：包含 CPU 架构、规范化 OS 标识（`ID-VERSION_ID`）、GCC/glibc 版本、13 个关键宿主工具路径与 SHA-256、显式编译环境变量，以及 `TOOLCHAIN_HOST_SEEDS`（编译器与 host tools 构建依赖包）的 `dpkg-query` 传递闭包。
  * 不再计入 `curl`、`ca-certificates`、`git`、`jq`、`u-boot-tools`、`squashfs-tools`、`llvm`/`clang` 等网络/镜像打包工具，避免每周 Ubuntu 常规安全更新触发 30–40 分钟全量冷编译。
  * 仅在发现显式 `-march/-mtune/-mcpu=native` 时才加入宿主 CPU flags。
* **性能与隔离**：每轮只在 `device-build.py cache` 计算一次完整指纹，`prepare` 直接复用已记录输入；`restore` 与 `seal` 继续执行完整 `check_inputs()` 校验，确保源码或配置在构建中被意外改写时 fail-closed。

## 恢复、校验与保存

* 缓存只保存 `staging_dir/host`、`staging_dir/toolchain-*` 和 `.ci-toolchain-cache.json`，不保存 `hostpkg`、`target-*/host` 或 `build_dir`。Rust 链接在缓存恢复后由 `refresh-rust-links.sh` 单独刷新。
* 恢复前备份 runner 干净宿主状态；精确命中后核对清单、所有安装文件/权限/链接、外部链接目标哈希及原始完成 stamp（对 LibreSSL 4.2.1 已知的 13 个 `bn_dump.3` 手册别名做精确白名单放行）。通过后仅规范化 `tools/`、`toolchain/` 源码时间为固定旧时间戳，不伪造或刷新 stamp，并由上游 `timestamp.pl` 验证可跳过编译。
* 缓存校验失败时还原干净宿主状态，告警后自动回退冷编译，坏 key 由独立 `device-cache-rollover` job 按发现时间定向删除。

## 轮换与配套缓存

* **Toolchain 缓存轮换**：按 ref / target 命名空间保留当前 key 及最新两代（不再无上限保留七天内全部条目），防止触发 GitHub 10 GB 缓存配额淘汰。
* **下载缓存（`./wrt/dl`，`dl-v2` 命名空间）**：精确命中不重复保存；`restore-keys` 补齐下载（`make download -j8`）后对比文件列表，仅当实际新增 tarball 或触发超限自愈清空（默认超过 `2048 MB` 自动清空重拉当前配置所需源码包）时才上传新缓存，避免缓存滚雪球膨胀。
* **编译缓存（`.ccache`，上限 2.5 GiB）**：统一使用 `./staging_dir/host/bin/ccache`（回退宿主 `ccache`），仅在 `cache_miss > 0`（`ccache_changed == 'true'`）时才保存新代。
* **辅助 CI 缓存清理（`prune_ci_caches.py`）**：在 `device-cache-rollover` 与每日 `Auto-Clean.yml` 中滚动清理过期 `ci-test-cache-v1-*`、`ci-integration-cargo-*`、`ci-ucode-*` 与按机型分组的 `ci-rustup-*`（每组仅保留最新 1 条），避免挤占 10 GB 配额。
* **Rust 工具链缓存**：优先按 `include/rust-values.mk` 的 `RUST_VERSION`（兼容旧版 `feeds/packages/lang/rust/Makefile` 的 `PKG_VERSION`）缓存 `~/.rustup/toolchains/<ver>-x86_64-unknown-linux-gnu`（含 `aarch64-unknown-linux-musl`），`prepare-rust.sh` 命中即跳过下载。
* **Cargo crate 缓存**：按源码包内 `Cargo.lock` 摘要分代，保存在 `/mnt/build_wrt/.cargo`。
