# 小米平板 8 Pro（piano / SM8750）原生 macOS 27.3 双系统实战指南

> 基于 [`counhopig/xiaomipad-8pro-macos-linux`](https://github.com/counhopig/xiaomipad-8pro-macos-linux)，在 **Windows 11（16 GB 内存宿主）+ WSL2 Ubuntu 24.04** 环境下，从零完成 **小米平板 8 Pro（16 + 512 GB，BOE 屏，国行 HyperOS OS4.0.6.0.XPYCNXM）** 原生 macOS 27.3（已无损原地升级至 **`v1.3.3` / `26C62` 正式版 + 默认原生零转译 Metal V2**）与 Android A 槽（200 GiB 安卓 + 约 260 GiB macOS）持久化双系统构建、落盘、无损升级、引导验证与空间回收的完整实录。

> [!CAUTION]
> **合规与隐私声明**
> - 本仓库**不包含任何 Apple 专有文件**（KDK、SDK、CLTools、`BOOT.BIN`、APFS 系统镜像等），也**不包含任何小米专有固件、分区镜像或个人设备身份信息**（`IDENTITY.BIN`、`piano-memory.json`、`gpt.bin`、`boot_a.img` 等）。
> - 所有必要输入文件请严格按上游 [`counhopig/xiaomipad-8pro-macos-linux`](https://github.com/counhopig/xiaomipad-8pro-macos-linux) 文档自行获取，且绝不要上传到任何公开仓库。

---

## 实测通过的软硬件环境

| 项目 | 实测配置 |
| --- | --- |
| 目标设备 | 小米平板 8 Pro，代号 `piano`，型号 `25091RP04C`，SoC Snapdragon 8 Elite（SM8750） |
| 内存 / 存储 | **16 GB RAM + 512 GB UFS**（4096 B 扇区，共 `124,552,192` 扇区） |
| 屏幕面板 | BOE `p81_35_02_0b`（`qcom,mdss_dsi_p81_35_02_0b_dualdsi_dsc_vid`） |
| 原厂系统 | 国行 HyperOS `OS4.0.6.0.XPYCNXM`（BL 已解锁，先完成 B 槽 → A 槽安全迁移） |
| 双系统分区布局 | `android-macos`：**200 GiB Android (`userdata`)** + 1 GiB `macos_esp` + 8 MiB `macos_nvram` + **~260.26 GiB `macos`** |
| 编译宿主机 | Windows 11 Pro，Intel Core i7-12700H（14C/20T），**16 GB 物理内存**，NVMe SSD |
| Linux 构建环境 | WSL2 Ubuntu 24.04（`nestedVirtualization=true`，`memory=10GB`，`swap=16GB`，`PIANO_BUILD_JOBS=4`） |
| 上游基准 | 首次安装：`68380b7e` + `f372f43c`（`26C5035r`）；首次大升：`1.0.0+`（`b594c05e`）；**当前已原地升级：`v1.3.3`（`6b91b9ad`，`26C62` + 原生 Metal V2 + 真机启动与引导修复）** |

> [!WARNING]
> **切勿混用 Pad 6S Pro（`sheng` / SM8550）教程或脚本！**
> 网上流传的 `sheng` 相关教程、分区表、内核和驱动与 8 Pro（`piano` / SM8750）**完全不兼容**，严禁在 8 Pro 上运行任何 `*sheng*` 脚本。

---

## 硬件安全铁律（全程必须遵守）

1. **先备后写**：任何修改 GPT 或刷写 UFS 之前，必须确认 **A 槽 Android 可正常启动**（`current-slot: a`、`slot-successful:a: yes`、`slot-unbootable:a: no`），并完整保存原厂 `gpt.bin`、`table.txt`、`boot_a`、`init_boot_a`、`vendor_boot_a` 备份且多份 SHA-256 核验一致。
2. **禁止盲目切槽**：Virtual A/B 机型（`ro.virtual_ab.enabled=true`）在 B 槽运行时，严禁直接执行 `fastboot --set-active=a`；必须通过同版完整 OTA 或完整刷写 A 槽（含 `super` 内逻辑分区）使 A 槽就绪。
3. **绝不回锁 BL**：任何情况下禁止运行 `flash_all_lock.bat` 或重新上锁 Bootloader。
4. **先 RAM 试启动再写 `boot_a`**：先用纯 RAM `fastboot boot` 诊断镜像确认屏幕点亮与内核正常，再通过正式试启动确认 PMIC SDAM2 保护计数清零（`SDAM_B64` 严格解码为 8 字节且后 6 字节全零）后，才允许写入 `boot_a` 并做 RAM 全量回读校验。
5. **严禁覆盖原厂备份、严禁伪造试启动报告或手工清标记绕过保护检查**。

---

## 文档导航

按实际执行顺序阅读：

1. **[01 — Windows 11（16 GB 内存）+ WSL2 Ubuntu 24.04 环境搭建](docs/01-windows-wsl2-setup.md)**
   - 16 GB 宿主机 `.wslconfig` 调优、Docker systemd 代理配置（避开 `~/.docker/config.json` 坑）
   - WSL2 `systemd` PID 1 继承 1 个 seccomp filter 导致 `preflight.py` 报错的根因与补丁
   - 大文件断连处理、火绒 `hrdevmon` 与 `usbipd` 冲突规避、Windows USB 桥接思路
2. **[02 — 输入准备、实机内存图提取与 200 GiB 双系统构建](docs/02-inputs-and-build.md)**
   - Apple 输入清单 + 小米双版本固件拆分（`OS4.0.6.0` 11 个 + `OS3.0.303.0` 4 个 GPU/VPU blob）
   - 零写入提取 16 GB 实机 FDT 与 `piano-memory.json`
   - 实机 17/18 分区 `vm-bootsys_a/b` GUID 匹配、`boot.img` 纯 RAM 诊断启动与正式 bundle 构建
3. **[03 — B 槽切 A 槽、RAM 流式落盘、试启动排障与永久引导](docs/03-dualboot-install-and-pitfalls.md)**
   - B 槽安全迁移到 A 槽（本地同版完整 OTA + 兜底方案）
   - 绕过小米 ABL 21 GiB `fastboot flash` 断连：RAM 流式写盘 + 最后单写 4 KiB header
   - **核心排障 #1**：上游 `0066` 补丁把 ADT `/chosen/piano-boot-args`（含 `piano-reset-to=normal`）拼在 `CommandLine` 后，覆盖了试启动参数 `piano-reset-to=bootloader` 导致 180 秒重启必掉回安卓——用 `Sm8750Dwc3` 内核 USB 调试口（`1209:0001 MI_00`）在 macOS 正常清零 SDAM 后发送 `reset fastboot` 优雅解决
   - **核心排障 #2**：刷写 `boot_a` 后高通 ABL 自动将 `slot-successful:a` 重置为 `no`（`retry-count:a=7`），回读校验与首次启动 Android A 复位的处理
   - **核心排障 #3**：小米平板 8 Pro 实体键进 Fastboot 防无限重启循环技巧
4. **[04 — 双系统验收、110 MB 极简救援备份与 WSL2 C 盘空间回收](docs/04-post-install-backup-and-cleanup.md)**
   - 拔线冷启动、双系统互切、改默认密码、关闭 HyperOS 自动 OTA
   - 最小化救援包（约 110 MB）与编译环境离线归档（约 5.3 GB）打包校验
   - 解决 WSL2 `ext4.vhdx` 占满 200 GB C 盘：`SparseFile` + `fstrim` + `Optimize-VHD` 实测回收上百 GB
5. **[05 — 无损原地升级至 `1.0.0+`（`26C62` 正式版 + 原生零转译 Metal V2）](docs/05-upgrade-to-1.0.0-metal-v2.md)**
   - 保留 Data 卷、账号数据与 200 GiB 安卓，通过 `tools/install update` + RAM `blkstream` 原地替换 System / Preboot 卷（`26C5035r → 26C62`）
   - `1.0.0` 单一原生 `ld64` 容器构建、在线 Rust 容器代理透传与 `mesa-v2` 分块浅克隆避坑
   - Windows TCP 环回串口桥接 + 分块 RX 校验重试（解决 `usbser.sys` 丢字节）与 `boot_a` 重合成全量回读验收
6. **[06 — 无损原地升级至 `v1.3.3`（避开 `v1.3.2` 真机 Panic 与脚本兼容修复）](docs/06-upgrade-to-1.3.3.md)**
   - 实机踩坑复盘：`v1.3.2` 的 `sm8750_sdam_map()` 永久映射导致 `piano_reset_init()` XNU Kernel Panic（Android 正常但 macOS 无法启动），上游 `v1.3.3`（`6b91b9ad`）已彻底修复
   - `v1.3.3` 同步原生兼容高通 A/B 互换的 17/18 分区（`vm-bootsys_a/b`）GUID、修复 SDAM 试启动偏移与菜单 `boot-args` 优先级
   - `26C62` 同基底无损原地更新（不动 `/dev/sda37` 与 Android）、Windows `usbser.sys` 串口竞争重试与 `wsl-update-wrapper.py` 备份覆写修复

---

## 仓库目录结构

```text
.
├── docs/
│   ├── 01-windows-wsl2-setup.md                 # Win11 + WSL2 + Docker 搭建与避坑
│   ├── 02-inputs-and-build.md                   # 输入文件、固件拆分、FDT 提取与构建
│   ├── 03-dualboot-install-and-pitfalls.md      # 切 A 槽、流式写盘、试启动排障与永久引导
│   ├── 04-post-install-backup-and-cleanup.md    # 验收清单、备份归档与 C 盘空间回收
│   ├── 05-upgrade-to-1.0.0-metal-v2.md          # 无损原地升级 1.0.0+（26C62 + 原生 Metal V2）实录
│   └── 06-upgrade-to-1.3.3.md                   # 无损原地升级 v1.3.3 与 v1.3.2 实机 Panic 排障实录
├── patches/                                     # 历史补丁（1.0.0+ 已内置或移除 Darling，无需再打）
│   ├── wsl2-preflight-seccomp.patch             # 旧版 Darling 方案下 preflight.py seccomp 兼容补丁
│   └── arm64-parse-piano-reset-to-as-string.patch # piano_reset_init 字符串参数解析补丁（已合入 1.0.0）
└── scripts/
    ├── pad8pro-win-setup.ps1                    # Windows 侧 WSL2 / PlatformTools / usbipd 初始化脚本
    ├── pad8pro-ubuntu-setup.sh                  # WSL2 Ubuntu 24.04 依赖与仓库拉取脚本
    ├── win-com-bridge.py                        # Windows TCP 环回串口桥接（RAM 安装器 1d6b:0104）
    ├── wsl-update-wrapper.py                    # WSL2 无损升级包装器（分块 RX 重试 + 官方 main.py）
    ├── watch_macos_reset.py                     # 监听 macOS 内核 USB 串口并在桌面就绪后触发 reset fastboot
    └── pack-rescue-backup.py                    # 打包并逐文件校验最小化救援备份 zip
```

---

## 致谢与上游项目

- [`counhopig/xiaomipad-8pro-macos-linux`](https://github.com/counhopig/xiaomipad-8pro-macos-linux) — 本实战全程使用的纯 Linux + Docker 构建与安装工具链
- [`UniXNU/UniXNU`](https://github.com/UniXNU/UniXNU) 与 SM8750 / k27 原生 macOS 移植社区开发者
