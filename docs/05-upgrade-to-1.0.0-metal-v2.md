# 05 — 无损原地升级至 `1.0.0+`（macOS 27.3 `26C62` 正式版 + 原生零转译 Metal V2）

> 上游 [`counhopig/xiaomipad-8pro-macos-linux`](https://github.com/counhopig/xiaomipad-8pro-macos-linux) 发布了独立版本号 **`1.0.0`**（本实录实测跟进至 `main` **`b594c05e`**，含 `v1.0.0` 及后续 4 个触控/电源/USB 修复）。
> 如果你已经按前四章装好了双系统（例如 `68380b7e` / `26C5035r` Beta），**完全不需要清空重装、不需要重分区、也不动 Android**：`1.0.0` 已内置 `tools/install update` + RAM-Linux `blkstream` 流式写盘器，支持跨版本**原地替换 System / Preboot 卷并完整保留 Data 卷、原有账号和 200 GiB 安卓**。

---

## 1. `1.0.0+` 核心变化（为什么值得升级）

1. **默认启用原生零转译 Metal V2（`AIR → NIR → IR3 → PM4`）**：
   - 全桌面零加载 `libvulkan_freedreno.dylib`，Wired 内存直降约 **48.1%**，实机 Geekbench 7.1.2 GPU Metal 从 Turnip V1 的 ~6,168 跃升至 ~10,331（+67.5%）。
   - 保留菜单栏 `PianoStatus.app` 与 `sysctl machdep.sm8750_gpu_metal_v2=0` 一键切回 Turnip V1 兜底。
2. **macOS 27.3 `26C62` 正式版**：从 Beta `26C5035r` 跨版本升级至 `26C62` 正式版。
3. **功耗、蓝牙与稳定性全面升级**：
   - 空闲 DDR 档位从 `8` 降至 `5`（亮屏静置约 3.9 W / 息屏约 1.5–1.7 W）。
   - 蓝牙 UART RX FIFO 合并（`bluetoothd` 上下文切换 -67%，空闲唤醒 -96%）。
   - 修复 `Sm8750Video`（Iris VPU 硬编硬解）冷启 16 KiB 内核栈溢出 Panic；修复非原生缩放接缝锯齿（QSEED4）与夜览休眠唤醒重放。
   - 新增动态内存表（UEFI/DarwinLoader 直接从实时 ABL FDT 计算内存图，不再依赖 `piano-memory.json`）、软件 FileVault SecureToken、Wi-Fi 5 GHz/DFS 优选与 802.1X。
4. **构建栈大幅简化**：
   - 彻底移除旧的 Darling + CLTools 双容器方案，改为**单一无特权原生 `ld64-957.1` 容器**（`piano-macos-build:<tag>`，设 `PIANO_PULL_IMAGE=1` 可直接拉取预构建镜像）。
   - 之前章节的两个补丁（`patches/wsl2-preflight-seccomp.patch` 与 `patches/arm64-parse-piano-reset-to-as-string.patch`）在 `1.0.0+` 中**均已不再需要**。

---

## 2. 复用旧输入与准备 `1.0.0` 板级配置

### 2.1 输入文件复用（不用重新找 Apple SDK / 小米固件）

- 原先准备的 **`Kernel_Debug_Kit_26.5.2_build_25F84.dmg`**、**`iPhoneOS26.5.sdk/`**、**`MacOSX26.1.sdk/`** 以及 **`piano-firmware/`** 在 `1.0.0+` 中**完全不变**，可直接解压离线归档复用。
- 旧的 Darling/appleclang Docker 镜像**无需再导入**（`PIANO_PULL_IMAGE=1` 会直接拉取新的原生容器）。
- `26C62` IPSW 构件（约 13 GB）与 Metal V2 依赖会在构建时自动拉取校验。

> [!TIP]
> 若你从之前打包的 `Piano8Pro-Inputs-And-Repo.tar.gz` 解压恢复且里面含旧的 GPT 恢复演练稀疏目录（`rescue-200/restore-test`），解压后可先删除该演练目录，避免稀疏文件展开占满 WSL 磁盘。

### 2.2 更新仓库并基于 `1.0.0` 重新生成本机板级配置

```bash
cd ~/piano-macos/xiaomipad-8pro-macos-linux
git checkout -- tools/build-support/preflight.py   # 移除旧 WSL seccomp 补丁
git fetch --tags origin main
git pull --ff-only origin main
```

> [!IMPORTANT]
> **切勿直接沿用旧版 `preview-only-piano-a/board.toml`！**
> `1.0.0` 的 `boards/piano/board.toml` 删掉了写死的 `root_match_volume_uuid`（改为从 `disk.json` 动态注入）、新增了 `no-effaceable-storage = 1`，并将 `idle_ddr_level` 降为 `5`。
> 正确做法是**以 `1.0.0` 新的 `boards/piano/` 为底**，仅合并你本机 17/18 分区（`vm-bootsys_a/b`）的 GUID 差异到新目录 `~/piano-macos/board-piano-1.0.0/`：
> - **编译阶段（`tools/build bundle`）**：仍传入 `--board piano`（因为 Docker 容器只挂载仓库内 `boards/piano`，且容器内编译并不读取 `[[installer.protected]]`）。
> - **升级阶段（`tools/install update`）**：在宿主机导出 `export BOARD="$HOME/piano-macos/board-piano-1.0.0"`，让安装器匹配实机 17/18 分区 GUID。

---

## 3. Windows + WSL2 代理环境编译 `1.0.0+` 踩坑与解法

### 坑 #1：Metal / Metal V2 的在线 Rust 容器默认不走宿主机代理
`tools/build` 中绝大多数容器使用 `--network none`，唯独 `compile_metal` 与 `compile_metal_v2` 在未提供离线 `inputs/rustup` + `inputs/cargo` 时需要联网拉取 `nightly-2026-09-05` 工具链和 crates，但默认 bridge 网络不会继承 WSL2 的 `127.0.0.1:<代理端口>`。

**无侵入解法（不修改仓库代码，保持 `PROJECT_REVISION` 干净）**：
1. 若代理对大文件（~40 MB）容易断连，先用 `curl --http1.1 -C -` 断点续传拉下 `rustc-nightly-x86_64-unknown-linux-gnu.tar.xz` 并离线装好 `nightly-2026-09-05` + `rust-src` 到 `~/piano-macos/rustup-cache` 与 `~/piano-macos/cargo-bin-cache`。
2. 在 `/tmp/piano-docker-wrap/docker` 放一个极简包装脚本并置于 `PATH` 最前：仅当 `docker run` **未指定 `--network`** 时注入 `--network host`、代理环境变量、只读挂载 `/rustup` 与 `/cargo-ro`（仅含 `bin/`，保留 `registry/` 可写）以及 `CARGO_HTTP_MULTIPLEXING=false`；带 `--network none` 的离线容器原样透传。

### 坑 #2：`mesa-v2`（`gitlab.freedesktop.org/mesa/mesa.git`）单次 fetch 超过代理断连阈值
`1.0.0` 新增 `pins/metal-v2.lock.toml`（独立 Mesa 提交 `85fda3b36405bcaea8bffc64aa4f2651dc90770d`）。如果代理单连接 ~40 MB 会触发 GnuTLS `-9 / -110` 断连，可预先用 **partial clone + 小批量拉取大文件** 补齐本地缓存 `~/piano-macos/inputs/git/mesa-v2`：

```bash
M2="$HOME/piano-macos/inputs/git/mesa-v2"
COMMIT="85fda3b36405bcaea8bffc64aa4f2651dc90770d"
git init -q "$M2"
git -C "$M2" remote add origin https://gitlab.freedesktop.org/mesa/mesa.git
# 1. 先拉树结构与 <=50KB 小文件（约 25 MiB）
git -C "$M2" fetch --depth=1 --filter=blob:limit=50k origin "$COMMIT"
# 2. 按每批 15 个对象循环补齐剩余大文件，再移除 promisor 标记使其完全离线可用
git -C "$M2" rev-list --objects --missing=print "$COMMIT" | awk '/^\?/ {print substr($1,2)}' \
  | xargs -n 15 sh -c 'M2="$1"; shift; for i in 1 2 3 4 5; do git -C "$M2" fetch --no-tags --no-write-fetch-head -q origin "$@" && exit 0; sleep 1; done; exit 1' _ "$M2"
git -C "$M2" config --unset remote.origin.promisor || true
git -C "$M2" config --unset remote.origin.partialclonefilter || true
git -C "$M2" checkout -f "$COMMIT"
```

### 正式构建 200 GiB 双系统升级包

```bash
export PATH="/tmp/piano-docker-wrap:$PATH"
export PIANO_BUILD_JOBS=4
export PIANO_PULL_IMAGE=1

cd ~/piano-macos/xiaomipad-8pro-macos-linux
python3 tools/build bundle \
  --board piano \
  --inputs ~/piano-macos/inputs \
  --output ~/piano-macos/out-piano-1.0.0 \
  --layout android-macos \
  --disk-sectors 124552192 \
  --android-gib 200
```

实测 16 GB 内存 + WSL2 宿主机全程约 45 分钟完成，`BOOT.BIN`（15,410 Mach-O slices，0 missing）与 `bundle-android-macos`（`store_bytes = 279453872128`，与现有 `/dev/sda37` 字节完全一致）校验一次通过。

---

## 4. 无损原地升级（Windows 串口桥接 + 官方 `tools/install update`）

### 坑 #3：Windows `usbser.sys` 串口驱动大块接收丢字节
在 Windows 11 宿主机（特别是装了火绒 `hrdevmon` 过滤驱动不便使用 `usbipd` 时），通过 Windows `pyserial` 打开 RAM 安装器的 USB ACM 串口（`1d6b:0104`）转发给 WSL2 有两个注意事项：
1. **不要用 Windows→WSL 标准输出管道传大块二进制流**，利用 `.wslconfig` 的 `networkingMode=mirrored` 走本地 `127.0.0.1` TCP 环回转发更稳（见 [scripts/win-com-bridge.py](../scripts/win-com-bridge.py)）。
2. **`usbser.sys` 在平板单次连续发送超过数百 KB 时可能丢字节**（表现为 `read_macos` 或下载 `boot_a.img` 时触发 `gzip CRC check failed` / `invalid block type`）。在包装脚本中把 `read_macos` 切为 32 块（128 KiB）、`download` 切为 256 KiB 分块并自带 gzip CRC 校验重试后，实测读取 8,719 个 APFS 块、下载备份 96 MB `boot_a.img` + 167 MB `BOOT.BIN` 全程零错误；而主机→平板的 20.1 GiB `blkstream` 流式写盘自带逐 4 MiB 帧 CRC-32 校验与 `OK` 确认，实测稳定跑在 **30–36 MB/s**（见 [scripts/wsl-update-wrapper.py](../scripts/wsl-update-wrapper.py)）。

### 第一步：纯只读升级预览（必做，零写入）

平板进入 bootloader Fastboot（确认 `current-slot: a`、`slot-successful:a: yes`、`slot-unbootable:a: no`）后执行：

```bash
export BOARD="$HOME/piano-macos/board-piano-1.0.0"
python3 scripts/wsl-update-wrapper.py update \
  --serial <你的设备序列号> \
  --bundle ~/piano-macos/out-piano-1.0.0/bundle-android-macos \
  --work ~/piano-macos/update-piano-1.0.0/work-preview \
  --fastboot /path/to/fastboot-win
```

重点核对输出：
- `Installed VERSION: 0.11.0` → `Candidate VERSION: 1.0.0`
- `System: 84581E99-... -> A1F403C5-...: the System and Preboot volumes are replaced in checkpoint ...; the Data volume and the other volumes are not written`
- `boot_a: re-hook required`（因 `1.0.0` 升级了动态内存表 UEFI）
- 结尾提示 `Returned to fastboot without issuing storage write commands.`

### 第二步：执行无损原地升级（加 `--execute`）

确认预览无误后，换一个全新 `--work` 目录（保留原备份目录不动）并追加 `--execute`：

```bash
export BOARD="$HOME/piano-macos/board-piano-1.0.0"
python3 scripts/wsl-update-wrapper.py update \
  --serial <你的设备序列号> \
  --bundle ~/piano-macos/out-piano-1.0.0/bundle-android-macos \
  --work ~/piano-macos/update-piano-1.0.0/work-exec \
  --fastboot /path/to/fastboot-win \
  --execute
```

升级器按序自动完成：
1. 备份当前 `boot_a.img`、`BOOT.BIN`、`VERSION`、`UniXNU.efi`、`unixnu.toml` 到 `work-exec/update-backup/`，并在主机合成新版 v4 `boot-target.img`；
2. 通过 `blkstream` 向 `/dev/sda37` 空闲块写入 **20.1 GiB**（`pages.sparse` + `bitmap.sparse`）→ 清页缓存回读 SHA-256 校验 → 原子提交新 APFS checkpoint（`commit.sparse` + `copy.sparse`）；
3. 原子替换 ESP 上的 `BOOT.BIN`、`VERSION`、`UniXNU.efi`，移除旧 `BOOT.PREV.BIN`；
4. 写入临时试启动 `unixnu-update-trial.toml` 并 `fastboot boot uefi-esp.img` 试启动新版 macOS。

### 坑 #4：试启动阶段若 180 秒重启未自动落回 Fastboot
与首次安装类似，由于 `BOOT.BIN` 默认 ADT 含 `piano-reset-to=normal`，若试启动进入新 macOS 桌面后没有自动落回 Fastboot：
- 确认新 macOS 已进入桌面且持续运行（例如通过 `1209:0001` `MI_00` 内核串口确认 `uptime > 90 s`、`WindowServer` 与 `boot-healthy` 已完成）后，在串口发送 `live off` + `reset fastboot` 即可直接回到 ABL Fastboot（或在重启黑屏瞬间按住**音量下**）。
- 若恰好错过 300 秒超时窗口：此时 System/Preboot 与 ESP 已全部无损升级完成，`boot_a` 尚未改写；进入 RAM 安装器执行 `installer-device check-default-boot` 确认 `SDAM_B64=AAAAAAAAAAA=`（`trial_healthy == True`）后，从 `update-backup/` 恢复干净的 `unixnu.toml`，刷入已合成的 `boot-target.img` 并做 RAM 全量 `sha256sum /dev/disk/by-partlabel/boot_a` 回读校验，最后 `fastboot reboot` 即可。

---

## 5. 升级后验收与空间回收

1. **双系统实机验收**：
   - 拔线冷启动进入 **macOS 27.3 `26C62`**，确认原有账号与应用数据全部保留、无 3 分钟定时重启，菜单栏 `PianoStatus` 默认处于 **Metal V2**。
   - 重启在 UniXNU 菜单选择进入 **Android A** 一次，自动将 `slot-successful:a` 标回 `yes`（确认 200 GiB 数据完整、自动 OTA 保持关闭），再切回 macOS。
2. **补充归档（仅约 15 MB）**：将新版已验签的 `boot-target-1.0.0.img`、`board-piano-1.0.0/`、升级日志与 `install.json` 打包并做 SHA-256 校验存至私人备份目录（**切勿提交到公开仓库**）。
3. **清理 WSL2 与 C 盘空间回收**：
   ```bash
   rm -rf ~/piano-macos /tmp/piano-docker-wrap
   docker system prune -af
   ```
   随后在 Windows PowerShell 执行 `wsl -d Ubuntu-24.04 -u root -- fstrim -v /`，即可一次性将本次构建和写盘占用的约 90+ GB 空间归还给 C 盘。
