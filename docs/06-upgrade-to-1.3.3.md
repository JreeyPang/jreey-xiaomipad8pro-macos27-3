# 06 — 无损原地升级至 `v1.3.3`（避开 `v1.3.2` 真机 Panic 与脚本兼容修复）

本文记录在已完成 `1.0.0+`（`26C62`）双系统安装的小米平板 8 Pro（`piano`，16 + 512 GB）上，实测升级 `v1.3.2` 踩坑并最终无损原地升级至 **`v1.3.3`（`6b91b9ad`）** 的完整排查与操作要点。

---

## 1. 为什么必须跳过 `v1.3.2`、直接升 `v1.3.3`

在实机刷入 `v1.3.2`（`1f79d8fc`）后，出现了 **Android A 槽正常进入，但选择 macOS 无法进入** 的现象。对照上游 `v1.3.2..v1.3.3`（`6b91b9ad`）提交记录，确认是 `v1.3.2` 本身的真机缺陷，且全部已在 `v1.3.3` 修复：

| 提交 | 修复内容 | 对实机的影响 |
| --- | --- | --- |
| `9b696129` | `sm8750_sdam_map()` 改用 `ml_io_map_unmappable(..., VM_WIMG_IO)` | **根因修复**：`v1.3.2` 用 `ml_io_map()` 建立了 `KMA_PERMANENT` 永久映射，随后 `piano_reset_init()` 调用 `ml_io_unmap()` 会在真机上直接触发 XNU Kernel Panic |
| `be1f28cd` / `d09ddff1` | `UniXNU` 将菜单追加的 `boot-args` 拼到 ADT `/chosen/piano-boot-args` 尾部 | 解决 `BOOT.BIN` boot-args 超过 1023 字节时，ADT 尾部 `piano-reset-to=normal` 覆盖试启动参数 `piano-reset-to=bootloader` 的问题 |
| `dd3f938b` | 将 `sdam_trial_offset` 从 `0x7d` 迁移至 `0x45` | 小米/高通固件在 Fastboot 重启时会把 PMIC SDAM2 `0x7d..0x7f` 清零，`0x45..0x46` 经两台 `piano` 真机实测可跨 Fastboot 持久化 |
| `d89758e0` | 安装器原生接受受保护分区的 Qualcomm A/B 互换 Type GUID | **不再需要手工修改 `boards/piano/board.toml` 适配 17/18 分区（`vm-bootsys_a/b`）GUID 互换** |

---

## 2. 本次升级的改动范围（同 `26C62` 基底，数据完全不动）

因为已安装的 `1.0.0+` 与 `v1.3.3` 同属 macOS 27.3 **`26C62`** 基底，`root_code_sha256` 完全一致（`d775713f...`）：

- **不动**：`/dev/sda37`（macOS System / Preboot / Data APFS 卷）与 Android 全部数据分区。
- **更新**：
  - `/dev/sda35`（`macos_esp`）原子替换并 SHA-256 核验 `EFI/DARWIN/BOOT.BIN`、`EFI/DARWIN/VERSION`（`1.3.3`）与 `EFI/UniXNU/UniXNU.efi`。
  - 若从 `1.0.0+` 直接升级，会重新合成并经 RAM UEFI 试启动验证后刷写 `boot_a`（Stage 0 + UEFI）；若此前已刷过 `v1.3.2` 的 `boot_a`，`v1.3.3` 预检会直接识别为 `boot_a: unchanged`，仅更新 ESP 并在 1–2 分钟内完成。

---

## 3. Windows + WSL2 构建与刷写实操避坑

### 3.1 复用离线依赖与在线容器代理透传

1. 离线基础镜像（`gunyahvm-macos-kit-build` / `appleclang`）可直接 `docker load`，D 盘离线 `inputs/` 解压时务必排除历史 `rescue-200` 目录（避免 `tar` 扫描数百 GB 稀疏测试文件）。
2. 为 `tools/build` 的在线 Rust 容器（`metal` / `metal-v2`）准备临时 Docker 包装脚本（仅对**未带 `--network=none`** 的 `docker run` 注入 `--network=host` 与本地代理环境变量），不影响 `--network=none` 离线容器。
3. 预拉 `mesa-v2` 时可先从本地 `inputs/git/mesa` 做浅拷贝再 `fetch --depth=1` 指定 commit，减少代理断连风险。

### 3.2 本仓库脚本的 2 处重要兼容性修复

- **`scripts/win-com-bridge.py`**：Windows `usbser.sys` 枚举出 `COMx` 后约 50 ms 内直接 `serial.Serial()` 可能触发瞬态 `FileNotFoundError` / `SerialException`，现已加入 **20 次 × 0.5 s 自动重试**。
- **`scripts/wsl-update-wrapper.py`**：`v1.3.3` 的 `tools/installer/main.py` 在 ESP 备份阶段会对同一本地路径下载 `BOOT.PREV.ID` 两次；原脚本使用 `open('xb')` 会触发 `FileExistsError`，现已修正为 `open('wb')`。

### 3.3 官方只读预检与执行

```bash
export UPSTREAM_REPO=~/piano-133/xiaomipad-8pro-macos-linux
export WIN_PYTHON=/mnt/d/ProgramData/anaconda3/python.exe
export WIN_BRIDGE_PY='C:\path\to\win-com-bridge.py'
export BOARD=piano

# 1) 只读预检（不写入任何存储）
python3 -u scripts/wsl-update-wrapper.py update \
  --serial <YOUR_SERIAL> \
  --bundle ~/piano-133/out-piano-1.3.3/bundle-android-macos \
  --work ~/piano-133/update-1.3.3/work-preview \
  --fastboot ~/piano-133/update-1.3.3/fastboot-win

# 2) 确认 "the macos partition is not written" 后正式执行
python3 -u scripts/wsl-update-wrapper.py update \
  --serial <YOUR_SERIAL> \
  --bundle ~/piano-133/out-piano-1.3.3/bundle-android-macos \
  --work ~/piano-133/update-1.3.3/work-exec \
  --fastboot ~/piano-133/update-1.3.3/fastboot-win \
  --execute
```

> [!NOTE]
> **关于 `boot_slot.py` 在 Windows USB 串口下的警告**：若日志末尾出现 `WARNING boot_a is not marked as started successfully: corrupt base64 read ...; the partition table was put back as it was`，说明 `boot_slot.py` 在读取 `/dev/sde` 扇区时触发了 Windows `usbser.sys` 单次大包抖动，已安全回滚未改写 LUN4 GPT。
> - 若本次 `boot_a: unchanged` 且此前 `slot-successful:a` 已为 `yes`，则槽位状态本来就是正常的；
> - 若本次重新刷写了 `boot_a`，只需从 UniXNU 菜单进一次 **Android A** 并待其完全进入桌面，HyperOS 就会自动重新标记 `slot-successful:a = yes`。

---

## 4. 升级后验收与空间回收

1. 确认 **macOS `v1.3.3` 桌面**（以及触控、Wi-Fi、USB 设备 `1209:0001`）与 **Android A** 均正常进入，继续保持 HyperOS 自动 OTA 关闭。
2. 将 `install.json`、`VERSION`、`stage0.bin`、`uefi-esp.img`、`UniXNU.efi`、`boards/piano/*` 与 `preview.log`/`execute.log` 打包归档至非系统盘备份目录并记录 SHA-256。
3. 清理 WSL2 临时编译目录与 Docker 镜像，执行 `wsl -d Ubuntu-24.04 -u root -- fstrim -v /` 回收 C 盘约 100+ GB 空间。
