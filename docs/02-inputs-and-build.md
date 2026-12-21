# 02 — 输入文件准备、实机内存图提取与 200 GiB 双系统构建

本节记录在 `~/piano-macos/inputs/` 下准备全部构建输入、零写入提取本机 16 GB 内存映射，以及构建最终 200 GiB 双系统安装包的完整流程与关键踩坑点。

---

## 1. 输入文件准备清单（`~/piano-macos/inputs/`）

所有专有文件均需自行获取并放入 `~/piano-macos/inputs/`，通过上游 SHA-256 校验后再开始构建。

### 1.1 Apple 与 Linux 侧输入
- `Kernel_Debug_Kit_26.5.2_build_25F84.dmg`
- `iPhoneOS26.5.sdk/`
- `MacOSX26.1.sdk/`
- `CLTools-052-59890.pkg`
- `debs_20260608.zip`
- `apple-codesign-0.29.0-x86_64-unknown-linux-musl.tar.gz`
- Ubuntu `6.14.0-29` guest `.deb` 包、`dtc`/`libfdt1`、`piano-ubuntu-v1.6.7-boot.zip`
- `inputs/git/` 下预缓存的上游 Git 仓库（`builder`、`xnu`、`uefi/*`、`mesa`、`metal2vulkan` 等）

### 1.2 小米平板 8 Pro 15/15 专有固件（重点踩坑！）
目录：`~/piano-macos/inputs/piano-firmware/`。

**实测最大的固件坑：HyperOS `OS4.0.6.0.XPYCNXM` 不能单包凑齐全部 15 个固件，必须跨两个版本提取！**

| 来源官方包 | 提取的固件（共 15 个） | 说明 |
| --- | --- | --- |
| 国行 **`OS4.0.6.0.XPYCNXM`** 完整 OTA | 共 **11 个**：触控 BOE & CSOT（2 个）、`MCU_Upgrade.bin`、`fs19xx.fsm`、`Adreno830/gen80000_gmu.bin`、以及 WCN7860 Wi-Fi/BT 6 个固件 | 从 `modem.img` 提取 WCN7860 时注意文件名映射：`image/peach/bd_p81.elf` → `bdwlan.elf`，`regdb_xiaomi.bin` → `regdb.bin` |
| 国行 **`OS3.0.303.0.WPYCNXM`** 完整包 | 共 **4 个 GPU/VPU 固定版本 blob**：`Sm8750Video/vpu35_4v.mbn`、`Adreno830/gen80000_sqe.fw`、`Adreno830/gen80000_aqe.fw`、`Adreno830/gen80000_zap.mbn` | 上游 `tools/stock-inputs.py` 对这 4 个 GPU/VPU 固件锁定了 `OS3.0.303.0` 的 SHA-256；小米 CDN 对 HTTP Range 分片抓取极易中断，建议直接下载完整包用 `payload-dumper-go` 提取 |

放齐后务必运行上游校验脚本，确认 15/15 全部通过：

```bash
cd ~/piano-macos/xiaomipad-8pro-macos-linux
python3 tools/stock-inputs.py --inputs ~/piano-macos/inputs
```

---

## 2. 零写入提取本机 16 GB 实机内存图（`piano-memory.json`）

不同内存容量（12 GB vs 16 GB）和不同出厂批次的 DDR 内存映射不同，**严禁套用别人的 `piano-memory.json`**，必须从自己的平板实机提取。

1. 先构建纯 RAM 维护镜像 `installer.img`（96 MiB）。
2. 平板进入 Fastboot，使用**不写入闪存**的纯 RAM 启动：
   ```bash
   fastboot -s <SERIAL> boot installer.img
   ```
3. 平板会枚举出一个 USB ACM 串口（VID:PID `1d6b:0104`，Windows 下识别为 `COMx`）。
4. **串口读取踩坑记录**：
   - `boot/installer/server` 只认 `I[0-9]*` 格式的指令 token（例如 `I501`），其他前缀会超时无响应。
   - RAM initramfs 里没有 `/tmp`，临时文件必须放 `/run`。
   - 单次传输 100 KB 以上 base64 容易打爆 Windows `SerialPort` 缓冲区；建议设置 `rx_size=1048576`，按 **4 KiB–16 KiB 分块读取** `/sys/firmware/fdt`，并与设备端 `sha256sum /sys/firmware/fdt` 逐字节核验一致。
5. 用提取的 FDT 生成 `~/piano-macos/inputs/piano-memory.json`（16 GB 机型 DDR 顶部为 `0xc00000000`）。

---

## 3. 零写入诊断启动验证（强烈建议先做！）

在正式构建 22 GiB 大包和触碰分区表之前，先构建一个约 113 MiB 的纯 RAM 诊断镜像 `boot.img`（带 `--development --reset-after 60 --boot-arg piano-reset-to=bootloader`），用 `fastboot boot boot.img` 验证：

- **预期现象**：BOE 屏幕点亮并刷出密密麻麻的白色 XNU 内核日志，60 秒后自动重启回到 Fastboot。
- **意义**：零写入验证了本机 `piano-memory.json`、显示面板 GOP、内核补丁与设备树全部匹配。

---

## 4. 关键构建细节（实机 17/18 分区匹配与 200 GiB 方案）

### 4.1 匹配实机 `vm-bootsys_a/b` 分区类型 GUID（切勿硬改 GPT！）
在把平板通过同版 OTA 迁移到 A 槽（见 [03 节](03-dualboot-install-and-pitfalls.md)）后，实机 GPT 第 17/18 号分区 `vm-bootsys_a` / `vm-bootsys_b` 的类型 GUID 与分区标志可能和仓库默认 `boards/piano/board.toml` 略有差异。

- **正确原则**：复制一份自定义 BOARD 目录（例如 `preview-only-piano-a/`，包含 `board.toml`、`gop.toml` 和 DTS），将 `board.toml` 中的受保护分区表 17/18 项匹配到你的实机 `table.txt`；**严禁去修改实机 GPT 受保护分区（1–33）来迎合默认配置！**

### 4.2 应用 `piano-reset-to` 字符串解析补丁
在上游 `68380b7e` 上，`0057` 补丁误用了 `PE_parse_boot_argn("piano-reset-to", ...)`（按整数解析，无法解析字符串 `"bootloader"`）。构建前请确认已合入上游修正补丁 [patches/arm64-parse-piano-reset-to-as-string.patch](../patches/arm64-parse-piano-reset-to-as-string.patch)（上游 commit `f372f43c`）。

### 4.3 200 GiB 双系统布局规划与构建
512 GB UFS（`124,552,192` 个 4096 B 扇区）选择 `--layout android-macos --android-gib 200` 时，实际扇区分配如下（1–33 受保护分区原封不动）：

| 分区号与名称 | 起止 LBA（含首尾） | 容量 |
| --- | --- | --- |
| 1–33（含 `super`） | `6` – `3632127` | 保持原厂不动 |
| `34 userdata` | `3632128` – `56060927` | **200 GiB**（后留 4 MiB 间隔） |
| `35 macos_esp` | `56061952` – `56324095` | **1 GiB** |
| `36 macos_nvram` | `56324096` – `56326143` | **8 MiB** |
| `37 macos` | `56326144` – `124552186` | **279,453,872,128 B（约 260.26 GiB）** |

在宿主机执行完整构建（输出目录必须在仓库外，如 `~/piano-macos/out-piano-200`）：

- 构建完成且通过自检的标志：`PASS BOOT.BIN: 15411 Mach-O slices, 0 missing`，生成包含 `BOOT.BIN`、`disk.sparse`（约 21–22 GiB）、`disk-header.sparse`（4 KiB）、`esp.fat`（1 GiB）、`installer.img`、`stage0.bin`、`uefi-esp.img`、`UniXNU.efi`、`unixnu.toml`、`VERSION`、`install.json` 的完整 `bundle/`。
- **提醒**：构建出的 bundle 与中间产物非常占空间（每个构建目录约 25–61 GB），请提前确保 C 盘或 WSL 磁盘有 100 GB+ 余量，装机完成后可按 [04 节](04-post-install-backup-and-cleanup.md) 彻底回收。
